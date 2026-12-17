"""Testes do dashboard de resultados (tabelas, importação e cruzamento SIGE × CEDOM).
Rodar: python3 -m unittest test_avaliacoes.py (dentro de CEDOM_API)."""
import copy
import json
import os
import tempfile
import unittest

import avaliacoes as av
import servidor as srv

# Cadastro CEDOM de teste (formato da tabela registros/alunos)
CADASTRO = [
    {"id": 1, "nome": "ANA SOUZA", "turma": "6º A", "situacao": "Ativo"},
    {"id": 2, "nome": "JOÃO PEREIRA", "turma": "6º A", "situacao": "Transferido"},
    {"id": 3, "nome": "MARIA LIMA", "nome_original": "MARIA DE LIMA", "turma": "6º B", "situacao": "Ativo"},
    {"id": 4, "nome": "PEDRO ALVES", "turma": "6º A", "situacao": "Remanejado"},
    {"id": 5, "nome": "PEDRO ALVES", "turma": "6º B", "situacao": "Ativo"},
    {"id": 6, "nome": "CARLA DIAS", "turma": "6º B", "situacao": "Ativo"},
    {"id": 7, "nome": "LUCAS ROCHA", "turma": "6º A", "situacao": "Ativo"},
    {"id": 8, "nome": "BIA COSTA", "turma": "6º A", "situacao": "Ativo"},
    {"id": 9, "nome": "BIA COSTA", "turma": "6º B", "situacao": "Ativo"},
    {"id": 10, "nome": "SÓ NO CEDOM", "turma": "6º B", "situacao": "Ativo"},
]


def aluno(nome, status="Ativo", avg=7.0, faltas=2, freq=95.0):
    return {"name": nome, "status": status, "avg": avg, "faltas": faltas, "freq": freq, "freqAnual": freq,
            "faltasAno": faltas * 3, "subjects": {"Matemática": avg, "Arte": 8.0}, "faltasDisc": {"Matemática": faltas}}


def turma(nome, alunos):
    return {"name": nome, "totalStudents": len(alunos), "averageYield": 7.0, "attendanceRate": 95.0,
            "freqAnual": 95.0, "studentsAbove6": len(alunos), "studentsBelow6": 0,
            "niveis": {"avancado": 0, "adequado": len(alunos), "basico": 0, "critico": 0}, "totalFaltas": 4,
            "subjects": {"Matemática": 7.0, "Arte": 8.0},
            "topAbsences": [{"name": alunos[0]["name"], "absences": 2, "freq": 95.0}], "allStudents": alunos}


def dados_dashboard():
    a6 = [aluno("Ana Souza"), aluno("João Pereira", "Transferido"), aluno("Pedro Alves", "Remanejado (6B)"),
          aluno("Lucas Rocha", "Deixou de Frequentar"), aluno("Fulano Sem Cadastro")]
    b6 = [aluno("Maria de Lima"), aluno("Pedro Alves"), aluno("Carla Dias", "Reprovado"), aluno("Bia Costa")]
    bim = {b: [turma("6A", copy.deepcopy(a6)), turma("6B", copy.deepcopy(b6))] for b in ("B1", "B2", "B3", "B4")}
    anual = [turma("6A", copy.deepcopy(a6)), turma("6B", copy.deepcopy(b6))]
    anual[0]["reprovados"] = 0
    anual[1]["reprovados"] = 1
    return {"bimestresData": bim, "anualData": anual}


def html_dashboard(dados):
    return ("<html><script>/* chart.js */ const y={a:1};</script><script>\n"
            f"const subjectKeys = [\"Matemática\"];\nconst bimestresData = {json.dumps(dados['bimestresData'], ensure_ascii=False)};\n"
            f"const anualData = {json.dumps(dados['anualData'], ensure_ascii=False)};\nfunction init(){{}}\n</script></html>")


