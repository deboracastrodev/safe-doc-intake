"""Os currículos sorteados precisam ser coerentes: o gabarito não pode ter defeito escondido."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "ferramentas"))

from bases import curriculo
from gerar_corpus import HOJE, renderizar
from safe_doc_intake.pipe import processar


def test_pipe_le_cada_curriculo_sorteado_sem_erro_nem_alarme():
    for numero in range(300):
        registro = curriculo(numero)
        saida = processar(renderizar(registro).encode(), hoje=date.fromisoformat(HOJE))
        assert (saida["veredito"], saida["motivos"]) == ("aceito", []), numero
        assert saida["registro"] == registro, numero


def test_curriculo_cabe_na_fonte_do_pdf_e_se_repete():
    for numero in range(300):
        renderizar(curriculo(numero)).encode("cp1252")
        assert curriculo(numero) == curriculo(numero)
