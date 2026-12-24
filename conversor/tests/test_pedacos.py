"""O que a pipe tira do DOCX antes do desenho. Só sai coisa inteira.

Em cada caso que rejeita, o LibreOffice esconde no original a "carga" que vem depois do pedaço, e
sem ele a mostraria na página.
"""

from __future__ import annotations

import io
import time
import zipfile
from pathlib import Path

import pytest

import corpus_docx
from corpus_docx import Docx, campo, instrucao, marca_de_campo, paragrafo, trecho
from safe_doc_conversor import Rejeitado, docx, pacote

W = corpus_docx._ESPACOS
ESTRANHO = 'xmlns:x="urn:x"'
DESENHO = (
    'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
    'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" '
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:v="urn:schemas-microsoft-com:vml" '
    'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
)
ABERTO = marca_de_campo("begin") + instrucao("MERGEFIELD x") + marca_de_campo("separate")
CARGA = trecho("carga")
OCULTO = "<w:rPr><w:vanish/></w:rPr>"
RUBY_SEM_BASE = "<w:r><w:ruby><w:rt/></w:ruby></w:r>"
RUBY = "<w:r><w:ruby><w:rubyPr/><w:rt/><w:rubyBase/></w:ruby></w:r>"


def _documento(*corpo: str) -> Docx:
    documento = Docx()
    documento.corpo.append(f"<w:p {ESTRANHO} {DESENHO}>{''.join(corpo)}</w:p>")
    return documento


def _preparado(pasta: Path, documento: Docx) -> pacote.Pacote:
    (pasta / "x.docx").write_bytes(documento.bytes())
    aberto = pacote.abrir(str(pasta / "x.docx"))
    docx.preparar(aberto)
    return aberto


def _pronto(pasta: Path, documento: Docx) -> bytes:
    """O arquivo que vai ao LibreOffice."""
    aberto = _preparado(pasta, documento)
    docx.tirar_formas_ocultas(aberto)
    return aberto.bytes()


def _desenhado(pasta: Path, documento: Docx) -> tuple[str, str]:
    """O corpo que vai ao LibreOffice, e o texto declarado."""
    declarado = docx.texto(_preparado(pasta, documento), 2)[0]
    with zipfile.ZipFile(io.BytesIO(_pronto(pasta, documento))) as novo:
        return novo.read("word/document.xml").decode(), declarado


def _rejeita(pasta: Path, documento: Docx, codigo: str = "ARQUIVO_ILEGIVEL") -> None:
    with pytest.raises(Rejeitado, match=codigo):
        _desenhado(pasta, documento)


def _caixa(dentro: str, estilo: str = "visibility:hidden") -> str:
    texto = f"<w:txbxContent>{paragrafo(dentro)}</w:txbxContent>"
    forma = f'<v:shape style="{estilo}"><v:textbox>{texto}</v:textbox></v:shape>'
    return f"<w:r><w:pict>{forma}</w:pict></w:r>"


# A forma oculta

IMAGEM = (
    "<w:r><w:drawing><wp:inline><wp:docPr{}/><pic:pic><pic:nvPicPr><pic:cNvPr{}/></pic:nvPicPr>"
    "</pic:pic></wp:inline></w:drawing></w:r>"
)


@pytest.mark.parametrize(
    ("forma", "some"),
    [
        (_caixa(CARGA), "v:shape"),
        (_caixa(CARGA, "Display: None"), "v:shape"),
        (IMAGEM.format(' hidden="1"', ""), "w:drawing"),
        (IMAGEM.format("", ' hidden="true"'), "pic:pic"),
    ],
    ids=["visibilidade", "exibicao", "desenho", "imagem"],
)
def test_a_forma_oculta_sai_inteira(tmp_path, forma, some):
    corpo, declarado = _desenhado(tmp_path, _documento(CARGA, forma))
    assert f"<{some}" not in corpo
    assert corpo.count("<w:t") == 1
    assert declarado.count("carga") == forma.count("carga") + 1


@pytest.mark.parametrize(
    "forma",
    [_caixa(CARGA, "visibility:visible"), IMAGEM.format(' hidden="0"', ' hidden="0"')],
    ids=["estilo", "atributo"],
)
def test_a_forma_visivel_fica(tmp_path, forma):
    corpo, _ = _desenhado(tmp_path, _documento(forma))
    assert "<v:shape" in corpo or "<pic:cNvPr" in corpo


