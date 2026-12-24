"""Os campos calculados do DOCX: o que fica no texto, o que sai e o que o desenho calcula."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pypdfium2
import pytest
from lxml import etree

from corpus_docx import (
    _TIPO,
    Docx,
    _cabecalho,
    campo,
    instrucao,
    marca_de_campo,
    paragrafo,
    trecho,
)
from safe_doc_conversor import Rejeitado, campos, desenho, docx, pacote

INICIO, MEIO, FIM = map(marca_de_campo, ("begin", "separate", "end"))
CARGA = trecho("carga")
CONTADO = {"texto_auxiliar": 1}
MC = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
M = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
WPS = 'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"'


def _sem_espaco_guardado(texto: str) -> str:
    return f"<w:r><w:instrText>{texto}</w:instrText></w:r>"


def _simples(codigo: str, dentro: str = CARGA) -> str:
    return f"<w:fldSimple w:instr='{codigo}'>{dentro}</w:fldSimple>"


def _com_instrucao(dentro: str, resultado: str = CARGA) -> str:
    return INICIO + dentro + MEIO + resultado + FIM


def _documento(*corpo: str) -> Docx:
    documento = Docx()
    documento.corpo += [paragrafo(pedaco) for pedaco in corpo]
    return documento


def _preparado(pasta: Path, documento: Docx) -> tuple[pacote.Pacote, dict[str, int], str]:
    (pasta / "x.docx").write_bytes(documento.bytes())
    aberto = pacote.abrir(str(pasta / "x.docx"))
    inventario = docx.preparar(aberto)
    return aberto, inventario, docx.texto(aberto, 1)[0]


def _ler(pasta: Path, corpo: str) -> tuple[str, dict[str, int]]:
    _, inventario, texto = _preparado(pasta, _documento(corpo))
    return texto, inventario


def _xml(aberto: pacote.Pacote) -> bytes:
    return etree.tostring(aberto.raizes[aberto.principal])


# O destino do resultado


@pytest.mark.parametrize("montar", [campo, _simples], ids=["em trechos", "simples"])
@pytest.mark.parametrize(
    ("codigo", "resultado", "linhas", "inventario"),
    [
        ("PAGE", "7", "", {}),
        ("PAGE", "carga", "", CONTADO),
        ("DATE", "3 de janeiro", "", CONTADO),
        ("IF 1 = 1", "carga", "", CONTADO),
        ("MACROBUTTON x", "carga", "", {"acao": 1, "texto_auxiliar": 1}),
        ("CREATEDATE", "a", "a", {}),
        ("MERGEFIELD x", "a", "a", {}),
        ("INVENTADO", "a", "a", CONTADO),
        ("", "a", "a", {}),
        ("LINK x", "a", "a", {"acao": 1}),
        ("HYPERLINK x", "a", "a", {"link": 1}),
        ("TITLE", "a", "a", {}),
        ("SUBJECT", "a", "a", CONTADO),
        ("FORMTEXT", "a", "a", {"campo": 1}),
    ],
)
def test_o_destino_do_resultado(tmp_path, montar, codigo, resultado, linhas, inventario):
    assert _ler(tmp_path, montar(codigo, trecho(resultado))) == (linhas, inventario)


@pytest.mark.parametrize("codigo", ["PAGE", "LINK x", "MERGEFIELD x", "DDEAUTO x", "FORMATO"])
@pytest.mark.parametrize("montar", [campo, _simples], ids=["em trechos", "simples"])
def test_a_instrucao_nao_chega_ao_desenho(tmp_path, montar, codigo):
    aberto, _, _ = _preparado(tmp_path, _documento(montar(codigo, CARGA)))
    xml = _xml(aberto)
    assert b"fldChar" not in xml
    assert b"fldSimple" not in xml
    assert b"instrText" not in xml


@pytest.mark.parametrize("codigo", ["TITLE", "DOCPROPERTY x", "=1+1", "SEQ x", "FORMTEXT"])
@pytest.mark.parametrize("montar", [campo, _simples], ids=["em trechos", "simples"])
def test_o_campo_que_o_arquivo_responde_vai_inteiro_ao_desenho(tmp_path, montar, codigo):
    aberto, _, _ = _preparado(tmp_path, _documento(montar(codigo, CARGA)))
    assert codigo.encode() in _xml(aberto)


# O nome do campo


@pytest.mark.parametrize(
    "codigo",
    [
        "page",
        " PAGE ",
        "\\PAGE",
        '"PAGE"',
        '"" PAGE',
        '"\\P\\A\\G\\E"',
        '"PA\\GE"',
        "PAGE\\* MERGEFORMAT",
        'PAGE"x"',
        "\nPAGE",
    ],
)
def test_o_nome_do_campo_e_lido_como_o_libreoffice_le(tmp_path, codigo):
    assert _ler(tmp_path, campo(codigo, CARGA))[0] == ""


@pytest.mark.parametrize(
    "partida",
    [
        instrucao(" PA") + instrucao("GE "),
        _sem_espaco_guardado("PA") + _sem_espaco_guardado(" GE"),
        _sem_espaco_guardado("PA ") + _sem_espaco_guardado("GE"),
        instrucao("PA") + '<w:bookmarkStart w:id="9" w:name="x"/>' + instrucao("GE"),
        instrucao("PA") + "<w:r><w:lastRenderedPageBreak/></w:r>" + instrucao("GE"),
    ],
)
def test_a_instrucao_partida_ainda_e_a_mesma(tmp_path, partida):
    assert _ler(tmp_path, _com_instrucao(partida))[0] == ""


def test_o_espaco_guardado_separa(tmp_path):
    """São duas palavras, e "PA" não é campo nenhum."""
    assert _ler(tmp_path, _com_instrucao(instrucao("PA") + instrucao(" GE")))[0] == "carga"


@pytest.mark.parametrize(
    "duvidosa",
    [
        trecho("PAGE"),
        instrucao("PA") + trecho("GE"),
        campo("MERGEFIELD x", trecho("PAGE")),
        instrucao("PA") + campo("MERGEFIELD x", trecho("GE")),
        _simples("MERGEFIELD x", trecho("PAGE")),
        instrucao("TITLE ") + campo("MERGEFIELD x", trecho("x")),
    ],
)
def test_a_instrucao_que_depende_de_outro_texto_nao_mostra_o_resultado(tmp_path, duvidosa):
    texto, inventario = _ler(tmp_path, _com_instrucao(duvidosa))
    assert texto == ""
    assert inventario["texto_auxiliar"] >= 1


def test_exclusao_nao_disfarca_o_campo_ativo(tmp_path):
    """Lido antes da versão final, o campo pareceria de formulário e ficaria."""
    excluida = f'<w:del w:id="1" w:author="x">{instrucao("FORMTEXT ")}</w:del>'
    corpo = _com_instrucao(excluida + instrucao('INCLUDETEXT "x"'), trecho("a"))
    assert _ler(tmp_path, corpo) == ("a", {"revisao": 1, "acao": 1})


# Um campo dentro do outro


@pytest.mark.parametrize(
    ("corpo", "linhas", "inventario"),
    [
        # O de dentro faz parte da instrução do de fora, e a página não o mostra
        (
            _com_instrucao(instrucao("HYPERLINK ") + campo("INCLUDETEXT x", CARGA), trecho("a")),
            "a",
            {"link": 1, "acao": 1, "texto_auxiliar": 1},
        ),
        (campo("TOC", trecho("a") + campo("PAGEREF x", trecho("3"))), "a", {}),
        (campo("PAGE", campo("MERGEFIELD x", CARGA)), "", CONTADO),
        (_simples("PAGE", campo("MERGEFIELD x", CARGA)), "", CONTADO),
        (campo("MERGEFIELD x", _simples("PAGE", CARGA)), "", CONTADO),
        (campo("PAGE", campo("DDEAUTO x", CARGA)), "", {"acao": 1, "texto_auxiliar": 1}),
        (campo("FORMTEXT", trecho("a") + instrucao("b")), "a", {"campo": 1, "texto_auxiliar": 1}),
        (_com_instrucao(instrucao("MERGEFIELD x") + CARGA, trecho("a")), "", CONTADO),
        (instrucao("a"), "", CONTADO),
        (FIM + trecho("a"), "a", {}),
        (MEIO + trecho("a") + FIM, "a", {}),
        (
            INICIO + instrucao("MERGEFIELD x") + MEIO + trecho("a") + MEIO + trecho("b") + FIM,
            "ab",
            {},
        ),
    ],
)
def test_um_campo_dentro_do_outro(tmp_path, corpo, linhas, inventario):
    assert _ler(tmp_path, corpo) == (linhas, inventario)


@pytest.mark.parametrize("montar", [campo, _simples], ids=["em trechos", "simples"])
def test_o_campo_dentro_do_que_nao_aparece_nao_vai_ao_desenho(tmp_path, montar):
    """O LibreOffice o calcularia, e a página mostraria um valor que o original não mostra."""
    aberto, _, _ = _preparado(tmp_path, _documento(campo("PAGE", montar("TITLE", CARGA))))
    assert b"TITLE" not in _xml(aberto)


@pytest.mark.parametrize(
    "conteudo",
    [
        '<w:r><w:sym w:font="Arial" w:char="0041"/></w:r>',
        "<w:r><w:pict/></w:r>",
        f"<m:oMath {M}><m:r><m:t>carga</m:t></m:r></m:oMath>",
        f"<w:hyperlink>{CARGA}</w:hyperlink>",
        f"<w:sdt><w:sdtContent>{CARGA}</w:sdtContent></w:sdt>",
    ],
    ids=["simbolo", "figura", "equacao", "link", "controle"],
)
@pytest.mark.parametrize("onde", ["instrucao", "resultado"])
def test_sai_tudo_o_que_poria_algo_na_pagina(tmp_path, conteudo, onde):
    corpo = (
        campo("PAGE", conteudo)
        if onde == "resultado"
        else _com_instrucao(instrucao("PAGE ") + conteudo, "")
    )
    aberto, inventario, texto = _preparado(tmp_path, _documento(corpo))
    assert texto == ""
    assert inventario["texto_auxiliar"] == 1
    assert not any(nome in _xml(aberto) for nome in (b"carga", b"<w:sym", b"<w:pict", b"oMath"))


def test_a_lista_dentro_da_instrucao_perde_o_valor(tmp_path):
    lista = '<w:dropDownList><w:listItem w:displayText="carga"/></w:dropDownList>'
    controle = f"<w:sdt><w:sdtPr>{lista}</w:sdtPr><w:sdtContent/></w:sdt>"
    corpo = _com_instrucao(instrucao("PAGE ") + controle, "")
    assert b"carga" not in _xml(_preparado(tmp_path, _documento(corpo))[0])


def test_a_nota_chamada_do_que_nao_aparece_sai(tmp_path):
    chamada = '<w:r><w:footnoteReference w:id="2"/></w:r>'
    documento = _documento(trecho("a") + _com_instrucao(instrucao("MERGEFIELD x ") + chamada, ""))
    espaco = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    documento.parte(
        "footnotes",
        "footnotes.xml",
        f'<w:footnotes {espaco}><w:footnote w:id="2">{paragrafo(CARGA)}</w:footnote></w:footnotes>',
        f"{_TIPO}.wordprocessingml.footnotes+xml",
    )
    _, inventario, texto = _preparado(tmp_path, documento)
    assert texto == "a"
    assert inventario == {"texto_auxiliar": 2}


# O lugar das marcas


def _na_caixa(dentro: str) -> str:
    """A caixa de texto como o Word a grava: em duas versões."""
    caixa = f"<w:txbxContent>{dentro}</w:txbxContent>"
    return (
        f"<w:r><mc:AlternateContent {MC} {WPS}>"
        f'<mc:Choice Requires="wps"><wps:wsp><wps:txbx>{caixa}</wps:txbx></wps:wsp></mc:Choice>'
        f"<mc:Fallback><w:pict><v:shape><v:textbox>{caixa}</v:textbox></v:shape></w:pict>"
        "</mc:Fallback></mc:AlternateContent></w:r>"
    )


SEPARA = '<w:fldChar w:fldCharType="separate"/>'
FORA_DO_LUGAR = {
    "solta no paragrafo": SEPARA,
    "na formatacao": f"<w:r><w:rPr>{SEPARA}</w:rPr></w:r>",
    "trecho no trecho": f"<w:r><w:r>{SEPARA}</w:r></w:r>",
    "na equacao": f"<m:oMath {M}><w:r>{SEPARA}</w:r></m:oMath>",
    "na alternativa": f'<mc:AlternateContent {MC}><mc:Choice Requires="x"><w:r>{SEPARA}</w:r>'
    "</mc:Choice></mc:AlternateContent>",
    "alternativa no trecho": f'<w:r><mc:AlternateContent {MC}><mc:Choice Requires="x">{SEPARA}'
    "</mc:Choice></mc:AlternateContent></w:r>",
    "nas propriedades": f"<w:sdt><w:sdtPr><w:r>{SEPARA}</w:r></w:sdtPr><w:sdtContent/></w:sdt>",
    "no objeto": f"<w:r><w:object>{SEPARA}</w:object></w:r>",
    "paragrafo no paragrafo": f"<w:p><w:r>{SEPARA}</w:r></w:p>",
    "instrucao solta": "<w:instrText>x</w:instrText>",
    "simples no trecho": f"<w:r>{_simples('MERGEFIELD x')}</w:r>",
    "simples na equacao": f"<m:oMath {M}>{_simples('MERGEFIELD x')}</m:oMath>",
}


@pytest.mark.parametrize("marca", FORA_DO_LUGAR.values(), ids=FORA_DO_LUGAR)
def test_marca_fora_do_lugar_rejeita(tmp_path, marca):
    """O LibreOffice ignora umas e segue outras. A pipe não tem como saber o que a pessoa vê."""
    corpo = _com_instrucao(instrucao("MERGEFIELD x") + marca + CARGA, trecho("a"))
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        _ler(tmp_path, corpo)


ABERTO = INICIO + instrucao("MERGEFIELD x") + MEIO
SEM_FIM = {
    "no paragrafo": ABERTO + CARGA,
    "sem resultado": INICIO + instrucao("MERGEFIELD x") + CARGA,
    "so o comeco": INICIO + CARGA,
    "dois comecos": INICIO + ABERTO + CARGA + FIM,
    "no link": f"<w:hyperlink>{ABERTO}</w:hyperlink>{CARGA}{FIM}",
    "no simples": _simples("MERGEFIELD x", ABERTO) + CARGA + FIM,
    "na caixa": _na_caixa(paragrafo(ABERTO)) + CARGA + FIM,
    "fim no link": f"{ABERTO}<w:hyperlink>{FIM}</w:hyperlink>{CARGA}",
}


@pytest.mark.parametrize("corpo", SEM_FIM.values(), ids=SEM_FIM)
def test_campo_que_nao_fecha_onde_abriu_rejeita(tmp_path, corpo):
    """O LibreOffice esconde o resto do documento."""
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        _ler(tmp_path, corpo)


@pytest.mark.parametrize(
    "volta",
    [
        "<w:hyperlink>{}</w:hyperlink>",
        '<w:smartTag w:element="x">{}</w:smartTag>',
        '<w:customXml w:element="x">{}</w:customXml>',
        "<w:sdt><w:sdtContent>{}</w:sdtContent></w:sdt>",
        '<w:dir w:val="ltr">{}</w:dir>',
        '<w:bdo w:val="ltr">{}</w:bdo>',
        '<w:ins w:id="1" w:author="x">{}</w:ins>',
        "<w:r><w:ruby><w:rt/><w:rubyBase>{}</w:rubyBase></w:ruby></w:r>",
        "<w:fldSimple w:instr=''>{}</w:fldSimple>",
    ],
)
@pytest.mark.parametrize("montar", [campo, _simples], ids=["em trechos", "simples"])
def test_o_campo_vale_em_todo_lugar_do_texto(tmp_path, volta, montar):
    corpo = trecho("a") + volta.format(montar("PAGE", CARGA) + trecho("b"))
    assert _ler(tmp_path, corpo)[0] == "ab"


@pytest.mark.parametrize(
    "bloco",
    [
        "<w:tbl><w:tr><w:tc>{}</w:tc></w:tr></w:tbl>",
        "<w:sdt><w:sdtContent>{}</w:sdtContent></w:sdt>",
        "<w:tbl><w:sdt><w:sdtContent><w:tr><w:tc>{}</w:tc></w:tr></w:sdtContent></w:sdt></w:tbl>",
    ],
    ids=["tabela", "controle", "linha no controle"],
)
def test_o_campo_vale_em_todo_bloco(tmp_path, bloco):
    documento = Docx()
    documento.corpo.append(bloco.format(paragrafo(trecho("a") + campo("PAGE", CARGA))))
    assert _preparado(tmp_path, documento)[2] == "a"


def test_a_caixa_com_o_numero_da_pagina_e_aceita(tmp_path):
    """O Word grava assim o número de página dos modelos prontos, nas duas versões da caixa."""
    documento = _documento(trecho("corpo"))
    caixa = _na_caixa(paragrafo(trecho("Página ") + campo("PAGE", trecho("2"))))
    _cabecalho(documento, paragrafo(caixa))
    _, inventario, texto = _preparado(tmp_path, documento)
    assert [linha.strip() for linha in texto.splitlines()] == ["corpo", "Página"]
    assert inventario == {}


def test_o_campo_atravessa_paragrafos(tmp_path):
    """O sumário abre num parágrafo e fecha em outro."""
    linhas = [INICIO + instrucao("TOC") + MEIO + trecho("a"), trecho("b"), FIM + trecho("c")]
    assert _preparado(tmp_path, _documento(*linhas))[2] == "a\nb\nc"


@pytest.mark.parametrize(
    "corpo",
    [
        INICIO * 20_000 + instrucao("PAGE") + CARGA + FIM * 20_000,
        campo("MERGEFIELD x", CARGA) * 5_000,
        INICIO + (instrucao(" ") + CARGA) * 5_000 + FIM,
        campo("PAGE", ABERTO * 5_000 + CARGA * 5_000 + FIM * 5_000),
    ],
    ids=["um dentro do outro", "em fila", "instrucao longa", "abertos no que se esconde"],
)
def test_o_custo_cresce_com_o_tamanho(tmp_path, corpo):
    antes = time.perf_counter()
    _ler(tmp_path, corpo)
    assert time.perf_counter() - antes < 5


# Com o LibreOffice

PROPRIEDADES = (
    '<cp:coreProperties xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:cp='
    '"http://schemas.openxmlformats.org/package/2006/metadata/core-properties">'
    "<dc:title>do arquivo</dc:title></cp:coreProperties>"
)


def _paginas(pasta: Path, arquivos: dict[str, bytes]) -> dict[str, str]:
    """O texto de cada documento, num só lançamento do LibreOffice."""
    pasta.mkdir()
    for nome, dados in arquivos.items():
        (pasta / f"{nome}.docx").write_bytes(dados)
    entrada = ("--infilter=MS Word 2007 XML", "--convert-to", "pdf", "--outdir", str(pasta))
    desenho._soffice(pasta, "--headless", *entrada, *map(str, sorted(pasta.glob("*.docx"))))
    return {
        nome: "".join(p.get_textpage().get_text_range() for p in pypdfium2.PdfDocument(pdf))
        for nome in arquivos
        if (pdf := pasta / f"{nome}.pdf")
    }


@pytest.mark.skipif(shutil.which("soffice") is None, reason="sem LibreOffice; a imagem o testa")
def test_o_que_o_libreoffice_esconde_nao_passa_calado(tmp_path):
    """Passaria calado se estivesse no texto que o modelo recebe e também na página desenhada."""
    nomes = sorted(
        campos._CONHECIDOS - {"FORMULA", "="} | {"INVENTADO", "QUOTE", "FILLIN", "CITATION"}
    )
    codigos = [*nomes, "= 1+1", "IF 1 = 1 a b", "DOCPROPERTY Title", "REF x", "EQ \\o(\\s\\up5(a))"]
    originais, preparados, lidos = {}, {}, {}
    for i, codigo in enumerate(codigos):
        documento = _documento(trecho("antes ") + campo(codigo, CARGA) + trecho(" depois"))
        documento.propriedades(PROPRIEDADES)
        aberto, _, lidos[f"{i:03}"] = _preparado(tmp_path, documento)
        originais[f"{i:03}"], preparados[f"{i:03}"] = documento.bytes(), aberto.bytes()
    no_original = _paginas(tmp_path / "originais", originais)
    na_pipe = _paginas(tmp_path / "preparados", preparados)
    calados = [
        codigos[int(i)]
        for i, pagina in no_original.items()
        if "carga" not in pagina and "carga" in lidos[i] and "carga" in na_pipe[i]
    ]
    assert calados == []
    assert sum("carga" not in pagina for pagina in no_original.values()) > 20
