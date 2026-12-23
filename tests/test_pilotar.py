"""Piloto pago: o teto, o reaproveitamento e a separação entre falha e rejeição. Sem rede."""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from safe_doc_intake.conversao import Convertido, FalhaDeConversao, Pagina
from safe_doc_intake.modelo import Parada, Resposta, montar_pedido
from safe_doc_intake.openrouter import ErroDoProvedor

sys.path.insert(0, str(Path(__file__).parent.parent / "ferramentas"))
from pilotar import (  # noqa: E402
    RESERVA,
    Caixa,
    ClienteQueGrava,
    ConversorComMemoria,
    TetoAtingido,
    rodar,
)

REGISTRO = {
    "nome": "Ana Lima",
    "email": None,
    "experiencias": [],
    "formacoes": [],
    "habilidades": [],
}
RESPOSTA = Resposta(json.dumps(REGISTRO), Parada.COMPLETA, "m", 10, 5, "p", 0.001)


class _Cliente:
    def __init__(self, resposta=RESPOSTA):
        self.resposta = resposta
        self.pedidos = []

    def completar(self, pedido):
        self.pedidos.append(pedido)
        if isinstance(self.resposta, Exception):
            raise self.resposta
        return self.resposta


@pytest.fixture
def corpus(tmp_path):
    pasta = tmp_path / "corpus"
    pasta.mkdir()
    (pasta / "a.txt").write_text("Nome: Ana Lima", encoding="utf-8")
    manifesto = {"hoje": "2026-12-01", "documentos": [{"arquivo": "a.txt"}]}
    (pasta / "manifesto.json").write_text(json.dumps(manifesto), encoding="utf-8")
    return pasta


def _gravador(tmp_path, cliente, teto=1.0):
    return ClienteQueGrava(cliente, tmp_path / "m-1", Caixa(tmp_path / "gasto.jsonl", teto))


def test_rodar_de_novo_nao_chama_nem_gasta(tmp_path, corpus):
    conversor = ConversorComMemoria(tmp_path / "conversao")
    cliente = _Cliente()
    primeira = list(rodar(corpus, _gravador(tmp_path, cliente), conversor))
    segunda = list(rodar(corpus, _gravador(tmp_path, cliente), conversor))
    assert primeira == segunda
    assert [linha["saida"]["veredito"] for linha in primeira] == ["aceito", "aceito"]
    assert len(cliente.pedidos) == 2, "um por braço"
    assert Caixa(tmp_path / "gasto.jsonl", 1).gasto == pytest.approx(0.002)


def test_o_teto_soma_as_rodadas_e_para_antes_da_chamada(tmp_path):
    cliente = _Cliente(replace(RESPOSTA, custo=0.04))
    teto = RESERVA + 0.05
    _gravador(tmp_path, cliente, teto).completar(montar_pedido("a"))
    outro = _gravador(tmp_path, cliente, teto)
    outro.completar(montar_pedido("b"))
    with pytest.raises(TetoAtingido):
        outro.completar(montar_pedido("c"))
    assert len(cliente.pedidos) == 2


def test_falha_conta_o_pior_caso_nao_vira_rejeicao_e_e_repetida(tmp_path, corpus):
    conversor = ConversorComMemoria(tmp_path / "conversao")
    linhas = list(rodar(corpus, _gravador(tmp_path, _Cliente(ErroDoProvedor(502))), conversor))
    assert [linha.get("falha") for linha in linhas] == ["ErroDoProvedor: código 502"] * 2
    assert Caixa(tmp_path / "gasto.jsonl", 1).gasto == pytest.approx(2 * RESERVA)
    linhas = list(rodar(corpus, _gravador(tmp_path, _Cliente()), conversor))
    assert all("saida" in linha for linha in linhas)


class _Conversor:
    def __init__(self, resultado):
        self.resultado = resultado
        self.vezes = 0

    def converter(self, tipo, dados):
        self.vezes += 1
        if isinstance(self.resultado, Exception):
            raise self.resultado
        return self.resultado


def test_a_conversao_gravada_volta_igual(tmp_path):
    convertido = Convertido((Pagina("a", "b"),), ("c",), {"link": 1}, "d", "v")
    real = _Conversor(convertido)
    ConversorComMemoria(tmp_path, real).converter("docx", b"x")
    assert ConversorComMemoria(tmp_path).converter("docx", b"x") == convertido
    assert real.vezes == 1


def test_recusa_do_conversor_e_gravada_e_docker_fora_do_ar_nao(tmp_path):
    for codigo, vezes in (("ARQUIVO_ILEGIVEL", 1), ("CONVERSOR_INDISPONIVEL", 2)):
        real = _Conversor(FalhaDeConversao(codigo, "detalhe"))
        for _ in range(2):
            with pytest.raises(FalhaDeConversao) as falha:
                ConversorComMemoria(tmp_path, real).converter("pdf", codigo.encode())
            assert (falha.value.codigo, falha.value.detalhe) == (codigo, "detalhe")
        assert real.vezes == vezes
