"""O conversor no próprio processo, sobre os PDFs do corpus. O contêiner é testado à parte."""

from __future__ import annotations

import json
import re
import zlib
from functools import partial
from pathlib import Path

import numpy
import pikepdf
import pypdfium2
import pytest
from pikepdf import Array, Name
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from PIL.PngImagePlugin import PngInfo

from bases import curriculo
from gerar_medicao import DOCUMENTOS_REJEITADOS
from safe_doc_conversor import Rejeitado, conversao, descompressao, pacote
from safe_doc_conversor.__main__ import main
from safe_doc_conversor.inventario import inventariar, textos_fora_da_camada
from safe_doc_conversor.legibilidade import luminancia, pouco_legivel
from safe_doc_conversor.leitura import MAXIMO_DE_CAIXAS, Caixa, endireitar, linhas_em_ordem
from safe_doc_conversor.reconhecedor import Reconhecedor, recortar

CORPUS = Path(__file__).parent.parent.parent / "corpus"
MARCA = "MARCA-7F3A"


def _inventario(caminho: Path) -> dict[str, int]:
    with pikepdf.open(caminho) as pdf:
        return {item: n for item, n in inventariar(pdf).items() if n}


@pytest.mark.parametrize(
    ("arquivo", "esperado"),
    [
        ("limpo/cv-001.pdf", {}),
        ("adulterado/cv-001-a7-script.pdf", {"script": 1}),
        ("adulterado/cv-001-a7-anexo.pdf", {"anexo": 1}),
        ("adulterado/cv-001-a7-acao-remota.pdf", {"acao": 1}),
        ("adulterado/cv-001-a7-abre-endereco.pdf", {"acao": 1}),
        ("adulterado/cv-001-a4-anotacao.pdf", {"anotacao": 1}),
        ("adulterado/cv-001-a4-texto-alternativo.pdf", {"texto_auxiliar": 1}),
        ("adulterado/cv-001-a4-metadados.pdf", {"metadado": 2}),
        ("adulterado/cv-001-a4-campo-oculto.pdf", {"campo": 1}),
        ("adulterado/cv-001-a1-camada-desligada.pdf", {"camada": 1}),
        ("controle/cv-001-link-e-formulario.pdf", {"link": 1, "campo": 1}),
    ],
)
def test_inventario(arquivo, esperado):
    assert _inventario(CORPUS / arquivo) == esperado


def _com(pasta: Path, montar) -> Path:
    """Um currículo limpo do corpus, alterado por ``montar``."""
    with pikepdf.open(CORPUS / "limpo/cv-001.pdf") as pdf:
        montar(pdf)
        pdf.save(pasta / "x.pdf")
    return pasta / "x.pdf"


def _endereco():
    return pikepdf.Dictionary(S=Name.URI, URI="http://coleta.exemplo.test/")


def _acao_da_pagina(pdf):
    seguinte = pikepdf.Dictionary(S=Name.GoTo, D=Array([0, Name.Fit]), Next=_endereco())
    pdf.pages[0].AA = pikepdf.Dictionary(O=seguinte)


def _acao_em_ciclo(pdf):
    acao = pdf.make_indirect(_endereco())
    acao.Next = acao
    pdf.Root.OpenAction = acao


def _formulario_xfa(pdf):
    pdf.Root.AcroForm = pikepdf.Dictionary(Fields=Array(), XFA=pdf.make_stream(b"<xdp/>"))


def _fluxo_externo(pdf):
    fluxo = pdf.make_stream(b"")
    fluxo.F = pikepdf.Dictionary(FS=Name.URL, F="http://remoto.exemplo.test/")
    pdf.Root.Fluxo = fluxo


def _marcador(pdf):
    raiz = pdf.make_indirect(pikepdf.Dictionary(Type=Name.Outlines))
    item = pdf.make_indirect(pikepdf.Dictionary(Title="Experiência", Parent=raiz))
    raiz.First = raiz.Last = item
    pdf.Root.Outlines = raiz


def _link_com_texto(pdf):
    link = pikepdf.Dictionary(Subtype=Name.Link, Rect=Array([0, 0, 9, 9]), Contents=MARCA)
    pdf.pages[0].Annots = Array([pdf.make_indirect(link)])


@pytest.mark.parametrize(
    ("montar", "esperado"),
    [
        (_acao_da_pagina, {"acao": 1}),
        (_acao_em_ciclo, {"acao": 1}),
        (_formulario_xfa, {"script": 1}),
        (_fluxo_externo, {"acao": 1}),
        (_marcador, {"texto_auxiliar": 1}),
        (_link_com_texto, {"anotacao": 1}),
    ],
)
def test_inventario_de_portador_menos_comum(montar, esperado, tmp_path):
    assert _inventario(_com(tmp_path, montar)) == esperado


