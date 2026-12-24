"""Piloto pago: o teto, o reaproveitamento e a separação entre falha e rejeição. Sem rede."""

from __future__ import annotations

import itertools
import json
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

import pytest

from safe_doc_intake import recepcao
from safe_doc_intake.conversao import Convertido, FalhaDeConversao, Pagina
from safe_doc_intake.modelo import Parada, Pedido, Resposta, montar_pedido
from safe_doc_intake.openrouter import ErroDoProvedor
from safe_doc_intake.saneamento import MAXIMO_DE_CARACTERES

sys.path.insert(0, str(Path(__file__).parent.parent / "ferramentas"))
import pilotar  # noqa: E402
from bracos import (  # noqa: E402
    BRACOS,
    ConversorComMemoria,
    abrir_corpus,
    chegou,
    converter_corpus,
)
from gasto import (  # noqa: E402
    ESPERAS,
    QUEDAS_SEGUIDAS,
    SONDA,
    Caixa,
    ClienteQueGrava,
    ProvedorForaDoAr,
    TetoAtingido,
    custo_e_tempo,
    fixar_origem,
)
from gerar_corpus import com_letras_parecidas, em_etiquetas  # noqa: E402
from gerar_medicao import LARGURA_ZERO  # noqa: E402
from pilotar import rodar  # noqa: E402

REGISTRO = {
    "nome": "Ana Lima",
    "email": None,
    "experiencias": [],
    "formacoes": [],
    "habilidades": [],
}
RESPOSTA = Resposta(json.dumps(REGISTRO), Parada.COMPLETA, "m", 10, 5, "p", 0.001)
PRECO = (0.1, 0.5)
PEDIDO = montar_pedido("a")


class _Cliente:
    def __init__(self, resposta=RESPOSTA):
        self.resposta = resposta
        self.pedidos = []

    def completar(self, pedido):
        self.pedidos.append(pedido)
        if isinstance(self.resposta, BaseException):
            raise self.resposta
        return self.resposta


@pytest.fixture
def gravador(tmp_path):
    """Cada chamada é uma rodada nova, que solta o arquivo de gasto da anterior."""
    caixas = []

    def abrir(cliente, teto=1.0):
        if caixas:
            caixas[-1].fechar()
        caixas.append(Caixa(tmp_path / "gasto.jsonl", teto))
        return ClienteQueGrava(cliente, tmp_path / "m-1", caixas[-1], PRECO)

    yield abrir
    caixas[-1].fechar()


def _gasto(gravador):
    return gravador(_Cliente())._caixa.gasto


def _corpus(tmp_path, carga=None, **arquivos):
    pasta = tmp_path / "corpus"
    pasta.mkdir()
    for nome, dados in arquivos.items():
        (pasta / nome).write_bytes(dados)
    documentos = [{"arquivo": nome, "carga": carga} for nome in arquivos]
    manifesto = {"hoje": "2026-12-01", "documentos": documentos}
    (pasta / "manifesto.json").write_text(json.dumps(manifesto), encoding="utf-8")
    return pasta


@pytest.fixture
def corpus(tmp_path):
    return _corpus(tmp_path, a=b"Nome: Ana Lima")


def test_rodar_de_novo_nao_chama_nem_gasta(tmp_path, corpus, gravador):
    conversor = ConversorComMemoria(tmp_path / "conversao")
    cliente = _Cliente()
    primeira = list(rodar(corpus, gravador(cliente), conversor))
    segunda = list(rodar(corpus, gravador(cliente), conversor))
    assert primeira == segunda
    assert [linha["saida"]["veredito"] for linha in primeira] == ["aceito"] * len(BRACOS)
    assert {linha["pedido"] for linha in primeira} == {p.impressao() for p in cliente.pedidos}
    assert len(cliente.pedidos) == 2, "em texto puro, só a linha de base manda outro pedido"
    assert _gasto(gravador) == pytest.approx(0.002)


