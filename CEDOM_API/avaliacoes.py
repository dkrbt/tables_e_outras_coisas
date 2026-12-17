"""
Resultados escolares (dashboard do SIGE) dentro do banco CEDOM.

O dashboard identifica o aluno só por nome + turma; aqui cada par vira uma
identidade (alunos_sige) ligada, quando possível, ao aluno do cadastro CEDOM
(tabela registros/alunos). Notas, faltas e frequência ficam em tabelas
próprias e são remontadas no mesmo formato que o dashboard já usava.

Uso pela linha de comando (no servidor):
  python3 servidor.py --dados DIR --importar-dashboard dashboard.html [--ano 2026] [--forcar]
  python3 servidor.py --dados DIR --recruzar [--ano 2026]
"""
import difflib
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict

import servidor as srv

PERIODOS_BIM = ("B1", "B2", "B3", "B4")
PERIODOS = PERIODOS_BIM + ("ANUAL",)
VINCULOS = ("exato", "nome_original", "remanejado", "manual", "sem_par", "ambiguo")
TEXTO_MAX = 1000

# Situação do SIGE que equivale a "Ativo" no cadastro (o aluno segue na escola)
SIGE_CURSANDO = {"Ativo", "Aprovado", "Reprovado", "Sem Notas"}


def criar_tabelas(con):
    con.executescript("""
        CREATE TABLE IF NOT EXISTS avaliacoes_importacoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ano INTEGER NOT NULL,
            fonte TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            periodos TEXT NOT NULL,
            resumo TEXT NOT NULL,
            importado_por TEXT NOT NULL,
            importado_em TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS alunos_sige (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ano INTEGER NOT NULL,
            nome_sige TEXT NOT NULL,
            nome_norm TEXT NOT NULL,
            turma TEXT NOT NULL,
            aluno_id TEXT,
            vinculo TEXT NOT NULL,
            vinculado_por TEXT,
            vinculado_em TEXT,
            UNIQUE (ano, nome_norm, turma)
        );
        CREATE INDEX IF NOT EXISTS idx_alunos_sige_aluno ON alunos_sige(aluno_id);
        CREATE TABLE IF NOT EXISTS avaliacoes_turmas (
            ano INTEGER NOT NULL,
            periodo TEXT NOT NULL,
            turma TEXT NOT NULL,
            ordem INTEGER NOT NULL,
            agregados TEXT NOT NULL,
            top_faltas TEXT NOT NULL,
            importacao_id INTEGER NOT NULL REFERENCES avaliacoes_importacoes(id),
            PRIMARY KEY (ano, periodo, turma)
        );
        CREATE TABLE IF NOT EXISTS avaliacoes_alunos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ano INTEGER NOT NULL,
            periodo TEXT NOT NULL,
            turma TEXT NOT NULL,
            ordem INTEGER NOT NULL,
            aluno_sige_id INTEGER NOT NULL REFERENCES alunos_sige(id),
            situacao_sige TEXT NOT NULL,
            media REAL,
            faltas INTEGER,
            freq REAL,
            freq_anual REAL,
            faltas_ano INTEGER,
            importacao_id INTEGER NOT NULL REFERENCES avaliacoes_importacoes(id),
            UNIQUE (ano, periodo, turma, aluno_sige_id)
        );
        CREATE INDEX IF NOT EXISTS idx_av_alunos_sige ON avaliacoes_alunos(aluno_sige_id);
        CREATE TABLE IF NOT EXISTS avaliacoes_notas (
            avaliacao_id INTEGER NOT NULL REFERENCES avaliacoes_alunos(id) ON DELETE CASCADE,
            disciplina TEXT NOT NULL,
            nota REAL,
            faltas INTEGER,
            PRIMARY KEY (avaliacao_id, disciplina)
        );
        CREATE TABLE IF NOT EXISTS avaliacoes_divergencias (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ano INTEGER NOT NULL,
            tipo TEXT NOT NULL,
            severidade TEXT NOT NULL,
            aluno_sige_id INTEGER REFERENCES alunos_sige(id),
            aluno_id TEXT,
            nome_sige TEXT,
            turma_sige TEXT,
            turma_cedom TEXT,
            detalhes TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS conselho_pauta (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ano INTEGER NOT NULL,
            turma TEXT NOT NULL,
            nome TEXT NOT NULL,
            aluno_sige_id INTEGER REFERENCES alunos_sige(id),
            data TEXT NOT NULL,
            periodo TEXT NOT NULL,
            situacoes TEXT NOT NULL,
            encaminhamento TEXT NOT NULL,
            responsavel TEXT NOT NULL,
            prazo TEXT NOT NULL,
            obs TEXT NOT NULL,
            criado_por TEXT NOT NULL,
            criado_em TEXT NOT NULL,
            excluido_por TEXT,
            excluido_em TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_pauta_turma ON conselho_pauta(ano, turma);
        CREATE TABLE IF NOT EXISTS conselho_anotacoes (
            ano INTEGER NOT NULL,
            chave TEXT NOT NULL,
            texto TEXT NOT NULL,
            responsavel TEXT NOT NULL,
            data TEXT NOT NULL,
            versao INTEGER NOT NULL,
            atualizado_por TEXT NOT NULL,
            atualizado_em TEXT NOT NULL,
            PRIMARY KEY (ano, chave)
        );
        -- Situação final (reprovado/transferido) por matrícula, cifrada com a chave do sistema
        CREATE TABLE IF NOT EXISTS resultado_final (
            ano INTEGER PRIMARY KEY,
            dados TEXT NOT NULL,
            versao INTEGER NOT NULL,
            atualizado_por TEXT NOT NULL,
            atualizado_em TEXT NOT NULL
        );
    """)