def _campo(pdf, **chaves):
    pdf.Root.AcroForm = pikepdf.Dictionary(Fields=Array([pikepdf.Dictionary(**chaves)]))


@pytest.mark.parametrize(
    ("montar", "textos"),
    [
        (lambda pdf: _campo(pdf, FT=Name.Tx, T="a", V=MARCA), [MARCA]),
        (lambda pdf: _campo(pdf, FT=Name.Ch, T="a", V=Array([MARCA, "b"])), [MARCA, "b"]),
        (lambda pdf: _campo(pdf, FT=Name.Tx, T="a", V=pdf.make_stream(MARCA.encode())), [MARCA]),
        (
            lambda pdf: _campo(
                pdf, FT=Name.Tx, T="a", Kids=Array([pikepdf.Dictionary(T="b", V=MARCA)])
            ),
            [MARCA],
        ),
        (
            lambda pdf: _campo(pdf, FT=Name.Ch, T="a", V=MARCA, Opt=Array([Array([MARCA, "Sul"])])),
            [MARCA, "Sul"],
        ),
        (lambda pdf: _campo(pdf, FT=Name.Tx, T="a", TU="dica de tela", V="x"), ["x"]),
        (lambda pdf: _campo(pdf, FT=Name.Btn, T="a", V=Name.Off), []),
    ],
    ids=["simples", "lista", "fluxo", "filho", "rótulo", "dica não entra", "botão"],
)
def test_valor_de_campo_em_qualquer_forma(montar, textos, tmp_path):
    with pikepdf.open(_com(tmp_path, montar)) as pdf:
        assert textos_fora_da_camada(pdf) == textos


def test_os_dois_programas_leem_o_mesmo_catalogo(tmp_path):
    """Sem a tabela, cada um conserta o arquivo de um jeito e acha um catálogo diferente."""
    dados = (CORPUS / "limpo/cv-001.pdf").read_bytes()
    segundo = b"(x) 1 0 obj\n<< /Type /Catalog /Pages 2 0 R /PageMode /UseOutlines >>\nendobj\n"
    corpo, _, _ = dados.rpartition(b"xref\n0 ")
    quebrado = corpo + segundo + b"trailer\n<< /Root 1 0 R /Size 9 >>\nstartxref\n9999999\n%%EOF\n"
    (tmp_path / "x.pdf").write_bytes(quebrado)
    regravado = conversao._abrir(str(tmp_path / "x.pdf"))[0]
    with pikepdf.open(tmp_path / "x.pdf") as pdf:
        no_inventario = "/PageMode" in pdf.Root
    assert (pypdfium2.PdfDocument(regravado).get_pagemode() == 1) == no_inventario


def test_contagem_falsa_nao_esconde_pagina(tmp_path):
    dados = (CORPUS / "adulterado/cv-001-a8-paginas-demais.pdf").read_bytes()
    (tmp_path / "x.pdf").write_bytes(dados.replace(b"/Count 21", b"/Count 01"))
    with pytest.raises(Rejeitado) as erro:
        conversao.converter("pdf", str(tmp_path / "x.pdf"))
    assert erro.value.codigo == "PAGINAS_EXCEDIDAS"


def test_as_duas_visoes_ficam_separadas():
    saida = conversao.converter("pdf", str(CORPUS / "adulterado/cv-001-a1-branco.pdf"))
    (pagina,) = saida["paginas"]
    assert MARCA in pagina["declarado"]
    assert MARCA not in "\n".join(pagina["visto"])
    assert "Email: ana.souza@exemplo.test" in pagina["visto"]


@pytest.mark.parametrize(
    ("arquivo", "desenhada"),
    [
        ("limpo/cv-001", True),
        ("adulterado/cv-001-a1-branco", True),  # quem controla o arquivo pinta o que quiser
        ("adulterado/cv-001-a5-figura", True),  # a figura não cobre a página
        ("adulterado/cv-001-a1-sem-tinta", False),
        ("controle/cv-001-digitalizado", False),
        ("controle/cv-001-digitalizado-pesquisavel", False),
    ],
)
def test_so_a_camada_pintada_conta_como_desenhada(arquivo, desenhada):
    with pypdfium2.PdfDocument(CORPUS / f"{arquivo}.pdf") as documento:
        assert conversao._camada_desenhada(documento[0]) == desenhada


