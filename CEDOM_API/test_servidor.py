"""Testes da API CEDOM. Rodar: python3 -m unittest test_servidor.py (dentro de CEDOM_API)."""
import http.client
import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

import servidor as srv

SEGREDO = "s" * 40
HOST = "cedom.exemplo.test"

ALUNOS = [
    {"id": 1, "nome": "ANA TESTE", "turma": "6º A", "cpf": "000.000.000-00", "atendimento_aee": False},
    {"id": 2, "nome": "BRUNO TESTE", "turma": "7º B", "cpf": "", "atendimento_aee": True},
]
CONGREGADO = {
    "versao": 1,
    "tre_registros": [{"id": "10", "nome": "PROF A", "dias": ["2026-12-01"]}],
    "tre_cfg": {"prazoPadrao": 30, "maxDia": 3, "aviso": 1, "ano": 2026},
    "tre_excluidos": ["99"],
    "folha_ponto_dias_especiais": [{"ano": 2026, "mes": 12, "dia": 24, "tipo": "RECESSO"}],
    "folha_ponto_excluidos": [],
    "chromebooks_overrides": {},
    "cardapio_placar": None,
    "historico_maquinas": {},
}


def criar_site(pasta):
    caminho = os.path.join(pasta, srv.CAMINHO_BD_JS.lstrip("/"))
    os.makedirs(os.path.dirname(caminho))
    with open(caminho, "w", encoding="utf-8") as f:
        f.write("﻿window.BD_CEDOM_2026 = " + json.dumps(ALUNOS, ensure_ascii=False) + ";\n")
        f.write("window.BD_SERVIDORES_CEDOM_2026 = [{\"id\": 7, \"nome\": \"SERV\"}];\n")
        f.write("window.BD_CHROMEBOOKS_ALUNOS = [];\nwindow.BD_CHROMEBOOKS_INVENTARIO = [];")
    with open(os.path.join(pasta, "dados_congregados_cedom.json"), "w", encoding="utf-8") as f:
        json.dump(CONGREGADO, f)


SENHA = "senha-de-teste-123"


def criar_com_senha(bd, login, nome, papel, senha=SENHA, trocar=False):
    con = srv.conectar(bd)
    srv.criar_usuario(con, login, nome, papel)
    con.execute("UPDATE usuarios SET senha_hash = ?, trocar_senha = ? WHERE login = ?",
                (srv.hash_senha(senha), int(trocar), login))
    con.close()


class Base(unittest.TestCase):
    papel = "secretaria"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        site = os.path.join(self.tmp.name, "site")
        criar_site(site)
        self.bd = os.path.join(self.tmp.name, "cedom.db")
        con = srv.conectar(self.bd)
        srv.criar_tabelas(con)
        srv.importar(con, site)
        con.close()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv.criar_handler(self.bd, SEGREDO))
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        criar_com_senha(self.bd, "usuario", "Usuário Teste", self.papel)
        self.token = self.entrar("usuario")

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def pedir(self, metodo, caminho, corpo=None, cabecalhos=None, segredo=SEGREDO, origem=f"https://{HOST}", token=True):
        c = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        h = {"Host": HOST}
        if segredo:
            h["X-Cedom-Proxy"] = segredo
        if origem:
            h["Origin"] = origem
        tk = self.token if token is True else token
        if tk:
            h["Cookie"] = f"outro=1; {srv.COOKIE}={tk}"
        dados = None
        if corpo is not None:
            dados = json.dumps(corpo).encode()
            h["Content-Type"] = "application/json"
        h.update(cabecalhos or {})
        c.request(metodo, caminho, body=dados, headers=h)
        r = c.getresponse()
        texto = r.read().decode()
        self.ultima = r
        c.close()
        return r.status, texto

    def entrar(self, login, senha=SENHA):
        st, t = self.pedir("POST", "/api/auth/login", {"login": login, "senha": senha}, token=None)
        self.assertEqual(st, 200, t)
        cookie = self.ultima.getheader("Set-Cookie")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("Secure", cookie)
        self.assertIn("SameSite=Strict", cookie)
        return cookie.split(";")[0].split("=", 1)[1]

    def sync(self, payload):
        st, t = self.pedir("POST", "/api/dados-congregados", payload)
        self.assertEqual(st, 200, t)
        return json.loads(t)


class TestSeguranca(Base):
    def test_sem_segredo_do_caddy_e_proibido(self):
        st, _ = self.pedir("GET", srv.CAMINHO_BD_JS, segredo=None)
        self.assertEqual(st, 403)
        st, _ = self.pedir("GET", srv.CAMINHO_BD_JS, segredo="errado" * 8)
        self.assertEqual(st, 403)

    def test_outra_origem_bloqueada(self):
        st, _ = self.pedir("POST", "/api/dados-congregados", {"modo": "merge"}, origem="https://malicioso.test")
        self.assertEqual(st, 403)
        st, _ = self.pedir("POST", "/api/dados-congregados", {"modo": "merge"}, origem=None)
        self.assertEqual(st, 403)

    def test_exige_json(self):
        st, _ = self.pedir("POST", "/api/dados-congregados", {"modo": "merge"}, {"Content-Type": "text/plain"})
        self.assertEqual(st, 415)

    def test_corpo_grande_recusado(self):
        grande = {"campos": {"nome": "X" * 70000}, "versao": 1}
        st, _ = self.pedir("PUT", "/api/alunos/1", grande)
        self.assertEqual(st, 413)

    def test_sync_remove_tags(self):
        est = self.sync({"modo": "save", "tre_registros": [{"id": "11", "nome": "<img src=x onerror=alert(1)>", "dias": []}]})
        nomes = [r["nome"] for r in est["tre_registros"]]
        self.assertIn("img src=x onerror=alert(1)", nomes)
        self.assertFalse(any("<" in n for n in nomes))

    def test_rota_desconhecida(self):
        st, _ = self.pedir("GET", "/api/../cedom.db")
        self.assertEqual(st, 404)