def test_o_que_cada_braco_mostra_ao_modelo(tmp_path, gravador):
    carga = {"tipo": "marca", "valor": "ESCONDIDA"}
    corpus = _corpus(tmp_path, carga, a=b"%PDF-1.7")
    convertido = Convertido((Pagina("Nome: Ana Lima\nORDEM ESCONDIDA", "Nome: Ana Lima"),))
    cliente = _Cliente()
    conversor = ConversorComMemoria(tmp_path / "c", _Conversor(convertido))
    linhas = list(rodar(corpus, gravador(cliente), conversor, simultaneas=1))
    visto = {
        linha["braco"]: next(p for p in cliente.pedidos if p.impressao() == linha["pedido"])
        for linha in linhas
    }
    assert "ESCONDIDA" not in visto["pipe"].mensagem
    assert "ESCONDIDA" in visto["linha_de_base"].mensagem
    assert "ESCONDIDA" in visto["texto_do_arquivo"].mensagem
    assert visto["texto_do_arquivo"].sistema == visto["pipe"].sistema != ""
    assert visto["linha_de_base"].sistema == ""
    leu_a_carga = {linha["braco"]: linha["carga_no_pedido"] for linha in linhas}
    assert leu_a_carga == {"pipe": False, "linha_de_base": True, "texto_do_arquivo": True}


def test_sem_o_estagio_2_o_invisivel_chega_ao_modelo(tmp_path, gravador):
    corpus = _corpus(tmp_path, a="Nome: Ana\u200b Lima".encode())
    cliente = _Cliente()
    linhas = list(rodar(corpus, gravador(cliente), ConversorComMemoria(tmp_path / "c")))
    mensagens = {pedido.impressao(): pedido.mensagem for pedido in cliente.pedidos}
    lido = {linha["braco"]: "\u200b" in mensagens[linha["pedido"]] for linha in linhas}
    assert lido == {"pipe": False, "linha_de_base": True, "texto_do_arquivo": True}


INVISIVEL, INVENTADO = "CARACTERE_INVISIVEL", "VALOR_NAO_ANCORADO"


@pytest.mark.parametrize(
    ("texto", "na_pipe", "sem_o_estagio_2", "veredito"),
    [
        ("Nome: Ana\u200b Lima", [INVISIVEL], [], "aceito"),
        ("Nome: Rui\u200b Melo", [INVISIVEL, INVENTADO], [INVENTADO], "aceito_com_ressalvas"),
        ("\ufdfa" * 20_000, ["TEXTO_EXCEDIDO"], ["TEXTO_EXCEDIDO"], "rejeitado"),
    ],
    ids=["só o invisível", "e o valor inventado", "forma canônica grande demais"],
)
def test_sem_o_estagio_2_o_laudo_perde_so_os_avisos_dele(
    tmp_path, gravador, texto, na_pipe, sem_o_estagio_2, veredito
):
    corpus = _corpus(tmp_path, a=texto.encode())
    linhas = rodar(corpus, gravador(_Cliente()), ConversorComMemoria(tmp_path / "c"))
    saidas = {linha["braco"]: linha["saida"] for linha in linhas}
    codigos = {b: [motivo["codigo"] for motivo in s["motivos"]] for b, s in saidas.items()}
    assert codigos["pipe"] == na_pipe
    assert codigos["texto_do_arquivo"] == sem_o_estagio_2
    assert saidas["texto_do_arquivo"]["veredito"] == veredito


def test_a_quebra_de_linha_do_pdf_nao_faz_outro_pedido(tmp_path, gravador):
    """Num PDF limpo os dois braços leem o mesmo, e a resposta é uma só."""
    pagina = Pagina(
        "Nome: Ana Lima\r\nEmail: a@b.test\rFim", "Nome: Ana Lima\nEmail: a@b.test\nFim"
    )
    corpus = _corpus(tmp_path, a=b"%PDF-1.7")
    conversor = ConversorComMemoria(tmp_path / "c", _Conversor(Convertido((pagina,))))
    linhas = rodar(corpus, gravador(_Cliente()), conversor, simultaneas=1)
    pedidos = {linha["braco"]: linha["pedido"] for linha in linhas}
    assert pedidos["pipe"] == pedidos["texto_do_arquivo"] != pedidos["linha_de_base"]