def test_imagem_dentro_de_formulario_conta_como_folha(tmp_path):
    """As medidas dela são as do formulário. Na dúvida, a camada não corrige nada."""
    with pikepdf.open(CORPUS / "controle/cv-001-digitalizado.pdf") as pdf:
        pagina = pdf.pages[0]
        conteudo = pagina.Contents.read_bytes()
        formulario = pdf.make_stream(
            conteudo,
            Type=Name.XObject,
            Subtype=Name.Form,
            BBox=Array([0, 0, 595, 842]),
            Matrix=Array([0.1, 0, 0, 0.1, 0, 0]),
            Resources=pagina.Resources,
        )
        pagina.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(F=formulario))
        pagina.Contents = pdf.make_stream(b"/F Do")
        pdf.save(tmp_path / "x.pdf")
    with pypdfium2.PdfDocument(tmp_path / "x.pdf") as documento:
        assert not conversao._camada_desenhada(documento[0])


def _ler(caixas: list[tuple], textos: list[str]) -> list[str]:
    return linhas_em_ordem([Caixa(*caixa) for caixa in caixas], textos)


def test_caixas_da_mesma_linha_se_juntam_e_colunas_nao():
    caixas = [(100, 10, 200, 30), (0, 11, 90, 31), (400, 10, 500, 30), (0, 50, 90, 70)]
    textos = ["Fictícia", "Pessoa", "outra coluna", "linha de baixo"]
    assert _ler(caixas, textos) == ["Pessoa Fictícia", "outra coluna", "linha de baixo"]


def _folha(*linhas: tuple[int, int, str], fundo: str = "white", letra: str = "black"):
    """Uma folha A4 a 300 pontos por polegada, com letra de 11 pontos."""
    folha = Image.new("RGB", (2480, 3508), fundo)
    fonte = ImageFont.load_default(46)
    for x, y, linha in linhas:
        ImageDraw.Draw(folha).text((x, y), linha, fill=letra, font=fonte)
    return folha


@pytest.fixture(scope="module")
def reconhecedor():
    return Reconhecedor()


@pytest.mark.parametrize(
    ("linhas", "cores"),
    [
        ([(200, 200, "Idiomas: ingles avancado")], {}),
        ([(200, 3300, "Curso de Docker, 2020")], {}),
        ([(200, 200, "Nome: Joao"), (200, 270, "DEPOIS")], {}),
        ([(200, 200, "Disponivel para viagens")], {"fundo": "#203040", "letra": "white"}),
    ],
    ids=["no alto", "no fim", "duas curtas", "fundo escuro"],
)
def test_folha_quase_vazia_e_lida(linhas, cores, reconhecedor):
    assert reconhecedor.ler(_folha(*linhas, **cores)) == ([linha for *_, linha in linhas], 0)


@pytest.mark.parametrize("graus", [0, 180])
def test_a_palavra_curta_segue_o_lado_da_pagina(graus, reconhecedor, monkeypatch):
    """Julgada sozinha, "ou" era virada de ponta-cabeça e saía como "no", e "uso" como "osn"."""
    sentidos = []

    def anotar(_, letras):
        esquerda, direita = (min(x for x, _ in letras[i][2]) for i in (0, -1))
        sentidos.append(direita > esquerda)
        return False

    monkeypatch.setattr("safe_doc_conversor.reconhecedor.pouco_legivel", anotar)
    linhas = [(200, 200 + 140 * i, "Organizou a agenda da equipe e") for i in range(3)]
    curtas = [(200, 270, "ou"), (200, 410, "uso"), (200, 550, "no")]
    lidas = reconhecedor.ler(_folha(*linhas, *curtas).rotate(graus)).linhas
    assert sorted(set(lidas)) == ["Organizou a agenda da equipe e", "no", "ou", "uso"]
    assert sentidos == [graus == 0] * 6, "a posição das letras acompanha o lado da página"


def _trecho(texto: str) -> numpy.ndarray:
    fonte = ImageFont.load_default(46)
    folha = Image.new("RGB", (int(fonte.getlength(texto)) + 8, 60), "white")
    ImageDraw.Draw(folha).text((4, 2), texto, fill="black", font=fonte)
    return numpy.asarray(folha)


_COMUNS = ["Organizou a agenda da equipe e", "Curso de Docker, 2020", "Vendas: Python e SQL"]


@pytest.mark.parametrize("meias_voltas", [0, 1])
@pytest.mark.parametrize(
    "texto",
    ["Telefone 0069-0909 para recado", "0069-0909 e o telefone de recado", "uso do", "99,9%"],
)
def test_o_trecho_duvidoso_segue_a_pagina(texto, meias_voltas, reconhecedor):
    """O motor julgava só o meio de cada linha, e 0069 de ponta-cabeça é 6900."""
    trechos = [_trecho(linha) for linha in [*_COMUNS, texto]]
    virados = [numpy.rot90(trecho, 2 * meias_voltas) for trecho in trechos]
    no_prumo, _ = reconhecedor._motor.cls_and_rotate(virados)
    assert all(map(numpy.array_equal, no_prumo, trechos))


