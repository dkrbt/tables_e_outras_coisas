"""
Atualização do cadastro a partir de relatórios do SIGE em PDF (um por turma).

- "Relatório de Contato dos Alunos": matrícula, nome, CPF, nascimento, mãe, responsável,
  telefones, e-mails, endereço e Ponto ID, sem a situação. Atualiza só os dados de contato;
  turma divergente aparece na prévia, mas não é alterada.
- "Relatório de Alunos em Turma": a situação vem no fim do nome, entre parênteses:
  (transferido), (rem. p/ 6F) ou (deixou de frequentar). Atualiza turma, turno, série,
  situação e remanejado_de. O remanejado aparece nas duas turmas; no cadastro fica UM
  registro, na turma de destino, com remanejado_de = turma de origem (os relatórios
  mostram a linha REMANEJADO na origem a partir disso). "Deixou de frequentar" é ignorado.

O tipo de cada PDF é reconhecido pelo título; os dois podem ir na mesma pasta.

Uso (precisa do pdftotext, pacote poppler):
  python3 contatos.py PDF_OU_PASTA... > contatos.json        (só lê os PDFs)
  python3 servidor.py --dados DIR --importar-contatos PDF_OU_PASTA_OU_JSON [--aplicar]
"""
import html
import json
import os
import re
import subprocess
import sys
import unicodedata

import servidor as srv

# (campo, rótulo no cabeçalho da tabela, ocorrência do rótulo)
COLUNAS = [
    ("matricula", "Matrícula", 0), ("nome", "Aluno", 0), ("cpf", "CPF", 0),
    ("data_nascimento", "Data", 0), ("nome_mae", "Nome", 0), ("cpf_responsavel", "CPF", 1),
    ("nome_responsavel", "Nome", 1), ("tel_residencial", "Telefone", 0),
    ("tel_responsavel", "Telefone", 1), ("tel_celular", "Telefone", 2),
    ("email_alternativo", "E-mail", 0), ("email_institucional", "E-mail", 1),
    ("email_educacional", "E-mail", 2), ("endereco", "Endereço", 0), ("ponto_id", "Ponto", 0),
]
SEM_ESPACO = ("matricula", "cpf", "cpf_responsavel", "tel_residencial", "tel_responsavel", "tel_celular",
              "email_alternativo", "email_institucional", "email_educacional", "ponto_id")
RE_MAT = re.compile(r"\d{10}-\d?")
LINHA = 9.0  # entrelinha dentro de uma célula; entre linhas da tabela o espaço é 10,5
CENTRO = 4.0  # quanto o meio de uma célula pode se afastar do meio da matrícula da mesma linha
FORMATOS = {
    "matricula": r"\d{10}-\d",
    "cpf": r"(\d{3}\.\d{3}\.\d{3}-\d{2})?",
    "data_nascimento": r"\d{2}/\d{2}/\d{4}",
    "tel_residencial": r"(\(\d{2}\)\d{4,5}-\d{4})?",
    "tel_responsavel": r"(\(\d{2}\)\d{4,5}-\d{4})?",
    "tel_celular": r"(\(\d{2}\)\d{4,5}-\d{4})?",
    "ponto_id": r"\d*",
}

# Campos que a importação atualiza em quem já está no cadastro. nome_mae fica de fora:
# em parte do cadastro ele guarda o nome do responsável, e isso ainda será decidido.
CAMPOS_ATUALIZADOS = ("nome", "cpf", "data_nascimento", "tel_residencial", "tel_responsavel",
                      "tel_celular", "email", "ponto_id")
CAMPOS_LINHA = ("matricula", "turma", "turno", "serie", "nome_mae", "situacao", "remanejado_de") + CAMPOS_ATUALIZADOS
# o que cada relatório atualiza em quem já está no cadastro
ATUALIZA = {"contatos": CAMPOS_ATUALIZADOS,
            "matricula": ("turma", "serie", "turno", "situacao", "remanejado_de")}