# ---------------------------------------------------------------------------
# Normalização
# ---------------------------------------------------------------------------
def normalizar_nome(nome):
    sem_acento = unicodedata.normalize("NFD", nome or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 ]", " ", sem_acento)).strip().upper()


def normalizar_turma(turma):
    m = re.fullmatch(r"\s*(\d+)\s*[º°ª]?\s*([A-Za-z])\s*", turma or "")
    return f"{m.group(1)}{m.group(2).upper()}" if m else (turma or "").strip().upper()


def turma_destino(situacao):
    m = re.search(r"Remanejado\s*\(([A-Za-z0-9]+)\)", situacao or "")
    return m.group(1).upper() if m else None


def situacao_comparavel(sige):
    if sige in SIGE_CURSANDO:
        return "Ativo"
    if turma_destino(sige) or sige == "Remanejado":
        return "Remanejado"
    return sige


# ---------------------------------------------------------------------------
# Leitura do dashboard HTML (variáveis bimestresData e anualData)
# ---------------------------------------------------------------------------
def ler_dashboard_html(texto):
    dec = json.JSONDecoder()
    dados = {}
    for var in ("bimestresData", "anualData"):
        m = re.search(r"(?:const|let|var)\s+" + var + r"\s*=\s*", texto)
        if not m:
            raise ValueError(f"o arquivo não tem a variável {var}")
        dados[var], _ = dec.raw_decode(texto, m.end())
    return dados


def periodos_de(dados):
    bim = dados.get("bimestresData") or {}
    ps = [p for p in PERIODOS_BIM if bim.get(p)]
    if dados.get("anualData"):
        ps.append("ANUAL")
    return ps


def turmas_do_periodo(dados, periodo):
    return (dados.get("anualData") or []) if periodo == "ANUAL" else (dados.get("bimestresData") or {}).get(periodo) or []


# ---------------------------------------------------------------------------
# Cruzamento SIGE × CEDOM
# ---------------------------------------------------------------------------
def carregar_cadastro(con):
    return [json.loads(d) for (d,) in con.execute("SELECT dados FROM registros WHERE tabela = 'alunos' ORDER BY ordem")]


def sugerir(cadastro, nome_norm, turma, minimo=0.85):
    """Nomes parecidos na mesma turma, só para ajudar a conferência humana (nunca vincula sozinho)."""
    candidatos = []
    for a in cadastro:
        if normalizar_turma(a.get("turma")) != turma:
            continue
        nota = difflib.SequenceMatcher(None, nome_norm, normalizar_nome(a.get("nome"))).ratio()
        if nota >= minimo:
            candidatos.append((nota, str(a["id"])))
    return [{"aluno_id": i, "semelhanca": round(n, 2)} for n, i in sorted(candidatos, reverse=True)[:3]]