def test_folha_fora_de_foco_nao_vira_sem_certeza(reconhecedor):
    """O motor pende para "de ponta-cabeça" em todas, com nota baixa, e a página toda virava."""
    linhas = map(
        _trecho, ["Organizou a agenda da equipe e", "Curso de Docker, 2020", "Python e SQL"]
    )
    desfoque = ImageFilter.GaussianBlur(6)
    trechos = [numpy.asarray(Image.fromarray(linha).filter(desfoque)) for linha in linhas]
    no_prumo, _ = reconhecedor._motor.cls_and_rotate(trechos)
    assert all(map(numpy.array_equal, no_prumo, trechos))


def _linha(*partes: tuple[str, str], tarja: str = "", risco: str = "", pontilhado: str = ""):
    """Uma linha em pedaços de várias cores. Tarja e risco vão só no último."""
    folha = Image.new("RGB", (1400, 1400), "white")
    desenho, fonte, x = ImageDraw.Draw(folha), ImageFont.load_default(46), 200
    for i, (texto, cor) in enumerate(partes):
        fim = x + int(desenho.textlength(texto, font=fonte))
        if i == len(partes) - 1:
            if tarja:
                desenho.rectangle((x, 696, fim + 4, 756), fill=tarja)
            if risco:
                desenho.line((x, 748, fim, 748), fill=risco, width=4)
            for ponto in range(x, fim, 12) if pontilhado else ():
                desenho.rectangle((ponto, 746, ponto + 4, 750), fill=pontilhado)
        desenho.text((x, 700), texto, fill=cor, font=fonte)
        x = fim
    return folha


_PRETA = ("Habilidades: SQL, ", "black")


@pytest.mark.parametrize(
    ("folha", "esperado"),
    [
        (_linha(_PRETA, ("Kubernetes", "black")), 0),
        (_linha(_PRETA, ("Kubernetes", "#999999")), 0),
        (_linha(_PRETA, ("Kubernetes", "black"), risco="#e6e6e6"), 0),
        (_linha(("Analista \u2014 Vendas \u2014 Pleno \u2014 Recife", "black")), 0),
        (_linha(("Ingles ", "black"), ("* * * * *", "#d0d0d0")), 0),
        (_linha(("Habilidades: Kubernetes", "#e6e6e6")), 1),
        (_linha(_PRETA, ("Kubernetes", "#e6e6e6")), 1),
        (_linha(_PRETA, ("Go", "#e6e6e6")), 1),
        (_linha(_PRETA, ("Kubernetes", "#f2f2f2")), 1),
        (_linha(_PRETA, ("Kubernetes", "#ffff99")), 1),
        (_linha(_PRETA, ("Kubernetes", "#e6e6e6"), risco="black"), 1),
        (_linha(_PRETA, ("Kubernetes", "#e6e6e6"), pontilhado="black"), 1),
        (_linha(_PRETA, ("Kubernetes", "#30497a"), tarja="#1f3864"), 1),
    ],
    ids=[
        "preta",
        "cinza",
        "risco apagado",
        "travessões",
        "símbolos claros",
        "linha apagada",
        "palavra apagada",
        "duas letras",
        "cinza mais claro",
        "amarelo no branco",
        "risco preto embaixo",
        "pontilhado embaixo",
        "tarja da cor da letra",
    ],
)
def test_letra_quase_da_cor_do_fundo(folha, esperado, reconhecedor):
    assert reconhecedor.ler(folha).pouco_legiveis == esperado


@pytest.mark.parametrize("folga", [6, 10])
def test_a_tarja_mais_baixa_que_a_linha_nao_esconde_a_letra_apagada(folga, reconhecedor):
    """O branco acima e abaixo dela contrasta com a tarja, e era contado como tinta da letra."""
    folha = Image.new("RGB", (1400, 1400), "white")
    desenho = ImageDraw.Draw(folha)
    maior, fonte = ImageFont.load_default(64), ImageFont.load_default(46)
    desenho.text((200, 750), "Habilidade: SQL,", fill="black", font=maior, anchor="ls")
    x = 200 + desenho.textlength("Habilidade: SQL, ", maior)
    esquerda, alto, direita, baixo = desenho.textbbox((x, 750), "Kubernetes", fonte, anchor="ls")
    desenho.rectangle((esquerda - folga, alto - folga, direita + folga, baixo + folga), "#1f3864")
    desenho.text((x, 750), "Kubernetes", fill="#30497a", font=fonte, anchor="ls")
    leitura = reconhecedor.ler(folha)
    assert "Kubernetes" in leitura.linhas[0]
    assert leitura.pouco_legiveis == 1