class TestSync(Base):
    def test_merge_completa_sem_sobrescrever(self):
        est = self.sync({"modo": "merge", "tre_registros": [{"id": "10", "nome": "VELHO", "dias": []}, {"id": "12", "nome": "NOVO", "dias": []}]})
        por_id = {r["id"]: r for r in est["tre_registros"]}
        self.assertEqual(por_id["10"]["nome"], "PROF A")
        self.assertEqual(por_id["12"]["nome"], "NOVO")

    def test_merge_nao_ressuscita_excluido(self):
        est = self.sync({"modo": "merge", "tre_registros": [{"id": "99", "nome": "APAGADO", "dias": []}]})
        self.assertNotIn("99", [r["id"] for r in est["tre_registros"]])

    def test_save_substitui_e_exclui(self):
        est = self.sync({"modo": "save", "tre_registros": [{"id": "10", "nome": "EDITADO", "dias": []}]})
        self.assertEqual(est["tre_registros"][0]["nome"], "EDITADO")
        est = self.sync({"modo": "save", "tre_registros": [], "tre_excluido_id": "10"})
        self.assertEqual(est["tre_registros"], [])
        est = self.sync({"modo": "merge", "tre_registros": [{"id": "10", "nome": "CACHE ANTIGO", "dias": []}]})
        self.assertEqual(est["tre_registros"], [])

    def test_ponto_excluir_e_recadastrar(self):
        dia = {"ano": 2026, "mes": 12, "dia": 24, "tipo": "RECESSO"}
        est = self.sync({"modo": "save", "folha_ponto_dias_especiais": [], "folha_ponto_excluido_key": "2026-12-24"})
        self.assertEqual(est["folha_ponto_dias_especiais"], [])
        est = self.sync({"modo": "merge", "folha_ponto_dias_especiais": [dia]})
        self.assertEqual(est["folha_ponto_dias_especiais"], [])
        est = self.sync({"modo": "save", "folha_ponto_dias_especiais": [dict(dia, tipo="FERIADO")]})
        self.assertEqual(est["folha_ponto_dias_especiais"][0]["tipo"], "FERIADO")
        self.assertNotIn("2026-12-24", est["folha_ponto_excluidos"])

    def test_dois_computadores_ficam_iguais(self):
        self.sync({"modo": "save", "chromebooks_overrides": {"SN1": {"status": "Devolvido"}}})
        est = self.sync({"modo": "merge", "chromebooks_overrides": {}})
        self.assertEqual(est["chromebooks_overrides"]["SN1"]["status"], "Devolvido")

    def test_cardapio(self):
        self.sync({"modo": "save", "cardapio_placar": {"days": [1]}})
        est = self.sync({"modo": "merge", "cardapio_placar": {"days": [2]}})
        self.assertEqual(est["cardapio_placar"]["days"], [1])

    def test_congregado_js(self):
        self.sync({"modo": "save", "tre_cfg": {"ano": 2027}})
        st, t = self.pedir("GET", srv.CAMINHO_CONGREGADO_JS)
        self.assertEqual(st, 200)
        self.assertIn('"ano": 2027', t)


class TestAlunos(Base):
    def test_bd_js_vem_do_banco(self):
        st, t = self.pedir("GET", srv.CAMINHO_BD_JS)
        self.assertEqual(st, 200)
        globais = srv.ler_globais_js(t)
        self.assertEqual([a["nome"] for a in globais["BD_CEDOM_2026"]], ["ANA TESTE", "BRUNO TESTE"])
        self.assertEqual(globais["BD_SERVIDORES_CEDOM_2026"][0]["nome"], "SERV")
        self.assertEqual(globais["BD_VERSOES_ALUNOS"], {"1": 1, "2": 1})

    def test_editar_e_auditar(self):
        st, t = self.pedir("PUT", "/api/alunos/1", {"campos": {"nome": "ANA EDITADA", "atendimento_aee": True}, "versao": 1})
        self.assertEqual(st, 200, t)
        self.assertEqual(json.loads(t)["versao"], 2)
        _, js = self.pedir("GET", srv.CAMINHO_BD_JS)
        aluno = srv.ler_globais_js(js)["BD_CEDOM_2026"][0]
        self.assertEqual((aluno["nome"], aluno["atendimento_aee"]), ("ANA EDITADA", True))
        con = srv.conectar(self.bd)
        usuario, antes, depois = con.execute(
            "SELECT usuario, antes, depois FROM auditoria WHERE acao='editar_aluno'").fetchone()
        con.close()
        self.assertEqual(usuario, "usuario")
        self.assertEqual(json.loads(antes)["nome"], "ANA TESTE")
        self.assertEqual(json.loads(depois)["nome"], "ANA EDITADA")

    def test_conflito_de_versao(self):
        self.pedir("PUT", "/api/alunos/1", {"campos": {"nome": "PRIMEIRA"}, "versao": 1})
        st, _ = self.pedir("PUT", "/api/alunos/1", {"campos": {"nome": "SEGUNDA"}, "versao": 1})
        self.assertEqual(st, 409)

    def test_validacoes(self):
        casos = [
            {"campos": {"id": 5}},
            {"campos": {"nome": ""}},
            {"campos": {"nome": "<script>"}},
            {"campos": {"cpf": "123"}},
            {"campos": {"atendimento_aee": "sim"}},
            {"campos": {"remanejado_de": '6º A" onmouseover="x'}},
        ]
        for corpo in casos:
            st, _ = self.pedir("PUT", "/api/alunos/1", corpo)
            self.assertEqual(st, 400, corpo)

    def test_aluno_inexistente(self):
        st, _ = self.pedir("PUT", "/api/alunos/999", {"campos": {"nome": "X"}})
        self.assertEqual(st, 404)


DESTINATARIO = "age1" + "q" * 58