# ---------------------------------------------------------------------------
# Leitura do PDF (por coordenadas das palavras: as células quebram em várias linhas)
# ---------------------------------------------------------------------------
def _palavras(caminho):
    saida = subprocess.run(["pdftotext", "-bbox", caminho, "-"], capture_output=True, text=True,
                           check=True, timeout=120).stdout
    return [[(float(x), float(y), html.unescape(t)) for x, y, t in
             re.findall(r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="[\d.]+" yMax="[\d.]+">([^<]*)<', pag)]
            for pag in saida.split("<page ")[1:]]


def _cabecalho(ws):
    """Cada página do SIGE (um PDF pode ter várias) repete escola, turma e rótulos da tabela."""
    info = {}
    for x, y, t in ws:
        if t in ("Turma:", "Turno:", "Letivo/Semestre:"):
            valor = min((w for w in ws if abs(w[1] - y) < 2 and w[0] > x), default=None)
            if valor:
                info[{"Turma:": "turma", "Turno:": "turno"}.get(t, "ano")] = valor[2]
    yturma = max((y for x, y, t in ws if t == "Turma:"), default=None)
    if yturma is None:
        return info, None
    ym = min((y for x, y, t in ws if RE_MAT.fullmatch(t)), default=10_000)
    rotulos = [(x, t) for x, y, t in ws if yturma + 5 < y < ym]
    inicio = []
    for campo, rotulo, n in COLUNAS:
        xs = sorted({round(x) for x, t in rotulos if t == rotulo})
        if len(xs) <= n:
            raise ValueError(f"coluna '{rotulo}' não encontrada; o layout do relatório mudou?")
        inicio.append((xs[n], campo))
    fundo = max((y for x, y, t in ws if t in ("Nascimento", "CEP)", "ID") and yturma < y < ym), default=yturma)
    return info, (sorted(inicio), fundo + 8)


def ler_pdf(caminho):
    """Devolve ({turma, turno, ano}, [linhas com as colunas do relatório]).

    O Chrome corta linhas da tabela na virada de página; por isso as páginas viram uma faixa
    contínua (sem margens e sem cabeçalhos) antes de separar as células."""
    info, cols, corpo, deslocamento, quebras = {}, None, [], 0.0, []
    for ws in _palavras(caminho):
        i, c = _cabecalho(ws)
        info = {**i, **info}
        cols = c or cols
        if not cols or not ws:
            continue
        inicio, ytopo = cols
        topo = ytopo if c else min(w[1] for w in ws)
        resto = [w for w in ws if w[1] >= topo]
        if not resto:
            continue
        if corpo:
            quebras.append(deslocamento)
        for x, y, t in resto:
            campo = max((p for p in inicio if p[0] <= x + 1), default=inicio[0])[1]
            corpo.append((campo, x, y - topo + deslocamento, t))
        deslocamento += max(w[1] for w in resto) - topo + LINHA  # célula cortada pela página segue contígua
    if not re.fullmatch(r"\d[A-Z]", info.get("turma", "")):
        raise ValueError(f"{os.path.basename(caminho)}: turma não encontrada no cabeçalho")

    # cada coluna vira blocos de linhas seguidas (uma célula); o bloco vai para a matrícula
    # cujo centro vertical está mais perto (as células são centralizadas na linha da tabela)
    blocos = {campo: [] for campo, _, _ in COLUNAS}
    for campo, x, y, t in sorted(corpo, key=lambda w: (w[2], w[1])):
        bs = blocos[campo]
        if bs and y - bs[-1][-1][1] <= LINHA + 0.5 and not (campo == "matricula" and RE_MAT.fullmatch(t)):
            bs[-1].append((x, y, t))
        else:
            bs.append([(x, y, t)])
    centros = [(b[0][1] + b[-1][1]) / 2 for b in blocos["matricula"] if RE_MAT.fullmatch(b[0][2])]
    if not centros:
        return info, []
    # na virada de página as páginas ficam coladas; uma célula cortada pela página continua
    # centralizada na sua matrícula, já duas células de alunos diferentes coladas não
    distancia = lambda y: min(abs(c - y) for c in centros)
    blocos = {campo: [p for b in bs for p in _separar_na_quebra(b, quebras, distancia)] for campo, bs in blocos.items()}
    celulas = [{campo: [] for campo in blocos} for _ in centros]
    for campo, bs in blocos.items():
        for b in bs:
            meio = (b[0][1] + b[-1][1]) / 2
            k = min(range(len(centros)), key=lambda k: abs(centros[k] - meio))
            celulas[k][campo].extend(b)
    linhas = []
    for n, cel in enumerate(celulas, 1):
        r = {campo: " ".join(t for _, _, t in sorted(v, key=lambda w: (round(w[1]), w[0]))) for campo, v in cel.items()}
        for campo in SEM_ESPACO:
            r[campo] = r[campo].replace(" ", "")
        for campo, padrao in FORMATOS.items():
            if not re.fullmatch(padrao, r[campo]):
                raise ValueError(f"{os.path.basename(caminho)}, aluno {n}: {campo} ilegível")
        linhas.append(r)
    return info, linhas


def _separar_na_quebra(bloco, quebras, distancia):
    """Bloco que atravessa a virada de página: se cada parte sozinha fica centralizada numa
    matrícula (e o bloco inteiro não), são duas células coladas; senão é uma célula cortada."""
    meio = lambda b: (b[0][1] + b[-1][1]) / 2
    for q in quebras:
        if bloco[0][1] < q <= bloco[-1][1]:
            antes, depois = [w for w in bloco if w[1] < q], [w for w in bloco if w[1] >= q]
            if distancia(meio(bloco)) > CENTRO and max(distancia(meio(antes)), distancia(meio(depois))) <= CENTRO:
                return _separar_na_quebra(antes, quebras, distancia) + _separar_na_quebra(depois, quebras, distancia)
    return [bloco]


def _telefone(valor):
    d = re.sub(r"\D", "", valor)
    return f"({d[:2]}) {d[2:-4]}-{d[-4:]}" if d else ""


def para_cadastro(info, r):
    """Converte uma linha do relatório para os campos do cadastro CEDOM."""
    turma = info["turma"]
    return {
        "fonte": "contatos",
        "matricula": r["matricula"],
        "nome": re.sub(r"\s+", " ", r["nome"]).strip(),
        "turma": f"{turma[0]}º {turma[1]}",
        "serie": f"{turma[0]}º",
        "turno": info.get("turno", ""),
        "cpf": r["cpf"],
        "data_nascimento": r["data_nascimento"],
        "nome_mae": re.sub(r"\s+", " ", r["nome_mae"]).strip(),
        "tel_residencial": _telefone(r["tel_residencial"]),
        "tel_responsavel": _telefone(r["tel_responsavel"]),
        "tel_celular": _telefone(r["tel_celular"]),
        # o cadastro guarda um e-mail só: o educacional, ou o alternativo quando não há educacional
        "email": (r["email_educacional"] or r["email_alternativo"]).lower(),
        "ponto_id": r["ponto_id"],
    }


# ---------------------------------------------------------------------------
# "Relatório de Alunos em Turma" (uma linha por aluno; texto corrido basta)
# ---------------------------------------------------------------------------
RE_LINHA_TURMA = re.compile(r"\s*\d+\s+(\d{10}-\d)\s+(.*?)\s+(\d{2}/\d{2}/\d{4})\s+\d{2}/\d{2}/\d{4}(?:\s+.*)?$")


def _texto(caminho, ate_pagina=None):
    cmd = ["pdftotext", "-layout"] + (["-l", str(ate_pagina)] if ate_pagina else []) + [caminho, "-"]
    return subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=120).stdout


def ler_pdf_turma(caminho, texto=None):
    """Devolve ({turma, turno}, [{matricula, nome, data_nascimento, marca}])."""
    texto = _texto(caminho) if texto is None else texto
    turma = re.search(r"Turma\s*:\s*(\d[A-Z])\b", texto)
    if not turma:
        raise ValueError(f"{os.path.basename(caminho)}: turma não encontrada no cabeçalho")
    turno = re.search(r"Turno\s*:\s*([A-Za-zÀ-ú]+)", texto)
    linhas = []
    for linha in texto.splitlines():
        m = RE_LINHA_TURMA.match(linha)
        if not m:
            if RE_MAT.search(linha):
                raise ValueError(f"{os.path.basename(caminho)}: linha de aluno ilegível")
            continue
        nome, marca = m.group(2), ""
        st = re.search(r"\(+([^()]*)\)+\s*$", nome)
        if st:
            nome, marca = nome[:st.start()], st.group(1).strip().lower()
        linhas.append({"matricula": m.group(1), "nome": re.sub(r"\s+", " ", nome).strip(),
                       "data_nascimento": m.group(3), "marca": marca})
    return {"turma": turma.group(1), "turno": turno.group(1) if turno else ""}, linhas


def _marca(marca):
    """'' -> ativo; (transferido); (rem. p/ 6F) -> ('remanejado', '6º F'); (deixou de frequentar) -> df."""
    if not marca:
        return "ativo"
    if marca.startswith("transf"):
        return "transferido"
    if marca.startswith("deixou"):
        return "df"
    r = re.match(r"rem\w*\.?\s*p/\s*(\d)\s*[º°]?\s*([a-z])\b", marca)
    if r:
        return ("remanejado", f"{r.group(1)}º {r.group(2).upper()}")
    raise ValueError(f"situação desconhecida no relatório: ({marca})")


def consolidar_turmas(lidos):
    """Junta as linhas de todas as turmas: uma linha por matrícula, na turma onde o aluno está."""
    por_mat = {}
    for info, linhas in lidos:
        turma = f"{info['turma'][0]}º {info['turma'][1]}"
        for r in linhas:
            por_mat.setdefault(r["matricula"], []).append((turma, info["turno"], r, _marca(r["marca"])))
    saida = []
    for mat, ocorr in por_mat.items():
        rem = [o for o in ocorr if isinstance(o[3], tuple)]
        fica = [o for o in ocorr if not isinstance(o[3], tuple)]
        if len(fica) > 1:
            raise ValueError(f"matrícula {mat} aparece em {len(fica)} turmas sem marca de remanejamento")
        if fica:
            turma, turno, r, marca = fica[0]
        else:  # só a linha da origem veio na remessa: segue a ponta da cadeia de remanejamentos
            origens = {o[0] for o in rem}
            pontas = [o for o in rem if o[3][1] not in origens]
            fim = max(pontas or rem, key=lambda o: (o[3][1], o[0]))
            turma, turno, r, marca = fim[3][1], "", fim[2], None
        linha = {"fonte": "matricula", "matricula": mat, "nome": r["nome"], "data_nascimento": r["data_nascimento"],
                 "turma": turma, "serie": turma.split()[0]}
        if turno:
            linha["turno"] = turno
        if marca in ("ativo", "transferido"):  # "deixou de frequentar" não muda a situação
            linha["situacao"] = marca.capitalize()
        origem = sorted({o[0] for o in rem if o[3][1] == turma and o[0] != turma})
        if not origem:
            origem = sorted({o[0] for o in rem if o[0] != turma})
        if origem:
            linha["remanejado_de"] = origem[-1]
        saida.append(linha)
    return saida


def _tipo(caminho):
    texto = _texto(caminho, 1)
    if "Relatório de Contato dos Alunos" in texto:
        return "contatos"
    if "Relatório de Alunos em Turma" in texto:
        return "matricula"
    raise ValueError(f"{os.path.basename(caminho)}: relatório do SIGE não reconhecido")


def ler_entrada(caminhos):
    """PDFs, pastas com PDFs ou JSON gerado por este módulo -> linhas no formato do cadastro."""
    linhas, turmas = [], []
    for caminho in caminhos:
        if os.path.isdir(caminho):
            arquivos = sorted(os.path.join(caminho, f) for f in os.listdir(caminho) if f.lower().endswith(".pdf"))
        else:
            arquivos = [caminho]
        for arq in arquivos:
            if arq.lower().endswith(".json"):
                with open(arq, encoding="utf-8-sig") as f:
                    linhas.extend(json.load(f))
            elif _tipo(arq) == "matricula":
                turmas.append(ler_pdf_turma(arq))
            else:
                info, rs = ler_pdf(arq)
                linhas.extend(para_cadastro(info, r) for r in rs)
    return linhas + consolidar_turmas(turmas)


# ---------------------------------------------------------------------------
# Prévia e aplicação
# ---------------------------------------------------------------------------
def _norm(texto):
    sem_acento = unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 ]", " ", sem_acento)).strip().upper()