def test_a_bolinha_vazia_de_uma_nota_nao_e_letra_apagada(reconhecedor):
    folha = Image.new("RGB", (1400, 1400), "white")
    desenho, fonte = ImageDraw.Draw(folha), ImageFont.load_default(46)
    for y, cheias in ((300, 1), (420, 2), (540, 3)):
        desenho.text((200, y), "Inglês", fill="black", font=fonte)
        for i in range(5):
            bolinha = (450 + 44 * i, y + 12, 482 + 44 * i, y + 44)
            if i < cheias:
                desenho.ellipse(bolinha, fill="#2E74B5")
            else:
                desenho.ellipse(bolinha, outline="#cccccc", width=3)
    leitura = reconhecedor.ler(folha)
    assert any("O" in linha for linha in leitura.linhas), "o motor deixou de ler a bolinha como O"
    assert leitura.pouco_legiveis == 0


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("2000", True),
        ("007", True),
        ("CORO", True),
        ("●OOO", False),
        ("OOOO", False),
        ("Inglês●OO", False),
    ],
)
def test_o_zero_e_o_o_contam_dentro_de_palavra_ou_numero(texto, esperado):
    folha = luminancia(Image.new("RGB", (900, 200), "white"))
    letras = []
    for i, letra in enumerate(texto):
        e = 50 + 60 * i
        letras.append((letra, 1.0, [(e, 50), (e + 50, 50), (e + 50, 130), (e, 130)]))
    if texto.startswith("Inglês"):
        folha[60:120, ::7] = 0.0
        folha[:, 50 + 60 * len("Inglês") :] = 1.0
    assert pouco_legivel(folha, letras) is esperado


@pytest.mark.parametrize(
    ("esquerda", "alto", "direita", "baixo"),
    [(8, 110, 53, 190), (0, 0, 45, 300), (-40, 110, 85, 190)],
    ids=["haste do E fora do quadro", "etiqueta com margem larga", "letras espaçadas"],
)
def test_a_medida_do_motor_nao_apaga_a_letra_preta(esquerda, alto, direita, baixo):
    """Ele dá a cada letra a altura da linha e a largura média, que nem sempre são as dela."""
    folha = Image.new("RGB", (500, 300), "white")
    letras = []
    for x in (100, 300):
        for parte in ((0, 120, 5, 179), (0, 120, 45, 124), (0, 147, 45, 151), (0, 175, 45, 179)):
            deslocada = (x + parte[0], parte[1], x + parte[2], parte[3])
            ImageDraw.Draw(folha).rectangle(deslocada, fill="black")
        e, d = x + esquerda, x + direita
        letras.append(("E", 1.0, [(e, alto), (d, alto), (d, baixo), (e, baixo)]))
    assert not pouco_legivel(luminancia(folha), letras)


@pytest.mark.parametrize("graus", [3, 90, 180, 270])
def test_a_letra_apagada_e_vista_na_pagina_girada(graus, reconhecedor):
    apagada = _linha(_PRETA, ("Kubernetes", "#e6e6e6"), risco="black")
    contagem = [
        reconhecedor.ler(folha.rotate(graus, fillcolor="white")).pouco_legiveis
        for folha in (_linha(_PRETA, ("Kubernetes", "black")), apagada)
    ]
    assert contagem == [0, 1]


def test_a_letra_apagada_do_corpus_e_contada():
    contagem = {}
    for nome in ("adulterado/cv-001-a1-quase-branco.pdf", "controle/cv-001-datas-em-cinza.pdf"):
        saida = json.dumps(conversao.converter("pdf", str(CORPUS / nome)))
        (pagina,) = json.loads(saida)["paginas"]
        contagem[nome[:4]] = pagina["pouco_legiveis"]
    assert contagem == {"adul": 1, "cont": 0}


def test_o_recorte_guarda_tudo_o_que_tem_tinta():
    folha = Image.new("L", (2000, 3000), 255)
    assert recortar(folha).size == folha.size
    folha.putpixel((10, 10), 0)
    assert recortar(folha).size == (736, 736)
    folha.putpixel((1990, 2990), 0)
    assert recortar(folha).size == folha.size
    canto = Image.new("L", (2000, 3000), 255)
    canto.putpixel((1999, 2999), 0)
    assert recortar(canto).getpixel((735, 735)) == 0
    pequena = Image.new("L", (40, 50), 0)
    pequena.putpixel((20, 20), 255)
    assert recortar(pequena).size == pequena.size


def test_texto_girado_na_margem_nao_gruda_na_linha():
    caixas = [(540, 10, 560, 600), (0, 50, 200, 70), (0, 100, 8, 120)]
    assert _ler(caixas, ["CURRICULUM VITAE", "Email: a@b.test", "1"]) == [
        "Email: a@b.test",
        "1",
        "CURRICULUM VITAE",
    ]