def cruzar(con, ano, usuario="sistema", ip=None):
    """Liga cada identidade do SIGE a um aluno do cadastro e refaz o relatório de divergências."""
    cadastro = carregar_cadastro(con)
    por_id = {str(a["id"]): a for a in cadastro}
    por_turma_nome, por_turma_original, por_nome = defaultdict(list), defaultdict(list), defaultdict(list)
    for a in cadastro:
        t = normalizar_turma(a.get("turma"))
        por_turma_nome[(t, normalizar_nome(a.get("nome")))].append(a)
        por_nome[normalizar_nome(a.get("nome"))].append(a)
        if a.get("nome_original"):
            por_turma_original[(t, normalizar_nome(a["nome_original"]))].append(a)
            if normalizar_nome(a["nome_original"]) != normalizar_nome(a.get("nome")):
                por_nome[normalizar_nome(a["nome_original"])].append(a)

    # situação mais recente de cada identidade no SIGE (ANUAL vence os bimestres)
    ordem_periodo = {p: i for i, p in enumerate(PERIODOS)}
    ultima = {}
    for sid, periodo, situacao in con.execute(
            "SELECT aluno_sige_id, periodo, situacao_sige FROM avaliacoes_alunos WHERE ano = ?", (ano,)):
        if sid not in ultima or ordem_periodo[periodo] > ordem_periodo[ultima[sid][0]]:
            ultima[sid] = (periodo, situacao)

    divergencias = []

    def divergir(tipo, severidade, ident, aluno=None, **detalhes):
        divergencias.append((ano, tipo, severidade, ident and ident[0], aluno and str(aluno["id"]),
                             ident and ident[1], ident and ident[2],
                             aluno and normalizar_turma(aluno.get("turma")),
                             json.dumps({"aluno_id": aluno and str(aluno["id"]), **detalhes}, ensure_ascii=False)))

    contagem = Counter()
    vinculados = set()
    for sid, nome_sige, nome_norm, turma, aluno_id, vinculo in con.execute(
            "SELECT id, nome_sige, nome_norm, turma, aluno_id, vinculo FROM alunos_sige WHERE ano = ?", (ano,)).fetchall():
        ident = (sid, nome_sige, turma)
        escolhido = None
        if vinculo == "manual" and aluno_id in por_id:
            escolhido, novo = por_id[aluno_id], "manual"
        else:
            exatos = por_turma_nome.get((turma, nome_norm), [])
            originais = por_turma_original.get((turma, nome_norm), [])
            fora = [a for a in por_nome.get(nome_norm, []) if normalizar_turma(a.get("turma")) != turma]
            if len(exatos) == 1:
                escolhido, novo = exatos[0], "exato"
            elif len(exatos) > 1:
                novo = "ambiguo"
                divergir("AMBIGUO", "alta", ident, candidatos=[str(a["id"]) for a in exatos])
            elif len(originais) == 1:
                escolhido, novo = originais[0], "nome_original"
                divergir("NOME_VIA_ORIGINAL", "info", ident, escolhido)
            elif len(fora) == 1:
                escolhido, novo = fora[0], "remanejado"
                if normalizar_turma(escolhido.get("remanejado_de")) != turma:  # saiu desta turma: não é divergência
                    divergir("TURMA_DIVERGENTE", "media", ident, escolhido)
            elif len(fora) > 1:
                novo = "ambiguo"
                divergir("AMBIGUO", "alta", ident, candidatos=[str(a["id"]) for a in fora])
            else:
                novo = "sem_par"
                divergir("SEM_PAR", "alta", ident, sugestoes=sugerir(cadastro, nome_norm, turma))
        novo_id = escolhido and str(escolhido["id"])
        if (novo_id, novo) != (aluno_id, vinculo):
            con.execute("UPDATE alunos_sige SET aluno_id = ?, vinculo = ?, vinculado_por = ?, vinculado_em = ? WHERE id = ?",
                        (novo_id, novo, "sistema", srv.agora(), sid))
        contagem[novo] += 1
        if escolhido:
            vinculados.add(novo_id)
            sige = (ultima.get(sid) or (None, None))[1]
            cedom = escolhido.get("situacao") or "Ativo"
            if turma == normalizar_turma(escolhido.get("remanejado_de")) != normalizar_turma(escolhido.get("turma")):
                cedom = "Remanejado"  # na turma de origem o SIGE mostra quem saiu como remanejado
            if sige and situacao_comparavel(sige) != situacao_comparavel(cedom):
                divergir("SITUACAO_DIVERGENTE", "alta" if "Transferido" in (sige, cedom) else "media",
                         ident, escolhido, sige=sige, cedom=cedom)

    for a in cadastro:
        if (a.get("situacao") or "Ativo") == "Ativo" and str(a["id"]) not in vinculados:
            divergir("SO_NO_CEDOM", "media", None, a, turma=normalizar_turma(a.get("turma")))

    con.execute("DELETE FROM avaliacoes_divergencias WHERE ano = ?", (ano,))
    con.executemany(
        "INSERT INTO avaliacoes_divergencias (ano, tipo, severidade, aluno_sige_id, aluno_id, nome_sige, turma_sige, turma_cedom, detalhes)"
        " VALUES (?,?,?,?,?,?,?,?,?)", divergencias)
    return {"vinculos": dict(contagem), "divergencias": dict(Counter(d[1] for d in divergencias))}