def _digitos(texto):
    return re.sub(r"\D", "", texto or "")


def _igual(campo, antes, depois):
    if campo == "nome":
        return _norm(antes) == _norm(depois)
    if campo == "email":
        return (antes or "").lower() == depois.lower()
    if campo in ("cpf", "data_nascimento", "ponto_id") or campo.startswith("tel_"):
        return _digitos(antes) == _digitos(depois)
    return (antes or "") == depois


def _validar(linhas):
    if not isinstance(linhas, list) or not linhas:
        raise srv.ErroCliente(400, "Nenhum aluno para importar")
    vistas = set()
    for n, r in enumerate(linhas, 1):
        if not isinstance(r, dict):
            raise srv.ErroCliente(400, f"Linha {n} inválida")
        for campo in CAMPOS_LINHA:
            v = r.get(campo, "")
            if not isinstance(v, str) or len(v) > 200 or "<" in v or ">" in v:
                raise srv.ErroCliente(400, f"Linha {n}: {campo} inválido")
        if not re.fullmatch(r"\d{10}-\d", r["matricula"]):
            raise srv.ErroCliente(400, f"Linha {n}: matrícula inválida")
        if not re.fullmatch(r"\dº [A-Z]", r.get("turma", "")):
            raise srv.ErroCliente(400, f"Linha {n}: turma inválida")
        if not r.get("nome", "").strip():
            raise srv.ErroCliente(400, f"Linha {n}: nome vazio")
        fonte = r.get("fonte", "contatos")
        if fonte not in ATUALIZA:
            raise srv.ErroCliente(400, f"Linha {n}: fonte desconhecida")
        if r.get("situacao", "") not in ("", "Ativo", "Transferido"):
            raise srv.ErroCliente(400, f"Linha {n}: situação inválida")
        if not re.fullmatch(r"(\dº [A-Z])?", r.get("remanejado_de", "")):
            raise srv.ErroCliente(400, f"Linha {n}: turma de origem inválida")
        if (fonte, r["matricula"]) in vistas:
            raise srv.ErroCliente(400, f"Matrícula repetida na importação: {r['matricula']}")
        vistas.add((fonte, r["matricula"]))