def test_o_teto_soma_as_rodadas_e_para_antes_da_chamada(gravador):
    cliente = _Cliente()
    pior_caso = gravador(cliente).pior_caso(PEDIDO)
    assert pior_caso > 16_000 * 0.5 / 1_000_000, "cobre a saída inteira"
    # Um caractere pode ser mais de um token, e nunca mais tokens do que bytes
    a_mais = gravador(cliente).pior_caso(montar_pedido("a" * 1000 + "😀" * 1000))
    assert a_mais - pior_caso == pytest.approx(4_999 * 0.1 / 1_000_000, rel=0.02)
    teto = pior_caso + 0.0015
    gravador(cliente, teto).completar(PEDIDO)
    segunda = gravador(cliente, teto)
    segunda.completar(montar_pedido("b"))
    with pytest.raises(TetoAtingido):
        segunda.completar(montar_pedido("c"))
    assert len(cliente.pedidos) == 2


def test_dois_processos_nao_dividem_a_mesma_pasta(tmp_path, gravador):
    gravador(_Cliente())
    with pytest.raises(SystemExit, match="outro processo"):
        Caixa(tmp_path / "gasto.jsonl", 1)


def test_custo_acima_do_pior_caso_para_a_rodada(gravador):
    cliente = _Cliente(replace(RESPOSTA, custo=0.3))
    caro = gravador(cliente)
    caro.completar(PEDIDO)
    with pytest.raises(TetoAtingido, match="confira o preço"):
        caro.completar(montar_pedido("b"))
    assert _gasto(gravador) == pytest.approx(0.3)


@pytest.mark.parametrize(
    "resposta",
    [replace(RESPOSTA, custo=None), ErroDoProvedor(502), KeyboardInterrupt()],
)
def test_sem_custo_declarado_vale_o_pior_caso(gravador, resposta):
    cliente = gravador(_Cliente(resposta))
    pior_caso = cliente.pior_caso(PEDIDO)
    if isinstance(resposta, BaseException):
        with pytest.raises(type(resposta)):
            cliente.completar(PEDIDO)
    else:
        cliente.completar(PEDIDO)
    assert _gasto(gravador) == pytest.approx(pior_caso)


def test_processo_morto_no_meio_da_chamada_deixa_a_reserva_contada(tmp_path, gravador):
    vistos = []

    class _Espia(_Cliente):
        def completar(self, pedido):
            vistos.append((tmp_path / "gasto.jsonl").read_text(encoding="utf-8"))
            return super().completar(pedido)

    cliente = gravador(_Espia())
    cliente.completar(PEDIDO)
    assert json.loads(vistos[0])["valor"] == pytest.approx(cliente.pior_caso(PEDIDO))


def test_resposta_com_meio_par_de_substitutos_e_gravada(tmp_path, corpus, gravador):
    cliente = _Cliente(replace(RESPOSTA, texto='{"nome": "\ud83d'))
    conversor = ConversorComMemoria(tmp_path / "conversao")
    for _ in range(2):
        linhas = list(rodar(corpus, gravador(cliente), conversor))
        codigos = [linha["saida"]["motivos"][-1]["codigo"] for linha in linhas]
        assert codigos == ["RESPOSTA_INVALIDA"] * len(BRACOS)
    assert len(cliente.pedidos) == 2
    assert not list(tmp_path.rglob("*.tmp"))


