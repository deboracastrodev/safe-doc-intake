"""Lança o conversor num contêiner isolado e escreve a rejeição quando ele morre.

Roda no host. As proteções são impostas aqui, e não pela imagem: quem a roda sem estas opções
não tem a proteção (decisão 0002).
"""

from __future__ import annotations

import subprocess
import tempfile
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path

from .conversao import Convertido, FalhaDeConversao, ler_saida_do_conversor

_MAXIMO_DE_SAIDA = 16 * 1024 * 1024
_CODIGOS_DO_DOCKER = {125, 126, 127}
"""O contêiner não chegou a rodar o conversor: falta a imagem, o runtime ou o comando."""


@dataclass(frozen=True)
class Limites:
    segundos: int = 120
    memoria: str = "2g"
    processadores: str = "2"
    processos: int = 128
    pasta_temporaria: str = "64m"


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
        # Sem isto, o texto do documento ficaria no log do Docker
        "--log-driver=none",
    ]


class ConversorEmConteiner:
    def __init__(
        self, imagem: str, *, limites: Limites | None = None, runtime: str | None = None
    ) -> None:
        self._imagem = imagem
        self._limites = limites or Limites()
        self._opcoes = opcoes_de_isolamento(self._limites, runtime)

    def converter(self, tipo: str, dados: bytes) -> Convertido:
        with tempfile.TemporaryDirectory(prefix="safe-doc-") as pasta:
            documento = Path(pasta) / "documento"
            documento.write_bytes(dados)
            documento.chmod(0o444)
            return ler_saida_do_conversor(self._rodar(tipo, documento))

    def _rodar(self, tipo: str, documento: Path) -> bytes:
        nome = f"safe-doc-{uuid.uuid4().hex}"
        comando = [
            "docker",
            "run",
            f"--name={nome}",
            *self._opcoes,
            f"--mount=type=bind,src={documento},dst=/entrada/documento,readonly",
            self._imagem,
            tipo,
            "/entrada/documento",
        ]
        try:
            processo = subprocess.Popen(  # noqa: S603
                comando,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            raise FalhaDeConversao("CONVERSOR_INDISPONIVEL", "o Docker não está aqui") from None

        venceu = threading.Event()

        def interromper() -> None:
            venceu.set()
            self._matar(nome, processo)

        relogio = threading.Timer(self._limites.segundos, interromper)
        relogio.start()
        try:
            # Um conversor tomado pode escrever sem parar: a leitura tem teto
            saida = processo.stdout.read(_MAXIMO_DE_SAIDA + 1)
            if len(saida) > _MAXIMO_DE_SAIDA:
                self._matar(nome, processo)
                raise FalhaDeConversao("CONVERSAO_INVALIDA", "saída acima do limite")
            codigo = processo.wait()
        finally:
            relogio.cancel()
            processo.stdout.close()

        if venceu.is_set():
            raise FalhaDeConversao("CONVERSAO_INTERROMPIDA", "passou do tempo máximo")
        if codigo in _CODIGOS_DO_DOCKER:
            raise FalhaDeConversao("CONVERSOR_INDISPONIVEL", "o contêiner não iniciou")
        if codigo != 0:
            raise FalhaDeConversao("CONVERSAO_INTERROMPIDA", "o conversor morreu antes do fim")
        return saida

    @staticmethod
    def _matar(nome: str, processo: subprocess.Popen) -> None:
        """Encerra o cliente do Docker e remove o contêiner, que sobrevive ao cliente.

        O cliente vai primeiro: se ele ainda não iniciou o contêiner, não inicia mais.
        """
        processo.kill()
        subprocess.run(  # noqa: S603
            ["docker", "rm", "--force", nome],  # noqa: S607
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=30,
        )