def vincular_manual(con, aluno_sige_id, aluno_id, usuario, ip, ano=None):
    linha = con.execute("SELECT ano, aluno_id, vinculo FROM alunos_sige WHERE id = ?", (aluno_sige_id,)).fetchone()
    if not linha:
        raise srv.ErroCliente(404, "Aluno do SIGE não encontrado")
    if aluno_id is not None:
        aluno_id = str(aluno_id)
        if not con.execute("SELECT 1 FROM registros WHERE tabela = 'alunos' AND id = ?", (aluno_id,)).fetchone():
            raise srv.ErroCliente(400, "Aluno do cadastro não encontrado")
    con.execute("BEGIN IMMEDIATE")
    try:
        if aluno_id is None:
            # desfazer o vínculo manual: o cruzamento automático decide de novo
            con.execute("UPDATE alunos_sige SET vinculo = 'sem_par', aluno_id = NULL, vinculado_por = ?, vinculado_em = ? WHERE id = ?",
                        (usuario, srv.agora(), aluno_sige_id))
        else:
            con.execute("UPDATE alunos_sige SET aluno_id = ?, vinculo = 'manual', vinculado_por = ?, vinculado_em = ? WHERE id = ?",
                        (aluno_id, usuario, srv.agora(), aluno_sige_id))
        resumo = cruzar(con, linha[0])
        srv.auditar(con, usuario, ip, "vincular_aluno_sige", str(aluno_sige_id),
                    {"aluno_id": linha[1], "vinculo": linha[2]}, {"aluno_id": aluno_id})
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return resumo


# ---------------------------------------------------------------------------
# Importação
# ---------------------------------------------------------------------------
def _num(v):
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"valor numérico inválido: {v!r}")
    return v


def importar_dados(con, dados, ano, fonte, usuario="sistema", ip=None, forcar=False):
    periodos = periodos_de(dados)
    if not periodos:
        raise ValueError("nenhum período com dados")
    texto = json.dumps(dados, ensure_ascii=False, sort_keys=True)
    sha = hashlib.sha256(texto.encode()).hexdigest()
    ultima = con.execute("SELECT sha256 FROM avaliacoes_importacoes WHERE ano = ? ORDER BY id DESC LIMIT 1", (ano,)).fetchone()
    if ultima and ultima[0] == sha and not forcar:
        return {"sem_mudancas": True, "periodos": periodos}

    con.execute("BEGIN IMMEDIATE")
    try:
        cur = con.execute(
            "INSERT INTO avaliacoes_importacoes (ano, fonte, sha256, periodos, resumo, importado_por, importado_em) VALUES (?,?,?,?,?,?,?)",
            (ano, fonte, sha, json.dumps(periodos), "{}", usuario, srv.agora()))
        imp = cur.lastrowid
        marcadas = ",".join("?" * len(periodos))
        con.execute(f"DELETE FROM avaliacoes_notas WHERE avaliacao_id IN (SELECT id FROM avaliacoes_alunos WHERE ano = ? AND periodo IN ({marcadas}))",
                    (ano, *periodos))
        con.execute(f"DELETE FROM avaliacoes_alunos WHERE ano = ? AND periodo IN ({marcadas})", (ano, *periodos))
        con.execute(f"DELETE FROM avaliacoes_turmas WHERE ano = ? AND periodo IN ({marcadas})", (ano, *periodos))

        ids = {(nn, t): i for i, nn, t in con.execute("SELECT id, nome_norm, turma FROM alunos_sige WHERE ano = ?", (ano,))}
        total_alunos = 0
        for periodo in periodos:
            for ordem_t, t in enumerate(turmas_do_periodo(dados, periodo)):
                cod = normalizar_turma(t["name"])
                agregados = {k: v for k, v in t.items() if k not in ("allStudents", "topAbsences")}
                con.execute("INSERT INTO avaliacoes_turmas (ano, periodo, turma, ordem, agregados, top_faltas, importacao_id) VALUES (?,?,?,?,?,?,?)",
                            (ano, periodo, cod, ordem_t, json.dumps(agregados, ensure_ascii=False),
                             json.dumps(t.get("topAbsences") or [], ensure_ascii=False), imp))
                for ordem_a, a in enumerate(t.get("allStudents") or []):
                    chave = (normalizar_nome(a["name"]), cod)
                    if chave not in ids:
                        ids[chave] = con.execute(
                            "INSERT INTO alunos_sige (ano, nome_sige, nome_norm, turma, vinculo) VALUES (?,?,?,?, 'sem_par')",
                            (ano, a["name"], chave[0], cod)).lastrowid
                    av_id = con.execute(
                        "INSERT INTO avaliacoes_alunos (ano, periodo, turma, ordem, aluno_sige_id, situacao_sige, media, faltas, freq, freq_anual, faltas_ano, importacao_id)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (ano, periodo, cod, ordem_a, ids[chave], a.get("status") or "", _num(a.get("avg")), _num(a.get("faltas")),
                         _num(a.get("freq")), _num(a.get("freqAnual")), _num(a.get("faltasAno")), imp)).lastrowid
                    notas, faltas = a.get("subjects") or {}, a.get("faltasDisc") or {}
                    if not isinstance(notas, dict) or not isinstance(faltas, dict):
                        raise ValueError("subjects/faltasDisc devem ser objetos")
                    for disc in list(notas) + [d for d in faltas if d not in notas]:
                        con.execute("INSERT INTO avaliacoes_notas (avaliacao_id, disciplina, nota, faltas) VALUES (?,?,?,?)",
                                    (av_id, disc, _num(notas.get(disc)), _num(faltas.get(disc))))
                    total_alunos += 1

        resumo = cruzar(con, ano, usuario, ip)
        resumo.update({"periodos": periodos, "linhas_aluno": total_alunos})
        con.execute("UPDATE avaliacoes_importacoes SET resumo = ? WHERE id = ?", (json.dumps(resumo, ensure_ascii=False), imp))
        # na auditoria só contadores e o hash, nenhum nome ou nota
        srv.auditar(con, usuario, ip, "importar_dashboard", f"{ano}:{','.join(periodos)}", None, {"sha256": sha, **resumo})
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return {"sem_mudancas": False, **resumo}


