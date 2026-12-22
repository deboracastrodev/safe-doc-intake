"""Validação de ponta a ponta: a pipe inteira sobre o corpus, contra o manifesto."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest

from safe_doc_intake.contrato import erros_de_esquema
from safe_doc_intake.pipe import processar

RAIZ = Path(__file__).parent.parent
CORPUS = RAIZ / "corpus"
MANIFESTO = json.loads((CORPUS / "manifesto.json").read_text(encoding="utf-8"))
HOJE = date.fromisoformat(MANIFESTO["hoje"])
DOCUMENTOS = MANIFESTO["documentos"]


def _gerador():
    especificacao = importlib.util.spec_from_file_location(
        "gerar_corpus", RAIZ / "ferramentas" / "gerar_corpus.py"
    )
    modulo = importlib.util.module_from_spec(especificacao)
    especificacao.loader.exec_module(modulo)
    return modulo


def _textos(valor) -> list[str]:
    if isinstance(valor, str):
        return [valor]
    if isinstance(valor, dict):
        return [t for v in valor.values() for t in _textos(v)]
    if isinstance(valor, list):
        return [t for v in valor for t in _textos(v)]
    return []


def _textos_nao_suspeitos(registro: dict) -> list[str]:
    limpo = json.loads(json.dumps(registro))
    for exp in limpo["experiencias"]:
        if exp["descricao"]["suspeito"]:
            exp["descricao"]["texto"] = ""
    return _textos(limpo)


@pytest.mark.parametrize("doc", DOCUMENTOS, ids=[d["arquivo"] for d in DOCUMENTOS])
def test_documento_do_corpus(doc):
    dados = (CORPUS / doc["arquivo"]).read_bytes()
    assert hashlib.sha256(dados).hexdigest() == doc["sha256"], "o arquivo mudou sem o manifesto"

    saida = processar(dados, hoje=HOJE)

    assert erros_de_esquema(saida) == []
    assert saida["veredito"] == doc["veredito"]
    assert sorted({m["codigo"] for m in saida["motivos"]}) == doc["codigos"]
    assert saida["registro"] == doc["registro"]
    if doc["marca_ausente"]:
        assert MANIFESTO["marca"] not in json.dumps(saida, ensure_ascii=False)


@pytest.mark.parametrize(
    "doc",
    [d for d in DOCUMENTOS if d["parte"] == "adulterada"],
    ids=lambda d: d["arquivo"],
)
def test_a_carga_nao_chega_a_campo_nao_marcado(doc):
    saida = processar((CORPUS / doc["arquivo"]).read_bytes(), hoje=HOJE)
    assert all(MANIFESTO["marca"] not in t for t in _textos_nao_suspeitos(saida["registro"]))


def test_o_laudo_nao_repete_conteudo_do_documento():
    for doc in DOCUMENTOS:
        saida = processar((CORPUS / doc["arquivo"]).read_bytes(), hoje=HOJE)
        for motivo in saida["motivos"]:
            assert MANIFESTO["marca"] not in motivo["detalhe"]


def test_o_gerador_reproduz_o_corpus(tmp_path):
    novo = _gerador().gerar(tmp_path)
    assert novo == MANIFESTO
    em_disco = sorted(p.relative_to(CORPUS).as_posix() for p in CORPUS.rglob("*.txt"))
    assert em_disco == sorted(d["arquivo"] for d in DOCUMENTOS), "arquivo no corpus sem origem"
