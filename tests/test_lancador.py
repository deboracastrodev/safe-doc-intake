"""O lançador contra um Docker de mentira: comando montado, tempo, saída sem fim e limpeza."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest

from safe_doc_intake import lancador
from safe_doc_intake.contrato import erros_de_esquema
from safe_doc_intake.lancador import ConversorEmConteiner, Limites
from safe_doc_intake.pipe import processar

ERRO = json.dumps({"erro": "ARQUIVO_CIFRADO"})


@pytest.fixture
def docker(tmp_path, monkeypatch):
    """Instala um ``docker`` que registra cada chamada e roda o trecho dado para run e rm."""
    registro = tmp_path / "chamadas"
    registro.touch()
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    monkeypatch.setattr(lancador, "_SEGUNDOS_POR_TENTATIVA", 0.3)
    monkeypatch.setattr(lancador.time, "sleep", lambda _: None)

    def instalar(run: str, rm: str = "exit 0"):
        programa = tmp_path / "docker"
        programa.write_text(
            f'#!/bin/sh\necho "$@" >> {registro}\ncase $1 in\nrun) {run} ;;\nrm) {rm} ;;\nesac\n'
        )
        programa.chmod(0o755)
        return lambda: registro.read_text().splitlines()

    return instalar


def _motivo(**limites) -> tuple[str, str]:
    conversor = ConversorEmConteiner("imagem", limites=replace(Limites(), **limites))
    saida = processar(b"%PDF-1.7", conversor=conversor)
    assert erros_de_esquema(saida) == []
    (motivo,) = saida["motivos"]
    return motivo["codigo"], motivo["detalhe"]


def test_comando_leva_todas_as_protecoes(docker):
    chamadas = docker(f"echo '{ERRO}'")
    assert _motivo()[0] == "ARQUIVO_CIFRADO"
    (comando,) = chamadas()
    opcoes = comando.split()
    assert {
        "--rm",
        "--pull=never",
        "--network=none",
        "--read-only",
        "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=64m",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65532:65532",
        "--memory=2g",
        "--memory-swap=2g",
        "--cpus=2",
        "--pids-limit=128",
        "--log-driver=none",
        "--env=HTTPS_PROXY=",
        "--env=https_proxy=",
    } <= set(opcoes)
    (montagem,) = [o for o in opcoes if o.startswith("--mount=")]
    assert montagem.endswith(",dst=/entrada/documento,readonly")
    assert opcoes[-3:] == ["imagem", "pdf", "/entrada/documento"]


@pytest.mark.parametrize(
    ("codigo", "esperado"),
    [
        (125, "CONVERSOR_INDISPONIVEL"),
        (126, "CONVERSOR_INDISPONIVEL"),
        (127, "CONVERSOR_INDISPONIVEL"),
        (124, "CONVERSAO_INTERROMPIDA"),
        (137, "CONVERSAO_INTERROMPIDA"),
        (1, "CONVERSAO_INTERROMPIDA"),
    ],
)
def test_codigo_de_saida(docker, codigo, esperado):
    docker(f"exit {codigo}")
    assert _motivo()[0] == esperado


def test_tempo_maximo_remove_o_conteiner(docker):
    chamadas = docker("exec sleep 30")
    codigo, detalhe = _motivo(segundos=0.3)
    assert codigo == "CONVERSAO_INTERROMPIDA"
    assert "não confirmada" not in detalhe
    assert [c.split()[0] for c in chamadas()] == ["run", "rm"]


@pytest.mark.parametrize("rm", ["exec sleep 30", "exit 1"], ids=["travado", "recusado"])
def test_remocao_que_falha_e_dita_no_laudo(docker, rm):
    chamadas = docker("exec sleep 30", rm)
    codigo, detalhe = _motivo(segundos=0.3)
    assert codigo == "CONVERSAO_INTERROMPIDA"
    assert detalhe.endswith("remoção do contêiner não confirmada")
    assert [c.split()[0] for c in chamadas()] == ["run", "rm", "rm", "rm"]


def test_saida_sem_fim_e_cortada(docker):
    chamadas = docker("exec cat /dev/zero")
    assert _motivo() == ("CONVERSAO_INVALIDA", "saída acima do limite")
    assert [c.split()[0] for c in chamadas()] == ["run", "rm"]


@pytest.mark.parametrize(("a_mais", "codigo"), [(0, "ARQUIVO_CIFRADO"), (1, "CONVERSAO_INVALIDA")])
def test_teto_de_saida_no_limite_exato(docker, tmp_path, a_mais, codigo):
    saida = tmp_path / "saida"
    saida.write_text(ERRO.ljust(16 * 1024 * 1024 + a_mais))
    docker(f"exec cat {saida}")
    assert _motivo()[0] == codigo


def test_sem_docker(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert _motivo()[0] == "CONVERSOR_INDISPONIVEL"


def test_sem_pasta_temporaria(docker, monkeypatch):
    docker("exit 0")
    monkeypatch.setattr(lancador.tempfile, "tempdir", "/pasta/que/nao/existe")
    assert _motivo()[0] == "CONVERSOR_INDISPONIVEL"


def test_sinal_que_nao_interrompe_a_leitura_tambem_e_atendido(docker):
    """Entregue a outra linha de execução, o sinal fica pendente e a leitura não percebe."""
    chamadas = docker("exec sleep 8")

    def sinalizar():
        while not chamadas():
            time.sleep(0.01)
        signal.pthread_kill(threading.get_ident(), signal.SIGINT)

    threading.Thread(target=sinalizar).start()
    antes = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT})
    inicio = time.monotonic()
    try:
        with pytest.raises(KeyboardInterrupt):
            _motivo()
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, antes)
    assert time.monotonic() - inicio < 5
    assert [c.split()[0] for c in chamadas()] == ["run", "rm"]


@pytest.mark.parametrize("sinal", [signal.SIGINT, signal.SIGTERM])
def test_interrupcao_da_linha_de_comando_remove_o_conteiner(docker, tmp_path, sinal):
    chamadas = docker("exec sleep 30")
    documento: Path = tmp_path / "x.pdf"
    documento.write_bytes(b"%PDF-1.7")
    comando = [sys.executable, "-m", "safe_doc_intake", str(documento), "--conversor", "imagem"]
    processo = subprocess.Popen(  # noqa: S603
        comando, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    prazo = time.monotonic() + 10
    while not chamadas() and time.monotonic() < prazo:
        time.sleep(0.01)
    processo.send_signal(sinal)
    assert processo.wait(timeout=10) != 0
    assert [c.split()[0] for c in chamadas()] == ["run", "rm"]