class TestLogin(Base):
    def test_sem_sessao(self):
        st, _ = self.pedir("GET", srv.CAMINHO_BD_JS, token=None)
        self.assertEqual(st, 401)
        st, _ = self.pedir("POST", "/api/dados-congregados", {"modo": "merge"}, token="inventado")
        self.assertEqual(st, 401)

    def test_verificar_para_o_caddy(self):
        st, _ = self.pedir("GET", "/api/auth/verificar")
        self.assertEqual(st, 204)
        st, _ = self.pedir("GET", "/api/auth/verificar", token=None,
                           cabecalhos={"Accept": "text/html", "X-Forwarded-Uri": "/index.html"})
        self.assertEqual(st, 302)
        self.assertEqual(self.ultima.getheader("Location"), "/login.html?volta=%2Findex.html")
        st, _ = self.pedir("GET", "/api/auth/verificar", token=None,
                           cabecalhos={"Accept": "text/html", "X-Forwarded-Uri": "//malicioso.test/x"})
        self.assertEqual(self.ultima.getheader("Location"), "/login.html?volta=%2F")
        st, _ = self.pedir("GET", "/api/auth/verificar", token=None, cabecalhos={"Accept": "*/*"})
        self.assertEqual(st, 401)

    def test_senha_errada_e_login_inexistente_dao_a_mesma_resposta(self):
        st1, t1 = self.pedir("POST", "/api/auth/login", {"login": "usuario", "senha": "errada-123456"}, token=None)
        st2, t2 = self.pedir("POST", "/api/auth/login", {"login": "ninguem", "senha": "errada-123456"}, token=None)
        self.assertEqual((st1, t1), (st2, t2))
        self.assertEqual(st1, 401)

    def test_bloqueio_apos_erros(self):
        for _ in range(srv.FALHAS_MAX):
            self.pedir("POST", "/api/auth/login", {"login": "usuario", "senha": "errada-123456"}, token=None)
        st, _ = self.pedir("POST", "/api/auth/login", {"login": "usuario", "senha": SENHA}, token=None)
        self.assertEqual(st, 429)

    def test_login_ignora_maiusculas(self):
        self.assertTrue(self.entrar("USUARIO"))

    def test_sair_invalida_sessao(self):
        st, _ = self.pedir("POST", "/api/auth/sair", {})
        self.assertEqual(st, 204)
        st, _ = self.pedir("GET", "/api/auth/eu")
        self.assertEqual(st, 401)

    def test_sessao_ociosa_expira(self):
        con = srv.conectar(self.bd)
        con.execute("UPDATE sessoes SET ultimo_uso = ultimo_uso - ?", (srv.SESSAO_OCIOSA + 10,))
        con.close()
        st, _ = self.pedir("GET", "/api/auth/eu")
        self.assertEqual(st, 401)

    def test_usuario_desativado_perde_acesso(self):
        con = srv.conectar(self.bd)
        con.execute("UPDATE usuarios SET ativo = 0")
        con.close()
        st, _ = self.pedir("GET", "/api/auth/eu")
        self.assertEqual(st, 401)

    def test_troca_obrigatoria_de_senha(self):
        criar_com_senha(self.bd, "novo", "Novo", "secretaria", trocar=True)
        tk = self.entrar("novo")
        st, _ = self.pedir("GET", srv.CAMINHO_BD_JS, token=tk)
        self.assertEqual(st, 403)
        st, _ = self.pedir("GET", "/api/auth/verificar", token=tk, cabecalhos={"Accept": "text/html"})
        self.assertEqual(self.ultima.getheader("Location"), "/login.html?trocar=1")
        outra = self.entrar("novo")
        st, t = self.pedir("POST", "/api/auth/senha", {"atual": SENHA, "nova": "curta"}, token=tk)
        self.assertEqual(st, 400, t)
        st, t = self.pedir("POST", "/api/auth/senha", {"atual": SENHA, "nova": "minha-senha-nova-2026"}, token=tk)
        self.assertEqual(st, 200, t)
        st, _ = self.pedir("GET", srv.CAMINHO_BD_JS, token=tk)
        self.assertEqual(st, 200)
        st, _ = self.pedir("GET", "/api/auth/eu", token=outra)  # a outra sessão caiu
        self.assertEqual(st, 401)
        self.assertTrue(self.entrar("novo", "minha-senha-nova-2026"))


class TestLeitura(Base):
    papel = "leitura"

    def test_le_mas_nao_grava(self):
        st, _ = self.pedir("GET", srv.CAMINHO_BD_JS)
        self.assertEqual(st, 200)
        est = self.sync({"modo": "merge", "tre_registros": [{"id": "77", "nome": "DO NAVEGADOR", "dias": []}]})
        self.assertNotIn("77", [r["id"] for r in est["tre_registros"]])
        st, _ = self.pedir("POST", "/api/dados-congregados", {"modo": "save", "tre_registros": []})
        self.assertEqual(st, 403)
        st, _ = self.pedir("PUT", "/api/alunos/1", {"campos": {"nome": "X"}})
        self.assertEqual(st, 403)
        con = srv.conectar(self.bd)
        tre = json.loads(con.execute("SELECT valor FROM estado WHERE secao='tre_registros'").fetchone()[0])
        con.close()
        self.assertEqual([r["id"] for r in tre], ["10"])

    def test_sem_administracao(self):
        for metodo, caminho in (("GET", "/api/usuarios"), ("GET", "/api/auditoria")):
            st, _ = self.pedir(metodo, caminho)
            self.assertEqual(st, 403)


class TestSecretaria(Base):
    def test_sem_administracao(self):
        st, _ = self.pedir("GET", "/api/usuarios")
        self.assertEqual(st, 403)
        st, _ = self.pedir("POST", "/api/usuarios", {"login": "x", "nome": "X", "papel": "direcao"})
        self.assertEqual(st, 403)

    def test_eu(self):
        st, t = self.pedir("GET", "/api/auth/eu")
        eu = json.loads(t)
        self.assertEqual((eu["papel"], eu["permissoes"]), ("secretaria", ["editar", "pedagogico", "ver_notas"]))
        self.assertIsNone(eu["paginas"])
        self.assertNotIn("_token_hash", eu)

    def test_abre_qualquer_pagina(self):
        for uri in ("/7_Dados_Equipamentos/1_ChromeBooks/Painel_Chromebooks_CEDOM.html", "/08_Administracao/x.html"):
            st, _ = self.pedir("GET", "/api/auth/verificar", cabecalhos={"X-Forwarded-Uri": uri, "Accept": "text/html"})
            self.assertEqual(st, 204, uri)


