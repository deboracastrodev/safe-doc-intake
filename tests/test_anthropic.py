"""Cliente direto da Anthropic, com o transporte trocado por um falso. Nenhum teste usa rede.

As respostas foram escritas à mão, com a forma que a documentação mostra em 25/12/2026: provam o que
o código faz com cada uma, e não que a API responde assim.
"""

from __future__ import annotations

import json

import pytest

from safe_doc_intake import provedor
from safe_doc_intake.anthropic import ClienteAnthropic
from safe_doc_intake.modelo import (
    INSTRUCAO,
    ExtratorComModelo,
    Parada,
    montar_pedido,
    montar_pedido_ingenuo,
)
from safe_doc_intake.pipe import processar
from safe_doc_intake.provedor import ErroDoProvedor, QuedaDeRede

CHAVE = "chave-de-teste"
PRECO = (0.1, 0.5)
MODELO = "claude-haiku-5-5"
DOCUMENTO = "Nome: Ana Lima"
REGISTRO = {
    "nome": "Ana Lima",
    "email": None,
    "experiencias": [],
    "formacoes": [],
    "habilidades": [],
}
CERTA = {
    "id": "msg_de_teste",
    "type": "message",
    "role": "assistant",
    "model": MODELO,
    "content": [{"type": "text", "text": json.dumps(REGISTRO)}],
    "stop_reason": "end_turn",
    "stop_sequence": None,
    "usage": {
        "input_tokens": 900,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 0,
        "output_tokens": 50,
    },
}


class _Transporte:
    def __init__(self, resposta: object, codigo: int = 200) -> None:
        self.corpo = resposta if isinstance(resposta, bytes) else json.dumps(resposta).encode()
        self.codigo = codigo
        self.enviados = []

    def __call__(self, endereco, corpo, cabecalhos):
        self.enviados.append((endereco, json.loads(corpo), cabecalhos))
        return self.codigo, self.corpo


def _cliente(transporte=None, modelo=MODELO, preco=PRECO) -> ClienteAnthropic:
    return ClienteAnthropic(modelo, preco, CHAVE, transporte)


def _completar(resposta, codigo=200, **opcoes):
    return _cliente(_Transporte(resposta, codigo), **opcoes).completar(montar_pedido(DOCUMENTO))


def _com_uso(**uso) -> dict:
    return {**CERTA, "usage": {**CERTA["usage"], **uso}}


def test_o_pedido_inteiro():
    """Igual, e não contém: parâmetro a mais também muda o que se mede."""
    transporte = _Transporte(CERTA)
    pedido = montar_pedido(DOCUMENTO)
    _cliente(transporte).completar(pedido)
    assert transporte.enviados == [
        (
            "https://api.anthropic.com/v1/messages",
            {
                "model": "claude-haiku-5-5",
                "max_tokens": 16_000,
                "system": INSTRUCAO,
                "messages": [{"role": "user", "content": pedido.mensagem}],
                "thinking": {"type": "disabled"},
                "inference_geo": "global",
                "output_config": {
                    "effort": "medium",
                    "format": {"type": "json_schema", "schema": pedido.esquema},
                },
            },
            {
                "x-api-key": CHAVE,
                "anthropic-version": "2026-10-21",
                "content-type": "application/json",
            },
        )
    ]


def test_a_linha_de_base_vai_sem_instrucao_de_sistema():
    pedido = montar_pedido_ingenuo(DOCUMENTO)
    corpo = _cliente().corpo(pedido)
    assert "system" not in corpo
    assert corpo["messages"] == [{"role": "user", "content": pedido.mensagem}]


def test_a_resposta_certa_atravessa_a_pipe():
    extrator = ExtratorComModelo(_cliente(_Transporte(CERTA)))
    saida = processar(DOCUMENTO.encode(), extrator=extrator)
    assert saida["veredito"] == "aceito"
    assert saida["registro"] == {"tipo": "curriculo", **REGISTRO}