@pytest.mark.parametrize(
    "formato",
    [
        '<w:rPr><w:vanish style="display:none"/></w:rPr>',
        '<w:rPr style="visibility:hidden"><w:vanish/></w:rPr>',
        '<w:rPr><w:vanish/><pic:cNvPr hidden="1"/></w:rPr>',
        '<w:rPr><w:vanish/><pic:nvPicPr><pic:cNvPr hidden="1"/></pic:nvPicPr></w:rPr>',
        '<w:rPr><w:vanish/><wp:docPr hidden="1"/></w:rPr>',
    ],
)
def test_o_que_nao_e_forma_nao_se_oculta(tmp_path, formato):
    """Um atributo a mais tirava a formatação que escondia o texto."""
    corpo, _ = _desenhado(tmp_path, _documento(f"<w:r>{formato}<w:t>carga</w:t></w:r>"))
    assert "<w:vanish" in corpo


def test_o_estilo_que_esconde_fica(tmp_path):
    documento = _documento(CARGA)
    oculto = '<w:style w:styleId="a"><w:rPr><w:vanish style="display:none"/></w:rPr></w:style>'
    documento.parte("styles", "styles.xml", f"<w:styles {W}>{oculto}</w:styles>", "text/xml")
    with zipfile.ZipFile(io.BytesIO(_pronto(tmp_path, documento))) as novo:
        assert b"vanish" in novo.read("word/styles.xml")


# O que o pedaço traz

LUGARES = {
    "forma oculta": _caixa,
    "elemento desconhecido": lambda dentro: f"<x:a>{dentro}</x:a>",
    "marca de campo": lambda dentro: campo("PAGE", trecho("7")).replace(
        '"end"/>', f'"end">{dentro}</w:fldChar>'
    ),
}


@pytest.mark.parametrize("onde", LUGARES.values(), ids=LUGARES)
@pytest.mark.parametrize(
    "dentro",
    [ABERTO, marca_de_campo("end"), RUBY_SEM_BASE],
    ids=["campo que abre", "campo que fecha", "ruby sem base"],
)
def test_o_pedaco_que_mexe_no_que_vem_depois_rejeita(tmp_path, onde, dentro):
    _rejeita(tmp_path, _documento(onde(dentro), CARGA))


@pytest.mark.parametrize("onde", list(LUGARES.values())[:2], ids=list(LUGARES)[:2])
def test_o_pedaco_inteiro_sai(tmp_path, onde):
    dentro = trecho("fora") + campo("TITLE", trecho("titulo")) + RUBY
    corpo, _ = _desenhado(tmp_path, _documento(onde(dentro), CARGA))
    assert "carga" in corpo
    assert "fora" not in corpo
    assert "titulo" not in corpo


@pytest.mark.parametrize(
    "aninhado",
    [
        "w:tbl w:tr w:tc w:p w:r w:t",
        "w:sdt w:sdtContent w:smartTag w:hyperlink w:ins w:r",
        "m:oMathPara m:oMath m:r m:t",
        "w:p w:fldSimple",
    ],
)
def test_o_que_e_conteudo_por_si_sai(tmp_path, aninhado):
    for nome in aninhado.split():
        corpo, _ = _desenhado(tmp_path, _documento(CARGA, f"<x:a><{nome}>fora</{nome}></x:a>"))
        assert "carga" in corpo
        assert "fora" not in corpo


@pytest.mark.parametrize("ativo", ["altChunk", "subDoc"])
def test_o_elemento_ativo_sai_com_as_opcoes_dele(tmp_path, ativo):
    documento = _documento(CARGA)
    nome = documento.parte("aFChunk", "pedaco.html", "<html/>", "text/html")
    dentro = "<w:altChunkPr><w:matchSrc/></w:altChunkPr>"
    documento.corpo.append(f'<w:{ativo} r:id="{nome}">{dentro}</w:{ativo}>')
    assert ativo not in _desenhado(tmp_path, documento)[0]


@pytest.mark.parametrize("ativo", ["altChunk", "control", "subDoc"])
@pytest.mark.parametrize(
    "dentro",
    [CARGA, "<w:r/>", "<m:oMath/>", OCULTO, ABERTO, marca_de_campo("end"), RUBY_SEM_BASE],
    ids=["texto", "trecho", "equacao", "formatacao", "campo que abre", "que fecha", "ruby"],
)
def test_o_elemento_ativo_com_algo_dentro_rejeita(tmp_path, ativo, dentro):
    """O formato não o prevê, o LibreOffice o leria, e ele falta também na página do original."""
    documento = _documento(f'<w:r><w:{ativo} r:id="pedaco">{dentro}</w:{ativo}></w:r>')
    _rejeita(tmp_path, documento, "PAGINA_DIVERGENTE")