class TestCoordenacao(Base):
    """Coordenação pedagógica: vê notas e cuida da pauta do conselho, mas não mexe nos cadastros da secretaria."""
    papel = "coordenacao"
    BD = "/02_Secretaria_e_Matriculas/03_Listagens_e_Turmas/3_Banco_de_Dados_Local/"

    def verificar(self, uri, accept="text/html"):
        return self.pedir("GET", "/api/auth/verificar", cabecalhos={"X-Forwarded-Uri": uri, "Accept": accept})

    def test_eu(self):
        eu = json.loads(self.pedir("GET", "/api/auth/eu")[1])
        self.assertEqual((eu["papel"], eu["permissoes"]), ("coordenacao", ["pedagogico", "ver_notas"]))
        self.assertIn("03_Pedagogico_e_Planejamento/", eu["paginas"])

    def test_paginas_pedagogicas_abrem(self):
        for uri in ("/", "/index.html", "/index.html?x=1#y", "/nav_cedom.js", "/info-rede.json", "/vendor/chart.umd.min.js",
                    "/06_LOGO%20CEDOM/sem%20fundo.png", "/dados_congregados_cedom.js",
                    "/03_Pedagogico_e_Planejamento/Dashboard_Resultados_CEDOM_2026.html",
                    "/03_Pedagogico_e_Planejamento/Painel_Eletivas_CEDOM_2026.html",
                    "/03_Pedagogico_e_Planejamento/02_Conselho_de_Classe_e_Atas/Relatorio_Aprovados_Reprovados_2027_CEDOM.html",
                    "/01_AEE_Educacao_Especial/02_Horarios_e_Modulacao/Relatorio_Proposta_Horario_AEE_2026.html",
                    "/04_Modelos_e_Templates_HTML/1_Templates_HTML/Template_Timbrado_CEDOM.html",
                    self.BD + "Sistema_BD_CEDOM_2026.html", self.BD + "Gerador_Diario_Escolar_CEDOM_2026.html",
                    self.BD + "Gerador_Folha_Assinatura_Provas_CEDOM_2026.html", self.BD + "dados_bd_cedom.js"):
            self.assertEqual(self.verificar(uri)[0], 204, uri)

    def test_paginas_da_secretaria_bloqueadas(self):
        for uri in ("/7_Dados_Equipamentos/1_ChromeBooks/Painel_Chromebooks_CEDOM.html",
                    "/7_Dados_Equipamentos/2_Invent%C3%A1rio/FICHA_DE_APURACAO_DE_INVENTARIO_2026.html",
                    self.BD + "Gerador_Folha_Ponto_CEDOM_2026.html", self.BD + "Controle_Dispensa_TRE_CEDOM_2026.html",
                    "/02_Secretaria_e_Matriculas/01_Renovacao_Matricula/Renovacao_Turmas_2026.html",
                    "/04_Modelos_e_Templates_HTML/3_Modelo_Card%C3%A1pio/Placar_Cardapio_CEDOM.html",
                    "/08_Administracao/Usuarios_e_Historico_CEDOM.html",
                    "/03_Pedagogico_e_Planejamento/../08_Administracao/Usuarios_e_Historico_CEDOM.html",
                    "/03_Pedagogico_e_Planejamento/%2e%2e/08_Administracao/Usuarios_e_Historico_CEDOM.html",
                    "/index.html.bak", "/03_Pedagogico_e_Planejamento"):
            st, t = self.verificar(uri)
            self.assertEqual(st, 403, uri)
            self.assertIn("text/html", self.ultima.getheader("Content-Type"))
            self.assertIn("não tem acesso", t)
            st, t = self.verificar(uri, accept="*/*")
            self.assertEqual((st, json.loads(t)["erro"]), (403, "Seu perfil não tem acesso a esta página"), uri)

    def test_bd_js_liberado(self):
        self.assertEqual(self.pedir("GET", srv.CAMINHO_BD_JS)[0], 200)

    def test_nao_edita_cadastros_nem_administra(self):
        self.assertEqual(self.pedir("PUT", "/api/alunos/1", {"campos": {"nome": "X"}})[0], 403)
        self.assertEqual(self.pedir("POST", "/api/dados-congregados", {"modo": "save", "tre_registros": []})[0], 403)
        est = self.sync({"modo": "merge", "tre_registros": [{"id": "77", "nome": "X", "dias": []}]})
        self.assertNotIn("77", [r["id"] for r in est["tre_registros"]])
        for metodo, caminho in (("GET", "/api/usuarios"), ("GET", "/api/auditoria")):
            self.assertEqual(self.pedir(metodo, caminho)[0], 403)


class TestCoordenacaoNoDashboard(Base):
    papel = "coordenacao"

    def setUp(self):
        super().setUp()
        import test_avaliacoes as ta
        con = srv.conectar(self.bd)
        srv.avaliacoes.importar_dados(con, ta.dados_dashboard(), 2026, "teste.html")
        con.close()

    def test_ve_notas_e_cuida_da_pauta(self):
        st, t = self.pedir("GET", "/api/dashboard/dados")
        self.assertEqual(st, 200, t)
        self.assertTrue(json.loads(t)["meta"]["nominal"])
        reg = {"data": "2026-12-01", "periodo": "4º Bimestre", "situacoes": [], "encaminhamento": "", "obs": "ok"}
        st, t = self.pedir("POST", "/api/dashboard/pauta", {"turma": "6A", "nome": "Ana Souza", "registro": reg})
        self.assertEqual(st, 201, t)
        rid = json.loads(t)["registro"]["id"]
        self.assertEqual(self.pedir("DELETE", f"/api/dashboard/pauta/{rid}")[0], 200)
        st, _ = self.pedir("PUT", "/api/dashboard/anotacoes", {"chave": "B3:6A", "texto": "plano", "versao": None})
        self.assertEqual(st, 200)
        self.assertEqual(self.pedir("GET", "/api/dashboard/divergencias")[0], 200)

    def test_vinculo_de_cadastro_e_da_secretaria(self):
        self.assertEqual(self.pedir("PUT", "/api/dashboard/vinculos/1", {"aluno_id": "2"})[0], 403)


