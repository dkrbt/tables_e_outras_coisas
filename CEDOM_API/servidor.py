#!/usr/bin/env python3
"""
API do Sistema CEDOM: banco SQLite atrás do Caddy.

O login fica no Caddy (basic_auth). Esta API só escuta em 127.0.0.1 e só
responde a pedidos que trazem o cabeçalho secreto que o Caddy injeta, então
outro app do celular não consegue falar com ela diretamente.

Uso:
  python3 servidor.py --dados DIR --segredo ARQ [--porta 8092]
  (backups diários criptografados com a chave pública em DIR/backup.pub)
  python3 servidor.py --dados DIR --importar PASTA_DO_SITE   (carga inicial)
  python3 servidor.py --dados DIR --criar-usuario LOGIN "Nome" secretaria|direcao|leitura
  python3 servidor.py --dados DIR --resetar-senha LOGIN
  python3 servidor.py --dados DIR --importar-dashboard dashboard.html [--ano 2026] [--forcar]
  python3 servidor.py --dados DIR --recruzar [--ano 2026]
  python3 servidor.py --dados DIR --importar-contatos PDF_OU_PASTA_OU_JSON [--aplicar]
"""
import argparse
import base64
import copy
import datetime
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote, urlsplit

# Rodando como script, o módulo se chama __main__; avaliacoes.py importa "servidor" e precisa do MESMO módulo
sys.modules.setdefault("servidor", sys.modules[__name__])
import avaliacoes  # noqa: E402
import contatos  # noqa: E402

CAMINHO_BD_JS = "/02_Secretaria_e_Matriculas/03_Listagens_e_Turmas/3_Banco_de_Dados_Local/dados_bd_cedom.js"
CAMINHO_CONGREGADO_JS = "/dados_congregados_cedom.js"

# Variável global do JS -> tabela no banco (ordem de saída preservada)
LISTAS = {
    "BD_CEDOM_2026": "alunos",
    "BD_SERVIDORES_CEDOM_2026": "servidores",
    "BD_CHROMEBOOKS_ALUNOS": "chromebooks_alunos",
    "BD_CHROMEBOOKS_INVENTARIO": "chromebooks_inventario",
}

# Campos da ficha do estudante que podem ser editados pelo sistema
CAMPOS_ALUNO = {
    "nome": str, "matricula": str, "situacao": str, "turno": str, "serie": str,
    "turma": str, "cpf": str, "data_nascimento": str, "nome_mae": str,
    "tel_responsavel": str, "tel_celular": str, "tel_residencial": str,
    "email": str, "data_renovacao": str, "ponto_id": str,
    "atendimento_aee": bool, "turma_aee": str, "turno_aee": str,
    "remanejado_de": str,  # turma de origem de quem foi remanejado (a turma atual fica em "turma")
}

ESTADO_PADRAO = {
    "versao": 1,
    "atualizado_em": None,
    "tre_registros": [],
    "tre_cfg": {"prazoPadrao": 30, "maxDia": 3, "aviso": 1, "ano": 2026},
    "tre_excluidos": [],
    "folha_ponto_dias_especiais": [],
    "folha_ponto_excluidos": [],
    "chromebooks_overrides": {},
    "cardapio_placar": None,
    "historico_maquinas": {},
}

LIMITE_SYNC = 12 * 1024 * 1024
LIMITE_EDICAO = 64 * 1024
BACKUPS_MANTIDOS = 30


def agora():
    return datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat(timespec="seconds")