class BaseAv(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.con = srv.conectar(os.path.join(self.tmp.name, "cedom.db"))
        srv.criar_tabelas(self.con)
        for ordem, a in enumerate(CADASTRO):
            self.con.execute("INSERT INTO registros (tabela, id, ordem, dados, versao) VALUES ('alunos', ?, ?, ?, 1)",
                             (str(a["id"]), ordem, json.dumps(a, ensure_ascii=False)))
        self.dados = dados_dashboard()

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def importar(self, dados=None, **kw):
        return av.importar_dados(self.con, dados or self.dados, 2026, fonte="teste.html", usuario="sistema", **kw)

    def vinculo(self, nome, turma_cod):
        return self.con.execute("SELECT aluno_id, vinculo FROM alunos_sige WHERE nome_norm = ? AND turma = ?",
                                (av.normalizar_nome(nome), turma_cod)).fetchone()

    def divergencias(self, tipo):
        return [json.loads(d) | {"nome": n} for n, d in self.con.execute(
            "SELECT nome_sige, detalhes FROM avaliacoes_divergencias WHERE tipo = ?", (tipo,))]


class TestNormalizacao(unittest.TestCase):
    def test_nome(self):
        self.assertEqual(av.normalizar_nome("  Joã-o  d'Ávila  Júnior. "), "JOA O D AVILA JUNIOR")

    def test_turma(self):
        for t in ("6º A", "6° A", "6 A", "6A", "6a", " 6ºA "):
            self.assertEqual(av.normalizar_turma(t), "6A", t)

    def test_destino_remanejado(self):
        self.assertEqual(av.turma_destino("Remanejado (6F)"), "6F")
        self.assertIsNone(av.turma_destino("Ativo"))


class TestLerHtml(unittest.TestCase):
    def test_extrai_as_duas_variaveis(self):
        dados = dados_dashboard()
        lido = av.ler_dashboard_html(html_dashboard(dados))
        self.assertEqual(lido, dados)

    def test_html_sem_dados(self):
        with self.assertRaises(ValueError):
            av.ler_dashboard_html("<html></html>")


class TestCruzamento(BaseAv):
    def test_camadas_de_vinculo(self):
        self.importar()
        self.assertEqual(self.vinculo("Ana Souza", "6A"), ("1", "exato"))
        self.assertEqual(self.vinculo("Maria de Lima", "6B"), ("3", "nome_original"))
        # nome repetido na escola, mas o par na mesma turma decide
        self.assertEqual(self.vinculo("Pedro Alves", "6A"), ("4", "exato"))
        self.assertEqual(self.vinculo("Pedro Alves", "6B"), ("5", "exato"))
        self.assertEqual(self.vinculo("Bia Costa", "6B"), ("9", "exato"))
        self.assertEqual(self.vinculo("Fulano Sem Cadastro", "6A"), (None, "sem_par"))

    def test_outra_turma_e_ambiguo(self):
        dados = dados_dashboard()
        for t in dados["anualData"]:
            if t["name"] == "6B":
                t["allStudents"] += [aluno("Lucas Rocha")]
        dados["anualData"][0]["allStudents"] = [a for a in dados["anualData"][0]["allStudents"] if a["name"] != "Lucas Rocha"]
        for b in dados["bimestresData"].values():
            b[0]["allStudents"] = [a for a in b[0]["allStudents"] if a["name"] != "Lucas Rocha"]
        self.importar(dados)
        self.assertEqual(self.vinculo("Lucas Rocha", "6B"), ("7", "remanejado"))
        self.assertEqual([d["nome"] for d in self.divergencias("TURMA_DIVERGENTE")], ["Lucas Rocha"])

    def test_ambiguo_quando_ha_dois_candidatos_fora_da_turma(self):
        dados = dados_dashboard()
        dados["anualData"].append(turma("7C", [aluno("Bia Costa")]))
        self.importar(dados)
        self.assertEqual(self.vinculo("Bia Costa", "7C"), (None, "ambiguo"))
        amb = self.divergencias("AMBIGUO")
        self.assertEqual(sorted(amb[0]["candidatos"]), ["8", "9"])

    def test_divergencias(self):
        resumo = self.importar()
        self.assertEqual([d["nome"] for d in self.divergencias("SEM_PAR")], ["Fulano Sem Cadastro"])
        self.assertEqual([d["nome"] for d in self.divergencias("NOME_VIA_ORIGINAL")], ["Maria de Lima"])
        # Lucas: CEDOM Ativo x SIGE Deixou de Frequentar; Carla: Reprovado conta como cursando (sem divergência)
        sit = self.divergencias("SITUACAO_DIVERGENTE")
        self.assertEqual([(d["nome"], d["sige"], d["cedom"]) for d in sit], [("Lucas Rocha", "Deixou de Frequentar", "Ativo")])
        # ativos no CEDOM que não aparecem no SIGE (a Bia do 6º A só existe no cadastro)
        so = sorted(d["aluno_id"] for d in self.divergencias("SO_NO_CEDOM"))
        self.assertEqual(so, ["10", "8"])
        self.assertEqual(resumo["vinculos"]["sem_par"], 1)
        self.assertEqual(resumo["divergencias"]["SEM_PAR"], 1)

    def test_remanejado_fica_na_turma_nova_sem_divergencia(self):
        # cadastro: um registro só, na turma de destino, com a turma de origem em remanejado_de
        rita = {"id": 11, "nome": "RITA MOVIDA", "turma": "6º B", "situacao": "Ativo", "remanejado_de": "6º A"}
        self.con.execute("INSERT INTO registros (tabela, id, ordem, dados, versao) VALUES ('alunos', '11', 99, ?, 1)",
                         (json.dumps(rita),))
        dados = dados_dashboard()
        for t in dados["anualData"]:
            t["allStudents"].append(aluno("Rita Movida", "Remanejado (6B)" if t["name"] == "6A" else "Ativo"))
        self.importar(dados)
        self.assertEqual(self.vinculo("Rita Movida", "6A"), ("11", "remanejado"))
        self.assertEqual(self.vinculo("Rita Movida", "6B"), ("11", "exato"))
        self.assertNotIn("Rita Movida", [d["nome"] for d in self.divergencias("SITUACAO_DIVERGENTE")])
        self.assertNotIn("Rita Movida", [d["nome"] for d in self.divergencias("TURMA_DIVERGENTE")])

    def test_sem_par_sugere_nome_parecido_da_turma(self):
        dados = dados_dashboard()
        dados["anualData"][0]["allStudents"].append(aluno("Ana Sousa"))
        self.importar(dados)
        sem_par = {d["nome"]: d for d in self.divergencias("SEM_PAR")}
        self.assertEqual(sem_par["Ana Sousa"]["sugestoes"][0]["aluno_id"], "1")
        self.assertEqual(sem_par["Fulano Sem Cadastro"]["sugestoes"], [])

    def test_vinculo_manual_sobrevive_a_reimportacao(self):
        self.importar()
        sige_id = self.con.execute("SELECT id FROM alunos_sige WHERE nome_norm = 'FULANO SEM CADASTRO'").fetchone()[0]
        av.vincular_manual(self.con, sige_id, "6", "secretaria1", None)
        self.assertEqual(self.vinculo("Fulano Sem Cadastro", "6A"), ("6", "manual"))
        self.importar(forcar=True)
        self.assertEqual(self.vinculo("Fulano Sem Cadastro", "6A"), ("6", "manual"))
        self.assertEqual(self.divergencias("SEM_PAR"), [])

    def test_vinculo_manual_valida_aluno(self):
        self.importar()
        sige_id = self.con.execute("SELECT id FROM alunos_sige LIMIT 1").fetchone()[0]
        with self.assertRaises(srv.ErroCliente):
            av.vincular_manual(self.con, sige_id, "999", "x", None)
        with self.assertRaises(srv.ErroCliente):
            av.vincular_manual(self.con, 99999, "1", "x", None)


class TestImportacao(BaseAv):
    def test_reconstroi_o_formato_do_dashboard(self):
        self.importar()
        saida = av.montar_dados(self.con, 2026, nominal=True)
        self.assertEqual(sorted(saida["bimestresData"]), ["B1", "B2", "B3", "B4"])
        original = self.dados["anualData"][1]
        montado = saida["anualData"][1]
        for k, v in original.items():
            if k != "allStudents":
                self.assertEqual(montado[k], v, k)
        for a_orig, a_mont in zip(original["allStudents"], montado["allStudents"]):
            for k, v in a_orig.items():
                self.assertEqual(a_mont[k], v, k)
            self.assertIn(a_mont["vinculo"], av.VINCULOS)
        self.assertEqual(montado["allStudents"][0]["alunoId"], "3")
        self.assertEqual(saida["meta"]["nominal"], True)

    def test_leitura_nao_recebe_nomes(self):
        self.importar()
        saida = av.montar_dados(self.con, 2026, nominal=False)
        texto = json.dumps(saida, ensure_ascii=False)
        for a in CADASTRO:
            self.assertNotIn(a["nome"].split()[0].title(), texto)
        self.assertEqual(saida["anualData"][0]["allStudents"], [])
        self.assertEqual(saida["anualData"][0]["topAbsences"], [])
        self.assertEqual(saida["anualData"][0]["averageYield"], 7.0)
        self.assertFalse(saida["meta"]["nominal"])

    def test_freq_nula_continua_nula(self):
        self.dados["anualData"][0]["allStudents"][0]["freq"] = None
        self.importar()
        a = av.montar_dados(self.con, 2026, nominal=True)["anualData"][0]["allStudents"][0]
        self.assertIsNone(a["freq"])

    def test_mesmo_arquivo_nao_reimporta(self):
        self.importar()
        r = self.importar()
        self.assertTrue(r["sem_mudancas"])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM avaliacoes_importacoes").fetchone()[0], 1)

    def test_carga_parcial_preserva_outros_periodos(self):
        self.importar()
        so_b4 = {"bimestresData": {"B4": copy.deepcopy(self.dados["bimestresData"]["B4"])}, "anualData": []}
        so_b4["bimestresData"]["B4"][0]["allStudents"][0]["avg"] = 9.5
        self.importar(so_b4)
        saida = av.montar_dados(self.con, 2026, nominal=True)
        self.assertEqual(saida["bimestresData"]["B4"][0]["allStudents"][0]["avg"], 9.5)
        self.assertEqual(saida["bimestresData"]["B1"][0]["allStudents"][0]["avg"], 7.0)
        self.assertEqual(len(saida["anualData"]), 2)

    def test_erro_no_meio_desfaz_tudo(self):
        ruim = copy.deepcopy(self.dados)
        ruim["anualData"][1]["allStudents"][2]["subjects"] = "quebrado"
        with self.assertRaises(Exception):
            self.importar(ruim)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM avaliacoes_alunos").fetchone()[0], 0)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM alunos_sige").fetchone()[0], 0)

    def test_auditoria_sem_nomes(self):
        self.importar()
        linha = self.con.execute("SELECT alvo, depois FROM auditoria WHERE acao = 'importar_dashboard'").fetchone()
        self.assertIsNotNone(linha)
        self.assertNotIn("Ana", linha[1])
        self.assertNotIn("Fulano", linha[1])