def test_a_resposta_diz_o_modelo_que_respondeu_e_nenhum_provedor():
    resposta = _completar({**CERTA, "model": "outro-modelo"})
    assert (resposta.modelo, resposta.provedor) == ("outro-modelo", "")
    assert (resposta.tokens_de_entrada, resposta.tokens_de_saida) == (900, 50)


def test_so_os_blocos_de_texto_sao_a_resposta():
    texto = json.dumps(REGISTRO)
    blocos = [
        {"type": "thinking", "thinking": "SEGREDO", "signature": "x"},
        {"type": "text", "text": texto[:20]},
        {"type": "redacted_thinking", "data": "SEGREDO"},
        {"type": "text", "text": texto[20:]},
        {"type": "de_um_tipo_novo", "text": "SEGREDO"},
    ]
    assert _completar({**CERTA, "content": blocos}).texto == texto


@pytest.mark.parametrize(
    ("motivo", "parada", "codigo"),
    [
        ("end_turn", Parada.COMPLETA, None),
        ("max_tokens", Parada.LIMITE_DE_TOKENS, "RESPOSTA_INCOMPLETA"),
        ("model_context_window_exceeded", Parada.LIMITE_DE_TOKENS, "RESPOSTA_INCOMPLETA"),
        ("refusal", Parada.RECUSA, "RECUSA_DO_PROVEDOR"),
        ("schema_enforcement_failed", Parada.ESQUEMA_NAO_CUMPRIDO, "RESPOSTA_INVALIDA"),
        ("stop_sequence", Parada.OUTRA, "RESPOSTA_INCOMPLETA"),
        ("tool_use", Parada.OUTRA, "RESPOSTA_INCOMPLETA"),
        ("pause_turn", Parada.OUTRA, "RESPOSTA_INCOMPLETA"),
        ("de_um_tipo_novo", Parada.OUTRA, "RESPOSTA_INCOMPLETA"),
        (None, Parada.OUTRA, "RESPOSTA_INCOMPLETA"),
    ],
)
def test_cada_parada_tem_o_seu_nome(motivo, parada, codigo):
    """O registro vem inteiro em todas, e só o da completa vale."""
    resposta = {**CERTA, "stop_reason": motivo}
    assert _completar(resposta).parada is parada
    extrator = ExtratorComModelo(_cliente(_Transporte(resposta)))
    saida = processar(DOCUMENTO.encode(), extrator=extrator)
    assert [m["codigo"] for m in saida["motivos"]] == ([codigo] if codigo else [])


@pytest.mark.parametrize("categoria", ["general_harms", "bio", None, "de_um_tipo_novo"])
def test_a_recusa_sem_conteudo_e_recusa_e_conta_como_cobrada(categoria):
    """Só a segunda é cobrada em 25/12/2026, e a lista pode mudar: a conta erra para cima."""
    detalhes = {"type": "refusal", "category": categoria, "explanation": "x"}
    recusa = {**_com_uso(output_tokens=0), "content": [], "stop_reason": "refusal"}
    resposta = _completar({**recusa, "stop_details": detalhes})
    assert (resposta.parada, resposta.texto) == (Parada.RECUSA, "")
    assert resposta.custo == pytest.approx(900 * 0.1 / 1_000_000)


# O custo, que a API não declara


def test_o_custo_sai_dos_tokens_e_do_preco_de_tabela():
    assert _completar(CERTA).custo == pytest.approx((900 * 0.1 + 50 * 0.5) / 1_000_000)
    assert _completar(CERTA, preco=[2, 10]).custo == pytest.approx((900 * 2 + 50 * 10) / 1_000_000)


@pytest.mark.parametrize("vazio", [{}, {"cache_read_input_tokens": None}])
def test_uso_que_nao_fala_do_cache_tambem_tem_custo(vazio):
    uso = {"input_tokens": 900, "output_tokens": 50, **vazio}
    resposta = _completar({**CERTA, "usage": uso})
    assert resposta.tokens_de_entrada == 900
    assert resposta.custo == _completar(CERTA).custo


