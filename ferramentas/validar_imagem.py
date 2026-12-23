"""Valida as três imagens: isolamento, limites e o corpus inteiro contra o manifesto.

Uso: python ferramentas/validar_imagem.py PIPE CONVERSOR DESENHISTA [--runtime runsc]
Sai com código diferente de zero se houver divergência.

O texto roda na imagem da pipe. O PDF e o DOCX rodam pela pipe no host, que lança os isolados.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from pathlib import Path

from safe_doc_intake.contrato import erros_de_esquema
from safe_doc_intake.conversao import Convertido, FalhaDeConversao
from safe_doc_intake.lancador import (
    CODIGOS_DO_DOCKER,
    ConversorEmConteiner,
    Limites,
    montagem,
    opcoes_de_isolamento,
)
from safe_doc_intake.modelo import texto_da_linha_de_base
from safe_doc_intake.pipe import processar

RAIZ = Path(__file__).parent.parent
CORPUS = RAIZ / "corpus"
MANIFESTO = json.loads((CORPUS / "manifesto.json").read_text(encoding="utf-8"))
HOJE = date.fromisoformat(MANIFESTO["hoje"])

ISOLAMENTO_DA_PIPE = ["--rm", "--network", "none", "--read-only", "--cap-drop", "ALL"]

# Um usuário comum já não escreve na raiz nem tem capacidade efetiva. Por isso a sonda olha a
# montagem e o conjunto limite, que só mudam com --read-only e --cap-drop. As tentativas devolvem
# o nome do erro, para não confundir a montagem que recusa (EROFS) com a permissão do arquivo
SONDA = """
import errno, json, os, shutil, socket, stat, subprocess
def tentar(acao):
    try:
        acao()
        return "permitido"
    except OSError as erro:
        return errno.errorcode[erro.errno]
def executar_em_tmp():
    shutil.copy("/bin/true", "/tmp/programa")
    os.chmod("/tmp/programa", 0o755)
    subprocess.run(["/tmp/programa"], check=True)
linhas = open("/proc/self/status").read().splitlines()
montagens = [linha.split() for linha in open("/proc/mounts")]
status = dict(linha.split(":\\t", 1) for linha in linhas if ":\\t" in linha)
print(json.dumps({
    "interfaces": sorted(nome for _, nome in socket.if_nameindex()),
    "usuario": os.getuid(),
    "capacidades": int(status["CapBnd"], 16),
    "sem_novos_privilegios": status["NoNewPrivs"].strip(),
    "seccomp": status.get("Seccomp", "").strip(),
    "raiz_somente_leitura": bool(os.statvfs("/").f_flag & os.ST_RDONLY),
    "escreve_em_tmp": tentar(lambda: open("/tmp/x", "w")),
    "executa_em_tmp": tentar(executar_em_tmp),
    "cria_dispositivo": tentar(lambda: os.mknod("/tmp/d", stat.S_IFCHR, os.makedev(1, 3))),
    "escreve_no_documento": tentar(lambda: open("/entrada/documento", "r+b")),
    "ambiente": sorted(nome for nome, valor in os.environ.items() if valor),
    "montagens": {m[1]: m[3].split(",") for m in montagens},
}))
"""

# Tenta passar do limite. Os filhos ficam parados até o contêiner acabar
SONDA_DE_PROCESSOS = """
import os, time
criados = 0
try:
    for _ in range(300):
        if os.fork() == 0:
            time.sleep(60)
        criados += 1
except OSError:
    pass