class TestPautaEAnotacoes(BaseAv):
    REG = {"data": "2026-12-10", "periodo": "4º Bimestre", "situacoes": ["Notas baixas"],
           "encaminhamento": "Busca ativa", "responsavel": "Coord", "prazo": "", "obs": "ligar"}

    def test_pauta_no_formato_do_dashboard(self):
        self.importar()
        r = av.adicionar_pauta(self.con, "6A", "Ana Souza", self.REG, "sec", None)
        self.assertIsInstance(r["id"], int)
        pauta = av.ler_pauta(self.con, 2026)
        self.assertEqual(pauta["6A"]["Ana Souza"][0]["obs"], "ligar")
        av.excluir_pauta(self.con, r["id"], "sec", None)
        self.assertEqual(av.ler_pauta(self.con, 2026), {})

    def test_pauta_valida_texto(self):
        for ruim in ({**self.REG, "obs": "<b>"}, {**self.REG, "situacoes": "x"}, {**self.REG, "obs": "a" * 1001}):
            with self.assertRaises(srv.ErroCliente):
                av.adicionar_pauta(self.con, "6A", "Ana Souza", ruim, "sec", None)
        with self.assertRaises(srv.ErroCliente):
            av.adicionar_pauta(self.con, "6A<", "Ana", self.REG, "sec", None)

    def test_migrar_e_idempotente(self):
        antiga = {"6A": {"Ana Souza": [{**self.REG, "id": 1700000000000}]}}
        self.assertEqual(av.migrar_pauta(self.con, antiga, "sec", None), {"inseridos": 1, "ignorados": 0})
        self.assertEqual(av.migrar_pauta(self.con, antiga, "sec", None), {"inseridos": 0, "ignorados": 1})

    def test_anotacoes_com_versao(self):
        v = av.salvar_anotacao(self.con, {"chave": "B3:6A", "texto": "plano", "responsavel": "X", "data": "2026-12-01", "versao": None}, "sec", None)
        self.assertEqual(v, 1)
        self.assertEqual(av.salvar_anotacao(self.con, {"chave": "B3:6A", "texto": "plano 2", "versao": 1}, "sec", None), 2)
        with self.assertRaises(srv.ErroCliente) as e:
            av.salvar_anotacao(self.con, {"chave": "B3:6A", "texto": "velho", "versao": 1}, "sec", None)
        self.assertEqual(e.exception.status, 409)
        self.assertEqual(av.ler_anotacoes(self.con, 2026)["B3:6A"]["texto"], "plano 2")
        with self.assertRaises(srv.ErroCliente):
            av.salvar_anotacao(self.con, {"chave": "x y", "texto": "a", "versao": None}, "sec", None)


if __name__ == "__main__":
    unittest.main()