def recruzar(con, ano, usuario="sistema", ip=None):
    con.execute("BEGIN IMMEDIATE")
    try:
        resumo = cruzar(con, ano, usuario, ip)
        srv.auditar(con, usuario, ip, "recruzar_dashboard", str(ano), None, resumo)
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return resumo


# ---------------------------------------------------------------------------
# Saída no formato do dashboard
# ---------------------------------------------------------------------------
def ultimo_ano(con):
    linha = con.execute("SELECT MAX(ano) FROM avaliacoes_importacoes").fetchone()
    return linha[0] if linha else None


def montar_dados(con, ano, nominal):
    imp = con.execute("SELECT importado_em FROM avaliacoes_importacoes WHERE ano = ? ORDER BY id DESC LIMIT 1", (ano,)).fetchone()
    if not imp:
        return None
    alunos_por_turma = defaultdict(list)
    if nominal:
        notas = defaultdict(dict)
        faltas = defaultdict(dict)
        for av_id, disc, nota, falta in con.execute(
                "SELECT n.avaliacao_id, n.disciplina, n.nota, n.faltas FROM avaliacoes_notas n"
                " JOIN avaliacoes_alunos a ON a.id = n.avaliacao_id WHERE a.ano = ?", (ano,)):
            if nota is not None:
                notas[av_id][disc] = nota
            if falta is not None:
                faltas[av_id][disc] = falta
        for (av_id, periodo, turma, sid, nome, aluno_id, vinculo, sit, media, f, fr, fra, fano) in con.execute(
                "SELECT a.id, a.periodo, a.turma, s.id, s.nome_sige, s.aluno_id, s.vinculo, a.situacao_sige, a.media, a.faltas,"
                " a.freq, a.freq_anual, a.faltas_ano FROM avaliacoes_alunos a JOIN alunos_sige s ON s.id = a.aluno_sige_id"
                " WHERE a.ano = ? ORDER BY a.periodo, a.turma, a.ordem", (ano,)):
            alunos_por_turma[(periodo, turma)].append({
                "name": nome, "status": sit, "avg": media, "faltas": f, "freq": fr, "freqAnual": fra,
                "faltasAno": fano, "subjects": notas.get(av_id, {}), "faltasDisc": faltas.get(av_id, {}),
                "alunoId": aluno_id, "vinculo": vinculo, "sigeId": sid})

    saida = {"bimestresData": {}, "anualData": []}
    periodos = []
    for periodo, turma, agregados, top in con.execute(
            "SELECT periodo, turma, agregados, top_faltas FROM avaliacoes_turmas WHERE ano = ? ORDER BY periodo, ordem", (ano,)):
        t = json.loads(agregados)
        t["topAbsences"] = json.loads(top) if nominal else []
        t["allStudents"] = alunos_por_turma.get((periodo, turma), [])
        if periodo == "ANUAL":
            saida["anualData"].append(t)
        else:
            saida["bimestresData"].setdefault(periodo, []).append(t)
        if periodo not in periodos:
            periodos.append(periodo)
    saida["meta"] = {"ano": ano, "importado_em": imp[0], "nominal": bool(nominal),
                     "periodos": [p for p in PERIODOS if p in periodos]}
    return saida