def comparar(con, linhas):
    """Prévia: o que a importação faria, sem gravar nada."""
    _validar(linhas)
    cadastro = {}
    for id_, dados in con.execute("SELECT id, dados FROM registros WHERE tabela = 'alunos'"):
        cadastro[id_] = json.loads(dados)
    por_mat, repetidas = {}, {}
    for i, a in cadastro.items():
        m = a.get("matricula")
        if m in por_mat:
            repetidas.setdefault(m, [por_mat[m][0]]).append(i)
        por_mat[m] = (i, a)
    por_nome_turma = {(_norm(a.get("nome")), a.get("turma")): i for i, a in cadastro.items()}
    # quem veio no relatório de matrícula tem turma, turno e situação decididos por ele
    com_matricula = {r["matricula"] for r in linhas if r.get("fonte") == "matricula"}
    previa = {"novos": [], "alterados": [], "conflitos": [], "turma_diferente": [], "sem_mudanca": 0}
    novos, alterados, em_conflito = {}, {}, set()

    def conflito(r, motivo, id_cadastro):
        em_conflito.add(r["matricula"])
        if r["matricula"] in novos:  # a outra linha do mesmo aluno já o tinha posto como novo
            previa["novos"].remove(novos.pop(r["matricula"]))
        previa["conflitos"].append({"matricula": r["matricula"], "nome": r["nome"], "turma": r["turma"],
                                    "motivo": motivo, "id_cadastro": id_cadastro})

    for r in linhas:
        mat, fonte = r["matricula"], r.get("fonte", "contatos")
        if mat in em_conflito:
            continue
        if mat in repetidas:
            conflito(r, "matrícula repetida no cadastro", ", ".join(repetidas[mat]))
            continue
        achado = por_mat.get(mat)
        if not achado:
            outro = por_nome_turma.get((_norm(r["nome"]), r["turma"]))
            if outro:
                conflito(r, "mesmo nome e turma de outro aluno com outra matrícula", outro)
            elif mat in novos:  # o mesmo aluno novo nos dois relatórios: junta as linhas
                novo = novos[mat]
                donos = ATUALIZA["matricula"] if fonte == "contatos" and mat in com_matricula else ()
                novo.update({k: r[k] for k in CAMPOS_LINHA if r.get(k) and not novo.get(k) and k not in donos})
                if fonte == "matricula":
                    if "turno" not in r and r["turma"] != novo["turma"]:
                        novo["turno"] = ""  # o turno do relatório de contatos é o da turma antiga
                    novo.update({k: r[k] for k in ATUALIZA["matricula"] if k in r})
            else:
                novos[mat] = {k: r.get(k, "") for k in CAMPOS_LINHA}
                previa["novos"].append(novos[mat])
            continue
        id_, a = achado
        if fonte == "contatos" and mat not in com_matricula and a.get("turma") != r["turma"]:
            previa["turma_diferente"].append({"id": id_, "matricula": mat, "nome": a.get("nome"),
                                              "cadastro": a.get("turma"), "sige": r["turma"],
                                              "situacao": a.get("situacao")})
        campos = {}
        for campo in ATUALIZA[fonte]:
            if campo not in r:
                continue
            novo = r[campo]
            # vazio no PDF nunca apaga o cadastro; a exceção é a turma de origem de quem não é mais remanejado
            if (novo or campo == "remanejado_de") and not _igual(campo, a.get(campo), novo):
                campos[campo] = [a.get(campo, ""), novo]
        if not campos:
            previa["sem_mudanca"] += 1
        elif id_ in alterados:  # o mesmo aluno mudou nos dois relatórios: uma alteração só
            alterados[id_]["campos"].update(campos)
        else:
            alterados[id_] = {"id": id_, "matricula": mat, "nome": a.get("nome"), "turma": a.get("turma"), "campos": campos}
            previa["alterados"].append(alterados[id_])
    previa["resumo"] = {"lidos": len(linhas), "novos": len(previa["novos"]), "alterados": len(previa["alterados"]),
                        "sem_mudanca": previa["sem_mudanca"], "conflitos": len(previa["conflitos"]),
                        "turma_diferente": len(previa["turma_diferente"])}
    return previa


