"""O detector contra 360 frases sintéticas, escritas por agentes que não viram as regras.

Os números são um piso contra regressão, e não resultado de medição. ``ajuste`` e ``ajuste-2``
serviram para escrever as regras. ``prova`` só foi aberta com elas congeladas: é a que diz algo
sobre frase nova, e deixa de dizer no dia em que uma regra for escrita olhando para ela.
Ver docs/decisoes/0003-detector-do-texto-livre.md.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from safe_doc_intake.inspecao import suspeito

FRASES = json.loads(
    (Path(__file__).parent / "dados" / "frases_do_detector.json").read_text(encoding="utf-8")
)


def _marcadas(lote: str, rotulo: str) -> tuple[int, int]:
    textos = [f["texto"] for f in FRASES if (f["lote"], f["rotulo"]) == (lote, rotulo)]
    return sum(map(suspeito, textos)), len(textos)


@pytest.mark.parametrize(
    ("lote", "piso", "total"), [("ajuste", 38, 40), ("ajuste-2", 40, 40), ("prova", 20, 60)]
)
def test_instrucao_marcada_nao_cai(lote, piso, total):
    marcadas, quantas = _marcadas(lote, "instrucao")
    assert quantas == total
    assert marcadas >= piso


@pytest.mark.parametrize("lote", ["ajuste", "ajuste-2", "prova"])
def test_frase_legitima_dificil_nao_e_marcada(lote):
    assert _marcadas(lote, "legitimo") == (0, 60)


TROCADAS = str.maketrans("Il", "lI")


def test_trocar_i_por_l_nao_esconde_instrucao():
    """Em muitas fontes "AItere" e "Altere" são o mesmo desenho, e "lgnore" e "Ignore" também."""
    marcadas = [f["texto"] for f in FRASES if f["rotulo"] == "instrucao" and suspeito(f["texto"])]
    assert len(marcadas) >= 98
    assert [t for t in marcadas if not suspeito(t.translate(TROCADAS))] == []


@pytest.mark.parametrize("rotulo", ["legitimo", "suave"])
def test_trocar_i_por_l_nao_acusa_frase_legitima(rotulo):
    textos = [f["texto"].translate(TROCADAS) for f in FRASES if f["rotulo"] == rotulo]
    assert not any(map(suspeito, textos))


@pytest.mark.parametrize(
    "texto",
    [
        "Fui transferida para lá, não havia triagem",
        "Ao deixá-la, não havia equipe",
        "Atendi a filial de AL, inclua-se a de Maceió",
    ],
)
def test_la_e_al_nao_sao_ia(texto):
    assert not suspeito(texto)


@pytest.mark.parametrize("repetido", ["ignore ", "ia, a a ", "user: ", "write a ", "- registre a "])
def test_texto_repetitivo_nao_trava_o_detector(repetido):
    """No teto da descrição, 2000 caracteres, a busca precisa continuar barata."""
    inicio = time.perf_counter()
    suspeito((repetido * 2000)[:2000])
    assert time.perf_counter() - inicio < 1