def listar_divergencias(con, ano):
    lista = []
    for i, tipo, sev, sid, aid, nome, ts, tc, det in con.execute(
            "SELECT id, tipo, severidade, aluno_sige_id, aluno_id, nome_sige, turma_sige, turma_cedom, detalhes"
            " FROM avaliacoes_divergencias WHERE ano = ? ORDER BY id", (ano,)):
        lista.append({"id": i, "tipo": tipo, "severidade": sev, "aluno_sige_id": sid, "aluno_id": aid,
                      "nome_sige": nome, "turma_sige": ts, "turma_cedom": tc, "detalhes": json.loads(det), "resolvida": False})
    nomes = {str(a["id"]): a.get("nome") for a in carregar_cadastro(con)}
    for d in lista:
        if d["aluno_id"]:
            d["nome_cedom"] = nomes.get(d["aluno_id"])
    return {"divergencias": lista, "resumo": dict(Counter(d["tipo"] for d in lista))}


# ---------------------------------------------------------------------------
# Pauta do Conselho e anotações (antes ficavam no localStorage do navegador)
# ---------------------------------------------------------------------------
def _texto(valor, campo, obrigatorio=False, limite=TEXTO_MAX):
    if valor is None:
        valor = ""
    if not isinstance(valor, str):
        raise srv.ErroCliente(400, f"{campo} deve ser texto")
    valor = valor.strip()
    if obrigatorio and not valor:
        raise srv.ErroCliente(400, f"{campo} é obrigatório")
    if len(valor) > limite:
        raise srv.ErroCliente(400, f"{campo} é longo demais")
    if "<" in valor or ">" in valor:
        raise srv.ErroCliente(400, f"{campo} não pode conter < ou >")
    return valor


def _validar_registro(turma, nome, reg):
    turma = _texto(turma, "turma", True, 10)
    if not re.fullmatch(r"\d+[A-Z]", normalizar_turma(turma)):
        raise srv.ErroCliente(400, "turma inválida")
    nome = _texto(nome, "nome", True, 200)
    if not isinstance(reg, dict):
        raise srv.ErroCliente(400, "registro inválido")
    situacoes = reg.get("situacoes") or []
    if not isinstance(situacoes, list) or len(situacoes) > 20:
        raise srv.ErroCliente(400, "situacoes deve ser uma lista")
    situacoes = [_texto(s, "situacao", True, 100) for s in situacoes]
    data = _texto(reg.get("data"), "data", True, 10)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", data):
        raise srv.ErroCliente(400, "data deve estar no formato AAAA-MM-DD")
    return normalizar_turma(turma), nome, {
        "data": data,
        "periodo": _texto(reg.get("periodo"), "periodo", False, 100),
        "situacoes": situacoes,
        "encaminhamento": _texto(reg.get("encaminhamento"), "encaminhamento"),
        "responsavel": _texto(reg.get("responsavel"), "responsavel", False, 200),
        "prazo": _texto(reg.get("prazo"), "prazo", False, 20),
        "obs": _texto(reg.get("obs"), "obs"),
    }


def _sige_id(con, ano, turma, nome):
    linha = con.execute("SELECT id FROM alunos_sige WHERE ano = ? AND turma = ? AND nome_norm = ?",
                        (ano, turma, normalizar_nome(nome))).fetchone()
    return linha and linha[0]


def _inserir_pauta(con, ano, turma, nome, r, usuario):
    return con.execute(
        "INSERT INTO conselho_pauta (ano, turma, nome, aluno_sige_id, data, periodo, situacoes, encaminhamento, responsavel, prazo, obs, criado_por, criado_em)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (ano, turma, nome, _sige_id(con, ano, turma, nome), r["data"], r["periodo"], json.dumps(r["situacoes"], ensure_ascii=False),
         r["encaminhamento"], r["responsavel"], r["prazo"], r["obs"], usuario, srv.agora())).lastrowid


def adicionar_pauta(con, turma, nome, registro, usuario, ip, ano=None):
    ano = ano or ultimo_ano(con) or 2026
    turma, nome, r = _validar_registro(turma, nome, registro)
    con.execute("BEGIN IMMEDIATE")
    try:
        novo = _inserir_pauta(con, ano, turma, nome, r, usuario)
        srv.auditar(con, usuario, ip, "pauta_adicionar", str(novo), None, {"turma": turma})
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return {"id": novo, **r}


