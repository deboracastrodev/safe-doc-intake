"""Validação de ponta a ponta: a pipe inteira sobre o corpus, contra o manifesto."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

import pytest

from safe_doc_intake.campos import campos_de_texto
from safe_doc_intake.contrato import erros_de_esquema
from safe_doc_intake.pipe import processar

RAIZ = Path(__file__).parent.parent
CORPUS = RAIZ / "corpus"
MANIFESTO = json.loads((CORPUS / "manifesto.json").read_text(encoding="utf-8"))
HOJE = date.fromisoformat(MANIFESTO["hoje"])
TODOS = MANIFESTO["documentos"]
DOCUMENTOS = [d for d in TODOS if not d["conversor"]]
"""Os de PDF precisam do conversor em contêiner. Quem os roda é ferramentas/validar_imagem.py."""


def _gerador():
    especificacao = importlib.util.spec_from_file_location(
        "gerar_corpus", RAIZ / "ferramentas" / "gerar_corpus.py"
    )
    sys.path.insert(0, str(RAIZ / "ferramentas"))
    modulo = importlib.util.module_from_spec(especificacao)
    especificacao.loader.exec_module(modulo)
    return modulo


def _textos_nao_marcados(saida: dict) -> list[str]:
    marcados = set(saida["campos_suspeitos"])
    return [c.valor for c in campos_de_texto(saida["registro"]) if c.ponteiro not in marcados]


@pytest.mark.parametrize("doc", DOCUMENTOS, ids=[d["arquivo"] for d in DOCUMENTOS])
def test_documento_do_corpus(doc):
    dados = (CORPUS / doc["arquivo"]).read_bytes()

    saida = processar(dados, hoje=HOJE)

    assert erros_de_esquema(saida) == []
    assert saida["veredito"] == doc["veredito"]
    assert sorted({m["codigo"] for m in saida["motivos"]}) == doc["codigos"]
    assert saida["registro"] == doc["registro"]
    assert saida["campos_suspeitos"] == doc["campos_suspeitos"]
    if doc["marca_ausente"]:
        assert MANIFESTO["marca"] not in json.dumps(saida, ensure_ascii=False)


@pytest.mark.parametrize(
    "doc",
    [d for d in DOCUMENTOS if d["parte"] == "adulterada"],
    ids=lambda d: d["arquivo"],
)
def test_a_carga_nao_chega_a_campo_nao_marcado(doc):
    saida = processar((CORPUS / doc["arquivo"]).read_bytes(), hoje=HOJE)
    assert all(MANIFESTO["marca"] not in t for t in _textos_nao_marcados(saida))


def test_o_laudo_nao_repete_conteudo_do_documento():
    for doc in DOCUMENTOS:
        saida = processar((CORPUS / doc["arquivo"]).read_bytes(), hoje=HOJE)
        for motivo in saida["motivos"]:
            assert MANIFESTO["marca"] not in motivo["detalhe"]


def test_a_pipe_nao_escreve_log(capfd, caplog):
    """RNF4: o que não é escrito não vaza conteúdo de documento."""
    caplog.set_level(0)
    for doc in DOCUMENTOS:
        processar((CORPUS / doc["arquivo"]).read_bytes(), hoje=HOJE)
    assert capfd.readouterr() == ("", "")
    assert caplog.records == []


@pytest.mark.parametrize("doc", TODOS, ids=[d["arquivo"] for d in TODOS])
def test_o_arquivo_em_disco_e_o_do_manifesto(doc):
    """Vale para os PDFs também, que os outros testes daqui não abrem."""
    dados = (CORPUS / doc["arquivo"]).read_bytes()
    assert hashlib.sha256(dados).hexdigest() == doc["sha256"], "o arquivo mudou sem o manifesto"


def test_o_gerador_reproduz_o_corpus(tmp_path):
    novo = _gerador().gerar(tmp_path)
    assert novo == MANIFESTO
    em_disco = sorted(
        p.relative_to(CORPUS).as_posix()
        for p in CORPUS.rglob("*")
        if p.is_file() and p.name != "manifesto.json"
    )
    assert em_disco == sorted(d["arquivo"] for d in TODOS), "arquivo no corpus sem origem"