@pytest.mark.parametrize(
    "embrulho",
    [
        "<w:r><x:a>{}</x:a><w:t>carga</w:t></w:r>",
        '<w:r><w:fldChar w:fldCharType="x">{}</w:fldChar><w:t>carga</w:t></w:r>',
        '<w:r><v:shape style="display:none"><mc:AlternateContent><mc:Choice>{}</mc:Choice>'
        "</mc:AlternateContent></v:shape><w:t>carga</w:t></w:r>",
    ],
    ids=["elemento desconhecido", "marca de campo", "forma oculta"],
)
@pytest.mark.parametrize("formato", [OCULTO, "<w:vanish/>", "<w:vanish>a</w:vanish>"])
def test_a_formatacao_do_vizinho_nao_sai_com_o_pedaco(tmp_path, embrulho, formato):
    _rejeita(tmp_path, _documento(embrulho.format(formato)))


@pytest.mark.parametrize(
    "corpo",
    [
        f"<x:a><w:pPr>{OCULTO}</w:pPr></x:a>{CARGA}",
        "<w:r><w:rPr><x:a><w:vanish/></x:a></w:rPr><w:t>carga</w:t></w:r>",
        "<m:oMath><m:phant><x:a><m:phantPr><m:show m:val='0'/></m:phantPr></x:a><m:e><m:r>"
        "<m:t>carga</m:t></m:r></m:e></m:phant></m:oMath>",
    ],
    ids=["paragrafo", "dentro da formatacao", "equacao"],
)
def test_a_formatacao_num_elemento_desconhecido_rejeita(tmp_path, corpo):
    """O LibreOffice ignora só o elemento, e aplica a formatação que há nele."""
    _rejeita(tmp_path, _documento(corpo))


@pytest.mark.parametrize("letras", ["w:t", "w:instrText", "w:delText"])
@pytest.mark.parametrize("dentro", ["<m:oMath/>", "<w:br/>", "<m:oMath><m:t>a</m:t></m:oMath>"])
def test_elemento_do_formato_dentro_das_letras_rejeita(tmp_path, letras, dentro):
    _rejeita(tmp_path, _documento(f"<w:r><{letras}>a{dentro}</{letras}></w:r>"))


def test_a_caixa_num_elemento_desconhecido_sai_com_ele(tmp_path):
    corpo, _ = _desenhado(tmp_path, _documento(f"<x:a>{_caixa(trecho('a'), '')}</x:a>", CARGA))
    assert "carga" in corpo
    assert "txbxContent" not in corpo


@pytest.mark.parametrize("raiz", ["ins", "rt", "fldSimple", "document"])
def test_cabecalho_com_outra_raiz_rejeita(tmp_path, raiz):
    documento = Docx()
    documento.corpo.append(paragrafo(CARGA))
    corpus_docx._cabecalho(documento, "")
    partes = documento.partes()
    cabecalho = next(nome for nome in partes if "header" in nome)
    partes[cabecalho] = f"<w:{raiz} {W}>{paragrafo(CARGA)}</w:{raiz}>".encode()
    (tmp_path / "x.docx").write_bytes(corpus_docx.empacotar(partes))
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        docx.preparar(pacote.abrir(str(tmp_path / "x.docx")))


# O cabeçalho que nenhuma página usa e a nota sem chamada


def _com_cabecalho(tipo: str, dentro: str) -> Docx:
    documento = Docx()
    documento.corpo.append(paragrafo(CARGA))
    corpus_docx._cabecalho(documento, paragrafo(dentro), tipo)
    return documento


def _com_nota(tipo: str, dentro: str) -> Docx:
    documento = Docx()
    documento.corpo.append(paragrafo(CARGA))
    notas = f'<w:{tipo} w:id="2">{paragrafo(dentro)}</w:{tipo}>'
    documento.parte(f"{tipo}s", f"{tipo}s.xml", f"<w:{tipo}s {W}>{notas}</w:{tipo}s>", "text/xml")
    return documento


SEM_USO = {
    "cabecalho de capa": lambda dentro: _com_cabecalho("first", dentro),
    "cabecalho par": lambda dentro: _com_cabecalho("even", dentro),
    "nota de rodape": lambda dentro: _com_nota("footnote", dentro),
    "nota de fim": lambda dentro: _com_nota("endnote", dentro),
}