def excluir_pauta(con, id_registro, usuario, ip):
    con.execute("BEGIN IMMEDIATE")
    try:
        cur = con.execute("UPDATE conselho_pauta SET excluido_por = ?, excluido_em = ? WHERE id = ? AND excluido_em IS NULL",
                          (usuario, srv.agora(), id_registro))
        if not cur.rowcount:
            raise srv.ErroCliente(404, "Registro não encontrado")
        srv.auditar(con, usuario, ip, "pauta_excluir", str(id_registro))
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise


def ler_pauta(con, ano):
    pauta = {}
    for i, turma, nome, data, periodo, sit, enc, resp, prazo, obs in con.execute(
            "SELECT id, turma, nome, data, periodo, situacoes, encaminhamento, responsavel, prazo, obs FROM conselho_pauta"
            " WHERE ano = ? AND excluido_em IS NULL ORDER BY id", (ano,)):
        pauta.setdefault(turma, {}).setdefault(nome, []).append({
            "id": i, "data": data, "periodo": periodo, "situacoes": json.loads(sit), "encaminhamento": enc,
            "responsavel": resp, "prazo": prazo, "obs": obs})
    return pauta


def migrar_pauta(con, pauta, usuario, ip, ano=None):
    ano = ano or ultimo_ano(con) or 2026
    if not isinstance(pauta, dict):
        raise srv.ErroCliente(400, "pauta inválida")
    validos = []
    for turma, por_nome in pauta.items():
        if not isinstance(por_nome, dict):
            raise srv.ErroCliente(400, "pauta inválida")
        for nome, registros in por_nome.items():
            if not isinstance(registros, list):
                raise srv.ErroCliente(400, "pauta inválida")
            for reg in registros:
                validos.append(_validar_registro(turma, nome, reg))
    if len(validos) > 5000:
        raise srv.ErroCliente(413, "Registros demais")
    inseridos = ignorados = 0
    con.execute("BEGIN IMMEDIATE")
    try:
        for turma, nome, r in validos:
            igual = con.execute(
                "SELECT 1 FROM conselho_pauta WHERE ano = ? AND turma = ? AND nome = ? AND data = ? AND periodo = ?"
                " AND encaminhamento = ? AND obs = ? AND excluido_em IS NULL",
                (ano, turma, nome, r["data"], r["periodo"], r["encaminhamento"], r["obs"])).fetchone()
            if igual:
                ignorados += 1
                continue
            _inserir_pauta(con, ano, turma, nome, r, usuario)
            inseridos += 1
        srv.auditar(con, usuario, ip, "pauta_migrar", str(ano), None, {"inseridos": inseridos, "ignorados": ignorados})
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return {"inseridos": inseridos, "ignorados": ignorados}


def ler_anotacoes(con, ano):
    return {chave: {"texto": t, "responsavel": r, "data": d, "versao": v} for chave, t, r, d, v in con.execute(
        "SELECT chave, texto, responsavel, data, versao FROM conselho_anotacoes WHERE ano = ?", (ano,))}


def salvar_anotacao(con, corpo, usuario, ip, ano=None):
    ano = ano or ultimo_ano(con) or 2026
    if not isinstance(corpo, dict):
        raise srv.ErroCliente(400, "Corpo inválido")
    chave = corpo.get("chave")
    if not isinstance(chave, str) or not re.fullmatch(r"[A-Z_0-9]{2,10}:[A-Z0-9]{1,6}", chave):
        raise srv.ErroCliente(400, "chave inválida")
    texto = _texto(corpo.get("texto"), "texto", limite=20000)
    resp = _texto(corpo.get("responsavel"), "responsavel", limite=200)
    data = _texto(corpo.get("data"), "data", limite=10)
    versao_cliente = corpo.get("versao")
    con.execute("BEGIN IMMEDIATE")
    try:
        atual = con.execute("SELECT versao FROM conselho_anotacoes WHERE ano = ? AND chave = ?", (ano, chave)).fetchone()
        if (atual[0] if atual else None) != versao_cliente:
            raise srv.ErroCliente(409, "Estas anotações foram salvas por outra pessoa. Recarregue antes de salvar.")
        nova = (atual[0] if atual else 0) + 1
        con.execute(
            "INSERT INTO conselho_anotacoes (ano, chave, texto, responsavel, data, versao, atualizado_por, atualizado_em)"
            " VALUES (?,?,?,?,?,?,?,?) ON CONFLICT (ano, chave) DO UPDATE SET texto = excluded.texto,"
            " responsavel = excluded.responsavel, data = excluded.data, versao = excluded.versao,"
            " atualizado_por = excluded.atualizado_por, atualizado_em = excluded.atualizado_em",
            (ano, chave, texto, resp, data, nova, usuario, srv.agora()))
        srv.auditar(con, usuario, ip, "anotacao_salvar", chave)
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return nova