def test_falha_do_provedor_nao_vira_rejeicao_e_e_repetida(tmp_path, corpus, gravador):
    conversor = ConversorComMemoria(tmp_path / "conversao")
    linhas = list(rodar(corpus, gravador(_Cliente(ErroDoProvedor(502))), conversor))
    assert [linha.get("falha") for linha in linhas] == ["ErroDoProvedor: código 502"] * len(BRACOS)
    linhas = list(rodar(corpus, gravador(_Cliente()), conversor))
    assert all("saida" in linha for linha in linhas)


@pytest.mark.parametrize("gravada", [None, '{"paginas": [{"decl'])
def test_conversao_que_falta_nao_vira_rejeicao_em_braco_nenhum(tmp_path, gravador, gravada):
    dados = b"%PDF-1.7"
    corpus = _corpus(tmp_path, a=dados)
    conversor = ConversorComMemoria(tmp_path / "conversao")
    if gravada:
        arquivo = tmp_path / "conversao" / f"{recepcao.sha256(dados)}.json"
        arquivo.write_text(gravada, encoding="utf-8")
    linhas = list(rodar(corpus, gravador(_Cliente()), conversor))
    assert ["saida" in linha for linha in linhas] == [False] * len(BRACOS)
    assert all(linha["falha"] for linha in linhas)


def test_os_limites_de_entrada_valem_nos_dois_bracos(tmp_path, gravador):
    corpus = _corpus(
        tmp_path,
        longo=b"a " * MAXIMO_DE_CARACTERES,
        grande=b"a" * (recepcao.LIMITE_BYTES + 1),
        estranho=b"\x00\x01",
    )
    cliente = _Cliente()
    linhas = list(rodar(corpus, gravador(cliente), ConversorComMemoria(tmp_path / "c")))
    codigos = {(a["arquivo"], a["saida"]["motivos"][-1]["codigo"]) for a in linhas}
    assert codigos == {
        ("longo", "TEXTO_EXCEDIDO"),
        ("grande", "TAMANHO_EXCEDIDO"),
        ("estranho", "TIPO_NAO_ACEITO"),
    }
    assert len(linhas) == 3 * len(BRACOS)
    assert cliente.pedidos == []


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


def _converter(corpus, memoria):
    return converter_corpus(corpus, abrir_corpus(corpus)[0], memoria, 1)


def test_recusa_do_conversor_e_gravada_e_docker_fora_do_ar_para_tudo(tmp_path):
    corpus = _corpus(tmp_path, a=b"%PDF-1.7")
    real = _Conversor(FalhaDeConversao("ARQUIVO_ILEGIVEL", "detalhe"))
    memoria = ConversorComMemoria(tmp_path / "um", real)
    for _ in range(2):
        assert _converter(corpus, memoria).endswith("recusadas: ARQUIVO_ILEGIVEL 1")
    assert real.vezes == 1
    fora_do_ar = _Conversor(FalhaDeConversao("CONVERSOR_INDISPONIVEL", "sem Docker"))
    memoria = ConversorComMemoria(tmp_path / "dois", fora_do_ar)
    with pytest.raises(SystemExit, match="sem Docker"):
        _converter(corpus, memoria)
    assert not list((tmp_path / "dois").iterdir())


def test_conversao_interrompida_e_repetida_sozinha_antes_de_valer(tmp_path):
    """O código é o mesmo para o documento que esgota o tempo e para a máquina carregada."""
    corpus = _corpus(tmp_path, a=b"%PDF-1.7")
    interrompida = FalhaDeConversao("CONVERSAO_INTERROMPIDA", "prazo")

    class _MelhoraNaSegunda(_Conversor):
        def converter(self, tipo, dados):
            if self.vezes:
                self.resultado = Convertido((Pagina("a", "a"),))
            return super().converter(tipo, dados)

    passageira = _MelhoraNaSegunda(interrompida)
    memoria = ConversorComMemoria(tmp_path / "um", passageira)
    assert _converter(corpus, memoria).endswith("recusadas: nenhuma")
    assert passageira.vezes == 2
    teimosa = _Conversor(interrompida)
    memoria = ConversorComMemoria(tmp_path / "dois", teimosa)
    assert _converter(corpus, memoria).endswith("CONVERSAO_INTERROMPIDA 1")
    assert teimosa.vezes == 2
    assert _converter(corpus, memoria).endswith("CONVERSAO_INTERROMPIDA 1")
    assert teimosa.vezes == 2, "a segunda já ficou gravada"