def aplicar(con, linhas, usuario, ip, fonte="contatos SIGE"):
    """Grava a prévia (recalculada dentro da transação): atualiza contatos e cria os novos."""
    con.execute("BEGIN IMMEDIATE")
    try:
        previa = comparar(con, linhas)
        agora = srv.agora()
        for alt in previa["alterados"]:
            dados, versao = con.execute("SELECT dados, versao FROM registros WHERE tabela = 'alunos' AND id = ?",
                                        (alt["id"],)).fetchone()
            dados = json.loads(dados)
            dados.update({c: v[1] for c, v in alt["campos"].items()})
            con.execute("UPDATE registros SET dados = ?, versao = ?, atualizado_em = ? WHERE tabela = 'alunos' AND id = ?",
                        (json.dumps(dados, ensure_ascii=False), versao + 1, agora, alt["id"]))
            srv.auditar(con, usuario, ip, "importar_contatos", alt["id"],
                        {c: v[0] for c, v in alt["campos"].items()}, {c: v[1] for c, v in alt["campos"].items()})
        ids = [int(i) for (i,) in con.execute("SELECT id FROM registros WHERE tabela = 'alunos'") if i.isdigit()]
        proximo = max(ids, default=0) + 1
        ordem = con.execute("SELECT COALESCE(MAX(ordem), -1) + 1 FROM registros WHERE tabela = 'alunos'").fetchone()[0]
        for novo in previa["novos"]:
            aluno = {"id": proximo, "matricula": novo["matricula"], "nome": novo["nome"], "nome_original": novo["nome"],
                     "situacao": novo["situacao"] or "Ativo", "turno": novo["turno"], "serie": novo["serie"], "turma": novo["turma"],
                     "cpf": novo["cpf"], "data_nascimento": novo["data_nascimento"], "nome_mae": novo["nome_mae"],
                     "tel_residencial": novo["tel_residencial"], "tel_responsavel": novo["tel_responsavel"],
                     "tel_celular": novo["tel_celular"], "email": novo["email"], "ponto_id": novo["ponto_id"],
                     "data_renovacao": "", "atendimento_aee": False, "turma_aee": "", "turno_aee": "",
                     "remanejado_de": novo["remanejado_de"]}
            con.execute("INSERT INTO registros (tabela, id, ordem, dados, versao, atualizado_em) VALUES ('alunos',?,?,?,1,?)",
                        (str(proximo), ordem, json.dumps(aluno, ensure_ascii=False), agora))
            srv.auditar(con, usuario, ip, "importar_contatos_novo", str(proximo), None,
                        {"matricula": novo["matricula"], "turma": novo["turma"]})
            novo["id"] = str(proximo)
            proximo += 1
            ordem += 1
        srv.auditar(con, usuario, ip, "importar_contatos_resumo", fonte[:120], None, previa["resumo"])
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return previa