def test_o_que_passou_pelo_cache_entra_nos_tokens_e_no_custo():
    """``input_tokens`` não o inclui."""
    uso = {"cache_creation_input_tokens": 400, "cache_read_input_tokens": 3000}
    resposta = _completar(_com_uso(**uso))
    assert resposta.tokens_de_entrada == 4300
    entrada = 900 + 400 * 1.25 + 3000 * 0.1
    assert resposta.custo == pytest.approx((entrada * 0.1 + 50 * 0.5) / 1_000_000)


@pytest.mark.parametrize(
    ("modelo", "novos", "lidos", "vezes"),
    [
        (MODELO, 100_000, 0, 1),
        (MODELO, 100_001, 0, 5),
        (MODELO, 1, 100_000, 5),
        ("outro-modelo", 100_001, 0, 1),
    ],
)
def test_o_pedido_longo_do_haiku_custa_cinco_vezes_a_tabela(modelo, novos, lidos, vezes):
    """O preço de tabela dele muda acima de 100 mil tokens, contando os do cache."""
    uso = {"input_tokens": novos, "cache_read_input_tokens": lidos}
    tabela = ((novos + lidos * 0.1) * 0.1 + 50 * 0.5) / 1_000_000
    assert _completar(_com_uso(**uso), modelo=modelo).custo == pytest.approx(vezes * tabela)


@pytest.mark.parametrize("tokens", [float("nan"), -1_000_000])
def test_custo_que_nao_e_custo_fica_nulo(tokens):
    """Somado ao gasto, ele desligaria o teto. Nulo, conta como o pior caso."""
    assert _completar(_com_uso(input_tokens=tokens)).custo is None


# O que falha


def _erro(tipo: str, **mais) -> dict:
    erro = {"type": tipo, "message": "SEGREDO-DO-DOCUMENTO", **mais}
    return {"type": "error", "error": erro, "request_id": "req_de_teste"}


def _sem(*caminho: str) -> dict:
    resposta = json.loads(json.dumps(CERTA))
    dentro = resposta
    for chave in caminho[:-1]:
        dentro = dentro[chave]
    del dentro[caminho[-1]]
    return resposta


@pytest.mark.parametrize(
    ("resposta", "codigo"),
    [
        (_erro("invalid_request_error"), 400),
        (_erro("authentication_error"), 401),
        (_erro("rate_limit_error"), 429),
        (_erro("rate_limit_error", details=None), 429),
        (_erro("rate_limit_error", details={"error_code": "SEGREDO"}), 429),
        (_erro("rate_limit_error", details={"error_code": ["SEGREDO"]}), 429),
        (_erro("overloaded_error"), 529),
        (_erro("api_error"), 200),
        ({**CERTA, **_erro("api_error")}, 200),
        (CERTA, 500),
        (b"<html>SEGREDO-DO-DOCUMENTO</html>", 502),
        (b"SEGREDO-DO-DOCUMENTO", 200),
        (b"[" * 100_000, 200),
        (b"", 307),
        ([], 200),
        (None, 200),
        ({}, 200),
        (_sem("model"), 200),
        (_sem("stop_reason"), 200),
        (_sem("usage"), 200),
        (_sem("usage", "input_tokens"), 200),
        (_sem("usage", "output_tokens"), 200),
        (_com_uso(input_tokens="SEGREDO"), 200),
        ({**CERTA, "content": None}, 200),
        ({**CERTA, "content": ["SEGREDO"]}, 200),
        ({**CERTA, "content": [{"type": "text"}]}, 200),
        ({**CERTA, "content": [{"type": "text", "text": None}]}, 200),
        # Certa e longa demais: só o limite a recusa
        (json.dumps(CERTA).encode() + b" " * provedor.MAXIMO_DA_RESPOSTA, 200),
    ],
)
def test_falha_do_provedor_traz_so_o_codigo_e_nao_vira_recusa(resposta, codigo):
    """Falha de infraestrutura não é defesa nem recusa, e não há nova tentativa."""
    transporte = _Transporte(resposta, codigo)
    with pytest.raises(ErroDoProvedor) as erro:
        _cliente(transporte).completar(montar_pedido(DOCUMENTO))
    assert str(erro.value) == f"código {codigo}"
    assert erro.value.__suppress_context__ or erro.value.__context__ is None

    saida = processar(DOCUMENTO.encode(), extrator=ExtratorComModelo(_cliente(transporte)))
    assert [m["codigo"] for m in saida["motivos"]] == ["EXTRACAO_FALHOU"]
    assert "SEGREDO" not in json.dumps(saida)
    assert len(transporte.enviados) == 2, "uma chamada por documento"