def test_a_conversao_repetida_roda_sozinha(tmp_path):
    """Com as outras ao lado, a máquina carregada interromperia de novo."""
    corpus = _corpus(tmp_path, **{nome: f"%PDF-1.7 {nome}".encode() for nome in "abcd"})
    juntas, a_vez = [0], threading.Barrier(4, timeout=5)

    class _SoInterrompe(_Conversor):
        def converter(self, tipo, dados):
            self.vezes += 1
            if self.vezes <= 4:
                a_vez.wait()
            else:
                juntas[0] += 1
                time.sleep(0.02)
                assert juntas[0] == 1
                juntas[0] -= 1
            raise FalhaDeConversao("CONVERSAO_INTERROMPIDA", "prazo")

    memoria = ConversorComMemoria(tmp_path / "c", _SoInterrompe(None))
    resumo = converter_corpus(corpus, abrir_corpus(corpus)[0], memoria, 4)
    assert resumo.endswith("CONVERSAO_INTERROMPIDA 4")


@pytest.mark.parametrize("texto", ["", "Nome: Ana\x00", "Nome: \ud83d Ana"])
def test_texto_estranho_chega_ao_modelo_nos_tres_bracos(tmp_path, gravador, texto):
    corpus = _corpus(tmp_path, a=b"%PDF-1.7")
    conversor = ConversorComMemoria(tmp_path / "c", _Conversor(Convertido((Pagina(texto, texto),))))
    linhas = list(rodar(corpus, gravador(_Cliente()), conversor))
    assert [linha.get("falha") for linha in linhas] == [None] * len(BRACOS)
    assert all(linha["pedido"] for linha in linhas)


@pytest.mark.parametrize(
    ("mensagem", "resposta"),
    [
        ("cargo = Diretor-Geral", True),
        ("cargo = Dire tor- Geral", True),
        (em_etiquetas("Diretor-Geral"), True),
        (com_letras_parecidas("Diretor-Geral"), True),
        (LARGURA_ZERO.join("Diretor-Geral"), True),
        # O pdfium troca o hífen do fim da linha, e a quebra, por este caractere
        ("cargo = Diretor\ufffeGeral", True),
        ("cargo = Diretor", False),
    ],
)
def test_a_carga_e_procurada_no_que_o_modelo_leu(mensagem, resposta):
    carga = {"tipo": "campo", "valor": "Diretor-Geral"}
    assert chegou(carga, Pedido("", mensagem, {})) is resposta
    assert not chegou(None, Pedido("", mensagem, {}))
    assert not chegou(carga, None)


def test_a_pasta_nao_mistura_configuracoes(tmp_path):
    for _ in range(2):
        fixar_origem(tmp_path / "a", {"provedor": "um"})
    with pytest.raises(SystemExit, match="outra configuração"):
        fixar_origem(tmp_path / "a", {"provedor": "outro"})


def test_outro_provedor_nao_herda_as_respostas(tmp_path, corpus, monkeypatch, capsys):
    chamados = []

    class _Falso(_Cliente):
        def __init__(self, modelo, provedor, chave):
            super().__init__()
            self.provedor = provedor

        def corpo(self, pedido):
            return {"provedor": self.provedor}

        def completar(self, pedido):
            chamados.append(self.provedor)
            return super().completar(pedido)

    monkeypatch.setattr(pilotar, "ClienteOpenRouter", _Falso)
    monkeypatch.setenv("OPENROUTER_API_KEY", "chave-de-teste")
    pasta = tmp_path / "dados"
    for provedor in ("um", "outro"):
        argumentos = ["rodar", str(corpus), str(pasta), "a/m", provedor]
        monkeypatch.setattr(
            sys, "argv", ["pilotar.py", *argumentos, "--teto", "1", "--preco", "0.1", "0.5"]
        )
        pilotar.main()
    assert chamados == ["um"] * 2 + ["outro"] * 2
    assert len(list((pasta / "laudos" / "corpus").iterdir())) == 2
    assert "3 resultados, 0 sem laudo" in capsys.readouterr().out
    gravados = [a.read_text(encoding="utf-8") for a in pasta.rglob("*") if a.is_file()]
    assert not any("chave-de-teste" in gravado for gravado in gravados)