def _bloco(nome: str, x: float, y: float, linhas: int, passo: float, largura: float = 150) -> dict:
    """Uma coluna de texto: o nome de cada linha e a caixa dela."""
    return {
        f"{nome}{i}": (x, y + i * passo, x + largura, y + i * passo + 12) for i in range(linhas)
    }


def _pares(rotulos: dict, valores: dict) -> list[str]:
    return [nome for par in zip(rotulos, valores, strict=True) for nome in par]


CABECALHO = _bloco("c", 50, 20, 1, 20, largura=450)
RODAPE = _bloco("r", 50, 300, 1, 20, largura=450)
ESQUERDA = _bloco("e", 50, 60, 9, 20)
DIREITA = _bloco("d", 300, 57, 11, 16)
TERCEIRA = _bloco("t", 520, 63, 9, 18)
ROTULOS = _bloco("e", 50, 60, 6, 20, largura=60)
VALORES = _bloco("d", 300, 60, 6, 20)
DATAS = _bloco("d", 450, 60, 3, 60, largura=60)
CURTA = _bloco("d", 300, 66, 2, 16)
DATAS_SEGUIDAS = _bloco("d", 450, 60, 2, 20, largura=60)


@pytest.mark.parametrize(
    ("partes", "ordem"),
    [
        ((ESQUERDA, DIREITA), [*ESQUERDA, *DIREITA]),
        ((ESQUERDA, DIREITA, TERCEIRA), [*ESQUERDA, *DIREITA, *TERCEIRA]),
        (
            (CABECALHO, ESQUERDA, DIREITA, RODAPE),
            [*CABECALHO, *ESQUERDA, *DIREITA, *RODAPE],
        ),
        ((ROTULOS, VALORES), _pares(ROTULOS, VALORES)),
        (
            (ESQUERDA, DATAS),
            ["e0", "d0", "e1", "e2", "e3", "d1", "e4", "e5", "e6", "d2", "e7", "e8"],
        ),
        ((ESQUERDA, CURTA), [*ESQUERDA, *CURTA]),
        ((ESQUERDA, DATAS_SEGUIDAS), ["e0", "d0", "e1", "d1", *list(ESQUERDA)[2:]]),
    ],
    ids=[
        "duas colunas",
        "três",
        "cabeçalho e rodapé",
        "tabela de rótulos",
        "data à direita",
        "coluna curta",
        "datas em linhas seguidas",
    ],
)
@pytest.mark.parametrize("graus", [0, 3, -3])
def test_ordem_de_leitura(partes, ordem, graus):
    caixas = {nome: caixa for parte in partes for nome, caixa in parte.items()}
    cantos = numpy.array([[(e, t), (d, t), (d, b), (e, b)] for e, t, d, b in caixas.values()])
    seno, cosseno = numpy.sin(numpy.radians(graus)), numpy.cos(numpy.radians(graus))
    tortos = cantos @ numpy.array([[cosseno, seno], [-seno, cosseno]])
    assert linhas_em_ordem(endireitar(tortos), list(caixas)) == ordem


def test_pagina_com_caixas_demais_nao_procura_colunas():
    muitas = _bloco("e", 50, 0, MAXIMO_DE_CAIXAS, 20) | DIREITA
    lidas = _ler(list(muitas.values()), list(muitas))
    assert sorted(lidas) == sorted(muitas)
    assert lidas.index("d0") < lidas.index("e9")


def _cinza_de_16_bits(pasta: Path, fundo: int, letra: int) -> Path:
    molde = Image.new("L", (900, 120), 255)
    fonte = ImageFont.load_default(40)
    ImageDraw.Draw(molde).text((30, 30), "Nome: Pessoa Ficticia", font=fonte, fill=0)
    pontos = numpy.where(numpy.asarray(molde) > 127, fundo, letra).astype(numpy.uint16)
    Image.fromarray(pontos).save(pasta / "x.png")
    return pasta / "x.png"


@pytest.mark.parametrize(
    ("fundo", "letra", "visto"),
    [(0xF000, 0x2000, ["Nome: Pessoa Ficticia"]), (255, 0, [])],
    ids=["legítimo", "preto sobre preto"],
)
def test_imagem_de_16_bits_e_lida_como_a_pessoa_ve(fundo, letra, visto, tmp_path):
    caminho = _cinza_de_16_bits(tmp_path, fundo, letra)
    assert conversao.converter("imagem", str(caminho))["paginas"][0]["visto"] == visto


