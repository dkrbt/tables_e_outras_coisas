"""Testes da importação do relatório de contatos do SIGE. Rodar: python3 -m unittest test_contatos.py"""
import json
import os
import tempfile
import unittest
from unittest import mock

import contatos
import servidor as srv
from test_servidor import criar_site

# dados fictícios: CPF zerado e matrículas que não existem
CADASTRO = [
    {"id": 1, "matricula": "0000000001-1", "nome": "ANA TESTE", "nome_original": "ANA TESTE", "situacao": "Ativo",
     "turma": "6º A", "turno": "Vespertino", "serie": "6º", "cpf": "000.000.000-00", "data_nascimento": "01/01/2014",
     "nome_mae": "MAE DA ANA", "tel_residencial": "", "tel_responsavel": "(61) 90000-0001", "tel_celular": "(61) 90000-0002",
     "email": "ana@exemplo.test", "ponto_id": "11"},
    {"id": 2, "matricula": "0000000002-2", "nome": "BRUNO TESTE", "nome_original": "BRUNO TESTE", "situacao": "Transferido",
     "turma": "6º A", "turno": "Vespertino", "serie": "6º", "cpf": "", "data_nascimento": "02/02/2014",
     "nome_mae": "RESPONSAVEL DO BRUNO", "tel_residencial": "", "tel_responsavel": "(61) 90000-0003", "tel_celular": "",
     "email": "", "ponto_id": "12"},
]


def linha(**campos):
    base = {"matricula": "0000000001-1", "nome": "ANA TESTE", "turma": "6º A", "turno": "Vespertino", "serie": "6º",
            "cpf": "000.000.000-00", "data_nascimento": "01/01/2014", "nome_mae": "MAE DA ANA",
            "tel_residencial": "", "tel_responsavel": "(61) 90000-0001", "tel_celular": "(61) 90000-0002",
            "email": "ana@exemplo.test", "ponto_id": "11"}
    base.update(campos)
    return base