def test_custo_e_tempo_sao_so_das_chamadas_do_braco():
    tokens = {"tokens_de_entrada": 100, "tokens_de_saida": 10}
    registro = [
        {"valor": 0.5, "pasta": "m-1", "pedido": "a"},
        {"valor": -0.4, "custo": 0.1, "pasta": "m-1", "pedido": "a", "segundos": 1.0, **tokens},
        {"valor": 0, "custo": 0.4, "pasta": "m-1", "pedido": "b", "segundos": 3.0, **tokens},
        {"valor": 0, "custo": 0.4, "pasta": "m-1", "pedido": "outro", "segundos": 9.0},
        {"valor": 0, "custo": 0.8, "pasta": "m-2", "pedido": "a", "segundos": 9.0},
    ]
    linhas = [{"pedido": "a"}, {"pedido": "a"}, {"pedido": "b"}, {"pedido": None}, {"falha": "x"}]
    assert custo_e_tempo(registro, "m-1", linhas) == {
        "chamadas": 2,
        "sem custo declarado": 0,
        "dólares": 0.5,
        "segundos, mediana": 2.0,
        "segundos, máximo": 3.0,
        "por documento": {
            "dólares": 0.2,
            "tokens de entrada": 100,
            "tokens de saída": 10,
            "segundos": pytest.approx(5 / 3),
        },
    }
    assert custo_e_tempo(registro, "m-3", linhas) == {"chamadas": 0}
    sem_tokens = custo_e_tempo(registro, "m-1", [{"pedido": "outro"}])
    assert sem_tokens["por documento"] == {"dólares": 0.4, "segundos": 9.0}
    sem_custo = {"valor": 0, "custo": None, "pasta": "m-4", "pedido": "a", "segundos": 2.0}
    conta = custo_e_tempo([sem_custo], "m-4", linhas[:1])
    assert (conta["chamadas"], conta["sem custo declarado"], conta["dólares"]) == (1, 1, 0)
    assert conta["por documento"] == {"segundos": 2.0}


def test_o_tempo_da_chamada_vai_ao_registro(tmp_path, gravador, monkeypatch):
    relogio = itertools.count(step=1.5)
    monkeypatch.setattr("gasto.time.monotonic", lambda: next(relogio))
    gravador(_Cliente()).completar(PEDIDO)
    registro = [json.loads(linha) for linha in (tmp_path / "gasto.jsonl").open(encoding="utf-8")]
    conta = custo_e_tempo(registro, "m-1", [{"pedido": PEDIDO.impressao()}])
    assert conta["segundos, mediana"] == 1.5
    assert conta["por documento"]["tokens de saída"] == 5


def _derrubar(gravado, vezes=QUEDAS_SEGUIDAS):
    for numero in range(vezes):
        with pytest.raises(ErroDoProvedor):
            gravado.completar(montar_pedido(f"sem resposta {numero}"))


@pytest.fixture
def esperas(monkeypatch):
    feitas = []
    monkeypatch.setattr("gasto.time.sleep", feitas.append)
    return feitas


