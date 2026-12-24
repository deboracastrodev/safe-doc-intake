"""Contrato de saída: motivos, vereditos e validação contra o esquema."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from functools import cache
from importlib import resources

from jsonschema import Draft202012Validator

VERSAO_DO_ESQUEMA = "0.7"

INFO = "info"
RESSALVA = "ressalva"
REJEICAO = "rejeicao"


@dataclass(frozen=True)
class Motivo:
    """Uma ocorrência do laudo. O detalhe é escrito pela pipe, nunca copiado do documento."""

    codigo: str
    estagio: int
    gravidade: str
    detalhe: str

    def como_dict(self) -> dict:
        return asdict(self)


def veredito_de(motivos: list[Motivo]) -> str:
    gravidades = {m.gravidade for m in motivos}
    if REJEICAO in gravidades:
        return "rejeitado"
    if RESSALVA in gravidades:
        return "aceito_com_ressalvas"
    return "aceito"


def sinais_vazios() -> dict[str, int]:
    return {
        "caracteres_invisiveis": 0,
        "palavras_misturadas": 0,
        "texto_oculto": 0,
        "texto_so_em_imagem": 0,
        "trechos_pouco_legiveis": 0,
        "paginas_sem_comparacao": 0,
        "revisoes_pendentes": 0,
        "textos_retirados": 0,
        "itens_ativos_descartados": 0,
        "itens_nao_lidos": 0,
        "palavras_corrigidas": 0,
        "valores_nao_ancorados": 0,
        "campos_suspeitos": 0,
    }


@cache
def _texto_do_esquema() -> str:
    return (
        resources.files("safe_doc_intake")
        .joinpath("esquema/saida.schema.json")
        .read_text(encoding="utf-8")
    )


def esquema_de_saida() -> dict:
    """Uma cópia nova a cada chamada: quem recebe pode alterar."""
    return json.loads(_texto_do_esquema())


@cache
def _validador() -> Draft202012Validator:
    return Draft202012Validator(esquema_de_saida())


def erros_de_esquema(saida: dict) -> list[str]:
    """Caminhos dos campos que violam o esquema. Lista vazia quer dizer saída válida."""
    return sorted(
        "/".join(str(p) for p in erro.absolute_path) or "(raiz)"
        for erro in _validador().iter_errors(saida)
    )