class ErroCliente(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status = status
        self.msg = msg


# ---------------------------------------------------------------------------
# Higiene dos dados: as páginas montam HTML com innerHTML sem escapar, então
# "<" e ">" nunca entram no banco (evita que um registro vire script na tela
# de outra pessoa).
# ---------------------------------------------------------------------------
def limpar(valor, profundidade=0):
    if profundidade > 12:
        raise ErroCliente(400, "Estrutura de dados profunda demais")
    if isinstance(valor, str):
        return valor.replace("<", "").replace(">", "")
    if isinstance(valor, list):
        return [limpar(v, profundidade + 1) for v in valor]
    if isinstance(valor, dict):
        return {limpar(str(k), profundidade + 1): limpar(v, profundidade + 1) for k, v in valor.items()}
    return valor


# ---------------------------------------------------------------------------
# Banco
# ---------------------------------------------------------------------------
def conectar(caminho):
    con = sqlite3.connect(caminho, timeout=15, isolation_level=None)
    con.execute("PRAGMA foreign_keys = ON")
    return con


def criar_tabelas(con):
    con.executescript("""
        CREATE TABLE IF NOT EXISTS registros (
            tabela TEXT NOT NULL,
            id TEXT NOT NULL,
            ordem INTEGER NOT NULL,
            dados TEXT NOT NULL,
            versao INTEGER NOT NULL DEFAULT 1,
            atualizado_em TEXT,
            PRIMARY KEY (tabela, id)
        );
        CREATE TABLE IF NOT EXISTS estado (
            secao TEXT PRIMARY KEY,
            valor TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS auditoria (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            quando TEXT NOT NULL,
            usuario TEXT,
            ip TEXT,
            acao TEXT NOT NULL,
            alvo TEXT,
            antes TEXT,
            depois TEXT
        );
    """)
    criar_tabelas_auth(con)
    avaliacoes.criar_tabelas(con)


def auditar(con, usuario, ip, acao, alvo=None, antes=None, depois=None):
    con.execute(
        "INSERT INTO auditoria (quando, usuario, ip, acao, alvo, antes, depois) VALUES (?,?,?,?,?,?,?)",
        (agora(), usuario, ip, acao, alvo,
         None if antes is None else json.dumps(antes, ensure_ascii=False),
         None if depois is None else json.dumps(depois, ensure_ascii=False)),
    )


def ler_estado(con):
    est = copy.deepcopy(ESTADO_PADRAO)
    for secao, valor in con.execute("SELECT secao, valor FROM estado"):
        est[secao] = json.loads(valor)
    return est


def gravar_estado(con, est):
    for secao, valor in est.items():
        con.execute(
            "INSERT INTO estado (secao, valor) VALUES (?, ?) "
            "ON CONFLICT(secao) DO UPDATE SET valor = excluded.valor",
            (secao, json.dumps(valor, ensure_ascii=False)),
        )


# ---------------------------------------------------------------------------
# Sincronização (mesmo formato que o nav_cedom.js já usa)
#   modo "merge": o navegador manda o que tem guardado; o banco só completa
#                 o que falta e nunca ressuscita o que foi excluído.
#   modo "save":  o navegador acabou de editar; a versão dele vale.
# ---------------------------------------------------------------------------
def _chave_dia(d):
    return f"{d['ano']}-{d['mes']}-{d['dia']}"


def _dia_valido(d):
    return isinstance(d, dict) and d.get("ano") and d.get("mes") and d.get("dia")


def aplicar_sync(est, p, modo):
    est = copy.deepcopy(est)
    salvar = modo == "save"

    # --- TRE (registros com id único; ids nunca se repetem) ---
    excl_tre = {str(x) for x in est.get("tre_excluidos") or []}
    if salvar and p.get("tre_excluido_id"):
        excl_tre.add(str(p["tre_excluido_id"]))
    mapa = {}
    for r in est.get("tre_registros") or []:
        if isinstance(r, dict) and r.get("id") and str(r["id"]) not in excl_tre:
            mapa[str(r["id"])] = r
    for r in p.get("tre_registros") or []:
        if not isinstance(r, dict) or not r.get("id") or str(r["id"]) in excl_tre:
            continue
        rid = str(r["id"])
        atual = mapa.get(rid)
        if salvar or atual is None:
            mapa[rid] = r
        elif isinstance(r.get("dias"), list) and (
            not isinstance(atual.get("dias"), list) or len(r["dias"]) > len(atual["dias"])
        ):
            mapa[rid] = r
    est["tre_registros"] = list(mapa.values())
    est["tre_excluidos"] = sorted(excl_tre)

    cfg = p.get("tre_cfg")
    if isinstance(cfg, dict) and (salvar or not est.get("tre_cfg")):
        est["tre_cfg"] = cfg

    # --- Folha de ponto: dias especiais (chave = data) ---
    excl_ponto = {str(x) for x in est.get("folha_ponto_excluidos") or []}
    chave_excluida = str(p["folha_ponto_excluido_key"]) if salvar and p.get("folha_ponto_excluido_key") else None
    if chave_excluida:
        excl_ponto.add(chave_excluida)
    dias = {}
    for d in est.get("folha_ponto_dias_especiais") or []:
        if _dia_valido(d) and _chave_dia(d) not in excl_ponto:
            dias[_chave_dia(d)] = d
    for d in p.get("folha_ponto_dias_especiais") or []:
        if not _dia_valido(d):
            continue
        k = _chave_dia(d)
        if salvar and k != chave_excluida:
            excl_ponto.discard(k)  # dia cadastrado de novo depois de excluído
            dias[k] = d
        elif k not in excl_ponto and k not in dias:
            dias[k] = d
    est["folha_ponto_dias_especiais"] = list(dias.values())
    est["folha_ponto_excluidos"] = sorted(excl_ponto)

    # --- Chromebooks: ajustes por item, o último a gravar vale ---
    ov = p.get("chromebooks_overrides")
    if isinstance(ov, dict):
        est["chromebooks_overrides"] = {**(est.get("chromebooks_overrides") or {}), **ov}

    # --- Cardápio ---
    cardapio = p.get("cardapio_placar")
    if isinstance(cardapio, dict) and (salvar or not est.get("cardapio_placar")):
        est["cardapio_placar"] = cardapio

    est["atualizado_em"] = agora()
    return est


def sincronizar(con, payload, usuario, ip, pode_editar=True):
    if not isinstance(payload, dict):
        raise ErroCliente(400, "Corpo deve ser um objeto JSON")
    payload = limpar(payload)
    modo = payload.get("modo")
    if modo not in ("merge", "save"):
        raise ErroCliente(400, "modo deve ser merge ou save")
    if not pode_editar:
        # perfil leitura: recebe o estado do banco, mas nada do navegador é gravado
        if modo == "save":
            raise ErroCliente(403, "Seu perfil é somente leitura; a alteração não foi salva")
        return ler_estado(con)
    origem = str(payload.get("origem") or "?")[:120]
    con.execute("BEGIN IMMEDIATE")
    try:
        antes = ler_estado(con)
        depois = aplicar_sync(antes, payload, modo)
        depois.setdefault("historico_maquinas", {})[f"{usuario or '?'} @ {ip} ({origem})"] = {
            "modo": modo, "ultima_sincronizacao": depois["atualizado_em"],
        }
        gravar_estado(con, depois)
        if modo == "save":
            secoes = sorted(k for k in payload if k not in ("modo", "origem"))
            auditar(con, usuario, ip, "sync_save", ",".join(secoes))
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return depois


# ---------------------------------------------------------------------------
# Cadastros (alunos, servidores, chromebooks)
# ---------------------------------------------------------------------------
def listar(con, tabela):
    return [json.loads(d) for (d,) in con.execute(
        "SELECT dados FROM registros WHERE tabela = ? ORDER BY ordem", (tabela,))]


def versoes(con, tabela):
    return {i: v for i, v in con.execute("SELECT id, versao FROM registros WHERE tabela = ?", (tabela,))}


def gerar_bd_js(con):
    partes = []
    for var, tabela in LISTAS.items():
        partes.append(f"window.{var} = {json.dumps(listar(con, tabela), ensure_ascii=False)};")
    partes.append(f"window.BD_VERSOES_ALUNOS = {json.dumps(versoes(con, 'alunos'))};")
    partes.append("window.BD_CEDOM_ONLINE = true;")
    return "\n".join(partes) + "\n"


def gerar_congregado_js(con):
    return f"window.CEDOM_DADOS_CONGREGADOS = {json.dumps(ler_estado(con), ensure_ascii=False)};\n"


def editar_aluno(con, id_aluno, corpo, usuario, ip):
    if not isinstance(corpo, dict) or not isinstance(corpo.get("campos"), dict):
        raise ErroCliente(400, "Envie {campos: {...}, versao: n}")
    versao_cliente = corpo.get("versao")
    novos = {}
    for campo, valor in corpo["campos"].items():
        tipo = CAMPOS_ALUNO.get(campo)
        if tipo is None:
            raise ErroCliente(400, f"Campo não editável: {campo}")
        if tipo is bool:
            if not isinstance(valor, bool):
                raise ErroCliente(400, f"{campo} deve ser verdadeiro/falso")
        else:
            if valor is None:
                valor = ""
            if not isinstance(valor, str):
                raise ErroCliente(400, f"{campo} deve ser texto")
            valor = valor.strip()
            if len(valor) > 200:
                raise ErroCliente(400, f"{campo} é longo demais")
            if "<" in valor or ">" in valor:
                raise ErroCliente(400, f"{campo} não pode conter < ou >")
        novos[campo] = valor
    if "nome" in novos and not novos["nome"]:
        raise ErroCliente(400, "O nome não pode ficar vazio")
    if novos.get("remanejado_de") and not re.fullmatch(r"\dº [A-Z]", novos["remanejado_de"]):
        raise ErroCliente(400, "Turma de origem deve estar no formato 6º A")
    cpf = novos.get("cpf")
    if cpf and not re.fullmatch(r"\d{3}\.\d{3}\.\d{3}-\d{2}|\d{11}", cpf):
        raise ErroCliente(400, "CPF deve estar no formato 000.000.000-00")

    con.execute("BEGIN IMMEDIATE")
    try:
        linha = con.execute(
            "SELECT dados, versao FROM registros WHERE tabela = 'alunos' AND id = ?", (str(id_aluno),)
        ).fetchone()
        if not linha:
            raise ErroCliente(404, "Estudante não encontrado")
        dados, versao = json.loads(linha[0]), linha[1]
        if versao_cliente is not None and versao_cliente != versao:
            raise ErroCliente(409, "Esta ficha foi alterada por outra pessoa. Recarregue a página e tente de novo.")
        antes = {k: dados.get(k) for k in novos}
        mudou = {k: v for k, v in novos.items() if dados.get(k) != v}
        if mudou:
            dados.update(mudou)
            versao += 1
            con.execute(
                "UPDATE registros SET dados = ?, versao = ?, atualizado_em = ? WHERE tabela = 'alunos' AND id = ?",
                (json.dumps(dados, ensure_ascii=False), versao, agora(), str(id_aluno)),
            )
            auditar(con, usuario, ip, "editar_aluno", str(id_aluno),
                    {k: antes[k] for k in mudou}, mudou)
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return {"aluno": dados, "versao": versao}


# ---------------------------------------------------------------------------
# Carga inicial a partir dos arquivos do site
# ---------------------------------------------------------------------------
def ler_globais_js(texto):
    resultado = {}
    dec = json.JSONDecoder()
    for m in re.finditer(r"window\.(\w+)\s*=\s*", texto):
        valor, _ = dec.raw_decode(texto, m.end())
        resultado[m.group(1)] = valor
    return resultado


def importar(con, pasta_site, forcar=False):
    ja_tem = con.execute("SELECT COUNT(*) FROM registros").fetchone()[0]
    if ja_tem and not forcar:
        print(f"Banco já tem {ja_tem} registros; nada importado (use --forcar).")
        return
    with open(os.path.join(pasta_site, CAMINHO_BD_JS.lstrip("/")), encoding="utf-8-sig") as f:
        globais = ler_globais_js(f.read())
    with open(os.path.join(pasta_site, "dados_congregados_cedom.json"), encoding="utf-8-sig") as f:
        congregado = json.load(f)
    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute("DELETE FROM registros")
        con.execute("DELETE FROM estado")
        for var, tabela in LISTAS.items():
            for ordem, item in enumerate(globais.get(var) or []):
                con.execute(
                    "INSERT INTO registros (tabela, id, ordem, dados, versao, atualizado_em) VALUES (?,?,?,?,1,?)",
                    (tabela, str(item["id"]), ordem, json.dumps(item, ensure_ascii=False), agora()),
                )
        est = copy.deepcopy(ESTADO_PADRAO)
        est.update({k: v for k, v in congregado.items() if k in ESTADO_PADRAO})
        gravar_estado(con, est)
        auditar(con, "sistema", None, "importacao_inicial", pasta_site)
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    for var, tabela in LISTAS.items():
        print(f"{tabela}: {len(globais.get(var) or [])}")


# ---------------------------------------------------------------------------
# Backup diário (cópia consistente do SQLite, guarda os últimos 30).
# Cada cópia é criptografada com a chave PÚBLICA do age: o celular consegue
# gerar o backup, mas só quem tem a chave privada (fora do celular) abre.
# ---------------------------------------------------------------------------
CMD_AGE = "age"
PADRAO_BACKUP = r"cedom-\d{4}-\d{2}-\d{2}\.db\.age"


def criptografar(origem, destino, destinatario):
    subprocess.run([CMD_AGE, "-r", destinatario, "-o", destino, origem], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=300)


def fazer_backup(caminho_bd, pasta_backup, destinatario, rotulo=None):
    """Sem rótulo: o backup do dia (um por dia, guarda os últimos 30). Com rótulo: cópia avulsa
    antes de uma importação, que não entra no rodízio."""
    if not re.fullmatch(r"age1[0-9a-z]{58}", destinatario or ""):
        raise ValueError("chave pública do backup inválida")
    os.makedirs(pasta_backup, mode=0o700, exist_ok=True)
    nome = datetime.date.today().isoformat()
    if rotulo:
        nome += "-" + rotulo + datetime.datetime.now().strftime("-%H%M%S")
    destino = os.path.join(pasta_backup, f"cedom-{nome}.db.age")
    if os.path.exists(destino):
        return None
    temp_claro = destino + ".claro.tmp"
    temp_cifrado = destino + ".tmp"
    try:
        origem = conectar(caminho_bd)
        try:
            alvo = sqlite3.connect(temp_claro)
            with alvo:
                origem.backup(alvo)
            alvo.close()
        finally:
            origem.close()
        criptografar(temp_claro, temp_cifrado, destinatario)
        os.chmod(temp_cifrado, 0o600)
        os.replace(temp_cifrado, destino)
    finally:
        for f in (temp_claro, temp_cifrado):
            if os.path.exists(f):
                os.remove(f)
    antigos = sorted(f for f in os.listdir(pasta_backup) if re.fullmatch(PADRAO_BACKUP, f))
    for nome in antigos[:-BACKUPS_MANTIDOS]:
        os.remove(os.path.join(pasta_backup, nome))
    return destino


def laco_backup(caminho_bd, pasta_backup, destinatario):
    while True:
        try:
            feito = fazer_backup(caminho_bd, pasta_backup, destinatario)
            if feito:
                print(f"backup: {feito}", flush=True)
        except Exception as e:  # o servidor continua mesmo se o backup falhar
            print(f"backup falhou: {e}", file=sys.stderr, flush=True)
        time.sleep(3600)


# ---------------------------------------------------------------------------
# Cifra de dados sensíveis guardados no banco, com a chave geral do sistema
# (o mesmo segredo do Caddy). Só biblioteca padrão: HMAC-SHA256 em modo
# contador gera o fluxo da cifra e outro HMAC autentica o resultado
# (cifra-depois-autentica). O contexto entra nas duas chaves, então um valor
# copiado para outro lugar do banco não decifra. Trocar o segredo torna
# ilegível o que foi cifrado com o anterior.
# ---------------------------------------------------------------------------
VERSAO_CIFRA = "c1"


def _chaves_cifra(segredo, contexto):
    if not segredo:
        raise ValueError("sem chave do sistema")
    base = segredo.encode("utf-8")
    return (hmac.new(base, f"cedom/cifra/{contexto}".encode(), hashlib.sha256).digest(),
            hmac.new(base, f"cedom/autentica/{contexto}".encode(), hashlib.sha256).digest())


def _fluxo(chave, nonce, tamanho):
    blocos = (hmac.new(chave, nonce + i.to_bytes(8, "big"), hashlib.sha256).digest() for i in range((tamanho + 31) // 32))
    return b"".join(blocos)[:tamanho]


def cifrar(segredo, contexto, texto):
    k_cifra, k_auth = _chaves_cifra(segredo, contexto)
    nonce = secrets.token_bytes(16)
    claro = texto.encode("utf-8")
    cifrado = bytes(a ^ b for a, b in zip(claro, _fluxo(k_cifra, nonce, len(claro))))
    etiqueta = hmac.new(k_auth, VERSAO_CIFRA.encode() + nonce + cifrado, hashlib.sha256).digest()
    return VERSAO_CIFRA + ":" + base64.urlsafe_b64encode(nonce + cifrado + etiqueta).decode()


def decifrar(segredo, contexto, guardado):
    versao, _, corpo = (guardado or "").partition(":")
    if versao != VERSAO_CIFRA:
        raise ValueError("formato de cifra desconhecido")
    try:
        bruto = base64.urlsafe_b64decode(corpo.encode())
    except ValueError:
        raise ValueError("cifra corrompida")
    if len(bruto) < 48:
        raise ValueError("cifra corrompida")
    nonce, cifrado, etiqueta = bruto[:16], bruto[16:-32], bruto[-32:]
    k_cifra, k_auth = _chaves_cifra(segredo, contexto)
    esperada = hmac.new(k_auth, VERSAO_CIFRA.encode() + nonce + cifrado, hashlib.sha256).digest()
    if not hmac.compare_digest(etiqueta, esperada):
        raise ValueError("cifra adulterada ou chave do sistema diferente")
    return bytes(a ^ b for a, b in zip(cifrado, _fluxo(k_cifra, nonce, len(cifrado)))).decode("utf-8")


# ---------------------------------------------------------------------------
# Usuários, papéis e sessões (RBAC)
#   leitura     -> só consulta
#   coordenacao -> vê notas por aluno e cuida da pauta do conselho; só abre as páginas pedagógicas
#   secretaria  -> consulta e edita (fichas, TRE, ponto, chromebooks, cardápio) + o que a coordenação faz
#   direcao     -> tudo da secretaria + usuários + histórico de alterações
# Permissões: editar = cadastros da secretaria; pedagogico = pauta e anotações do dashboard;
#             ver_notas = notas por aluno; administrar = usuários e auditoria
# ---------------------------------------------------------------------------
PERMISSOES = {
    "leitura": set(),
    "coordenacao": {"ver_notas", "pedagogico"},
    "secretaria": {"editar", "ver_notas", "pedagogico"},
    "direcao": {"editar", "ver_notas", "pedagogico", "administrar"},
}

# Páginas e arquivos do site que cada papel pode abrir (conferido no forward_auth do Caddy).
# Papel fora daqui abre tudo. Caminhos relativos à raiz do site; terminando em "/" vale a pasta inteira.
_PASTA_BD = "02_Secretaria_e_Matriculas/03_Listagens_e_Turmas/3_Banco_de_Dados_Local/"
PAGINAS_POR_PAPEL = {
    "coordenacao": (
        "", "index.html", "nav_cedom.js", "favicon.ico", "info-rede.json", "dados_congregados_cedom.js",
        "vendor/", "06_LOGO CEDOM/",
        "03_Pedagogico_e_Planejamento/",
        "01_AEE_Educacao_Especial/",
        "04_Modelos_e_Templates_HTML/1_Templates_HTML/",
        _PASTA_BD + "Sistema_BD_CEDOM_2026.html",
        _PASTA_BD + "Gerador_Diario_Escolar_CEDOM_2026.html",
        _PASTA_BD + "Gerador_Folha_Assinatura_Provas_CEDOM_2026.html",
        _PASTA_BD + "dados_bd_cedom.js",
    ),
}


def pagina_permitida(papel, uri):
    regras = PAGINAS_POR_PAPEL.get(papel)
    if regras is None:
        return True
    rel = unquote(urlsplit(uri or "/").path)
    partes = rel.split("/")
    if not rel.startswith("/") or "\\" in rel or any(p in (".", "..") for p in partes):
        return False
    rel = rel[1:]
    return any(rel == r or (r.endswith("/") and rel.startswith(r)) for r in regras)
COOKIE = "cedom_sessao"
SESSAO_MAX = 12 * 3600          # duração máxima de uma sessão
SESSAO_OCIOSA = 15 * 60         # sai sozinho depois de 15 min sem uso (a barra avisa 2 min antes)
FALHAS_MAX = 5                  # tentativas erradas antes de bloquear
BLOQUEIO = 15 * 60              # tempo de bloqueio após errar demais
SENHA_MIN = 10
ALFABETO_SENHA = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _sql_usuarios(tabela):
    papeis = ", ".join(f"'{p}'" for p in PERMISSOES)
    return f"""
        CREATE TABLE IF NOT EXISTS {tabela} (
            login TEXT PRIMARY KEY,
            nome TEXT NOT NULL,
            papel TEXT NOT NULL CHECK (papel IN ({papeis})),
            senha_hash TEXT NOT NULL,
            trocar_senha INTEGER NOT NULL DEFAULT 1,
            ativo INTEGER NOT NULL DEFAULT 1,
            falhas INTEGER NOT NULL DEFAULT 0,
            bloqueado_ate REAL NOT NULL DEFAULT 0,
            criado_em TEXT NOT NULL
        );"""


def _migrar_papeis(con):
    """Banco criado antes de um papel novo: o CHECK do SQLite não muda com ALTER, então refaz a tabela."""
    sql = con.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'usuarios'").fetchone()[0]
    if all(f"'{p}'" in sql for p in PERMISSOES):
        return
    con.execute("PRAGMA foreign_keys = OFF")  # senão apagar a tabela antiga levaria as sessões junto
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute("DROP TABLE IF EXISTS usuarios_novo")
        con.execute(_sql_usuarios("usuarios_novo"))
        con.execute("INSERT INTO usuarios_novo (login, nome, papel, senha_hash, trocar_senha, ativo, falhas, "
                    "bloqueado_ate, criado_em) SELECT login, nome, papel, senha_hash, trocar_senha, ativo, falhas, "
                    "bloqueado_ate, criado_em FROM usuarios")
        con.execute("DROP TABLE usuarios")
        con.execute("ALTER TABLE usuarios_novo RENAME TO usuarios")
        if con.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("migração de papéis deixou sessões órfãs")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.execute("PRAGMA foreign_keys = ON")


def criar_tabelas_auth(con):
    con.executescript(_sql_usuarios("usuarios") + """
        CREATE TABLE IF NOT EXISTS sessoes (
            token_hash TEXT PRIMARY KEY,
            login TEXT NOT NULL REFERENCES usuarios(login) ON DELETE CASCADE,
            criada_em REAL NOT NULL,
            ultimo_uso REAL NOT NULL
        );
    """)
    _migrar_papeis(con)


def hash_senha(senha, sal=None):
    sal = sal or secrets.token_bytes(16)
    h = hashlib.scrypt(senha.encode("utf-8"), salt=sal, n=2 ** 14, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=32)
    return f"scrypt$16384$8$1${sal.hex()}${h.hex()}"


def conferir_senha(senha, guardado):
    try:
        _, n, r, p, sal, h = guardado.split("$")
        calc = hashlib.scrypt(senha.encode("utf-8"), salt=bytes.fromhex(sal), n=int(n), r=int(r), p=int(p),
                              maxmem=64 * 1024 * 1024, dklen=len(h) // 2)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(calc.hex(), h)


# Hash de uma senha qualquer, usado para gastar o mesmo tempo quando o login não existe
HASH_FALSO = hash_senha("senha-que-nao-existe")


def senha_temporaria():
    return "".join(secrets.choice(ALFABETO_SENHA) for _ in range(14))


def validar_nova_senha(senha, login):
    if not isinstance(senha, str) or len(senha) < SENHA_MIN:
        raise ErroCliente(400, f"A senha precisa ter pelo menos {SENHA_MIN} caracteres")
    if len(senha) > 200:
        raise ErroCliente(400, "Senha longa demais")
    if login.lower() in senha.lower():
        raise ErroCliente(400, "A senha não pode conter o seu login")


def normalizar_login(login):
    login = (login or "").strip().lower() if isinstance(login, str) else ""
    if not re.fullmatch(r"[a-z0-9._-]{2,40}", login):
        raise ErroCliente(400, "Login inválido (use letras minúsculas, números, ponto ou traço)")
    return login


def criar_usuario(con, login, nome, papel, autor=None, ip=None):
    login = normalizar_login(login)
    nome = (nome or "").strip()
    if not nome or len(nome) > 80 or "<" in nome or ">" in nome:
        raise ErroCliente(400, "Nome inválido")
    if papel not in PERMISSOES:
        raise ErroCliente(400, "Papel deve ser " + ", ".join(PERMISSOES))
    senha = senha_temporaria()
    try:
        con.execute(
            "INSERT INTO usuarios (login, nome, papel, senha_hash, trocar_senha, criado_em) VALUES (?,?,?,?,1,?)",
            (login, nome, papel, hash_senha(senha), agora()),
        )
    except sqlite3.IntegrityError:
        raise ErroCliente(409, "Já existe um usuário com esse login")
    auditar(con, autor, ip, "criar_usuario", login, None, {"nome": nome, "papel": papel})
    return senha


def entrar(con, login, senha, ip=None):
    """Confere login e senha; devolve (token, usuario). Erros não dizem se o login existe."""
    erro = ErroCliente(401, "Login ou senha incorretos")
    try:
        login = normalizar_login(login)
    except ErroCliente:
        conferir_senha(senha or "", HASH_FALSO)
        raise erro
    if not isinstance(senha, str) or not senha or len(senha) > 200:
        raise erro
    u = con.execute(
        "SELECT login, nome, papel, senha_hash, trocar_senha, ativo, falhas, bloqueado_ate FROM usuarios WHERE login = ?",
        (login,),
    ).fetchone()
    if not u:
        conferir_senha(senha, HASH_FALSO)
        raise erro
    agora_ts = time.time()
    if u[7] > agora_ts:
        raise ErroCliente(429, "Muitas tentativas erradas. Aguarde alguns minutos e tente de novo.")
    if not conferir_senha(senha, u[3]) or not u[5]:
        falhas = u[6] + 1
        bloqueio = agora_ts + BLOQUEIO if falhas >= FALHAS_MAX else 0
        con.execute("UPDATE usuarios SET falhas = ?, bloqueado_ate = ? WHERE login = ?",
                    (0 if bloqueio else falhas, bloqueio, login))
        auditar(con, login, ip, "login_falhou")
        raise erro
    con.execute("UPDATE usuarios SET falhas = 0, bloqueado_ate = 0 WHERE login = ?", (login,))
    token = secrets.token_urlsafe(32)
    con.execute("INSERT INTO sessoes (token_hash, login, criada_em, ultimo_uso) VALUES (?,?,?,?)",
                (hashlib.sha256(token.encode()).hexdigest(), login, agora_ts, agora_ts))
    con.execute("DELETE FROM sessoes WHERE criada_em < ? OR ultimo_uso < ?",
                (agora_ts - SESSAO_MAX, agora_ts - SESSAO_OCIOSA))
    auditar(con, login, ip, "login")
    return token, {"login": u[0], "nome": u[1], "papel": u[2], "trocar_senha": bool(u[4])}


def sessao(con, token, renovar=True):
    """Usuário da sessão (ou None). Renova o tempo de uso, a não ser que renovar=False."""
    if not token or len(token) > 100:
        return None
    th = hashlib.sha256(token.encode()).hexdigest()
    agora_ts = time.time()
    u = con.execute(
        "SELECT u.login, u.nome, u.papel, u.trocar_senha, s.criada_em, s.ultimo_uso FROM sessoes s "
        "JOIN usuarios u ON u.login = s.login WHERE s.token_hash = ? AND u.ativo = 1",
        (th,),
    ).fetchone()
    if not u or u[4] < agora_ts - SESSAO_MAX or u[5] < agora_ts - SESSAO_OCIOSA:
        if u:
            con.execute("DELETE FROM sessoes WHERE token_hash = ?", (th,))
        return None
    ultimo = u[5]
    if renovar and agora_ts - ultimo > 30:
        con.execute("UPDATE sessoes SET ultimo_uso = ? WHERE token_hash = ?", (agora_ts, th))
        ultimo = agora_ts
    return {"login": u[0], "nome": u[1], "papel": u[2], "trocar_senha": bool(u[3]), "_token_hash": th,
            "_restante": int(min(ultimo + SESSAO_OCIOSA, u[4] + SESSAO_MAX) - agora_ts)}


def sair(con, token):
    if token:
        con.execute("DELETE FROM sessoes WHERE token_hash = ?", (hashlib.sha256(token.encode()).hexdigest(),))


def trocar_senha(con, usuario, atual, nova, ip=None):
    linha = con.execute("SELECT senha_hash FROM usuarios WHERE login = ?", (usuario["login"],)).fetchone()
    if not linha or not isinstance(atual, str) or not conferir_senha(atual, linha[0]):
        raise ErroCliente(400, "Senha atual incorreta")
    validar_nova_senha(nova, usuario["login"])
    if nova == atual:
        raise ErroCliente(400, "A nova senha precisa ser diferente da atual")
    con.execute("UPDATE usuarios SET senha_hash = ?, trocar_senha = 0 WHERE login = ?",
                (hash_senha(nova), usuario["login"]))
    # derruba as outras sessões desse usuário (fica só a atual)
    con.execute("DELETE FROM sessoes WHERE login = ? AND token_hash != ?",
                (usuario["login"], usuario.get("_token_hash", "")))
    auditar(con, usuario["login"], ip, "trocar_senha")


def listar_usuarios(con):
    return [
        {"login": l, "nome": n, "papel": p, "ativo": bool(a), "trocar_senha": bool(t),
         "bloqueado": b > time.time()}
        for l, n, p, a, t, b in con.execute(
            "SELECT login, nome, papel, ativo, trocar_senha, bloqueado_ate FROM usuarios ORDER BY nome")
    ]


def alterar_usuario(con, autor, login, corpo, ip=None):
    login = normalizar_login(login)
    if not isinstance(corpo, dict):
        raise ErroCliente(400, "Corpo inválido")
    u = con.execute("SELECT papel, ativo FROM usuarios WHERE login = ?", (login,)).fetchone()
    if not u:
        raise ErroCliente(404, "Usuário não encontrado")
    proprio = login == autor["login"]
    resposta = {}
    mudancas = {}
    if "papel" in corpo:
        if corpo["papel"] not in PERMISSOES:
            raise ErroCliente(400, "Papel deve ser " + ", ".join(PERMISSOES))
        if proprio and corpo["papel"] != u[0]:
            raise ErroCliente(400, "Você não pode mudar o seu próprio papel")
        mudancas["papel"] = corpo["papel"]
    if "ativo" in corpo:
        if not isinstance(corpo["ativo"], bool):
            raise ErroCliente(400, "ativo deve ser verdadeiro/falso")
        if proprio and not corpo["ativo"]:
            raise ErroCliente(400, "Você não pode desativar o seu próprio acesso")
        mudancas["ativo"] = int(corpo["ativo"])
    for campo, valor in mudancas.items():
        con.execute(f"UPDATE usuarios SET {campo} = ? WHERE login = ?", (valor, login))
    if mudancas.get("ativo") == 0 or "papel" in mudancas:
        con.execute("DELETE FROM sessoes WHERE login = ?", (login,))
    if corpo.get("resetar_senha") is True:
        senha = senha_temporaria()
        con.execute("UPDATE usuarios SET senha_hash = ?, trocar_senha = 1, falhas = 0, bloqueado_ate = 0 WHERE login = ?",
                    (hash_senha(senha), login))
        con.execute("DELETE FROM sessoes WHERE login = ?", (login,))
        mudancas["resetar_senha"] = True
        resposta["senha_temporaria"] = senha
    if not mudancas:
        raise ErroCliente(400, "Nada para alterar")
    auditar(con, autor["login"], ip, "alterar_usuario", login, {"papel": u[0], "ativo": bool(u[1])},
            {k: v for k, v in mudancas.items()})
    return resposta


def ler_auditoria(con, limite=300):
    return [
        {"quando": q, "usuario": us, "acao": a, "alvo": al,
         "antes": json.loads(an) if an else None, "depois": json.loads(de) if de else None}
        for q, us, a, al, an, de in con.execute(
            "SELECT quando, usuario, acao, alvo, antes, depois FROM auditoria ORDER BY id DESC LIMIT ?", (limite,))
    ]


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
PAGINA_SEM_ACESSO = """<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sem acesso — CEDOM</title>
<style>body{font-family:system-ui,sans-serif;background:#fafaf9;color:#1c1917;display:flex;align-items:center;
justify-content:center;min-height:100vh;margin:0;padding:16px}main{background:#fff;border:1px solid #e7e5e4;
border-radius:12px;padding:26px;max-width:420px}h1{font-size:17px;margin:0 0 8px}p{font-size:13.5px;color:#57534e;
line-height:1.5;margin:0 0 16px}a{color:#15803d;font-weight:600}</style></head>
<body><main><h1>Seu perfil não tem acesso a esta página</h1>
<p>Ela é usada pela secretaria ou pela direção. Se você precisa dela, peça à direção para ajustar o seu perfil.</p>
<a href="/index.html" target="_top">Voltar ao portal</a></main></body></html>
"""


def criar_handler(caminho_bd, segredo):
    class Handler(BaseHTTPRequestHandler):
        server_version = "cedom"
        sys_version = ""

        def log_message(self, fmt, *args):  # sem dados pessoais no log
            sys.stderr.write(f"{agora()} {self.command} {urlsplit(self.path).path} {args[1] if len(args) > 1 else ''}\n")

        def _responder(self, status, corpo, tipo="application/json; charset=utf-8"):
            dados = corpo.encode("utf-8") if isinstance(corpo, str) else corpo
            self.send_response(status)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(dados)))
            self.send_header("Cache-Control", "no-store, private")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(dados)

        def _json(self, status, obj):
            self._responder(status, json.dumps(obj, ensure_ascii=False))

        def _autorizado(self):
            recebido = self.headers.get("X-Cedom-Proxy", "")
            return bool(segredo) and hmac.compare_digest(recebido.encode(), segredo.encode())

        def _exigir_origem(self):
            # Pedido vindo de outro site (CSRF): o navegador manda Origin diferente do Host
            origem = self.headers.get("Origin")
            if not origem or urlsplit(origem).netloc.lower() != (self.headers.get("Host") or "").lower():
                raise ErroCliente(403, "Origem não permitida")

        def _ler_json(self, limite):
            if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
                raise ErroCliente(415, "Use Content-Type: application/json")
            self._exigir_origem()
            try:
                tamanho = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise ErroCliente(400, "Content-Length inválido")
            if tamanho <= 0 or tamanho > limite:
                raise ErroCliente(413, "Corpo vazio ou grande demais")
            try:
                return json.loads(self.rfile.read(tamanho).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ErroCliente(400, "JSON inválido")

        def _ip(self):
            ip = (self.headers.get("Cf-Connecting-Ip") or self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()[:60]
            return ip or None

        def _token(self):
            for parte in (self.headers.get("Cookie") or "").split(";"):
                nome, _, valor = parte.strip().partition("=")
                if nome == COOKIE:
                    return valor
            return None

        def _cookie(self, token, idade=None):
            # Sem Max-Age o cookie some quando o navegador fecha; Max-Age=0 apaga na hora (sair)
            validade = "" if idade is None else f"; Max-Age={idade}"
            return f"{COOKIE}={token}; Path=/; HttpOnly; Secure; SameSite=Strict{validade}"

        def _verificar(self, con):
            """Usado pelo forward_auth do Caddy antes de entregar qualquer página ou arquivo."""
            u = sessao(con, self._token())
            if u and not u["trocar_senha"]:
                if not pagina_permitida(u["papel"], self.headers.get("X-Forwarded-Uri") or "/"):
                    return self._sem_acesso()
                self.send_response(204)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
            # navegação de página vai para a tela de login; scripts/arquivos recebem 401
            if "text/html" in (self.headers.get("Accept") or ""):
                volta = self.headers.get("X-Forwarded-Uri") or "/"
                if not volta.startswith("/") or volta.startswith("//"):
                    volta = "/"
                destino = "/login.html" + ("?trocar=1" if u else "?volta=" + quote(volta, safe=""))
                self.send_response(302)
                self.send_header("Location", destino)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._json(401, {"erro": "Faça login"})

        def _sem_acesso(self):
            if "text/html" in (self.headers.get("Accept") or ""):
                return self._responder(403, PAGINA_SEM_ACESSO, "text/html; charset=utf-8")
            return self._json(403, {"erro": "Seu perfil não tem acesso a esta página"})

        def _exigir(self, u, permissao=None):
            if not u:
                raise ErroCliente(401, "Sessão expirada. Faça login de novo.")
            if u["trocar_senha"]:
                raise ErroCliente(403, "Troque a senha temporária antes de continuar")
            if permissao and permissao not in PERMISSOES[u["papel"]]:
                raise ErroCliente(403, "Seu perfil não tem permissão para isso")
            return u

        def _tratar(self, metodo):
            if not self._autorizado():
                return self._json(403, {"erro": "proibido"})
            url = urlsplit(self.path)
            caminho = url.path
            con = conectar(caminho_bd)
            try:
                ip = self._ip()
                if caminho == "/api/auth/verificar":
                    return self._verificar(con)
                if metodo == "POST" and caminho == "/api/auth/login":
                    corpo = self._ler_json(LIMITE_EDICAO)
                    if not isinstance(corpo, dict):
                        raise ErroCliente(400, "Corpo inválido")
                    token, u = entrar(con, corpo.get("login"), corpo.get("senha"), ip)
                    dados = json.dumps(u, ensure_ascii=False).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(dados)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Set-Cookie", self._cookie(token))
                    self.end_headers()
                    self.wfile.write(dados)
                    return
                if metodo == "POST" and caminho == "/api/auth/sair":
                    self._ler_json(LIMITE_EDICAO)  # exige Origin do próprio site
                    sair(con, self._token())
                    self.send_response(204)
                    self.send_header("Set-Cookie", self._cookie("", 0))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return

                # Contagem regressiva da barra: consultar o tempo não conta como uso
                if metodo == "GET" and caminho == "/api/auth/tempo":
                    u = sessao(con, self._token(), renovar=False)
                    if not u:
                        raise ErroCliente(401, "Sem sessão")
                    return self._json(200, {"restante": u["_restante"], "ociosa": SESSAO_OCIOSA})
                if metodo == "POST" and caminho == "/api/auth/renovar":
                    self._exigir_origem()
                    u = sessao(con, self._token(), renovar=False)
                    if not u:
                        raise ErroCliente(401, "Sessão expirada. Faça login de novo.")
                    con.execute("UPDATE sessoes SET ultimo_uso = ? WHERE token_hash = ?", (time.time(), u["_token_hash"]))
                    u = sessao(con, self._token(), renovar=False)
                    return self._json(200, {"restante": u["_restante"], "ociosa": SESSAO_OCIOSA})

                u = sessao(con, self._token())
                if metodo == "GET" and caminho == "/api/auth/eu":
                    if not u:
                        raise ErroCliente(401, "Sem sessão")
                    return self._json(200, {k: v for k, v in u.items() if not k.startswith("_")}
                                      | {"permissoes": sorted(PERMISSOES[u["papel"]]),
                                         "paginas": list(PAGINAS_POR_PAPEL.get(u["papel"]) or []) or None})
                if metodo == "POST" and caminho == "/api/auth/senha":
                    if not u:
                        raise ErroCliente(401, "Sessão expirada. Faça login de novo.")
                    corpo = self._ler_json(LIMITE_EDICAO)
                    if not isinstance(corpo, dict):
                        raise ErroCliente(400, "Corpo inválido")
                    trocar_senha(con, u, corpo.get("atual"), corpo.get("nova"), ip)
                    return self._json(200, {"ok": True})

                if metodo == "GET" and caminho == CAMINHO_BD_JS:
                    self._exigir(u)
                    if not pagina_permitida(u["papel"], caminho):
                        return self._sem_acesso()
                    return self._responder(200, gerar_bd_js(con), "text/javascript; charset=utf-8")
                if metodo == "GET" and caminho == CAMINHO_CONGREGADO_JS:
                    self._exigir(u)
                    if not pagina_permitida(u["papel"], caminho):
                        return self._sem_acesso()
                    return self._responder(200, gerar_congregado_js(con), "text/javascript; charset=utf-8")
                if metodo == "GET" and caminho == "/api/saude":
                    # só para quem está logado: sem sessão não revela nem que a API existe nem quantos alunos há
                    self._exigir(u)
                    total = con.execute("SELECT COUNT(*) FROM registros WHERE tabela='alunos'").fetchone()[0]
                    return self._json(200, {"ok": True, "alunos": total})
                if metodo == "POST" and caminho == "/api/dados-congregados":
                    self._exigir(u)
                    pode = "editar" in PERMISSOES[u["papel"]]
                    return self._json(200, sincronizar(con, self._ler_json(LIMITE_SYNC), u["login"], ip, pode))
                m = re.fullmatch(r"/api/alunos/([\w-]{1,40})", caminho)
                if metodo == "PUT" and m:
                    self._exigir(u, "editar")
                    return self._json(200, editar_aluno(con, m.group(1), self._ler_json(LIMITE_EDICAO), u["login"], ip))

                # ----- resultados escolares (dashboard): notas por aluno só para quem tem ver_notas -----
                if caminho.startswith("/api/dashboard/"):
                    return self._dashboard(con, metodo, caminho, u, ip)

                # ----- resultado final: aprovado / reprovado / transferido (cifrado com o segredo do sistema) -----
                m = re.fullmatch(r"/api/resultado-final/(\d{4})(?:/([\w-]{1,40}))?", caminho)
                if m:
                    ano, matricula = int(m.group(1)), m.group(2)
                    if metodo == "GET" and not matricula:
                        self._exigir(u, "ver_notas")
                        return self._json(200, avaliacoes.ler_resultado(con, ano, segredo))
                    if metodo == "PUT":
                        self._exigir(u, "pedagogico")
                        corpo = self._ler_json(LIMITE_SYNC if not matricula else LIMITE_EDICAO)
                        if not isinstance(corpo, dict):
                            raise ErroCliente(400, "Corpo inválido")
                        if matricula:
                            return self._json(200, avaliacoes.marcar_situacao(con, ano, matricula, corpo, segredo, u["login"], ip))
                        return self._json(200, avaliacoes.salvar_resultado(con, ano, corpo, segredo, u["login"], ip))

                # ----- direção -----
                if metodo == "GET" and caminho == "/api/usuarios":
                    self._exigir(u, "administrar")
                    return self._json(200, {"usuarios": listar_usuarios(con)})
                if metodo == "POST" and caminho == "/api/usuarios":
                    self._exigir(u, "administrar")
                    corpo = self._ler_json(LIMITE_EDICAO)
                    if not isinstance(corpo, dict):
                        raise ErroCliente(400, "Corpo inválido")
                    senha = criar_usuario(con, corpo.get("login"), corpo.get("nome"), corpo.get("papel"), u["login"], ip)
                    return self._json(201, {"senha_temporaria": senha})
                m = re.fullmatch(r"/api/usuarios/([a-z0-9._-]{2,40})", caminho)
                if metodo == "PUT" and m:
                    self._exigir(u, "administrar")
                    return self._json(200, alterar_usuario(con, u, m.group(1), self._ler_json(LIMITE_EDICAO), ip))
                if metodo == "GET" and caminho == "/api/auditoria":
                    self._exigir(u, "administrar")
                    return self._json(200, {"eventos": ler_auditoria(con)})
                return self._json(404, {"erro": "não encontrado"})
            except ErroCliente as e:
                return self._json(e.status, {"erro": e.msg})
            except Exception as e:
                sys.stderr.write(f"erro interno: {type(e).__name__}: {e}\n")
                return self._json(500, {"erro": "erro interno"})
            finally:
                con.close()

        def _dashboard(self, con, metodo, caminho, u, ip):
            self._exigir(u)
            ano = avaliacoes.ultimo_ano(con)
            if metodo == "GET" and caminho == "/api/dashboard/dados":
                dados = ano and avaliacoes.montar_dados(con, ano, "ver_notas" in PERMISSOES[u["papel"]])
                if not dados:
                    raise ErroCliente(404, "Nenhum resultado importado ainda")
                return self._json(200, dados)
            if metodo == "GET":
                self._exigir(u, "ver_notas")
                if caminho == "/api/dashboard/pauta":
                    return self._json(200, {"pauta": avaliacoes.ler_pauta(con, ano) if ano else {}})
                if caminho == "/api/dashboard/anotacoes":
                    return self._json(200, {"anotacoes": avaliacoes.ler_anotacoes(con, ano) if ano else {}})
                if caminho == "/api/dashboard/divergencias":
                    return self._json(200, avaliacoes.listar_divergencias(con, ano) if ano else {"divergencias": [], "resumo": {}})
                raise ErroCliente(404, "não encontrado")
            m = re.fullmatch(r"/api/dashboard/vinculos/(\d{1,12})", caminho)
            self._exigir(u, "editar" if m else "pedagogico")
            if metodo == "DELETE":
                m = re.fullmatch(r"/api/dashboard/pauta/(\d{1,12})", caminho)
                if not m:
                    raise ErroCliente(404, "não encontrado")
                self._exigir_origem()  # DELETE vem sem corpo
                avaliacoes.excluir_pauta(con, int(m.group(1)), u["login"], ip)
                return self._json(200, {"ok": True})
            corpo = self._ler_json(LIMITE_SYNC if caminho.endswith("/migrar") else LIMITE_EDICAO)
            if not isinstance(corpo, dict):
                raise ErroCliente(400, "Corpo inválido")
            if metodo == "POST" and caminho == "/api/dashboard/pauta":
                reg = avaliacoes.adicionar_pauta(con, corpo.get("turma"), corpo.get("nome"), corpo.get("registro"), u["login"], ip)
                return self._json(201, {"registro": reg})
            if metodo == "POST" and caminho == "/api/dashboard/pauta/migrar":
                return self._json(200, avaliacoes.migrar_pauta(con, corpo.get("pauta"), u["login"], ip))
            if metodo == "PUT" and caminho == "/api/dashboard/anotacoes":
                return self._json(200, {"versao": avaliacoes.salvar_anotacao(con, corpo, u["login"], ip)})
            if metodo == "PUT" and m:
                aluno_id = corpo.get("aluno_id")
                if aluno_id is not None and not re.fullmatch(r"[\w-]{1,40}", str(aluno_id)):
                    raise ErroCliente(400, "aluno_id inválido")
                return self._json(200, avaliacoes.vincular_manual(con, int(m.group(1)), aluno_id, u["login"], ip))
            raise ErroCliente(404, "não encontrado")

        def do_GET(self):
            self._tratar("GET")

        def do_POST(self):
            self._tratar("POST")

        def do_PUT(self):
            self._tratar("PUT")

        def do_DELETE(self):
            self._tratar("DELETE")

    return Handler


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dados", required=True, help="pasta do banco e dos backups (fora da pasta pública)")
    ap.add_argument("--segredo", help="arquivo com o segredo compartilhado com o Caddy")
    ap.add_argument("--porta", type=int, default=8092)
    ap.add_argument("--importar", metavar="PASTA_SITE")
    ap.add_argument("--forcar", action="store_true")
    ap.add_argument("--criar-usuario", nargs=3, metavar=("LOGIN", "NOME", "PAPEL"),
                    help="cria usuário e imprime a senha temporária (troca obrigatória no 1º acesso)")
    ap.add_argument("--resetar-senha", metavar="LOGIN")
    ap.add_argument("--importar-dashboard", metavar="DASHBOARD_HTML",
                    help="importa notas/faltas do dashboard do SIGE e cruza com o cadastro")
    ap.add_argument("--recruzar", action="store_true", help="refaz o cruzamento SIGE × CEDOM sem reimportar")
    ap.add_argument("--importar-contatos", nargs="+", metavar="PDF_OU_PASTA_OU_JSON",
                    help="relatórios do SIGE (contato dos alunos / alunos da turma): mostra a prévia (grava só com --aplicar)")
    ap.add_argument("--aplicar", action="store_true", help="com --importar-contatos: grava as alterações")
    ap.add_argument("--ano", type=int, default=2026)
    a = ap.parse_args(argv)

    os.makedirs(a.dados, mode=0o700, exist_ok=True)
    os.umask(0o077)
    caminho_bd = os.path.join(a.dados, "cedom.db")
    pasta_backup = os.path.join(a.dados, "backups")
    destinatario = None
    caminho_pub = os.path.join(a.dados, "backup.pub")
    if os.path.exists(caminho_pub):
        with open(caminho_pub, encoding="utf-8") as f:
            destinatario = f.read().strip()
    con = conectar(caminho_bd)
    criar_tabelas(con)
    if a.criar_usuario or a.resetar_senha:
        try:
            if a.criar_usuario:
                login, nome, papel = a.criar_usuario
                print(f"{normalizar_login(login)}\t{criar_usuario(con, login, nome, papel, 'sistema')}")
            else:
                r = alterar_usuario(con, {"login": "sistema"}, a.resetar_senha, {"resetar_senha": True})
                print(f"{normalizar_login(a.resetar_senha)}\t{r['senha_temporaria']}")
        except ErroCliente as e:
            sys.exit(e.msg)
        finally:
            con.close()
        return
    if a.importar:
        if a.forcar and destinatario and con.execute("SELECT COUNT(*) FROM registros").fetchone()[0]:
            fazer_backup(caminho_bd, pasta_backup, destinatario)
        importar(con, a.importar, a.forcar)
        con.close()
        return
    if a.importar_contatos:
        try:
            linhas = contatos.ler_entrada(a.importar_contatos)
            if not a.aplicar:
                contatos.imprimir_previa(contatos.comparar(con, linhas))
                print("\nNada foi gravado. Confira e rode de novo com --aplicar.")
                return
            if not destinatario:
                sys.exit(f"Sem {caminho_pub}: a importação só é aplicada depois de um backup.")
            backup = fazer_backup(caminho_bd, pasta_backup, destinatario, "antes-contatos")
            if not backup:
                sys.exit("Backup não foi feito (já existe um com o mesmo nome); tente de novo.")
            print(f"backup: {backup}")
            previa = contatos.aplicar(con, linhas, "sistema", None, " ".join(os.path.basename(c) for c in a.importar_contatos))
            contatos.imprimir_previa(previa)
            ano = avaliacoes.ultimo_ano(con)
            if ano and (previa["novos"] or previa["alterados"]):
                print(f"cruzamento SIGE × CEDOM {ano}:", json.dumps(avaliacoes.recruzar(con, ano), ensure_ascii=False))
        except (ErroCliente, ValueError, OSError, subprocess.CalledProcessError) as e:
            sys.exit(f"Importação não feita: {getattr(e, 'msg', e)}")
        finally:
            con.close()
        return
    if a.importar_dashboard or a.recruzar:
        try:
            if a.importar_dashboard:
                with open(a.importar_dashboard, encoding="utf-8-sig") as f:
                    dados = avaliacoes.ler_dashboard_html(f.read())
                # backup avulso: o do dia pode já existir e não refletir o banco de agora
                if not destinatario:
                    sys.exit(f"Sem {caminho_pub}: a importação só é aplicada depois de um backup.")
                backup = fazer_backup(caminho_bd, pasta_backup, destinatario, "antes-dashboard")
                if not backup:
                    sys.exit("Backup não foi feito (já existe um com o mesmo nome); tente de novo.")
                print(f"backup: {backup}")
                r =avaliacoes.importar_dados(con, dados, a.ano, os.path.basename(a.importar_dashboard), forcar=a.forcar)
            else:
                r = avaliacoes.recruzar(con, a.ano)
        finally:
            con.close()
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return
    con.close()

    with open(a.segredo, encoding="utf-8") as f:
        segredo = f.read().strip()
    if len(segredo) < 32:
        sys.exit("segredo curto demais")
    if destinatario:
        threading.Thread(target=laco_backup, args=(caminho_bd, pasta_backup, destinatario), daemon=True).start()
    else:
        print(f"AVISO: sem {caminho_pub}; backups desativados", file=sys.stderr, flush=True)
    servidor = ThreadingHTTPServer(("127.0.0.1", a.porta), criar_handler(caminho_bd, segredo))
    print(f"API CEDOM em 127.0.0.1:{a.porta}", flush=True)
    servidor.serve_forever()


if __name__ == "__main__":
    main()