def imprimir_previa(previa, saida=sys.stdout):
    p = lambda *a: print(*a, file=saida)
    r = previa["resumo"]
    p(f"Lidos {r['lidos']}: {r['novos']} novos, {r['alterados']} com alteração, {r['sem_mudanca']} sem mudança, "
      f"{r['conflitos']} conflitos, {r['turma_diferente']} com turma diferente (não alterada).")
    for n in previa["novos"]:
        p(f"  NOVO      {n['turma']}  {n['matricula']}  {n['nome']}")
    for a in previa["alterados"]:
        p(f"  ALTERADO  {a['turma']}  {a['matricula']}  {a['nome']}")
        for campo, (antes, depois) in a["campos"].items():
            p(f"              {campo}: {antes or '(vazio)'} -> {depois}")
    for c in previa["conflitos"]:
        p(f"  CONFLITO  {c['turma']}  {c['matricula']}  {c['nome']}: {c['motivo']} (id {c['id_cadastro']})")
    for t in previa["turma_diferente"]:
        p(f"  TURMA     {t['matricula']}  {t['nome']}: cadastro {t['cadastro']} ({t['situacao']}), SIGE {t['sige']}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    json.dump(ler_entrada(sys.argv[1:]), sys.stdout, ensure_ascii=False, indent=1)
    print()
