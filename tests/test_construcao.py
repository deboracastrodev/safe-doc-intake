"""As imagens saem das mesmas bases em qualquer dia: na revisão, no ensaio e na medição."""

from __future__ import annotations

import re
from pathlib import Path

RAIZ = Path(__file__).parents[1]
RECEITAS = ["Dockerfile", "conversor/Dockerfile", "conversor/Dockerfile.desenhista"]
BASE = re.compile(r"^FROM (\S+)", re.MULTILINE)
COM_DIGEST = re.compile(r"[a-z]+:[\w.-]+@sha256:[0-9a-f]{64}")


def _bases(receita: str) -> list[str]:
    return BASE.findall((RAIZ / receita).read_text())


def test_toda_receita_do_repositorio_esta_na_lista():
    achadas = {r.relative_to(RAIZ).as_posix() for r in RAIZ.glob("**/Dockerfile*")}
    assert {r for r in achadas if ".venv" not in r} == set(RECEITAS)


def test_toda_base_tem_digest():
    for receita in RECEITAS:
        assert _bases(receita)
        assert all(COM_DIGEST.fullmatch(base) for base in _bases(receita)), receita


def test_a_pipe_e_o_conversor_usam_o_mesmo_python():
    assert len({*_bases("Dockerfile"), *_bases("conversor/Dockerfile")}) == 1