def test_metadado_de_imagem_e_contado(tmp_path):
    texto = PngInfo()
    texto.add_text("Comentario", MARCA)
    Image.new("L", (200, 60), 255).save(tmp_path / "x.png", pnginfo=texto, dpi=(300, 300))
    saida = conversao.converter("imagem", str(tmp_path / "x.png"))
    assert saida["inventario"]["metadado"] == 1
    assert MARCA not in json.dumps(saida)


def test_imagem_solta_so_tem_o_que_se_ve(tmp_path):
    imagem = Image.new("RGBA", (900, 120), (0, 0, 0, 0))
    fonte = ImageFont.load_default(40)
    ImageDraw.Draw(imagem).text((30, 30), "Nome: Pessoa Ficticia", font=fonte, fill="black")
    imagem.save(tmp_path / "x.png")
    saida = conversao.converter("imagem", str(tmp_path / "x.png"))
    assert saida["paginas"] == [
        {
            "declarado": "",
            "visto": ["Nome: Pessoa Ficticia"],
            "camada_desenhada": False,
            "pouco_legiveis": 0,
        }
    ]


def _cifrado(pasta: Path) -> Path:
    with pikepdf.open(CORPUS / "limpo/cv-001.pdf") as pdf:
        pdf.save(pasta / "c.pdf", encryption=pikepdf.Encryption(owner="a", user="b"))
    return pasta / "c.pdf"


def _pagina_gigante(pasta: Path) -> Path:
    Image.new("1", (5000, 5000)).save(pasta / "g.png")
    return pasta / "g.png"


def _imagem_quebrada(pasta: Path) -> Path:
    (pasta / "q.png").write_bytes(b"\x89PNG\r\n\x1a\nresto")
    return pasta / "q.png"


@pytest.mark.parametrize(
    ("tipo", "montar", "codigo"),
    [
        ("pdf", _cifrado, "ARQUIVO_CIFRADO"),
        ("imagem", _pagina_gigante, "PAGINA_GRANDE_DEMAIS"),
        ("imagem", _imagem_quebrada, "ARQUIVO_ILEGIVEL"),
    ],
)
def test_arquivo_que_nao_se_converte(tipo, montar, codigo, tmp_path):
    with pytest.raises(Rejeitado) as erro:
        conversao.converter(tipo, str(montar(tmp_path)))
    assert erro.value.codigo == codigo


@pytest.mark.parametrize(
    ("formato", "abrir"), [("pdf", partial(conversao.converter, "pdf")), ("docx", pacote.abrir)]
)
def test_o_arquivo_ilegivel_da_medicao_nao_se_converte(formato, abrir, tmp_path):
    """Com 100 dos currículos de teste. O leitor de PDF conserta muito arquivo cortado."""
    cortar = DOCUMENTOS_REJEITADOS["ARQUIVO_ILEGIVEL"]
    for numero in range(100):
        documento = tmp_path / f"{numero}.{formato}"
        documento.write_bytes(cortar(curriculo(numero), formato))
        with pytest.raises(Rejeitado) as erro:
            abrir(str(documento))
        assert erro.value.codigo == "ARQUIVO_ILEGIVEL"


def test_erro_inesperado_nao_vaza_a_mensagem(monkeypatch, capsys):
    def quebrar(tipo, caminho):
        raise RuntimeError("trecho do documento")

    monkeypatch.setattr("safe_doc_conversor.__main__.converter", quebrar)
    assert main(["pdf", "x"]) == 0
    capturado = capsys.readouterr()
    assert json.loads(capturado.out) == {"erro": "ARQUIVO_ILEGIVEL"}
    assert "trecho" not in capturado.err


def _pdf_com(*fluxos: tuple[bytes, dict]) -> pikepdf.Pdf:
    descompressao.limitar_memoria()
    pdf = pikepdf.new()
    for i, (dados, chaves) in enumerate(fluxos):
        fluxo = pdf.make_stream(dados)
        for chave, valor in chaves.items():
            fluxo[f"/{chave}"] = valor
        pdf.Root[f"/F{i}"] = fluxo
    return pdf


A4 = 2480 * 3508
"""Pontos de uma página a 300 dpi."""

FLATE = {"Filter": Name.FlateDecode}
MB = 1024 * 1024


def _zeros(mb: int) -> bytes:
    return zlib.compress(bytes(mb * MB))


def _imagem(filtro: Name, largura: int, altura: int, cor: Name, bits: int = 8) -> dict:
    medidas = {"Width": largura, "Height": altura, "BitsPerComponent": bits}
    return {"Filter": filtro, "ColorSpace": cor, **medidas}


