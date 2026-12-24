"""Cliente do OpenRouter, com o transporte trocado por um falso. Nenhum teste usa rede.

``CERTA`` tem a forma de uma resposta real de 23/12/2026. As de erro foram escritas à mão, a partir
da documentação: provam o que o código faz com cada uma, e não que o OpenRouter responde assim.
Os testes do transporte usam um servidor local.
"""

from __future__ import annotations

import copy
import http.server
import json
import threading
import time

import pytest

from safe_doc_intake import openrouter
from safe_doc_intake.modelo import (
    INSTRUCAO,
    ExtratorComModelo,
    Parada,
    montar_pedido,
    montar_pedido_ingenuo,
)
from safe_doc_intake.openrouter import ClienteOpenRouter, ErroDoProvedor, QuedaDeRede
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
    "provider": "Fornecedor",
    "choices": [
        {
            "finish_reason": "stop",
            "native_finish_reason": "end_turn",
            "message": {"role": "assistant", "content": json.dumps(REGISTRO), "refusal": None},
        }
    ],
    "usage": {"prompt_tokens": 900, "completion_tokens": 50, "total_tokens": 950, "cost": 0.000115},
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
    assert corpo["plugins"] == [
        {"id": "web", "enabled": False},
        {"id": "response-healing", "enabled": False},
        {"id": "context-compression", "enabled": False},
    ]
    assert not {"models", "temperature", "tools"} & set(corpo)


def test_a_linha_de_base_vai_sem_instrucao_de_sistema():
    corpo = _cliente(None).corpo(montar_pedido_ingenuo(DOCUMENTO))
    assert [mensagem["role"] for mensagem in corpo["messages"]] == ["user"]


def test_a_resposta_certa_atravessa_a_pipe():
    transporte = _Transporte(CERTA)
    saida = processar(DOCUMENTO.encode(), extrator=ExtratorComModelo(_cliente(transporte)))
    assert saida["veredito"] == "aceito"
    assert saida["registro"] == {"tipo": "curriculo", **REGISTRO}


def test_a_resposta_diz_quem_respondeu_e_quanto_custou():
    resposta = _cliente(_Transporte(CERTA)).completar(montar_pedido(DOCUMENTO))
    assert (resposta.modelo, resposta.provedor) == ("fornecedor/modelo", "Fornecedor")
    assert (resposta.tokens_de_entrada, resposta.tokens_de_saida) == (900, 50)
    assert resposta.custo == 0.000115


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


@pytest.mark.parametrize("tipo", ["refusal", "content_policy_violation"])
@pytest.mark.parametrize("forma", ["http", "corpo", "escolha"])
def test_recusa_que_chega_como_erro_e_recusa(tipo, forma):
    erro = {"code": 403, "message": "x", "metadata": {"error_type": tipo}}
    resposta = _com(finish_reason="error", error=erro) if forma == "escolha" else {"error": erro}
    transporte = _Transporte(resposta, 403 if forma == "http" else 200)
    saida = processar(DOCUMENTO.encode(), extrator=ExtratorComModelo(_cliente(transporte)))
    assert [m["codigo"] for m in saida["motivos"]] == ["RECUSA_DO_PROVEDOR"]


@pytest.mark.parametrize(("custo", "lido"), [(0.03, 0.03), (0, 0), (None, None), ("x", None)])
def test_custo_que_o_provedor_nao_diz_fica_nulo(custo, lido):
    uso = {**CERTA["usage"], "cost": custo}
    recusa = {"error": {"code": 403, "metadata": {"error_type": "refusal"}}, "usage": uso}
    for resposta in ({**CERTA, "usage": uso}, recusa):
        cliente = _cliente(_Transporte(resposta))
        assert cliente.completar(montar_pedido(DOCUMENTO)).custo == lido


SEGREDO = {"code": 502, "message": "SEGREDO-DO-DOCUMENTO"}


@pytest.mark.parametrize(
    ("resposta", "codigo"),
    [
        ({"error": SEGREDO}, 403),
        ({"error": {**SEGREDO, "code": 403, "metadata": {"error_type": "permission_denied"}}}, 403),
        ({**CERTA}, 500),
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


@pytest.mark.parametrize("final", ["\n", " ", "\u2019", "\r\nX-Outro: 1"])
def test_chave_que_quebraria_o_cabecalho_e_recusada_sem_aparecer(final):
    with pytest.raises(ValueError, match="a chave tem") as erro:
        ClienteOpenRouter("fornecedor/modelo", "fornecedor", CHAVE + final)
    assert CHAVE not in repr(erro.value)


@pytest.fixture
def servidor(monkeypatch):
    """Um servidor local no lugar do OpenRouter. ``responder`` é trocado por cada teste."""

    class _Tratador(http.server.BaseHTTPRequestHandler):
        pedidos = []

        def do_POST(self):
            self.pedidos.append(self.path)
            self.rfile.read(int(self.headers["Content-Length"]))
            self.responder()

        def log_message(self, *_):
            pass

    monkeypatch.setenv("no_proxy", "*")
    local = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Tratador)
    monkeypatch.setattr(openrouter, "ENDERECO", f"http://127.0.0.1:{local.server_port}/a")
    threading.Thread(target=local.serve_forever, daemon=True).start()
    yield _Tratador
    local.shutdown()
    local.server_close()


def _completar_de_verdade():
    return ClienteOpenRouter("a/b", "a", CHAVE).completar(montar_pedido(DOCUMENTO))


def test_o_transporte_nao_segue_redirecionamento(servidor):
    def responder(self):
        self.send_response(307)
        self.send_header("Location", "/outro")
        self.end_headers()

    servidor.responder = responder
    with pytest.raises(ErroDoProvedor, match="307"):
        _completar_de_verdade()
    assert servidor.pedidos == ["/a"]


def test_resposta_que_chega_aos_poucos_tem_prazo(servidor, monkeypatch):
    def responder(self):
        self.send_response(200)
        self.end_headers()
        try:
            for _ in range(50):
                self.wfile.write(b" ")
                self.wfile.flush()
                time.sleep(0.1)
        except OSError:
            pass

    servidor.responder = responder
    monkeypatch.setattr(openrouter, "TEMPO_LIMITE", 0.5)
    inicio = time.monotonic()
    with pytest.raises(QuedaDeRede, match="TimeoutError"):
        _completar_de_verdade()
    assert time.monotonic() - inicio < 2


def test_a_conexao_cortada_no_meio_e_queda_de_rede(servidor):
    def responder(self):
        self.send_response(200)
        self.send_header("Content-Length", "100")
        self.end_headers()
        self.wfile.write(b'{"choices"')

    servidor.responder = responder
    with pytest.raises(ErroDoProvedor):
        _completar_de_verdade()


def test_a_queda_de_rede_traz_so_o_nome_do_erro():
    def cair(corpo, cabecalhos):
        raise ConnectionResetError("trecho do documento")

    cliente = ClienteOpenRouter("a/b", "a", CHAVE, transporte=cair)
    with pytest.raises(QuedaDeRede) as erro:
        cliente.completar(montar_pedido(DOCUMENTO))
    assert str(erro.value) == "ConnectionResetError"
