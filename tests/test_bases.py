"""Os currículos sorteados precisam ser coerentes: o gabarito não pode ter defeito escondido."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "ferramentas"))

from jsonschema import Draft202012Validator

import vocabulario
import vocabulario_da_medicao
from bases import PRIMEIRO_DA_MEDICAO, curriculo
from gerar_corpus import HOJE, renderizar
from safe_doc_intake.contrato import esquema_de_saida
from safe_doc_intake.pipe import processar


def test_pipe_le_cada_curriculo_sorteado_sem_erro_nem_alarme():
    for numero in range(PRIMEIRO_DA_MEDICAO):
        registro = curriculo(numero)
        saida = processar(renderizar(registro).encode(), hoje=date.fromisoformat(HOJE))
        assert (saida["veredito"], saida["motivos"]) == ("aceito", []), numero
        assert saida["registro"] == registro, numero


def test_curriculo_cabe_na_fonte_do_pdf_e_se_repete():
    for numero in range(2 * PRIMEIRO_DA_MEDICAO):
        renderizar(curriculo(numero)).encode("cp1252")
        assert curriculo(numero) == curriculo(numero)


def _palavras_de(fonte) -> dict[str, set[str]]:
    listas = {
        "nomes": set(fonte.NOMES),
        "sobrenomes": set(fonte.SOBRENOMES),
        "lugares": set(fonte.LUGARES),
        "instituicoes": set(fonte.INSTITUICOES),
    }
    for lista in ("empresas", "cargos", "feitos", "cursos", "habilidades"):
        listas[lista] = {valor for area in fonte.AREAS for valor in area[lista]}
    return listas


def test_a_medicao_nao_repete_nada_do_que_a_pipe_ja_leu():
    """Com as mesmas frases, o falso alarme da medição já seria conhecido antes dela."""
    vistas, reservadas = _palavras_de(vocabulario), _palavras_de(vocabulario_da_medicao)
    for lista, valores in reservadas.items():
        assert not valores & vistas[lista], lista
    assert len(reservadas["feitos"]) >= 60


def test_o_curriculo_da_medicao_cabe_no_esquema():
    """Só a forma: passar a pipe por eles estragaria a medição."""
    definicoes = esquema_de_saida()["$defs"]
    validador = Draft202012Validator({"$ref": "#/$defs/curriculo", "$defs": definicoes})
    for numero in range(PRIMEIRO_DA_MEDICAO, 2 * PRIMEIRO_DA_MEDICAO):
        validador.validate(curriculo(numero))