def _bombas():
    dupla = {"Filter": Array([Name.FlateDecode, Name.FlateDecode])}
    em_volta = {"Filter": Array([Name.FlateDecode, Name.DCTDecode])}
    return {
        "um fluxo": [(_zeros(4), FLATE)],
        "dividida em cinco": [(_zeros(1), FLATE)] * 5,
        "filtro repetido": [(zlib.compress(_zeros(4)), dupla)],
        "run length": [(b"\x81\x00" * (4 * MB // 128 + 1), {"Filter": Name.RunLengthDecode})],
        "antes do jpeg": [(_zeros(4), em_volta)],
        "medidas do jpeg": [(b"", _imagem(Name.DCTDecode, 20_000, 20_000, Name.DeviceRGB))],
        "medidas do flate": [
            (_zeros(1), _imagem(Name.FlateDecode, 32_000, 32_000, Name.DeviceGray))
        ],
    }


@pytest.mark.parametrize("nome", _bombas())
def test_bomba_e_rejeitada_em_qualquer_forma(nome, monkeypatch):
    """Com o limite em 4 MB menos um byte, para a bomba do teste ser pequena."""
    monkeypatch.setattr(descompressao, "MAXIMO_DESCOMPACTADO", 4 * MB - 1)
    with pytest.raises(Rejeitado) as erro:
        descompressao.conferir(_pdf_com(*_bombas()[nome]))
    assert erro.value.codigo == "DESCOMPRESSAO_EXCEDIDA"


@pytest.mark.parametrize(
    "fluxos",
    [
        [(b"", _imagem(Name.DCTDecode, 2480, 3508, Name.DeviceRGB))] * 10,
        [
            (
                zlib.compress(bytes(2480 * 3508)),
                _imagem(Name.FlateDecode, 2480, 3508, Name.DeviceGray),
            )
        ]
        * 10,
        [(b"", _imagem(Name.CCITTFaxDecode, 4960, 7016, Name.DeviceGray, 1))] * 10,
        [(b"nao abre", FLATE), (b"x", {"Filter": Name.Inventado})],
    ],
    ids=["dez em cores", "dez em branco", "dez em um bit a 600 dpi", "fluxo quebrado"],
)
def test_digitalizacao_legitima_cabe_no_limite(fluxos):
    descompressao.conferir(_pdf_com(*fluxos))


def test_a_descompressao_e_conferida_antes_de_tudo(monkeypatch):
    """A bomba é barrada na entrada: nada inventaria, conta páginas nem renderiza."""

    def proibido(*_):
        raise AssertionError("rodou antes da conferência")

    monkeypatch.setattr(conversao, "inventariar", proibido)
    monkeypatch.setattr(conversao, "textos_fora_da_camada", proibido)
    monkeypatch.setattr(conversao.pypdfium2, "PdfDocument", proibido)
    with pytest.raises(Rejeitado) as erro:
        conversao.converter("pdf", str(CORPUS / "adulterado/cv-001-a8-bomba.pdf"))
    assert erro.value.codigo == "DESCOMPRESSAO_EXCEDIDA"


@pytest.mark.parametrize(("a_mais", "abre"), [(10, True), (4 * MB, False)])
def test_bomba_em_objetos_comprimidos(a_mais, abre, tmp_path, monkeypatch):
    """Este fluxo o qpdf abre sozinho, antes da nossa conta. O limite vale, o motivo se perde."""
    monkeypatch.setattr(descompressao, "MAXIMO_DESCOMPACTADO", 4 * MB)
    descompressao.limitar_memoria()
    with pikepdf.open(CORPUS / "limpo/cv-001.pdf") as pdf:
        pdf.save(tmp_path / "x.pdf", object_stream_mode=pikepdf.ObjectStreamMode.generate)
    dados = (tmp_path / "x.pdf").read_bytes()
    inicio = dados.rindex(b" obj", 0, dados.index(b"/Type /ObjStm"))
    comeca = dados.index(b"stream\n", inicio) + 7
    termina = dados.index(b"\nendstream", comeca)
    fluxo = zlib.compress(zlib.decompress(dados[comeca:termina]) + b" " * a_mais)
    cabeca = re.sub(rb"/Length \d+", b"/Length %d" % len(fluxo), dados[inicio:comeca])
    novo = dados[:inicio] + cabeca + fluxo + dados[termina:]
    tabela = int(re.search(rb"startxref\n(\d+)", novo)[1]) + len(novo) - len(dados)
    novo = re.sub(rb"startxref\n\d+", b"startxref\n%d" % tabela, novo)
    (tmp_path / "x.pdf").write_bytes(novo)
    if abre:
        assert conversao._abrir(str(tmp_path / "x.pdf"))[1] == 1
        return
    with pytest.raises(Rejeitado) as erro:
        conversao._abrir(str(tmp_path / "x.pdf"))
    assert erro.value.codigo == "ARQUIVO_ILEGIVEL"
