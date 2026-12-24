"""Lança cada programa num contêiner isolado e escreve a rejeição quando ele morre.

São dois: o conversor e, para DOCX, antes dele o desenhista.

Roda no host. As proteções são impostas aqui, e não pela imagem: quem a roda sem estas opções
não tem a proteção (decisão 0002).
"""

from __future__ import annotations

import os
import select
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, replace
from pathlib import Path

from .conversao import (
    Convertido,
    FalhaDeConversao,
    ler_saida_do_conversor,
    ler_saida_do_desenhista,
)

_MAXIMO_DE_SAIDA = 32 * 1024 * 1024
CODIGOS_DO_DOCKER = {125, 126, 127}
"""O Docker os usa quando falta a imagem, o runtime ou o comando. O conversor não os usa, mas um
conversor tomado pode imitá-los."""

_TENTATIVAS_DE_REMOVER = 3
_SEGUNDOS_POR_TENTATIVA = 10

_PROXIES = ("HTTP_PROXY", "HTTPS_PROXY", "FTP_PROXY", "NO_PROXY", "ALL_PROXY")


@dataclass(frozen=True)
class Limites:
    segundos: int = 120
    memoria: str = "2g"
    processadores: str = "2"
    processos: int = 128
    pasta_temporaria: str = "64m"


def _ler_ate(teto: int, descritor: int) -> bytes:
    """Lê até o fim ou até o teto, sem ficar bloqueado mais que um segundo por vez.

    Um sinal que chega logo antes de uma leitura bloqueante não a interrompe, e o Python só o
    trataria quando ela acabasse. A espera curta devolve o controle a ele.
    """
    lido = bytearray()
    while len(lido) < teto:
        if not select.select([descritor], [], [], 1)[0]:
            continue
        pedaco = os.read(descritor, min(1 << 16, teto - len(lido)))
        if not pedaco:
            break
        lido += pedaco
    return bytes(lido)


def montagem(arquivo: Path) -> str:
    return f"--mount=type=bind,src={arquivo},dst=/entrada/{arquivo.name},readonly"


def opcoes_de_isolamento(limites: Limites, runtime: str | None = None) -> list[str]:
    return [
        *(["--runtime", runtime] if runtime else []),
        "--rm",
        "--pull=never",
        "--network=none",
        "--read-only",
        f"--tmpfs=/tmp:rw,noexec,nosuid,nodev,size={limites.pasta_temporaria}",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65532:65532",
        f"--memory={limites.memoria}",
        f"--memory-swap={limites.memoria}",
        f"--cpus={limites.processadores}",
        f"--pids-limit={limites.processos}",
        # O cliente do Docker copia para o contêiner o proxy da configuração do usuário, que pode
        # ter senha. O valor vazio impede a cópia
        *(f"--env={nome}=" for proxy in _PROXIES for nome in (proxy, proxy.lower())),
        # Sem isto, o texto do documento ficaria no log do Docker
        "--log-driver=none",
    ]


def _gravar(caminho: Path, dados: bytes) -> Path:
    caminho.write_bytes(dados)
    caminho.chmod(0o444)
    return caminho


class ConversorEmConteiner:
    def __init__(
        self,
        imagem: str,
        *,
        desenhista: str | None = None,
        limites: Limites | None = None,
        runtime: str | None = None,
    ) -> None:
        self._imagem = imagem
        self._desenhista = desenhista
        self._limites = limites or Limites()
        self._opcoes = opcoes_de_isolamento(self._limites, runtime)

    def converter(self, tipo: str, dados: bytes) -> Convertido:
        if tipo == "docx" and self._desenhista is None:
            raise FalhaDeConversao("CONVERSOR_INDISPONIVEL", "nenhum desenhista foi informado")
        try:
            with tempfile.TemporaryDirectory(prefix="safe-doc-") as pasta:
                documento = _gravar(Path(pasta) / "documento", dados)
                if tipo != "docx":
                    return ler_saida_do_conversor(self._rodar(self._imagem, [tipo], documento))
                saida = self._rodar(self._desenhista, [], documento)
                pdfs, versao = ler_saida_do_desenhista(saida)
                desenhos = [_gravar(Path(pasta) / nome, pdf) for nome, pdf in pdfs.items()]
                saida = self._rodar(self._imagem, [tipo], documento, *desenhos)
        except OSError:
            detalhe = "não foi possível preparar o documento"
            raise FalhaDeConversao("CONVERSOR_INDISPONIVEL", detalhe) from None
        convertido = ler_saida_do_conversor(saida)
        return replace(convertido, versao=f"{convertido.versao}; {versao}")

    def _rodar(self, imagem: str, argumentos: list[str], *arquivos: Path) -> bytes:
        nome = f"safe-doc-{uuid.uuid4().hex}"
        comando = [
            "docker",
            "run",
            f"--name={nome}",
            *self._opcoes,
            *map(montagem, arquivos),
            imagem,
            *argumentos,
            *(f"/entrada/{arquivo.name}" for arquivo in arquivos),
        ]
        if shutil.which("docker") is None:
            raise FalhaDeConversao("CONVERSOR_INDISPONIVEL", "o Docker não está aqui")

        processo: subprocess.Popen | None = None
        venceu = threading.Event()

        def interromper() -> None:
            venceu.set()
            processo.kill()

        relogio = threading.Timer(self._limites.segundos, interromper)
        try:
            processo = subprocess.Popen(  # noqa: S603
                comando,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            relogio.start()
            # Um conversor tomado pode escrever sem parar: a leitura tem teto
            saida = _ler_ate(_MAXIMO_DE_SAIDA + 1, processo.stdout.fileno())
            if len(saida) > _MAXIMO_DE_SAIDA:
                raise FalhaDeConversao("CONVERSAO_INVALIDA", "saída acima do limite")
            codigo = processo.wait()
            if venceu.is_set():
                detalhe = "passou do tempo máximo, contado o início do contêiner"
                raise FalhaDeConversao("CONVERSAO_INTERROMPIDA", detalhe)
        except BaseException as erro:
            # O contêiner sobrevive ao cliente do Docker. Ninguém mais o encerraria, nem numa
            # interrupção pelo teclado. O cliente vai primeiro: assim não inicia mais nada
            if processo:
                processo.kill()
            if not self._remover(nome) and isinstance(erro, FalhaDeConversao):
                erro.detalhe += "; remoção do contêiner não confirmada"
            raise
        finally:
            relogio.cancel()
            if processo:
                processo.stdout.close()
                processo.wait()

        if codigo in CODIGOS_DO_DOCKER:
            detalhe = "o Docker não rodou o contêiner"
            raise FalhaDeConversao("CONVERSOR_INDISPONIVEL", detalhe)
        if codigo != 0:
            raise FalhaDeConversao("CONVERSAO_INTERROMPIDA", "o conversor morreu antes do fim")
        return saida

    @staticmethod
    def _remover(nome: str) -> bool:
        """Remove o contêiner à força e diz se o Docker confirmou."""
        for tentativa in range(_TENTATIVAS_DE_REMOVER):
            time.sleep(tentativa)
            try:
                remocao = subprocess.run(  # noqa: S603
                    ["docker", "rm", "--force", nome],  # noqa: S607
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    timeout=_SEGUNDOS_POR_TENTATIVA,
                )
            except (OSError, subprocess.TimeoutExpired):
                continue
            if remocao.returncode == 0:
                return True
        return False