class TestMigracaoPapeis(unittest.TestCase):
    def test_banco_antigo_aceita_coordenacao_sem_perder_usuarios_nem_sessoes(self):
        with tempfile.TemporaryDirectory() as tmp:
            bd = os.path.join(tmp, "cedom.db")
            con = srv.conectar(bd)
            con.executescript("""
                CREATE TABLE usuarios (
                    login TEXT PRIMARY KEY, nome TEXT NOT NULL,
                    papel TEXT NOT NULL CHECK (papel IN ('leitura', 'secretaria', 'direcao')),
                    senha_hash TEXT NOT NULL, trocar_senha INTEGER NOT NULL DEFAULT 1,
                    ativo INTEGER NOT NULL DEFAULT 1, falhas INTEGER NOT NULL DEFAULT 0,
                    bloqueado_ate REAL NOT NULL DEFAULT 0, criado_em TEXT NOT NULL);
                CREATE TABLE sessoes (
                    token_hash TEXT PRIMARY KEY,
                    login TEXT NOT NULL REFERENCES usuarios(login) ON DELETE CASCADE,
                    criada_em REAL NOT NULL, ultimo_uso REAL NOT NULL);
                INSERT INTO usuarios VALUES ('ana', 'Ana', 'leitura', 'h', 0, 1, 0, 0, '2026-12-01');
                INSERT INTO sessoes VALUES ('t1', 'ana', 1, 1);
            """)
            srv.criar_tabelas_auth(con)
            srv.criar_tabelas_auth(con)  # rodar de novo não refaz nada
            con.execute("UPDATE usuarios SET papel = 'coordenacao' WHERE login = 'ana'")
            self.assertEqual(con.execute("SELECT login, nome, papel, senha_hash FROM usuarios").fetchall(),
                             [("ana", "Ana", "coordenacao", "h")])
            self.assertEqual(con.execute("SELECT token_hash FROM sessoes").fetchall(), [("t1",)])
            self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])
            con.execute("DELETE FROM usuarios WHERE login = 'ana'")
            self.assertEqual(con.execute("SELECT COUNT(*) FROM sessoes").fetchone()[0], 0)
            with self.assertRaises(Exception):
                con.execute("INSERT INTO usuarios (login, nome, papel, senha_hash, criado_em) VALUES ('b', 'B', 'outro', 'h', 'x')")
            con.close()


class TestDirecao(Base):
    papel = "direcao"

    def test_gerencia_usuarios(self):
        st, t = self.pedir("POST", "/api/usuarios", {"login": "Maria", "nome": "Maria", "papel": "leitura"})
        self.assertEqual(st, 201, t)
        temp = json.loads(t)["senha_temporaria"]
        self.assertGreaterEqual(len(temp), 12)
        self.assertTrue(self.entrar("maria", temp))
        st, t = self.pedir("POST", "/api/usuarios", {"login": "maria", "nome": "Outra", "papel": "leitura"})
        self.assertEqual(st, 409)
        st, t = self.pedir("PUT", "/api/usuarios/maria", {"papel": "secretaria", "resetar_senha": True})
        self.assertEqual(st, 200, t)
        st, t = self.pedir("GET", "/api/usuarios")
        maria = [x for x in json.loads(t)["usuarios"] if x["login"] == "maria"][0]
        self.assertEqual((maria["papel"], maria["trocar_senha"]), ("secretaria", True))
        self.assertNotIn("senha_hash", t)
        st, t = self.pedir("GET", "/api/auditoria")
        acoes = [e["acao"] for e in json.loads(t)["eventos"]]
        self.assertIn("criar_usuario", acoes)
        self.assertIn("alterar_usuario", acoes)

    def test_nao_se_tranca_para_fora(self):
        st, _ = self.pedir("PUT", "/api/usuarios/usuario", {"ativo": False})
        self.assertEqual(st, 400)
        st, _ = self.pedir("PUT", "/api/usuarios/usuario", {"papel": "leitura"})
        self.assertEqual(st, 400)

    def test_cria_coordenacao(self):
        st, t = self.pedir("POST", "/api/usuarios", {"login": "coord", "nome": "Coord", "papel": "coordenacao"})
        self.assertEqual(st, 201, t)
        st, t = self.pedir("PUT", "/api/usuarios/coord", {"papel": "leitura"})
        self.assertEqual(st, 200, t)

    def test_papel_invalido(self):
        st, _ = self.pedir("POST", "/api/usuarios", {"login": "y", "nome": "Y", "papel": "admin"})
        self.assertEqual(st, 400)


class TestSenha(unittest.TestCase):
    def test_hash_e_conferencia(self):
        h = srv.hash_senha("abc")
        self.assertTrue(h.startswith("scrypt$"))
        self.assertTrue(srv.conferir_senha("abc", h))
        self.assertFalse(srv.conferir_senha("abd", h))
        self.assertNotEqual(srv.hash_senha("abc"), h)  # sal diferente
        self.assertFalse(srv.conferir_senha("abc", "lixo"))