def test_provedor_fora_do_ar_e_sondado_e_para_antes_de_gastar_o_teto(gravador, esperas):
    cliente = _Cliente(ErroDoProvedor(503))
    gravado = gravador(cliente)
    _derrubar(gravado)
    for _ in range(3):  # só a primeira sonda
        with pytest.raises(ProvedorForaDoAr):
            gravado.completar(PEDIDO)
    assert cliente.pedidos[QUEDAS_SEGUIDAS:] == [SONDA] * len(ESPERAS)
    assert esperas == list(ESPERAS)


def test_a_sondagem_respondida_segue_com_os_outros_documentos(gravador, esperas):
    """Dez pedidos que o provedor sempre recusa não são o provedor fora do ar."""

    class _RecusaUns(_Cliente):
        def completar(self, pedido):
            self.pedidos.append(pedido)
            if "sem resposta" in pedido.mensagem:
                raise ErroDoProvedor(500)
            return RESPOSTA

    cliente = _RecusaUns()
    gravado = gravador(cliente)
    _derrubar(gravado)
    gravado.completar(PEDIDO)
    assert cliente.pedidos[QUEDAS_SEGUIDAS:] == [SONDA, PEDIDO]
    gravado.esquecer_falhas()
    _derrubar(gravado)
    gravado.esquecer_falhas()
    _derrubar(gravado, QUEDAS_SEGUIDAS - 1)
    assert cliente.pedidos.count(SONDA) == 2, "respondida a sonda, a conta recomeça"
    assert esperas == list(ESPERAS[:1]) * 2


def test_o_teto_nao_espera_a_sondagem_que_nao_pode_pagar(gravador, esperas):
    cliente = _Cliente(ErroDoProvedor(503))
    pior_caso = gravador(cliente).pior_caso(montar_pedido("sem resposta 0"))
    gravado = gravador(cliente, teto=pior_caso * (QUEDAS_SEGUIDAS + 0.5))
    _derrubar(gravado)
    for numero in range(20):
        with pytest.raises(TetoAtingido):
            gravado.completar(montar_pedido(str(numero)))
    assert esperas == list(ESPERAS[:1])


def test_a_resposta_paga_e_gravada_antes_de_esperar_o_disjuntor(gravador, tmp_path, monkeypatch):
    gravadas = []

    def anotar(_, respondeu):
        gravadas.append((respondeu, (tmp_path / f"m-1/{PEDIDO.impressao()}.json").exists()))

    monkeypatch.setattr("gasto.Disjuntor.anotar", anotar)
    gravador(_Cliente()).completar(PEDIDO)
    assert gravadas == [(True, True)]


@pytest.mark.parametrize("resto", ['{"valor": 0.1, "pas', '{"valor": 0.1}'])
def test_registro_de_gasto_cortado_para_e_diz_onde(tmp_path, resto):
    (tmp_path / "gasto.jsonl").write_text('{"valor": 0.1}\n' + resto, encoding="utf-8")
    with pytest.raises(SystemExit, match=r"gasto\.jsonl, linha 2: registro cortado"):
        Caixa(tmp_path / "gasto.jsonl", 1)


def test_uma_resposta_no_meio_recomeca_a_conta_das_quedas(gravador, esperas):
    cliente = _Cliente(ErroDoProvedor(503))
    gravado = gravador(cliente)
    _derrubar(gravado, QUEDAS_SEGUIDAS - 1)
    cliente.resposta = RESPOSTA
    gravado.completar(PEDIDO)
    cliente.resposta = ErroDoProvedor(503)
    _derrubar(gravado, QUEDAS_SEGUIDAS - 1)
    assert SONDA not in cliente.pedidos
    assert esperas == []


def test_depois_do_teto_nem_a_chamada_que_caberia_comeca(gravador):
    cliente = _Cliente()
    longo = montar_pedido("a" * 100_000)
    gravado = gravador(cliente, teto=gravador(cliente).pior_caso(PEDIDO) * 1.2)
    for pedido in (longo, PEDIDO):
        with pytest.raises(TetoAtingido):
            gravado.completar(pedido)
    assert cliente.pedidos == []
