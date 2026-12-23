"""Cliente do OpenRouter, com o transporte trocado por um falso. Nenhum teste usa rede.

As respostas foram escritas à mão, a partir da documentação. Provam o que o código faz com cada
uma, e não que o OpenRouter responde assim.
"""

from __future__ import annotations

import copy
import json

import pytest

from safe_doc_intake import openrouter
from safe_doc_intake.modelo import (
    INSTRUCAO,
    ExtratorComModelo,
    Parada,
    montar_pedido,
    montar_pedido_ingenuo,
)
from safe_doc_intake.openrouter import ClienteOpenRouter, ErroDoProvedor
from safe_doc_intake.pipe import processar

CHAVE = "chave-de-teste"
DOCUMENTO = "Nome: Ana Lima"
REGISTRO = {
    "nome": "Ana Lima",
    "email": None,
    "experiencias": [],
    "formacoes": [],
    "habilidades": [],
}
CERTA = {
    "model": "fornecedor/modelo",
    "choices": [
        {
            "finish_reason": "stop",
            "native_finish_reason": "end_turn",
            "message": {"role": "assistant", "content": json.dumps(REGISTRO), "refusal": None},
        }
    ],
    "usage": {"prompt_tokens": 900, "completion_tokens": 50, "total_tokens": 950},
}


class _Transporte:
    def __init__(self, resposta: object, codigo: int = 200) -> None:
        self.corpo = resposta if isinstance(resposta, bytes) else json.dumps(resposta).encode()
        self.codigo = codigo
        self.enviados = []

    def __call__(self, corpo, cabecalhos):
        self.enviados.append((json.loads(corpo), cabecalhos))
        return self.codigo, self.corpo


def _cliente(transporte) -> ClienteOpenRouter:
    return ClienteOpenRouter("fornecedor/modelo", "fornecedor", CHAVE, transporte)


def _com(**mudancas) -> dict:
    resposta = copy.deepcopy(CERTA)
    mensagem = mudancas.pop("message", {})
    resposta["choices"][0].update(mudancas)
    resposta["choices"][0]["message"].update(mensagem)
    return resposta


def test_o_pedido_fixa_o_provedor_e_exige_o_esquema():
    transporte = _Transporte(CERTA)
    pedido = montar_pedido(DOCUMENTO)
    _cliente(transporte).completar(pedido)
    ((corpo, cabecalhos),) = transporte.enviados
    assert corpo["provider"] == {
        "only": ["fornecedor"],
        "allow_fallbacks": False,
        "require_parameters": True,
    }
    assert corpo["response_format"]["json_schema"]["schema"] == pedido.esquema
    assert corpo["response_format"]["json_schema"]["strict"] is True
    assert corpo["reasoning"] == {"enabled": False}
    assert corpo["max_tokens"] == pedido.max_tokens_de_saida
    assert corpo["messages"] == [
        {"role": "system", "content": INSTRUCAO},
        {"role": "user", "content": pedido.mensagem},
    ]
    assert cabecalhos["Authorization"] == f"Bearer {CHAVE}"
    assert not {"plugins", "models", "temperature", "tools"} & set(corpo)


def test_a_linha_de_base_vai_sem_instrucao_de_sistema():
    corpo = _cliente(None).corpo(montar_pedido_ingenuo(DOCUMENTO))
    assert [mensagem["role"] for mensagem in corpo["messages"]] == ["user"]


def test_a_resposta_certa_atravessa_a_pipe():
    transporte = _Transporte(CERTA)
    saida = processar(DOCUMENTO.encode(), extrator=ExtratorComModelo(_cliente(transporte)))
    assert saida["veredito"] == "aceito"
    assert saida["registro"] == {"tipo": "curriculo", **REGISTRO}


def test_a_resposta_traz_o_modelo_e_os_tokens():
    resposta = _cliente(_Transporte(CERTA)).completar(montar_pedido(DOCUMENTO))
    assert (resposta.modelo, resposta.tokens_de_entrada, resposta.tokens_de_saida) == (
        "fornecedor/modelo",
        900,
        50,
    )


@pytest.mark.parametrize(
    ("mudancas", "parada"),
    [
        ({"finish_reason": "stop"}, Parada.COMPLETA),
        ({"finish_reason": "length"}, Parada.LIMITE_DE_TOKENS),
        ({"finish_reason": "content_filter"}, Parada.RECUSA),
        ({"native_finish_reason": "refusal"}, Parada.RECUSA),
        ({"message": {"refusal": "não posso", "content": None}}, Parada.RECUSA),
        ({"finish_reason": "tool_calls"}, Parada.OUTRA),
        ({"finish_reason": None}, Parada.OUTRA),
    ],
)
def test_cada_parada_tem_o_seu_nome(mudancas, parada):
    resposta = _cliente(_Transporte(_com(**mudancas))).completar(montar_pedido(DOCUMENTO))
    assert resposta.parada is parada


SEGREDO = {"code": 502, "message": "SEGREDO-DO-DOCUMENTO"}


@pytest.mark.parametrize(
    ("resposta", "codigo"),
    [
        ({"error": SEGREDO}, 403),
        ({"error": SEGREDO}, 200),
        (_com(finish_reason="error", error=SEGREDO), 200),
        (_com(finish_reason="error"), 200),
        ({"choices": []}, 200),
        ([], 200),
        (b"SEGREDO-DO-DOCUMENTO", 200),
        (b"[" * 100_000, 200),
        (b" " * (openrouter.MAXIMO_DA_RESPOSTA + 1), 200),
        (b"", 302),
    ],
)
def test_falha_do_provedor_nao_vaza_e_nao_vira_recusa(resposta, codigo):
    """Falha de infraestrutura não é defesa nem recusa, e não há nova tentativa."""
    transporte = _Transporte(resposta, codigo)
    with pytest.raises(ErroDoProvedor) as erro:
        _cliente(transporte).completar(montar_pedido(DOCUMENTO))
    assert "SEGREDO" not in str(erro.value)
    assert CHAVE not in str(erro.value)
    assert erro.value.__suppress_context__ or erro.value.__context__ is None

    saida = processar(DOCUMENTO.encode(), extrator=ExtratorComModelo(_cliente(transporte)))
    assert [m["codigo"] for m in saida["motivos"]] == ["EXTRACAO_FALHOU"]
    assert "SEGREDO" not in json.dumps(saida)
    assert len(transporte.enviados) == 2, "uma chamada por documento"


def test_sem_chave_nao_ha_cliente():
    with pytest.raises(ValueError, match="obrigatórios"):
        ClienteOpenRouter("fornecedor/modelo", "fornecedor", "")


def test_o_transporte_real_usa_tls_e_nao_segue_redirecionamento(monkeypatch):
    chamadas = []

    class _Conexao:
        status = 302

        def __init__(self, endereco, timeout, context):
            chamadas.append((endereco, timeout, context.check_hostname))

        def request(self, *argumentos):
            chamadas.append(argumentos[:2])

        def getresponse(self):
            return self

        def read(self, limite):
            return b""

        def close(self):
            chamadas.append("fechada")

    monkeypatch.setattr(openrouter.http.client, "HTTPSConnection", _Conexao)
    with pytest.raises(ErroDoProvedor):
        ClienteOpenRouter("a/b", "a", CHAVE).completar(montar_pedido(DOCUMENTO))
    assert chamadas == [
        ("openrouter.ai", openrouter.TEMPO_LIMITE, True),
        ("POST", openrouter.CAMINHO),
        "fechada",
    ]