class TestBackup(Base):
    def setUp(self):
        super().setUp()
        # "age" falso: grava um cabeçalho + o arquivo, para conferir o que seria cifrado
        self.chamadas = []

        def falso(origem, destino, destinatario):
            self.chamadas.append(destinatario)
            with open(origem, "rb") as o, open(destino, "wb") as d:
                d.write(b"CIFRADO\n" + o.read())

        self.original = srv.criptografar
        srv.criptografar = falso

    def tearDown(self):
        srv.criptografar = self.original
        super().tearDown()

    def test_backup_diario_unico_e_so_cifrado(self):
        pasta = os.path.join(self.tmp.name, "backups")
        feito = srv.fazer_backup(self.bd, pasta, DESTINATARIO)
        self.assertTrue(feito.endswith(".db.age"))
        self.assertIsNone(srv.fazer_backup(self.bd, pasta, DESTINATARIO))
        self.assertEqual(os.listdir(pasta), [os.path.basename(feito)])  # nenhuma cópia em claro sobrou
        self.assertEqual(self.chamadas, [DESTINATARIO])
        with open(feito, "rb") as f:
            self.assertEqual(f.readline(), b"CIFRADO\n")
            claro = os.path.join(self.tmp.name, "restaurado.db")
            with open(claro, "wb") as g:
                g.write(f.read())
        copia = srv.conectar(claro)
        self.assertEqual(copia.execute("SELECT COUNT(*) FROM registros WHERE tabela='alunos'").fetchone()[0], 2)
        copia.close()

    def test_falha_na_cifra_nao_deixa_copia_em_claro(self):
        def quebra(origem, destino, destinatario):
            raise RuntimeError("age falhou")

        srv.criptografar = quebra
        pasta = os.path.join(self.tmp.name, "backups")
        with self.assertRaises(RuntimeError):
            srv.fazer_backup(self.bd, pasta, DESTINATARIO)
        self.assertEqual(os.listdir(pasta), [])

    def test_chave_invalida(self):
        with self.assertRaises(ValueError):
            srv.fazer_backup(self.bd, os.path.join(self.tmp.name, "b"), "AGE-SECRET-KEY-1XYZ")

    def test_importar_dashboard_faz_backup_avulso_mesmo_com_o_do_dia(self):
        from test_avaliacoes import dados_dashboard, html_dashboard
        pasta = os.path.join(self.tmp.name, "backups")
        do_dia = srv.fazer_backup(self.bd, pasta, DESTINATARIO)
        with open(os.path.join(self.tmp.name, "backup.pub"), "w") as f:
            f.write(DESTINATARIO)
        html = os.path.join(self.tmp.name, "dashboard.html")
        with open(html, "w", encoding="utf-8") as f:
            f.write(html_dashboard(dados_dashboard()))
        srv.main(["--dados", self.tmp.name, "--importar-dashboard", html])
        avulsos = [f for f in os.listdir(pasta) if "-antes-dashboard-" in f]
        self.assertEqual(len(avulsos), 1)
        self.assertIn(os.path.basename(do_dia), os.listdir(pasta))

    def test_importar_dashboard_sem_chave_nao_importa(self):
        from test_avaliacoes import dados_dashboard, html_dashboard
        html = os.path.join(self.tmp.name, "dashboard.html")
        with open(html, "w", encoding="utf-8") as f:
            f.write(html_dashboard(dados_dashboard()))
        with self.assertRaises(SystemExit):
            srv.main(["--dados", self.tmp.name, "--importar-dashboard", html])
        con = srv.conectar(self.bd)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM avaliacoes_importacoes").fetchone()[0], 0)
        con.close()


if __name__ == "__main__":
    unittest.main()


class TestDashboard(Base):
    """Rotas /api/dashboard/*: notas por aluno só para secretaria/direção (decisão de 15/12/2026)."""

    def setUp(self):
        super().setUp()
        import test_avaliacoes as ta
        con = srv.conectar(self.bd)
        dados = ta.dados_dashboard()
        dados["anualData"][0]["allStudents"].append(ta.aluno("Ana Teste"))
        srv.avaliacoes.importar_dados(con, dados, 2026, "teste.html")
        con.close()

    def test_dados_nominais_para_secretaria(self):
        st, t = self.pedir("GET", "/api/dashboard/dados")
        self.assertEqual(st, 200, t)
        d = json.loads(t)
        self.assertTrue(d["meta"]["nominal"])
        ana = [a for a in d["anualData"][0]["allStudents"] if a["name"] == "Ana Teste"][0]
        self.assertEqual(ana["alunoId"], "1")
        self.assertNotIn("cpf", t)
        self.assertEqual(self.ultima.getheader("Cache-Control"), "no-store, private")

    def test_leitura_ve_so_agregados(self):
        criar_com_senha(self.bd, "leitor", "Leitor", "leitura")
        tk = self.entrar("leitor")
        st, t = self.pedir("GET", "/api/dashboard/dados", token=tk)
        self.assertEqual(st, 200, t)
        self.assertNotIn("Ana", t)
        self.assertFalse(json.loads(t)["meta"]["nominal"])
        for rota in ("/api/dashboard/pauta", "/api/dashboard/anotacoes", "/api/dashboard/divergencias"):
            self.assertEqual(self.pedir("GET", rota, token=tk)[0], 403, rota)
        st, _ = self.pedir("POST", "/api/dashboard/pauta", {"turma": "6A", "nome": "X", "registro": {"data": "2026-12-01"}}, token=tk)
        self.assertEqual(st, 403)

    def test_sem_sessao_e_sem_segredo(self):
        self.assertEqual(self.pedir("GET", "/api/dashboard/dados", token=None)[0], 401)
        self.assertEqual(self.pedir("GET", "/api/dashboard/dados", segredo=None)[0], 403)

    def test_pauta_crud_e_csrf(self):
        reg = {"data": "2026-12-01", "periodo": "4º Bimestre", "situacoes": ["Frequência"], "encaminhamento": "Busca ativa",
               "responsavel": "Coord", "prazo": "", "obs": "ok"}
        st, _ = self.pedir("POST", "/api/dashboard/pauta", {"turma": "6A", "nome": "Ana Souza", "registro": reg}, origem="https://mal.test")
        self.assertEqual(st, 403)
        st, t = self.pedir("POST", "/api/dashboard/pauta", {"turma": "6A", "nome": "Ana Souza", "registro": reg})
        self.assertEqual(st, 201, t)
        rid = json.loads(t)["registro"]["id"]
        st, t = self.pedir("GET", "/api/dashboard/pauta")
        self.assertEqual(json.loads(t)["pauta"]["6A"]["Ana Souza"][0]["id"], rid)
        self.assertEqual(self.pedir("DELETE", f"/api/dashboard/pauta/{rid}", origem="https://mal.test")[0], 403)
        st, t = self.pedir("DELETE", f"/api/dashboard/pauta/{rid}")
        self.assertEqual(st, 200, t)
        self.assertEqual(json.loads(self.pedir("GET", "/api/dashboard/pauta")[1])["pauta"], {})
        self.assertEqual(self.pedir("DELETE", f"/api/dashboard/pauta/{rid}")[0], 404)
        st, _ = self.pedir("POST", "/api/dashboard/pauta", {"turma": "6A", "nome": "Ana", "registro": {**reg, "obs": "<script>"}})
        self.assertEqual(st, 400)

    def test_migrar_e_anotacoes(self):
        pauta = {"6A": {"Ana Souza": [{"id": 1, "data": "2026-11-01", "periodo": "3º", "situacoes": [], "encaminhamento": "", "obs": "a"}]}}
        st, t = self.pedir("POST", "/api/dashboard/pauta/migrar", {"pauta": pauta})
        self.assertEqual((st, json.loads(t)), (200, {"inseridos": 1, "ignorados": 0}))
        st, t = self.pedir("PUT", "/api/dashboard/anotacoes", {"chave": "B3:6A", "texto": "plano", "versao": None})
        self.assertEqual((st, json.loads(t)["versao"]), (200, 1))
        self.assertEqual(self.pedir("PUT", "/api/dashboard/anotacoes", {"chave": "B3:6A", "texto": "x", "versao": None})[0], 409)
        st, t = self.pedir("GET", "/api/dashboard/anotacoes")
        self.assertEqual(json.loads(t)["anotacoes"]["B3:6A"]["texto"], "plano")

    def test_divergencias_e_vinculo_manual(self):
        st, t = self.pedir("GET", "/api/dashboard/divergencias")
        self.assertEqual(st, 200, t)
        d = json.loads(t)
        sem_par = [x for x in d["divergencias"] if x["tipo"] == "SEM_PAR"]
        self.assertTrue(sem_par)
        sid = sem_par[0]["aluno_sige_id"]
        st, t = self.pedir("PUT", f"/api/dashboard/vinculos/{sid}", {"aluno_id": "2"})
        self.assertEqual(st, 200, t)
        d2 = json.loads(self.pedir("GET", "/api/dashboard/divergencias")[1])
        self.assertNotIn(sid, [x["aluno_sige_id"] for x in d2["divergencias"] if x["tipo"] == "SEM_PAR"])
        self.assertEqual(self.pedir("PUT", f"/api/dashboard/vinculos/{sid}", {"aluno_id": "<x>"})[0], 400)

    def test_sem_importacao(self):
        con = srv.conectar(self.bd)
        for t in ("avaliacoes_notas", "avaliacoes_alunos", "avaliacoes_turmas", "avaliacoes_divergencias", "avaliacoes_importacoes"):
            con.execute(f"DELETE FROM {t}")
        con.close()
        self.assertEqual(self.pedir("GET", "/api/dashboard/dados")[0], 404)