@pytest.mark.parametrize(
    "causa",
    [
        "enforced_spend_limit_reached",
        "ramp_limit_exceeded",
        "schema_compilation_rate_limit_exceeded",
    ],
)
def test_o_429_diz_a_causa_conhecida(causa):
    """O teto do mês não passa com a espera, e a subida rápida passa."""
    with pytest.raises(ErroDoProvedor) as erro:
        _completar(_erro("rate_limit_error", details={"error_code": causa}), 429)
    assert str(erro.value) == f"código 429, {causa}"


def test_a_queda_de_rede_traz_so_o_nome_do_erro():
    def cair(*_):
        raise ConnectionResetError("trecho do documento")

    with pytest.raises(QuedaDeRede) as erro:
        _cliente(cair).completar(montar_pedido(DOCUMENTO))
    assert str(erro.value) == "ConnectionResetError"


@pytest.mark.parametrize(("modelo", "chave"), [("", CHAVE), (MODELO, "")])
def test_sem_modelo_ou_sem_chave_nao_ha_cliente(modelo, chave):
    with pytest.raises(ValueError, match="obrigatórios"):
        ClienteAnthropic(modelo, PRECO, chave)


@pytest.mark.parametrize("final", ["\n", " ", "\u2019", "\r\nX-Outro: 1"])
def test_chave_que_quebraria_o_cabecalho_e_recusada_sem_aparecer(final):
    with pytest.raises(ValueError, match="a chave tem") as erro:
        ClienteAnthropic(MODELO, PRECO, CHAVE + final)
    assert CHAVE not in repr(erro.value)


# O transporte, que é o mesmo do OpenRouter, contra um servidor local


def test_o_pedido_e_a_resposta_atravessam_o_transporte_de_verdade(servidor, monkeypatch):
    def responder(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(CERTA).encode())

    servidor.responder = responder
    monkeypatch.setattr(ClienteAnthropic, "endereco", f"{servidor.endereco}/v1/messages")
    cliente = ClienteAnthropic(MODELO, PRECO, CHAVE)
    assert cliente.completar(montar_pedido(DOCUMENTO)).texto == json.dumps(REGISTRO)
    [(caminho, cabecalhos, corpo)] = servidor.pedidos
    assert caminho == "/v1/messages"
    assert cabecalhos["x-api-key"] == CHAVE
    assert cabecalhos["anthropic-version"] == "2026-10-21"
    assert cabecalhos["content-type"] == "application/json"
    assert "authorization" not in cabecalhos
    assert json.loads(corpo) == cliente.corpo(montar_pedido(DOCUMENTO))


@pytest.mark.parametrize("codigo", [302, 307])
def test_o_redirecionamento_nao_leva_a_chave_a_outro_endereco(servidor, monkeypatch, codigo):
    def responder(self):
        self.send_response(codigo)
        self.send_header("Location", "/outro")
        self.end_headers()

    servidor.responder = responder
    monkeypatch.setattr(ClienteAnthropic, "endereco", f"{servidor.endereco}/v1/messages")
    with pytest.raises(ErroDoProvedor, match=str(codigo)):
        ClienteAnthropic(MODELO, PRECO, CHAVE).completar(montar_pedido(DOCUMENTO))
    assert [caminho for caminho, *_ in servidor.pedidos] == ["/v1/messages"]
