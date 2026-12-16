"""Testes do implantar.py. Rodar: python3 -m unittest test_implantar.py (dentro de CEDOM_API)."""
import io
import os
import tarfile
import tempfile
import unittest
from unittest import mock

import implantar as imp


def tar_de(arquivos, raiz="tables_e_outras_coisas-abc123"):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for nome, conteudo in arquivos.items():
            info = tarfile.TarInfo("%s/%s" % (raiz, nome))
            info.size = len(conteudo)
            tar.addfile(info, io.BytesIO(conteudo))
    return buf.getvalue()


class LerArquivos(unittest.TestCase):
    def test_mapeia_pastas_do_repositorio(self):
        arq = imp.ler_arquivos(tar_de({
            "CEDOM_Web/index.html": b"<html>",
            "CEDOM_Web/vendor/chart.js": b"js",
            "CEDOM_API/servidor.py": b"py",
        }))
        self.assertEqual(arq, {
            ("cedom", "index.html"): b"<html>",
            ("cedom", "vendor/chart.js"): b"js",
            ("cedom-api", "servidor.py"): b"py",
        })

    def test_ignora_o_resto_do_repositorio_e_os_testes(self):
        arq = imp.ler_arquivos(tar_de({
            ".gitignore": b"x",
            ".github/workflows/ci.yml": b"x",
            "CEDOM_API/test_servidor.py": b"x",
            "Outro/arquivo.txt": b"x",
        }))
        self.assertEqual(arq, {})

    def test_recusa_caminho_que_sai_da_pasta(self):
        arq = imp.ler_arquivos(tar_de({"CEDOM_Web/../../etc/passwd": b"x"}))
        self.assertEqual(arq, {})


class Aplicar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name
        os.makedirs(os.path.join(self.base, "cedom"))
        self.escrever("cedom/index.html", b"antigo")
        self.escrever("cedom/bd_cedom_2026.json", b"dados dos alunos")

    def tearDown(self):
        self.tmp.cleanup()

    def escrever(self, rel, conteudo):
        caminho = os.path.join(self.base, rel)
        os.makedirs(os.path.dirname(caminho), exist_ok=True)
        with open(caminho, "wb") as f:
            f.write(conteudo)

    def ler(self, rel):
        with open(os.path.join(self.base, rel), "rb") as f:
            return f.read()

    def test_sobrescreve_cria_e_nao_apaga_dados(self):
        anteriores = imp.aplicar({
            ("cedom", "index.html"): b"novo",
            ("cedom", "nova/pagina.html"): b"p",
        }, self.base)
        self.assertEqual(self.ler("cedom/index.html"), b"novo")
        self.assertEqual(self.ler("cedom/nova/pagina.html"), b"p")
        self.assertEqual(self.ler("cedom/bd_cedom_2026.json"), b"dados dos alunos")
        self.assertEqual(set(anteriores), {
            os.path.join(self.base, "cedom/index.html"),
            os.path.join(self.base, "cedom/nova/pagina.html"),
        })

    def test_arquivo_igual_nao_conta_como_mudanca(self):
        self.assertEqual(imp.aplicar({("cedom", "index.html"): b"antigo"}, self.base), {})

    def test_desfazer_volta_ao_estado_anterior(self):
        anteriores = imp.aplicar({
            ("cedom", "index.html"): b"novo",
            ("cedom", "nova.html"): b"n",
        }, self.base)
        imp.desfazer(anteriores)
        self.assertEqual(self.ler("cedom/index.html"), b"antigo")
        self.assertFalse(os.path.exists(os.path.join(self.base, "cedom/nova.html")))

    def test_script_fica_executavel(self):
        imp.aplicar({("cedom-api", "iniciar.sh"): b"#!/bin/sh"}, self.base)
        self.assertTrue(os.access(os.path.join(self.base, "cedom-api/iniciar.sh"), os.X_OK))

    def test_so_py_da_api_reinicia(self):
        api = os.path.join(self.base, "cedom-api")
        self.assertTrue(imp.api_mudou({os.path.join(api, "servidor.py"): None}, self.base))
        self.assertFalse(imp.api_mudou({os.path.join(api, "implantar.py"): None}, self.base))
        self.assertFalse(imp.api_mudou({os.path.join(api, "CONTRATO_DASHBOARD.md"): None}, self.base))
        self.assertFalse(imp.api_mudou({os.path.join(self.base, "cedom/x.py"): None}, self.base))


class Checar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name
        os.makedirs(os.path.join(self.base, "cedom-dados"))
        self.estado = os.path.join(self.base, "cedom-dados", "implantado.txt")

    def tearDown(self):
        self.tmp.cleanup()

    def rodar(self, sha, resultado=True):
        with mock.patch.object(imp, "ultimo_sha_aprovado", return_value=sha), \
                mock.patch.object(imp, "implantar", return_value=resultado) as impl:
            imp.checar(self.base)
        return impl

    def test_implanta_sha_novo_e_registra(self):
        self.assertTrue(self.rodar("aaa").called)
        with open(self.estado) as f:
            self.assertEqual(f.read(), "aaa")

    def test_nao_repete_sha_ja_implantado(self):
        self.rodar("aaa")
        self.assertFalse(self.rodar("aaa").called)

    def test_sha_que_falhou_nao_e_tentado_de_novo(self):
        self.rodar("bbb", resultado=False)
        with open(self.estado) as f:
            self.assertEqual(f.read(), "falhou bbb")
        self.assertFalse(self.rodar("bbb").called)
        self.assertTrue(self.rodar("ccc").called)


class Implantar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name
        self.tar = tar_de({"CEDOM_API/servidor.py": b"v2", "CEDOM_Web/index.html": b"i"})
        os.makedirs(os.path.join(self.base, "cedom-api"))
        with open(os.path.join(self.base, "cedom-api/servidor.py"), "wb") as f:
            f.write(b"v1")

    def tearDown(self):
        self.tmp.cleanup()

    def rodar(self, no_ar):
        with mock.patch.object(imp, "baixar", return_value=self.tar), \
                mock.patch.object(imp, "parar_api") as parar, \
                mock.patch.object(imp, "api_no_ar", return_value=no_ar), \
                mock.patch.object(imp.time, "sleep"):
            ok = imp.implantar(self.base, "abc123")
        with open(os.path.join(self.base, "cedom-api/servidor.py"), "rb") as f:
            return ok, f.read(), parar.call_count

    def test_reinicia_api_quando_servidor_muda(self):
        self.assertEqual(self.rodar(no_ar=True), (True, b"v2", 1))

    def test_restaura_se_api_nao_volta(self):
        self.assertEqual(self.rodar(no_ar=False), (False, b"v1", 2))


if __name__ == "__main__":
    unittest.main()