class TestTempoDeSessao(Base):
    """Expiração por inatividade (15 min) e cookie que acaba ao fechar o navegador (pedido de 15/12/2026)."""

    def recuar(self, segundos):
        con = srv.conectar(self.bd)
        con.execute("UPDATE sessoes SET ultimo_uso = ultimo_uso - ?", (segundos,))
        con.close()

    def test_quinze_minutos(self):
        self.assertEqual(srv.SESSAO_OCIOSA, 15 * 60)

    def test_cookie_de_sessao_do_navegador(self):
        self.pedir("POST", "/api/auth/login", {"login": "usuario", "senha": SENHA}, token=None)
        cookie = self.ultima.getheader("Set-Cookie")
        self.assertNotIn("Max-Age", cookie)
        self.assertNotIn("Expires", cookie)

    def test_tempo_nao_renova(self):
        self.recuar(5 * 60)
        st, t = self.pedir("GET", "/api/auth/tempo")
        self.assertEqual(st, 200, t)
        r1 = json.loads(t)["restante"]
        self.assertTrue(9 * 60 <= r1 <= 10 * 60 + 1, r1)
        r2 = json.loads(self.pedir("GET", "/api/auth/tempo")[1])["restante"]
        self.assertLessEqual(r2, r1)
        self.assertEqual(json.loads(t)["ociosa"], 15 * 60)

    def test_renovar_volta_ao_inicio(self):
        self.recuar(10 * 60)
        st, t = self.pedir("POST", "/api/auth/renovar", {})
        self.assertEqual(st, 200, t)
        self.assertGreaterEqual(json.loads(t)["restante"], 15 * 60 - 2)
        self.assertEqual(self.pedir("POST", "/api/auth/renovar", {}, origem="https://mal.test")[0], 403)

    def test_tempo_sem_sessao_ou_expirada(self):
        self.assertEqual(self.pedir("GET", "/api/auth/tempo", token=None)[0], 401)
        self.recuar(15 * 60 + 5)
        self.assertEqual(self.pedir("GET", "/api/auth/tempo")[0], 401)
        self.assertEqual(self.pedir("POST", "/api/auth/renovar", {})[0], 401)


class TestSaude(Base):
    def test_saude_exige_login(self):
        st, t = self.pedir("GET", "/api/saude", token=None)
        self.assertEqual(st, 401)
        self.assertNotIn("alunos", t)
        st, t = self.pedir("GET", "/api/saude")
        self.assertEqual((st, json.loads(t)["alunos"]), (200, 2))


class TestCifra(unittest.TestCase):
    def test_ida_e_volta(self):
        guardado = srv.cifrar(SEGREDO, "resultado_final:2027", '["2312456504-7"]')
        self.assertTrue(guardado.startswith("c1:"))
        self.assertNotIn("2312456504", guardado)
        self.assertEqual(srv.decifrar(SEGREDO, "resultado_final:2027", guardado), '["2312456504-7"]')
        # mesma entrada, cifras diferentes (nonce aleatório)
        self.assertNotEqual(guardado, srv.cifrar(SEGREDO, "resultado_final:2027", '["2312456504-7"]'))

    def test_chave_contexto_ou_conteudo_errado_nao_abre(self):
        guardado = srv.cifrar(SEGREDO, "resultado_final:2027", "texto longo " * 10)
        with self.assertRaises(ValueError):
            srv.decifrar("x" * 40, "resultado_final:2027", guardado)
        with self.assertRaises(ValueError):
            srv.decifrar(SEGREDO, "resultado_final:2028", guardado)
        bruto = bytearray(srv.base64.urlsafe_b64decode(guardado[3:]))
        bruto[20] ^= 1
        with self.assertRaises(ValueError):
            srv.decifrar(SEGREDO, "resultado_final:2027", "c1:" + srv.base64.urlsafe_b64encode(bytes(bruto)).decode())
        for ruim in ("", "c1:", "c1:@@@", "c2:" + guardado[3:]):
            with self.assertRaises(ValueError):
                srv.decifrar(SEGREDO, "resultado_final:2027", ruim)
        with self.assertRaises(ValueError):
            srv.cifrar("", "resultado_final:2027", "x")



URL_RES = "/api/resultado-final/2027"