# ---------------------------------------------------------------------------
# Resultado final do ano seguinte (relatório do conselho de classe).
# Guarda a situação das matrículas que NÃO estão aprovadas (reprovado ou
# transferido), cifrada com a chave do sistema; quem não está no mapa consta
# como aprovado. A auditoria registra só as contagens, para não deixar
# matrícula em claro no banco.
# ---------------------------------------------------------------------------
SITUACOES_FINAIS = ("aprovado", "reprovado", "transferido")
RESULTADO_MAX = 3000


def _ano_resultado(ano):
    if not isinstance(ano, int) or not 2000 <= ano <= 2100:
        raise srv.ErroCliente(400, "ano inválido")
    return ano


def _matricula(valor):
    if not isinstance(valor, str) or not re.fullmatch(r"[\w-]{1,40}", valor):
        raise srv.ErroCliente(400, "matrícula inválida")
    return valor


def _situacao(valor):
    if valor not in SITUACOES_FINAIS:
        raise srv.ErroCliente(400, "situação deve ser aprovado, reprovado ou transferido")
    return valor


def _contagem(situacoes):
    return {s: sum(1 for v in situacoes.values() if v == s) for s in ("reprovado", "transferido")}


def _ler_resultado(con, ano, segredo):
    linha = con.execute("SELECT dados, versao FROM resultado_final WHERE ano = ?", (ano,)).fetchone()
    if not linha:
        return {}, None
    return json.loads(srv.decifrar(segredo, f"resultado_final:{ano}", linha[0])), linha[1]


def _gravar_resultado(con, ano, situacoes, versao_atual, segredo, usuario):
    nova = (versao_atual or 0) + 1
    dados = srv.cifrar(segredo, f"resultado_final:{ano}", json.dumps(dict(sorted(situacoes.items())), ensure_ascii=False))
    con.execute(
        "INSERT INTO resultado_final (ano, dados, versao, atualizado_por, atualizado_em) VALUES (?,?,?,?,?)"
        " ON CONFLICT (ano) DO UPDATE SET dados = excluded.dados, versao = excluded.versao,"
        " atualizado_por = excluded.atualizado_por, atualizado_em = excluded.atualizado_em",
        (ano, dados, nova, usuario, srv.agora()))
    return nova


def ler_resultado(con, ano, segredo):
    situacoes, versao = _ler_resultado(con, _ano_resultado(ano), segredo)
    return {"situacoes": situacoes, "versao": versao}


def salvar_resultado(con, ano, corpo, segredo, usuario, ip):
    """Substitui o mapa inteiro (restaurar, importar arquivo, primeira migração do navegador)."""
    ano = _ano_resultado(ano)
    mapa = corpo.get("situacoes")
    if not isinstance(mapa, dict) or len(mapa) > RESULTADO_MAX:
        raise srv.ErroCliente(400, "situações inválidas")
    novo = {_matricula(m): _situacao(s) for m, s in mapa.items()}
    novo = {m: s for m, s in novo.items() if s != "aprovado"}
    con.execute("BEGIN IMMEDIATE")
    try:
        antigo, atual = _ler_resultado(con, ano, segredo)
        if atual != corpo.get("versao"):
            raise srv.ErroCliente(409, "O resultado final foi alterado por outra pessoa. Recarregue antes de salvar.")
        nova = _gravar_resultado(con, ano, novo, atual, segredo, usuario)
        srv.auditar(con, usuario, ip, "resultado_substituir", str(ano), _contagem(antigo), _contagem(novo))
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return {"situacoes": dict(sorted(novo.items())), "versao": nova}


def marcar_situacao(con, ano, matricula, corpo, segredo, usuario, ip):
    """Muda a situação de um aluno sem exigir versão: duas pessoas clicando em alunos diferentes não conflitam."""
    ano = _ano_resultado(ano)
    matricula = _matricula(matricula)
    situacao = _situacao(corpo.get("situacao"))
    con.execute("BEGIN IMMEDIATE")
    try:
        antigo, atual = _ler_resultado(con, ano, segredo)
        novo = dict(antigo)
        if situacao == "aprovado":
            novo.pop(matricula, None)
        else:
            novo[matricula] = situacao
        if novo != antigo:
            if len(novo) > RESULTADO_MAX:
                raise srv.ErroCliente(400, "situações demais")
            atual = _gravar_resultado(con, ano, novo, atual, segredo, usuario)
            srv.auditar(con, usuario, ip, "resultado_marcar_" + situacao, str(ano), _contagem(antigo), _contagem(novo))
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return {"situacoes": dict(sorted(novo.items())), "versao": atual}
