#!/usr/bin/env python3
"""
Implantação contínua do CEDOM no Homedroid.

O celular não aceita conexões de fora, então é ele quem busca: a cada poucos
minutos pergunta ao GitHub qual é o último commit da main que passou no CI,
baixa esse commit e copia CEDOM_Web para ~/cedom e CEDOM_API para ~/cedom-api.

- Só sobrescreve arquivos que vêm do repositório; nada é apagado (os dados de
  alunos e servidores existem só no celular e nunca estão no repositório).
- Se algum .py da API mudou, reinicia a API (o iniciar.sh a sobe de novo) e, se
  ela não voltar, restaura os arquivos anteriores.

Uso (dentro do Alpine):
  python3 implantar.py --base /mnt/homedroid            (fica rodando)
  python3 implantar.py --base /mnt/homedroid --uma-vez  (checa uma vez e sai)
"""
import argparse
import http.client
import io
import json
import os
import signal
import tarfile
import time
import urllib.request

REPO = "dkrbt/tables_e_outras_coisas"
URL_RUNS = ("https://api.github.com/repos/%s/actions/workflows/ci.yml/runs"
            "?branch=main&event=push&status=success&per_page=1" % REPO)
URL_TAR = "https://codeload.github.com/%s/tar.gz/%s"
INTERVALO = 300
PORTA_API = 8092

# pasta do repositório -> pasta no celular (relativa à base)
DESTINOS = {"CEDOM_Web": "cedom", "CEDOM_API": "cedom-api"}


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


def baixar(url, tentativas=3):
    req = urllib.request.Request(url, headers={"User-Agent": "cedom-implantar"})
    for i in range(tentativas):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except OSError:
            if i == tentativas - 1:
                raise
            time.sleep(10)


def ultimo_sha_aprovado():
    runs = json.loads(baixar(URL_RUNS))["workflow_runs"]
    return runs[0]["head_sha"] if runs else None


def ler_arquivos(tar_bytes):
    """{(pasta_destino, caminho_relativo): conteúdo} dos arquivos que vão para o celular."""
    arquivos = {}
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tar:
        for m in tar.getmembers():
            if not m.isfile():
                continue
            partes = m.name.split("/")[1:]  # tira a pasta "repo-sha/"
            if len(partes) < 2 or partes[0] not in DESTINOS:
                continue
            rel = partes[1:]
            if any(p in ("", ".", "..") for p in rel) or rel[-1].startswith("test_"):
                continue
            arquivos[(DESTINOS[partes[0]], "/".join(rel))] = tar.extractfile(m).read()
    return arquivos


def aplicar(arquivos, base):
    """Grava só o que mudou. Devolve {caminho: conteúdo_anterior ou None} do que foi trocado."""
    anteriores = {}
    for (pasta, rel), conteudo in sorted(arquivos.items()):
        destino = os.path.join(base, pasta, rel)
        try:
            with open(destino, "rb") as f:
                atual = f.read()
        except FileNotFoundError:
            atual = None
        if atual == conteudo:
            continue
        gravar(destino, conteudo)
        anteriores[destino] = atual
    return anteriores


def gravar(destino, conteudo):
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    tmp = destino + ".implantando"
    with open(tmp, "wb") as f:
        f.write(conteudo)
    if destino.endswith(".sh"):
        os.chmod(tmp, 0o755)
    os.replace(tmp, destino)


def desfazer(anteriores):
    for destino, conteudo in anteriores.items():
        if conteudo is None:
            os.remove(destino)
        else:
            gravar(destino, conteudo)


def api_mudou(anteriores, base):
    pasta_api = os.path.join(base, DESTINOS["CEDOM_API"]) + os.sep
    return any(c.startswith(pasta_api) and c.endswith(".py") and not c.endswith("implantar.py")
               for c in anteriores)


def parar_api():
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open("/proc/%s/cmdline" % pid, "rb") as f:
                cmd = f.read().replace(b"\0", b" ")
        except OSError:
            continue
        if b"cedom-api/servidor.py" in cmd:
            os.kill(int(pid), signal.SIGTERM)


def api_no_ar(espera=60):
    # sem o segredo a API responde 403; qualquer resposta HTTP prova que ela subiu
    fim = time.time() + espera
    while time.time() < fim:
        try:
            con = http.client.HTTPConnection("127.0.0.1", PORTA_API, timeout=5)
            con.request("GET", "/api/auth/verificar")
            con.getresponse().read()
            return True
        except OSError:
            time.sleep(3)
    return False


def implantar(base, sha):
    anteriores = aplicar(ler_arquivos(baixar(URL_TAR % (REPO, sha))), base)
    log("%s: %d arquivo(s) atualizado(s)" % (sha[:7], len(anteriores)))
    if api_mudou(anteriores, base):
        parar_api()
        time.sleep(6)  # o iniciar.sh espera 5 s antes de subir de novo
        if not api_no_ar():
            log("API não voltou; restaurando a versão anterior")
            desfazer(anteriores)
            parar_api()
            return False
        log("API reiniciada")
    return True


def checar(base):
    arq_estado = os.path.join(base, "cedom-dados", "implantado.txt")
    try:
        with open(arq_estado) as f:
            feito = f.read().strip()
    except FileNotFoundError:
        feito = ""
    sha = ultimo_sha_aprovado()
    if not sha or sha in feito.split():
        return
    ok = implantar(base, sha)
    # um commit que falhou fica marcado e não é tentado de novo; o próximo push tenta
    with open(arq_estado, "w") as f:
        f.write(sha if ok else "falhou " + sha)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base", required=True, help="home do Homedroid dentro do Alpine")
    ap.add_argument("--uma-vez", action="store_true")
    args = ap.parse_args(argv)
    while True:
        try:
            checar(args.base)
        except Exception as e:  # rede fora, GitHub fora do ar etc.: tenta na próxima volta
            log("erro: %r" % e)
        if args.uma_vez:
            return
        time.sleep(INTERVALO)


if __name__ == "__main__":
    main()