class TestImportacao(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        site = os.path.join(self.tmp.name, "site")
        criar_site(site)
        caminho = os.path.join(site, srv.CAMINHO_BD_JS.lstrip("/"))
        with open(caminho, "w", encoding="utf-8") as f:
            f.write("window.BD_CEDOM_2026 = " + json.dumps(CADASTRO, ensure_ascii=False) + ";\n")
        self.con = srv.conectar(os.path.join(self.tmp.name, "cedom.db"))
        srv.criar_tabelas(self.con)
        srv.importar(self.con, site)

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def aluno(self, id_):
        dados, versao = self.con.execute("SELECT dados, versao FROM registros WHERE tabela='alunos' AND id=?",
                                         (str(id_),)).fetchone()
        return json.loads(dados), versao

    def test_formato_diferente_nao_e_mudanca(self):
        p = contatos.comparar(self.con, [linha(tel_celular="(61)90000-0002", nome="Ana Teste", ponto_id="11")])
        self.assertEqual(p["resumo"]["sem_mudanca"], 1)
        self.assertEqual(p["alterados"], [])

    def test_previa_nao_grava(self):
        contatos.comparar(self.con, [linha(tel_celular="(61) 90000-0009"), linha(matricula="0000000003-3", nome="CAIO NOVO")])
        self.assertEqual(self.aluno(1), (CADASTRO[0] | {"id": 1}, 1))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM registros WHERE tabela='alunos'").fetchone()[0], 2)

    def test_aplicar_altera_audita_e_cria(self):
        p = contatos.aplicar(self.con, [
            linha(tel_celular="(61) 90000-0009", tel_responsavel="", email="ana.nova@exemplo.test", nome_mae="OUTRA"),
            linha(matricula="0000000003-3", nome="CAIO NOVO", turma="6º A", nome_mae="MAE DO CAIO"),
        ], "secretaria1", "127.0.0.1")
        self.assertEqual(p["resumo"]["alterados"], 1)
        self.assertEqual(p["resumo"]["novos"], 1)
        ana, versao = self.aluno(1)
        self.assertEqual(versao, 2)
        self.assertEqual(ana["tel_celular"], "(61) 90000-0009")
        self.assertEqual(ana["email"], "ana.nova@exemplo.test")
        self.assertEqual(ana["tel_responsavel"], "(61) 90000-0001")  # vazio no PDF não apaga
        self.assertEqual(ana["nome_mae"], "MAE DA ANA")  # nome_mae não é atualizado
        caio, versao = self.aluno(3)
        self.assertEqual((caio["nome_original"], caio["situacao"], caio["turma"], caio["nome_mae"], versao),
                         ("CAIO NOVO", "Ativo", "6º A", "MAE DO CAIO", 1))
        self.assertEqual(set(caio), set(CADASTRO[0]) | {"data_renovacao", "atendimento_aee", "turma_aee", "turno_aee", "remanejado_de"})
        acoes = [a for (a,) in self.con.execute("SELECT acao FROM auditoria WHERE usuario = 'secretaria1' ORDER BY id")]
        self.assertEqual(acoes, ["importar_contatos", "importar_contatos_novo", "importar_contatos_resumo"])
        antes, depois = self.con.execute("SELECT antes, depois FROM auditoria WHERE acao = 'importar_contatos'").fetchone()
        self.assertEqual(json.loads(antes)["tel_celular"], "(61) 90000-0002")
        self.assertEqual(json.loads(depois)["tel_celular"], "(61) 90000-0009")
        # reaplicar a mesma remessa não muda nada
        p = contatos.aplicar(self.con, [linha(tel_celular="(61) 90000-0009", email="ana.nova@exemplo.test"),
                                        linha(matricula="0000000003-3", nome="CAIO NOVO")], "secretaria1", None)
        self.assertEqual((p["resumo"]["novos"], p["resumo"]["alterados"]), (0, 0))

    def test_turma_e_situacao_nao_mudam(self):
        p = contatos.aplicar(self.con, [linha(matricula="0000000002-2", nome="BRUNO TESTE", turma="7º B",
                                              tel_responsavel="(61) 90000-0003", ponto_id="12",
                                              data_nascimento="02/02/2014", cpf="", tel_celular="", email="")],
                             "x", None)
        self.assertEqual(p["turma_diferente"][0]["sige"], "7º B")
        bruno, versao = self.aluno(2)
        self.assertEqual((bruno["turma"], bruno["situacao"], versao), ("6º A", "Transferido", 1))

    def test_conflito_de_nome_e_turma_nao_cria(self):
        p = contatos.aplicar(self.con, [linha(matricula="0000000009-9")], "x", None)
        self.assertEqual(len(p["conflitos"]), 1)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM registros WHERE tabela='alunos'").fetchone()[0], 2)

    def test_validacoes(self):
        for linhas in ([], [linha(matricula="123")], [linha(turma="6A")], [linha(nome=" ")],
                       [linha(), linha()], [linha(nome="<b>ANA</b>")]):
            with self.assertRaises(srv.ErroCliente):
                contatos.comparar(self.con, linhas)

    def test_erro_desfaz_tudo(self):
        with mock.patch.object(srv, "auditar", side_effect=[None, RuntimeError("falhou")]):
            with self.assertRaises(RuntimeError):
                contatos.aplicar(self.con, [linha(tel_celular="(61) 90000-0009"),
                                            linha(matricula="0000000003-3", nome="CAIO NOVO")], "x", None)
        self.assertEqual(self.aluno(1)[1], 1)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM registros WHERE tabela='alunos'").fetchone()[0], 2)


TEXTO_TURMA_6A = """
                                                                       Relatório de Alunos em Turma
Data da Impressão: 17/12/2026                                                 Ano Letivo/Semestre: 2026/2
                  001 - Ensino Fundamental de 6º ao 9º Ano                     Série : 6º Ano                   Turno :      Vespertino          Turma : 6A
Nº Matrícula               Nome                                                                 Data de Nascimento        Data Matrícula   Observação
1 0000000001-1             ANA TESTE                                                            01/01/2014                01/01/2026
2 0000000002-2             BRUNO TESTE ((transferido))                                          02/02/2014                01/01/2026
3 0000000004-4             DORA TESTE ((rem. p/ 6B))                                            04/04/2014                01/01/2026
4 0000000005-5             EDU TESTE ((deixou de frequentar))                                   05/05/2014                01/01/2026
"""
TEXTO_TURMA_6B = """
                  001 - Ensino Fundamental de 6º ao 9º Ano                     Série : 6º Ano                   Turno :      Matutino            Turma : 6B
1 0000000004-4             DORA TESTE                                                           04/04/2014                01/03/2026
"""


class TestRelatorioDeTurma(TestImportacao):
    def lidos(self):
        return contatos.consolidar_turmas([contatos.ler_pdf_turma("6a.pdf", TEXTO_TURMA_6A),
                                           contatos.ler_pdf_turma("6b.pdf", TEXTO_TURMA_6B)])

    def test_le_situacao_no_fim_do_nome(self):
        info, linhas = contatos.ler_pdf_turma("6a.pdf", TEXTO_TURMA_6A)
        self.assertEqual(info, {"turma": "6A", "turno": "Vespertino"})
        self.assertEqual([(r["nome"], r["marca"]) for r in linhas],
                         [("ANA TESTE", ""), ("BRUNO TESTE", "transferido"), ("DORA TESTE", "rem. p/ 6b"),
                          ("EDU TESTE", "deixou de frequentar")])

    def test_consolida_remanejado_na_turma_de_destino(self):
        por_mat = {r["matricula"]: r for r in self.lidos()}
        self.assertEqual(len(por_mat), 4)
        dora = por_mat["0000000004-4"]
        self.assertEqual((dora["turma"], dora["turno"], dora["situacao"], dora["remanejado_de"]),
                         ("6º B", "Matutino", "Ativo", "6º A"))
        self.assertEqual(por_mat["0000000002-2"]["situacao"], "Transferido")
        self.assertNotIn("situacao", por_mat["0000000005-5"])  # deixou de frequentar é ignorado
        self.assertNotIn("remanejado_de", por_mat["0000000001-1"])

    def test_so_a_linha_de_origem(self):
        lidos = contatos.consolidar_turmas([contatos.ler_pdf_turma("6a.pdf", TEXTO_TURMA_6A)])
        dora = {r["matricula"]: r for r in lidos}["0000000004-4"]
        self.assertEqual((dora["turma"], dora["remanejado_de"]), ("6º B", "6º A"))
        self.assertNotIn("situacao", dora)

    def test_aplica_situacao_turma_e_origem(self):
        self.con.execute("UPDATE registros SET dados = json_set(dados, '$.situacao', 'Remanejado') WHERE id = '1'")
        p = contatos.aplicar(self.con, self.lidos(), "secretaria1", None)
        ana, _ = self.aluno(1)
        self.assertEqual(ana["situacao"], "Ativo")
        bruno, versao = self.aluno(2)
        self.assertEqual((bruno["situacao"], versao), ("Transferido", 1))  # já estava transferido
        novos = {n["matricula"]: n for n in p["novos"]}
        self.assertEqual(set(novos), {"0000000004-4", "0000000005-5"})
        dora = next(json.loads(d) for (d,) in self.con.execute("SELECT dados FROM registros WHERE tabela='alunos'")
                    if json.loads(d)["matricula"] == "0000000004-4")
        self.assertEqual((dora["turma"], dora["serie"], dora["turno"], dora["situacao"], dora["remanejado_de"]),
                         ("6º B", "6º", "Matutino", "Ativo", "6º A"))
        # reaplicar não muda nada; voltar à turma de origem sem marca limpa remanejado_de
        self.assertEqual(contatos.comparar(self.con, self.lidos())["resumo"]["alterados"], 0)
        volta = [r | {"turma": "6º A", "remanejado_de": ""} if r["matricula"] == "0000000004-4" else r for r in self.lidos()]
        alt = {a["matricula"]: a["campos"] for a in contatos.comparar(self.con, volta)["alterados"]}
        self.assertEqual(alt["0000000004-4"]["remanejado_de"], ["6º A", ""])

    def test_mesmo_aluno_nos_dois_relatorios_e_uma_alteracao(self):
        p = contatos.comparar(self.con, [linha(turma="6º B", tel_celular="(61) 90000-0009"),
                                         linha(fonte="matricula", turma="6º B", serie="6º", situacao="Ativo")])
        self.assertEqual(len(p["alterados"]), 1)
        self.assertEqual(set(p["alterados"][0]["campos"]), {"tel_celular", "turma"})
        self.assertEqual(p["turma_diferente"], [])  # a turma vem do relatório de matrícula

    def test_conflito_tira_o_aluno_novo(self):
        p = contatos.comparar(self.con, [linha(matricula="0000000009-9", nome="NOVO TESTE", turma="6º B"),
                                         linha(fonte="matricula", matricula="0000000009-9", nome="ANA TESTE", turma="6º A")])
        self.assertEqual((len(p["novos"]), len(p["conflitos"])), (0, 1))

    def test_matricula_repetida_no_cadastro_vira_conflito(self):
        self.con.execute("UPDATE registros SET dados = json_set(dados, '$.matricula', '0000000001-1') WHERE id = '2'")
        p = contatos.comparar(self.con, [linha(tel_celular="(61) 90000-0009")])
        self.assertEqual((p["alterados"], p["conflitos"][0]["id_cadastro"]), ([], "1, 2"))

    def test_turno_da_turma_antiga_nao_passa_para_o_novo(self):
        for ordem in (1, -1):
            linhas = [linha(matricula="0000000009-9", nome="NOVO TESTE", turma="6º A", turno="Vespertino"),
                      {"fonte": "matricula", "matricula": "0000000009-9", "nome": "NOVO TESTE", "turma": "6º B",
                       "serie": "6º", "remanejado_de": "6º A"}][::ordem]
            novo = contatos.comparar(self.con, linhas)["novos"][0]
            self.assertEqual((novo["turma"], novo["turno"], novo["tel_celular"]), ("6º B", "", "(61) 90000-0002"))

    def test_contatos_e_turma_juntos(self):
        linhas = self.lidos() + [linha(tel_celular="(61) 90000-0009")]
        alt = {a["matricula"]: a["campos"] for a in contatos.comparar(self.con, linhas)["alterados"]}
        self.assertIn("tel_celular", alt["0000000001-1"])

    def test_aluno_novo_nos_dois_relatorios_vira_um_so(self):
        dora_contatos = linha(matricula="0000000004-4", nome="DORA TESTE", turma="6º B", tel_celular="(61) 90000-0044")
        p = contatos.aplicar(self.con, [dora_contatos] + self.lidos(), "x", None)
        doras = [n for n in p["novos"] if n["matricula"] == "0000000004-4"]
        self.assertEqual(len(doras), 1)
        self.assertEqual((doras[0]["tel_celular"], doras[0]["remanejado_de"], doras[0]["turno"]),
                         ("(61) 90000-0044", "6º A", "Matutino"))

    def test_situacao_desconhecida(self):
        with self.assertRaisesRegex(ValueError, "desconhecida"):
            contatos.consolidar_turmas([contatos.ler_pdf_turma("6a.pdf", TEXTO_TURMA_6A.replace("transferido", "falecido"))])

    def test_remessa_parcial_nao_apaga_remanejado_de(self):
        contatos.aplicar(self.con, self.lidos(), "secretaria1", None)
        parcial = contatos.consolidar_turmas([contatos.ler_pdf_turma("6b.pdf", TEXTO_TURMA_6B)])
        dora_lida = {r["matricula"]: r for r in parcial}["0000000004-4"]
        self.assertNotIn("remanejado_de", dora_lida)
        self.assertEqual(contatos.comparar(self.con, parcial)["alterados"], [])
        contatos.aplicar(self.con, parcial, "secretaria1", None)
        dora = next(json.loads(d) for (d,) in self.con.execute("SELECT dados FROM registros WHERE tabela='alunos'")
                    if json.loads(d)["matricula"] == "0000000004-4")
        self.assertEqual(dora["remanejado_de"], "6º A")

    def test_observacao_depois_da_data_de_matricula_e_ignorada(self):
        texto = """
                                                                       Relatório de Alunos em Turma
                  001 - Ensino Fundamental de 6º ao 9º Ano                     Série : 6º Ano                   Turno :      Vespertino          Turma : 6A
Nº Matrícula               Nome                                                                 Data de Nascimento        Data Matrícula   Observação
1 0000000001-1             ANA TESTE                                                            01/01/2014                01/01/2026       Matrícula confirmada
2 0000000002-2             BRUNO TESTE ((transferido))                                          02/02/2014                01/01/2026       Guia emitida em 10/03/2026
3 0000000004-4             DORA TESTE ((rem. p/ 6B))                                            04/04/2014                01/01/2026       Pedido da família (protocolo 12)
"""
        info, linhas = contatos.ler_pdf_turma("6a.pdf", texto)
        self.assertEqual(info, {"turma": "6A", "turno": "Vespertino"})
        self.assertEqual([(r["matricula"], r["nome"], r["data_nascimento"], r["marca"]) for r in linhas],
                         [("0000000001-1", "ANA TESTE", "01/01/2014", ""),
                          ("0000000002-2", "BRUNO TESTE", "02/02/2014", "transferido"),
                          ("0000000004-4", "DORA TESTE", "04/04/2014", "rem. p/ 6b")])

    def test_cadeia_de_remanejamento_sem_fica_independe_da_ordem(self):
        turma_6a = """
                  Série : 6º Ano                   Turno :      Vespertino          Turma : 6A
1 0000000006-6             FLAVIO TESTE ((rem. p/ 6B))                                          06/06/2014                01/01/2026
"""
        turma_6b = """
                  Série : 6º Ano                   Turno :      Matutino            Turma : 6B
1 0000000006-6             FLAVIO TESTE ((rem. p/ 6C))                                          06/06/2014                01/02/2026
"""
        a, b = contatos.ler_pdf_turma("6a.pdf", turma_6a), contatos.ler_pdf_turma("6b.pdf", turma_6b)
        for ordem in ([a, b], [b, a]):
            flavio = {r["matricula"]: r for r in contatos.consolidar_turmas(ordem)}["0000000006-6"]
            self.assertEqual((flavio["turma"], flavio["serie"], flavio["remanejado_de"]), ("6º C", "6º", "6º B"))
            self.assertNotIn("situacao", flavio)

        # cadeia decrescente (6C -> 6B -> 6A): a ponta é 6A, não a maior letra
        turma_6c_volta = """
                  Série : 6º Ano                   Turno :      Vespertino          Turma : 6C
1 0000000007-7             GABI TESTE ((rem. p/ 6B))                                            07/07/2014                01/01/2026
"""
        turma_6b_volta = """
                  Série : 6º Ano                   Turno :      Matutino            Turma : 6B
1 0000000007-7             GABI TESTE ((rem. p/ 6A))                                            07/07/2014                01/02/2026
"""
        c, bv = contatos.ler_pdf_turma("6c.pdf", turma_6c_volta), contatos.ler_pdf_turma("6b.pdf", turma_6b_volta)
        for ordem in ([c, bv], [bv, c]):
            gabi = {r["matricula"]: r for r in contatos.consolidar_turmas(ordem)}["0000000007-7"]
            self.assertEqual((gabi["turma"], gabi["remanejado_de"]), ("6º A", "6º B"))

    def test_remanejado_de_nunca_igual_a_turma_final(self):
        # aluno marcado como rem. p/ 6B na 6A e também ativo na própria 6A
        turma_6a_dupla = """
                  Série : 6º Ano                   Turno :      Vespertino          Turma : 6A
1 0000000008-8             HUGO TESTE ((rem. p/ 6B))                                            08/08/2014                01/01/2026
2 0000000008-8             HUGO TESTE                                                           08/08/2014                01/03/2026
"""
        lidos = contatos.consolidar_turmas([contatos.ler_pdf_turma("6a.pdf", turma_6a_dupla)])
        hugo = {r["matricula"]: r for r in lidos}["0000000008-8"]
        self.assertEqual(hugo["turma"], "6º A")
        self.assertNotIn("remanejado_de", hugo)

        # marca apontando para a própria turma sem linha "fica"
        turma_auto = """
                  Série : 6º Ano                   Turno :      Vespertino          Turma : 6A
1 0000000009-9             IRIS TESTE ((rem. p/ 6A))                                            09/09/2014                01/01/2026
"""
        lidos_auto = contatos.consolidar_turmas([contatos.ler_pdf_turma("6a.pdf", turma_auto)])
        iris = {r["matricula"]: r for r in lidos_auto}["0000000009-9"]
        self.assertEqual(iris["turma"], "6º A")
        self.assertNotIn("remanejado_de", iris)


def _pagina_1():
    """Cabeçalho do SIGE + rótulos da tabela nas posições do relatório real e 1 aluno inteiro."""
    ws = [(349.5, 163.0, "Turma:"), (413.3, 163.0, "6A"), (517.8, 163.0, "Turno:"), (584.6, 163.0, "Vespertino"),
          (380.9, 132.3, "Letivo/Semestre:"), (443.1, 132.3, "2026/2")]
    rotulos = [(37.9, "Matrícula"), (78.6, "Aluno"), (158.7, "CPF"), (205.1, "Data"), (234.6, "Nome"),
               (303.4, "CPF"), (349.8, "Nome"), (418.7, "Telefone"), (459.4, "Telefone"), (500.2, "Telefone"),
               (540.9, "E-mail"), (592.9, "E-mail"), (644.9, "E-mail"), (696.9, "Endereço"), (788.2, "Ponto")]
    ws += [(x, 186.3, t) for x, t in rotulos] + [(205.1, 200.5, "Nascimento"), (755.9, 205.8, "CEP)")]
    return ws + _aluno(235.0, "0000000001-", "1", "ANA", "TESTE", "000.000.000-", "00", "(61)", "90000-", "0002")


def _aluno(y, mat, dv, nome1, nome2, cpf1, cpf2, ddd, tel1, tel2):
    """Células centralizadas: endereço alto (5 linhas), telefone em 3 linhas, matrícula em 2."""
    return [(38, y, mat), (38, y + 9, dv), (79, y, nome1), (79, y + 9, nome2), (159, y, cpf1), (159, y + 9, cpf2),
            (206, y + 4.5, "01/01/2014"), (235, y + 4.5, "MAE"), (304, y + 4.5, "000.000.000-00"), (350, y + 4.5, "RESP"),
            (500, y - 4.5, ddd), (500, y + 4.5, tel1), (500, y + 13.5, tel2), (645, y + 4.5, "a@exemplo.test"),
            (697, y - 13.5, "Urbana"), (697, y - 4.5, "RUA"), (697, y + 4.5, "Bairro"), (697, y + 13.5, "CIDADE,"),
            (697, y + 22.5, "CEP"), (789, y + 4.5, "77")]


class TestLeitorPdf(unittest.TestCase):
    def test_celulas_quebradas_e_linha_cortada_pela_pagina(self):
        p1 = _pagina_1()
        # 2º aluno começa no pé da página 1 e o telefone/endereço terminam no topo da página 2
        p1 += [(38, 560.0, "0000000002-"), (38, 569.0, "2"), (79, 564.5, "BRUNO"), (159, 564.5, "000.000.000-00"),
               (206, 564.5, "02/02/2014"), (235, 564.5, "MAE"), (304, 564.5, "000.000.000-00"), (350, 564.5, "RESP"),
               (500, 560.0, "(61)"), (500, 569.0, "90000-"), (697, 551.0, "Urbana"), (697, 560.0, "RUA"),
               (697, 569.0, "Bairro"), (789, 564.5, "78")]
        p2 = [(500, 36.0, "0003"), (697, 36.0, "CEP")]
        p2 += _aluno(80.0, "0000000003-", "3", "CAIO", "NOVO", "000.000.000-", "00", "(61)", "90000-", "0004")
        with mock.patch.object(contatos, "_palavras", return_value=[p1, p2]):
            info, linhas = contatos.ler_pdf("6a.pdf")
        self.assertEqual(info, {"turma": "6A", "turno": "Vespertino", "ano": "2026/2"})
        self.assertEqual([r["matricula"] for r in linhas], ["0000000001-1", "0000000002-2", "0000000003-3"])
        self.assertEqual([r["tel_celular"] for r in linhas], ["(61)90000-0002", "(61)90000-0003", "(61)90000-0004"])
        self.assertEqual(linhas[0]["nome"], "ANA TESTE")
        self.assertEqual(linhas[0]["endereco"], "Urbana RUA Bairro CIDADE, CEP")
        self.assertEqual(linhas[1]["endereco"], "Urbana RUA Bairro CEP")
        self.assertEqual([r["ponto_id"] for r in linhas], ["77", "78", "77"])
        c = contatos.para_cadastro(info, linhas[0])
        self.assertEqual((c["turma"], c["serie"], c["tel_celular"], c["email"]), ("6º A", "6º", "(61) 90000-0002", "a@exemplo.test"))

    def test_quebra_de_pagina_limpa_nao_junta_alunos(self):
        p1 = _pagina_1()  # aluno 1 inteiro; endereço termina em y=257.5
        # página 2 começa direto com o aluno 2 inteiro, endereço já na primeira linha do topo
        p2 = _aluno(49.5, "0000000002-", "2", "BRUNO", "TESTE", "000.000.000-", "00", "(61)", "90000-", "0003")
        with mock.patch.object(contatos, "_palavras", return_value=[p1, p2]):
            _, linhas = contatos.ler_pdf("6a.pdf")
        self.assertEqual([r["endereco"] for r in linhas], ["Urbana RUA Bairro CIDADE, CEP"] * 2)
        self.assertEqual([r["nome"] for r in linhas], ["ANA TESTE", "BRUNO TESTE"])

    def test_campo_ilegivel_para_a_importacao(self):
        p1 = _pagina_1()
        p1[-1] = (789, 239.5, "7x")  # Ponto ID com letra
        with mock.patch.object(contatos, "_palavras", return_value=[p1]):
            with self.assertRaisesRegex(ValueError, "ponto_id ilegível"):
                contatos.ler_pdf("6a.pdf")

    def test_layout_desconhecido(self):
        p1 = [w for w in _pagina_1() if w[2] != "Ponto"]
        with mock.patch.object(contatos, "_palavras", return_value=[p1]):
            with self.assertRaisesRegex(ValueError, "layout"):
                contatos.ler_pdf("6a.pdf")

    def test_turma_sem_matriculas_devolve_lista_vazia(self):
        p1 = [w for w in _pagina_1() if w[1] < 210] + [(79, 235.0, "Nenhum registro")]
        with mock.patch.object(contatos, "_palavras", return_value=[p1]):
            info, linhas = contatos.ler_pdf("6a.pdf")
        self.assertEqual(info["turma"], "6A")
        self.assertEqual(linhas, [])


if __name__ == "__main__":
    unittest.main()