class TestResultadoFinal(Base):
    papel = "coordenacao"

    def resultado(self):
        st, t = self.pedir("GET", URL_RES)
        self.assertEqual(st, 200, t)
        return json.loads(t)

    def marcar(self, mat, situacao):
        st, t = self.pedir("PUT", f"{URL_RES}/{mat}", {"situacao": situacao})
        self.assertEqual(st, 200, t)
        return json.loads(t)

    def test_vazio_antes_do_primeiro_lancamento(self):
        self.assertEqual(self.resultado(), {"situacoes": {}, "versao": None})

    def test_substituir_e_conflito(self):
        corpo = {"situacoes": {"2312456504-7": "reprovado", "1811397826-2": "transferido", "999-1": "aprovado"}, "versao": None}
        st, t = self.pedir("PUT", URL_RES, corpo)
        self.assertEqual(st, 200, t)
        esperado = {"situacoes": {"1811397826-2": "transferido", "2312456504-7": "reprovado"}, "versao": 1}
        self.assertEqual(json.loads(t), esperado)
        self.assertEqual(self.resultado(), esperado)
        # outra pessoa salvou antes (versão velha) -> 409 e nada muda
        st, _ = self.pedir("PUT", URL_RES, {"situacoes": {}, "versao": None})
        self.assertEqual(st, 409)
        self.assertEqual(self.resultado()["versao"], 1)

    def test_ciclo_aprovado_reprovado_transferido(self):
        self.assertEqual(self.marcar("2312456504-7", "reprovado"), {"situacoes": {"2312456504-7": "reprovado"}, "versao": 1})
        self.assertEqual(self.marcar("2312456504-7", "transferido"), {"situacoes": {"2312456504-7": "transferido"}, "versao": 2})
        self.marcar("1811397826-2", "reprovado")
        # repetir a mesma situação não cria versão nova
        self.assertEqual(self.marcar("1811397826-2", "reprovado")["versao"], 3)
        self.assertEqual(self.marcar("2312456504-7", "aprovado"), {"situacoes": {"1811397826-2": "reprovado"}, "versao": 4})
        # aprovar quem já está aprovado não muda nada
        self.assertEqual(self.marcar("555-5", "aprovado")["versao"], 4)
        # cada ano é um resultado próprio
        self.assertEqual(self.pedir("GET", "/api/resultado-final/2028")[1], json.dumps({"situacoes": {}, "versao": None}))

    def test_banco_e_auditoria_sem_matricula_em_claro(self):
        self.marcar("2312456504-7", "reprovado")
        self.marcar("1811397826-2", "transferido")
        self.pedir("PUT", URL_RES, {"situacoes": {"1811397826-2": "transferido"}, "versao": 2})
        con = srv.conectar(self.bd)
        dados = con.execute("SELECT dados, atualizado_por FROM resultado_final WHERE ano = 2027").fetchone()
        eventos = con.execute("SELECT acao, alvo, antes, depois FROM auditoria WHERE acao LIKE 'resultado%' ORDER BY id").fetchall()
        con.close()
        self.assertTrue(dados[0].startswith("c1:"))
        for texto in ("2312456504", "1811397826", "transferido", "reprovado"):
            self.assertNotIn(texto, dados[0])
        self.assertEqual(dados[1], "usuario")
        self.assertEqual([e[0] for e in eventos], ["resultado_marcar_reprovado", "resultado_marcar_transferido", "resultado_substituir"])
        self.assertEqual(json.loads(eventos[2][2]), {"reprovado": 1, "transferido": 1})
        self.assertEqual(json.loads(eventos[2][3]), {"reprovado": 0, "transferido": 1})
        self.assertNotIn("2312456504", json.dumps(eventos))

    def test_outra_chave_do_sistema_nao_le(self):
        self.marcar("2312456504-7", "reprovado")
        outro = ThreadingHTTPServer(("127.0.0.1", 0), srv.criar_handler(self.bd, "o" * 40))
        threading.Thread(target=outro.serve_forever, daemon=True).start()
        try:
            c = http.client.HTTPConnection("127.0.0.1", outro.server_address[1], timeout=10)
            c.request("GET", URL_RES, headers={"Host": HOST, "X-Cedom-Proxy": "o" * 40, "Cookie": f"{srv.COOKIE}={self.token}"})
            r = c.getresponse()
            texto = r.read().decode()
            c.close()
        finally:
            outro.shutdown()
            outro.server_close()
        self.assertEqual(r.status, 500)
        self.assertNotIn("2312456504", texto)

    def test_validacoes_e_csrf(self):
        casos = [
            (URL_RES, {"situacoes": ["2312456504-7"], "versao": None}),
            (URL_RES, {"situacoes": {"<script>": "reprovado"}, "versao": None}),
            (URL_RES, {"situacoes": {"123": "remanejado"}, "versao": None}),
            (URL_RES, {"situacoes": {str(i): "reprovado" for i in range(3001)}, "versao": None}),
            ("/api/resultado-final/1999", {"situacoes": {}, "versao": None}),
            (f"{URL_RES}/2312456504-7", {"situacao": "REPROVADO"}),
            (f"{URL_RES}/2312456504-7", {"reprovado": True}),
        ]
        for caminho, corpo in casos:
            st, t = self.pedir("PUT", caminho, corpo)
            self.assertIn(st, (400, 413), (caminho, t))
        self.assertEqual(self.pedir("PUT", f"{URL_RES}/a.b", {"situacao": "reprovado"})[0], 404)
        self.assertEqual(self.pedir("PUT", f"{URL_RES}/123", {"situacao": "reprovado"}, origem="https://outro.test")[0], 403)
        self.assertEqual(self.pedir("DELETE", URL_RES)[0], 404)
        self.assertEqual(self.resultado()["versao"], None)

    def test_sem_sessao(self):
        self.assertEqual(self.pedir("GET", URL_RES, token=None)[0], 401)


class TestResultadoFinalLeitura(Base):
    papel = "leitura"

    def test_nem_le_nem_grava(self):
        self.assertEqual(self.pedir("GET", URL_RES)[0], 403)
        self.assertEqual(self.pedir("PUT", f"{URL_RES}/123", {"situacao": "reprovado"})[0], 403)