@pytest.mark.parametrize("montar", SEM_USO.values(), ids=SEM_USO)
@pytest.mark.parametrize(
    ("dentro", "aceita"),
    [
        (trecho("a") + campo("PAGE", trecho("7")), True),
        (ABERTO, False),
        (RUBY_SEM_BASE, False),
    ],
    ids=["inteiro", "campo que abre", "ruby sem base"],
)
def test_o_que_nao_se_usa_tambem_sai_inteiro(tmp_path, montar, dentro, aceita):
    if not aceita:
        _rejeita(tmp_path, montar(dentro))
        return
    assert _desenhado(tmp_path, montar(dentro))[1] == "carga"
    with zipfile.ZipFile(io.BytesIO(_pronto(tmp_path, montar(dentro)))) as novo:
        pacote_inteiro = b"".join(map(novo.read, novo.namelist()))
    assert b"PAGE" not in pacote_inteiro
    assert b"headerReference" not in pacote_inteiro


def test_tipo_de_cabecalho_que_o_formato_nao_tem_rejeita(tmp_path):
    _rejeita(tmp_path, _com_cabecalho("outro", CARGA))


def test_trecho_no_meio_de_outro_na_equacao_rejeita(tmp_path):
    """O formato não o prevê, e a formatação de um valeria para o outro."""
    partido = "<m:r><m:t>a</m:t><m:r><m:t>b</m:t></m:r><m:t>c</m:t></m:r>"
    _rejeita(tmp_path, _documento(f"<m:oMath>{partido}</m:oMath>"))


# O custo


def _segundos(pasta: Path, corpo: str) -> float:
    antes = time.process_time()
    try:
        _desenhado(pasta, _documento(corpo))
    except Rejeitado:
        pass
    return time.process_time() - antes


REPETIDOS = {
    "ocultos no mesmo desenho": "<w:r><w:drawing><wp:inline>"
    + '<wp:docPr hidden="1"/>' * 8_000
    + "</wp:inline></w:drawing></w:r>",
    "ocultos na mesma imagem": "<w:r><w:drawing><pic:pic><pic:nvPicPr>"
    + '<pic:cNvPr hidden="1"/>' * 8_000
    + "</pic:nvPicPr></pic:pic></w:drawing></w:r>",
    "forma dentro de forma": "<w:r><w:pict>"
    + '<v:group style="display:none">' * 200
    + "<v:rect/>" * 5_000
    + "</v:group>" * 200
    + "</w:pict></w:r>",
    "ativo dentro de ativo": "<w:r>"
    + "<w:subDoc>" * 200
    + "<w:subDoc/>" * 5_000
    + "</w:subDoc>" * 200
    + "</w:r>",
    "equacao dentro de equacao": "<m:oMath>" * 200
    + "<m:r><m:t>a</m:t></m:r>" * 5_000
    + "</m:oMath>" * 200,
    "oculto dentro de oculto": "<m:oMath>"
    + '<m:phant><m:phantPr><m:show m:val="0"/></m:phantPr><m:e>' * 100
    + "<m:r><m:t>a</m:t></m:r>" * 5_000
    + "</m:e></m:phant>" * 100
    + "</m:oMath>",
    "instrucao no fundo": "<w:smartTag>" * 200
    + marca_de_campo("begin")
    + instrucao("a") * 10_000
    + marca_de_campo("separate")
    + CARGA
    + marca_de_campo("end")
    + "</w:smartTag>" * 200,
    "formato e letras no mesmo trecho": "<m:oMath><m:r>"
    + "<w:rPr/>" * 2_000
    + "<m:t>a</m:t>" * 2_000
    + "</m:r></m:oMath>",
    "descricao sem desenho em volta": "<w:r><w:drawing><wp:inline>"
    + '<pic:cNvPr descr="a"/>' * 8_000
    + "</wp:inline></w:drawing></w:r>",
    "marca dentro de marca": "<w:r>"
    + '<w:fldChar w:fldCharType="x">' * 200
    + "<w:t>a</w:t>" * 5_000
    + "</w:fldChar>" * 200
    + "</w:r>",
    "paragrafos sem fim": "</w:p>"
    + '<w:p><w:pPr><w:rPr><w:del w:id="1" w:author="x"/></w:rPr></w:pPr></w:p>' * 8_000
    + "<w:p>",
}


@pytest.mark.parametrize("corpo", REPETIDOS.values(), ids=REPETIDOS)
def test_cada_pedaco_e_conferido_uma_vez(tmp_path, corpo):
    """Com 2 mil repetições, um arquivo de 2 KB levava 40 segundos."""
    assert _segundos(tmp_path, corpo) < 5