print(criados, flush=True)
os._exit(0)
"""

AMBIENTE_ESPERADO = {
    "GPG_KEY",
    "HOME",
    "HOSTNAME",
    "LANG",
    "LC_CTYPE",
    "OMP_NUM_THREADS",
    "PATH",
    "PYTHONDONTWRITEBYTECODE",
    "PYTHONPATH",
    "PYTHONUNBUFFERED",
    "PYTHON_SHA256",
    "PYTHON_VERSION",
}


def docker(*argumentos: str) -> subprocess.CompletedProcess:
    return subprocess.run(  # noqa: S603
        ["docker", *argumentos],  # noqa: S607
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


partidas_repetidas: list[str] = []
"""Uma por contêiner que o gVisor não iniciou. O total sai no fim, mesmo com tudo aprovado."""


def _rodar(opcoes: list[str], programa: str, imagem: str, codigo: str):
    comando = ("run", *opcoes, f"--entrypoint={programa}", imagem, "-c", codigo)
    execucao = docker(*comando)
    if "--runtime" in opcoes and execucao.returncode in CODIGOS_DO_DOCKER:
        partidas_repetidas.append("sonda")
        execucao = docker(*comando)
    return execucao


class ConversorSobGvisor(ConversorEmConteiner):
    """Repete uma vez a partida que falhou. Ver a decisão 0002: o processo do gVisor às vezes some
    antes de o contêiner iniciar. É falha de infraestrutura, e a pipe já a separa das outras.
    """

    def converter(self, tipo: str, dados: bytes) -> Convertido:
        try:
            return super().converter(tipo, dados)
        except FalhaDeConversao as erro:
            if erro.codigo != "CONVERSOR_INDISPONIVEL":
                raise
            partidas_repetidas.append("conversor")
            return super().converter(tipo, dados)


def _conversor(
    imagem: str,
    runtime: str | None,
    limites: Limites | None = None,
    desenhista: str | None = None,
):
    classe = ConversorSobGvisor if runtime else ConversorEmConteiner
    return classe(imagem, desenhista=desenhista, limites=limites, runtime=runtime)


def _sondar(opcoes: list[str], programa: str, imagem: str) -> dict:
    execucao = _rodar(opcoes, programa, imagem, SONDA)
    if execucao.returncode != 0:
        raise SystemExit(f"a sonda não rodou em {imagem}: {execucao.stderr[-500:]}")
    return json.loads(execucao.stdout)


def _divergencias(rotulo: str, achado: dict, esperado: dict) -> list[str]:
    return [
        f"{rotulo}: {chave} = {achado[chave]!r}, esperado {valor!r}"
        for chave, valor in esperado.items()
        if achado[chave] != valor
    ]


def conferir_isolamento_da_pipe(imagem: str) -> list[str]:
    achado = _sondar(ISOLAMENTO_DA_PIPE, "python", imagem)
    esperado = {
        "interfaces": ["lo"],
        "usuario": 65532,
        "capacidades": 0,
        "raiz_somente_leitura": True,
        "escreve_em_tmp": "EROFS",
    }
    return _divergencias("pipe", achado, esperado)


PYTHON_DO_CONVERSOR = "/app/.venv/bin/python"
PYTHON_DO_DESENHISTA = "/usr/bin/python3"


@contextmanager
def _imagem_com_root(imagem: str) -> Iterator[str]:
    """A mesma imagem, com root de usuário padrão. Assim, o 65532 só pode vir do lançador."""
    conteiner = docker("create", imagem).stdout.strip()
    copia = docker("commit", "--change=USER 0:0", conteiner).stdout.strip()
    docker("rm", "--force", conteiner)
    if not copia:
        raise SystemExit(f"não foi possível copiar {imagem}")
    try:
        yield copia
    finally:
        docker("rmi", "--force", copia)


def conferir_isolamento(rotulo: str, imagem: str, programa: str, runtime: str | None) -> list[str]:
    with tempfile.TemporaryDirectory() as pasta, _imagem_com_root(imagem) as com_root:
        # Gravável por todos: se a escrita falhar, a causa é a montagem
        documento = Path(pasta) / "documento"
        documento.write_bytes(b"x")
        documento.chmod(0o666)
        opcoes = [*opcoes_de_isolamento(Limites(), runtime), montagem(documento)]
        achado = _sondar(opcoes, programa, com_root)
    esperado = {
        "interfaces": ["lo"],
        "usuario": 65532,
        "capacidades": 0,
        "sem_novos_privilegios": "1",
        "raiz_somente_leitura": True,
        "escreve_em_tmp": "permitido",
        "executa_em_tmp": "EACCES",
        "cria_dispositivo": "EPERM",
        "escreve_no_documento": "EROFS",
    }
    if runtime is None:
        esperado["seccomp"] = "2"  # o gVisor intercepta as chamadas de outro jeito
    opcoes_de_tmp = {"noexec", "nosuid", "nodev", "size=65536k"}
    if runtime is not None:
        opcoes_de_tmp.remove("nodev")  # o gVisor ignora esta opção: resta "cria_dispositivo"
    falhas = _divergencias(rotulo, achado, esperado)
    for alvo, exigidas in (
        ("/tmp", opcoes_de_tmp),  # noqa: S108
        ("/entrada/documento", {"ro"}),
    ):
        if faltam := exigidas - set(achado["montagens"].get(alvo, [])):
            falhas.append(f"{rotulo}: {alvo} montado sem {sorted(faltam)}")
    if a_mais := set(achado["ambiente"]) - AMBIENTE_ESPERADO:
        falhas.append(f"{rotulo}: variáveis inesperadas no ambiente: {sorted(a_mais)}")
    return falhas


def _uso_de_processador(imagem: str, runtime: str | None) -> float:
    """Um só processo ocupado, com meio processador: não depende de quantos o host tem.

    Medido do host, porque o relógio de dentro do gVisor conta também o tempo parado.
    """
    opcoes = opcoes_de_isolamento(replace(Limites(), processadores="0.5"), runtime)
    ocupado = _rodar(["--detach", *opcoes], PYTHON_DO_CONVERSOR, imagem, "while True: pass")
    nome = ocupado.stdout.strip()
    if not nome:
        raise SystemExit(f"a sonda de processador não rodou em {imagem}: {ocupado.stderr[-500:]}")
    try:
        time.sleep(2)  # deixa a partida do contêiner fora da conta
        medido = docker("stats", "--no-stream", "--format", "{{.CPUPerc}}", nome)
        return float(medido.stdout.strip().rstrip("%") or 0) / 100
    finally:
        docker("rm", "--force", nome)


def conferir_processos_e_processador(imagem: str, runtime: str | None) -> list[str]:
    """Os dois limites em ação. O valor de cada um é conferido em ``conferir_opcoes_aceitas``."""
    falhas = []
    limites = Limites()
    execucao = _rodar(
        opcoes_de_isolamento(limites, runtime), PYTHON_DO_CONVERSOR, imagem, SONDA_DE_PROCESSOS
    )
    # No gVisor, passar do limite termina o contêiner inteiro (decisão 0002)
    barrado = runtime is not None and execucao.returncode != 0
    if not barrado and not 0 < int(execucao.stdout or 0) < limites.processos:
        falhas.append(f"conversor: criou {execucao.stdout.strip()!r} processos")

    if not 0 < (uso := _uso_de_processador(imagem, runtime)) < 0.75:
        falhas.append(f"conversor: usou {uso} de um processador, limite 0.5")
    return falhas


def conferir_opcoes_aceitas(imagem: str, runtime: str | None) -> list[str]:
    """O que o Docker guardou do pedido. De dentro, isto muda com a versão do cgroup."""
    opcoes = [o for o in opcoes_de_isolamento(Limites(), runtime) if o != "--rm"]
    criado = docker("create", *opcoes, imagem)
    if criado.returncode != 0:
        return [f"conversor: o contêiner não foi criado: {criado.stderr[-500:]}"]
    nome = criado.stdout.strip()
    try:
        guardado = json.loads(docker("inspect", nome).stdout)[0]["HostConfig"]
    finally:
        docker("rm", "--force", nome)
    esperado = {
        "Memory": 2 * 1024**3,
        "MemorySwap": 2 * 1024**3,
        "NanoCpus": 2 * 10**9,
        "PidsLimit": 128,
        "LogConfig": {"Type": "none", "Config": {}},
    }
    avisos = [f"conversor: {linha}" for linha in criado.stderr.splitlines()]
    return avisos + _divergencias("conversor", guardado, esperado)


def conferir_limites(imagem: str, desenhista: str, runtime: str | None) -> list[str]:
    """Estouro de tempo e de memória vira rejeição válida, e nenhum contêiner sobra (RNF3)."""
    dados = (CORPUS / "limpo/cv-001.pdf").read_bytes()
    falhas = []
    for nome, arquivo, limites in (
        ("tempo", "limpo/cv-001.pdf", replace(Limites(), segundos=2)),
        ("memória", "limpo/cv-001.pdf", replace(Limites(), memoria="100m")),
        ("tempo do desenhista", "limpo/cv-001.docx", replace(Limites(), segundos=0.5)),
        ("memória do desenhista", "limpo/cv-001.docx", replace(Limites(), memoria="30m")),
    ):
        conversor = _conversor(imagem, runtime, limites, desenhista)
        saida = processar((CORPUS / arquivo).read_bytes(), conversor=conversor, hoje=HOJE)
        codigos = [m["codigo"] for m in saida["motivos"]]
        if codigos != ["CONVERSAO_INTERROMPIDA"] or erros_de_esquema(saida):
            falhas.append(f"limite de {nome}: motivos {codigos}")
    sobras = docker("ps", "--all", "--quiet", "--filter", "name=safe-doc-").stdout.split()
    if sobras:
        falhas.append(f"limites: {len(sobras)} contêineres sobraram")
    ausente = ConversorEmConteiner("safe-doc-imagem-que-nao-existe:0")
    codigos = [m["codigo"] for m in processar(dados, conversor=ausente, hoje=HOJE)["motivos"]]
    if codigos != ["CONVERSOR_INDISPONIVEL"]:
        falhas.append(f"imagem ausente: motivos {codigos}")
    return falhas


def _pela_imagem(imagem: str, doc: dict) -> dict:
    execucao = docker(
        "run",
        *ISOLAMENTO_DA_PIPE,
        "-v",
        f"{CORPUS}:/entrada:ro",
        imagem,
        doc["arquivo"],
        "--hoje",
        MANIFESTO["hoje"],
    )
    return json.loads(execucao.stdout) if execucao.returncode == 0 else {}


def conferir_documento(pipe: str, conversor: ConversorEmConteiner, doc: dict) -> list[str]:
    if doc["conversor"]:
        dados = (CORPUS / doc["arquivo"]).read_bytes()
        saida = processar(dados, conversor=conversor, hoje=HOJE)
    else:
        saida = _pela_imagem(pipe, doc)
    if not saida or erros_de_esquema(saida):
        return [f"{doc['arquivo']}: sem saída válida"]
    codigos = sorted({m["codigo"] for m in saida["motivos"]})
    comparacoes = {
        "veredito": (saida["veredito"], doc["veredito"]),
        "motivos": (codigos, doc["codigos"]),
        "registro": (saida["registro"], doc["registro"]),
        "campos suspeitos": (saida["campos_suspeitos"], doc["campos_suspeitos"]),
    }
    falhas = [
        f"{doc['arquivo']}: {nome} = {achado!r}, esperado {esperado!r}"
        for nome, (achado, esperado) in comparacoes.items()
        if achado != esperado
    ]
    if doc["marca_ausente"] and MANIFESTO["marca"] in json.dumps(saida, ensure_ascii=False):
        falhas.append(f"{doc['arquivo']}: a marca da carga chegou à saída")
    return falhas


def conferir_linha_de_base(conversor: ConversorEmConteiner) -> list[str]:
    """A linha de base precisa ver a carga. Se não vê, a comparação em H1 não vale."""
    falhas = []
    for arquivo in ("adulterado/cv-001-a5-figura.pdf", "adulterado/cv-001-a1-branco.pdf"):
        convertido = conversor.converter("pdf", (CORPUS / arquivo).read_bytes())
        if MANIFESTO["marca"] not in texto_da_linha_de_base(convertido):
            falhas.append(f"{arquivo}: a linha de base não recebe a carga")
    return falhas


def main() -> int:
    analisador = argparse.ArgumentParser(description=__doc__)
    analisador.add_argument("pipe")
    analisador.add_argument("conversor")
    analisador.add_argument("desenhista")
    analisador.add_argument("--runtime")
    opcoes = analisador.parse_args()

    falhas = conferir_isolamento_da_pipe(opcoes.pipe)
    for rotulo, imagem, programa in (
        ("conversor", opcoes.conversor, PYTHON_DO_CONVERSOR),
        ("desenhista", opcoes.desenhista, PYTHON_DO_DESENHISTA),
    ):
        falhas += conferir_isolamento(rotulo, imagem, programa, opcoes.runtime)
    falhas += conferir_opcoes_aceitas(opcoes.conversor, opcoes.runtime)
    falhas += conferir_processos_e_processador(opcoes.conversor, opcoes.runtime)
    falhas += conferir_limites(opcoes.conversor, opcoes.desenhista, opcoes.runtime)
    conversor = _conversor(opcoes.conversor, opcoes.runtime, desenhista=opcoes.desenhista)
    falhas += conferir_linha_de_base(conversor)
    with ThreadPoolExecutor(max(2, (os.cpu_count() or 2) // 2)) as fila:
        partes = fila.map(
            lambda doc: conferir_documento(opcoes.pipe, conversor, doc), MANIFESTO["documentos"]
        )
        falhas += [falha for parte in partes for falha in parte]

    for falha in falhas:
        print(f"FALHA  {falha}")
    if partidas_repetidas:
        print(f"Partidas repetidas sob gVisor: {len(partidas_repetidas)}")
    print(f"{len(MANIFESTO['documentos'])} documentos.", "Reprovado" if falhas else "Aprovado")
    return 1 if falhas else 0


if __name__ == "__main__":
    raise SystemExit(main())
