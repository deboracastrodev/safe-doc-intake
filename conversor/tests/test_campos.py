"""Os campos calculados do DOCX: o que vai ao desenho, o que entra no texto e o que é contado."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pypdfium2
import pytest
from lxml import etree

from corpus_docx import Docx, _cabecalho, campo, instrucao, marca_de_campo, paragrafo, trecho
from safe_doc_conversor import Rejeitado, campos, desenho, docx, pacote

INICIO, MEIO, FIM = map(marca_de_campo, ("begin", "separate", "end"))
CARGA = trecho("carga")
CONTADO = {"texto_auxiliar": 1}
MC = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
M = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
WPS = 'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"'


def _simples(codigo: str, dentro: str = CARGA) -> str:
    return f"<w:fldSimple w:instr='{codigo}'>{dentro}</w:fldSimple>"


NOS_DOIS_JEITOS = pytest.mark.parametrize(
    "montar", [campo, _simples], ids=["em trechos", "simples"]
)


def _com_instrucao(dentro: str, resultado: str = CARGA) -> str:
    return INICIO + dentro + MEIO + resultado + FIM


def _travado(codigo: str, resultado: str) -> str:
    aberto = INICIO.replace("/></w:r>", ' w:fldLock="1"/></w:r>')
    assert aberto != INICIO
    return aberto + instrucao(codigo) + MEIO + resultado + FIM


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


def _no_desenho(pasta: Path, corpo: str) -> str:
    aberto, _, _ = _preparado(pasta, _documento(corpo))
    return etree.tostring(aberto.raizes[aberto.principal], encoding="unicode")


# O texto declarado e a contagem


@NOS_DOIS_JEITOS
@pytest.mark.parametrize(
    ("codigo", "inventario"),
    [
        ("PAGE", {}),
        ("TITLE", {}),
        ("MERGEFIELD x", {}),
        ("", {}),
        ("SUBJECT", CONTADO),
        ("INVENTADO", CONTADO),
        ("IF 1 = 1", CONTADO),
        ("HYPERLINK x", {"link": 1}),
        ("FORMTEXT", {"campo": 1}),
        ("INCLUDETEXT x", {"acao": 1}),
        ("MACROBUTTON x", {"acao": 1}),
    ],
)
def test_o_resultado_gravado_entra_no_texto(tmp_path, montar, codigo, inventario):
    """Quem decide se ele aparece é o desenho. O que a página esconde a comparação aponta."""
    assert _ler(tmp_path, montar(codigo, CARGA)) == ("carga", inventario)


@NOS_DOIS_JEITOS
@pytest.mark.parametrize("codigo", sorted(campos._DA_MAQUINA))
def test_o_valor_que_depende_da_maquina_e_so_contado(tmp_path, montar, codigo):
    """Nem no documento honesto a página repete a data de quando ele foi salvo."""
    assert _ler(tmp_path, montar(codigo, CARGA)) == ("", CONTADO)


def test_texto_longo_nao_passa_por_valor_da_maquina(tmp_path):
    for tamanho, texto in ((60, ""), (61, "a" * 61)):
        corpo = campo("DATE", trecho("a" * (tamanho - 1)) + trecho("a"))
        assert _ler(tmp_path, corpo)[0] == texto


def test_o_valor_travado_e_o_que_a_pagina_mostra(tmp_path):
    assert _ler(tmp_path, _travado("DATE", trecho("3 de janeiro"))) == ("3 de janeiro", {})


def test_exclusao_nao_disfarca_o_campo_ativo(tmp_path):
    """Lido antes da versão final, o campo pareceria de formulário."""
    excluida = f'<w:del w:id="1" w:author="x">{instrucao("FORMTEXT ")}</w:del>'
    corpo = _com_instrucao(excluida + instrucao('INCLUDETEXT "x"'), trecho("a"))
    assert _ler(tmp_path, corpo) == ("a", {"revisao": 1, "acao": 1})


@pytest.mark.parametrize(
    "codigo",
    [
        "date",
        " DATE ",
        "\\DATE",
        '"DATE"',
        '"" DATE',
        "DATE\\* MERGEFORMAT",
        'DATE"x"',
        "\nDATE",
    ],
)
def test_o_nome_do_campo_e_lido_como_o_libreoffice_le(tmp_path, codigo):
    assert _ler(tmp_path, campo(codigo, CARGA))[0] == ""


def _sem_espaco_guardado(texto: str) -> str:
    return f"<w:r><w:instrText>{texto}</w:instrText></w:r>"


@pytest.mark.parametrize(
    ("partida", "nome"),
    [
        (instrucao(" DA") + instrucao("TE "), "DATE"),
        (_sem_espaco_guardado("DA") + _sem_espaco_guardado(" TE"), "DATE"),
        (_sem_espaco_guardado("DA ") + _sem_espaco_guardado("TE"), "DATE"),
        (instrucao("DA") + "<w:r><w:lastRenderedPageBreak/></w:r>" + instrucao("TE"), "DATE"),
        # Com o espaço guardado são duas palavras, e "DA" não é campo nenhum
        (instrucao("DA") + instrucao(" TE"), "DA"),
    ],
)
def test_a_instrucao_partida_ainda_e_a_mesma(tmp_path, partida, nome):
    texto, inventario = _ler(tmp_path, _com_instrucao(partida))
    assert (texto, inventario) == ("" if nome == "DATE" else "carga", CONTADO)


# O que vai ao desenho


@NOS_DOIS_JEITOS
@pytest.mark.parametrize("codigo", ["PAGE", "TITLE", "MERGEFIELD x", "MACROBUTTON x", "INVENTADO"])
def test_o_campo_vai_inteiro_ao_desenho(tmp_path, montar, codigo):
    xml = _no_desenho(tmp_path, montar(codigo, CARGA))
    assert codigo in xml
    assert "carga" in xml


@NOS_DOIS_JEITOS
@pytest.mark.parametrize("codigo", sorted(campos._DE_FORA))
def test_o_campo_ativo_perde_o_endereco(tmp_path, montar, codigo):
    xml = _no_desenho(tmp_path, montar(f"{codigo} endereco", CARGA))
    assert codigo in xml
    assert "endereco" not in xml


@NOS_DOIS_JEITOS
def test_a_condicao_perde_os_dois_textos(tmp_path, montar):
    """O LibreOffice poria um deles na página, no lugar do resultado gravado."""
    xml = _no_desenho(tmp_path, montar("IF 1 = 1 umtexto outrotexto", CARGA))
    assert "umtexto" not in xml
    assert "outrotexto" not in xml
    assert "IF 1 = 1" in xml


@NOS_DOIS_JEITOS
@pytest.mark.parametrize(
    "valor", ["7", "R$ 1.100,00", "03/2019", "3 de março de 2020", "Mon, 3 Jan 2020 10:00 AM"]
)
def test_o_numero_e_a_data_ficam_no_lugar_do_campo(tmp_path, montar, valor):
    """O LibreOffice refaz a conta e a data, e erra as duas."""
    corpo = montar("SEQ x", trecho(valor.split(" ")[0]) + trecho(valor[len(valor.split(" ")[0]) :]))
    xml = _no_desenho(tmp_path, trecho("antes ") + corpo + trecho(" depois"))
    assert "fld" not in xml
    assert "instrText" not in xml
    assert _ler(tmp_path, corpo)[0] == valor


@pytest.mark.parametrize(
    "corpo",
    [
        campo("PAGE", trecho("7")),
        campo("SEQ x", trecho("7 instrução")),
        campo("SEQ x", ""),
        campo("SET x", trecho("7")),
        campo("FORMTEXT", trecho("7")),
        campo("SEQ x", trecho("7") + "<w:r><w:tab/></w:r>"),
        _com_instrucao(instrucao("SEQ ") + trecho("x"), trecho("7")),
        # O de fora aparece ou não conforme o de dentro
        campo("MERGEFIELD x", CARGA + campo("SEQ x", trecho("7"))),
        campo(
            "MERGEFIELD x",
            "<w:r><w:pict>{}</w:pict></w:r>".format(
                f"<w:txbxContent>{paragrafo(campo('SEQ x', trecho('7')))}</w:txbxContent>"
            ),
        ),
    ],
    ids=[
        "o editor refaz",
        "tem texto",
        "vazio",
        "nunca aparece",
        "formulario",
        "nao e so texto",
        "texto na instrucao",
        "dentro de outro",
        "na caixa dentro de outro",
    ],
)
def test_os_outros_numeros_continuam_num_campo(tmp_path, corpo):
    assert _no_desenho(tmp_path, corpo).count("fldChar ") == corpo.count("fldChar ")


@pytest.mark.parametrize("codigo", ["PAGE", "DATE \\@ d/M/yy"])
def test_o_numero_travado_fica(tmp_path, codigo):
    assert "fldChar" not in _no_desenho(tmp_path, _travado(codigo, trecho("7")))


def test_o_que_fica_dentro_da_marca_sai(tmp_path):
    """Há programa que grava ali o aviso de atualizar o sumário. Editor nenhum o mostra."""
    marca = '<w:r><w:fldChar w:fldCharType="separate"><w:t>atualize</w:t></w:fldChar></w:r>'
    corpo = INICIO + instrucao("TOC") + marca + trecho("a") + FIM
    assert _ler(tmp_path, corpo) == ("a", CONTADO)
    assert "atualize" not in _no_desenho(tmp_path, corpo)


def test_o_formulario_na_marca_fica(tmp_path):
    marca = '<w:r><w:fldChar w:fldCharType="begin"><w:ffData><w:name/></w:ffData></w:fldChar></w:r>'
    corpo = marca + instrucao("FORMTEXT") + MEIO + CARGA + FIM
    assert "ffData" in _no_desenho(tmp_path, corpo)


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


ABERTO = INICIO + instrucao("MERGEFIELD x") + MEIO
ATRAVESSA = {
    "abre na caixa": _na_caixa(paragrafo(ABERTO)) + CARGA + FIM,
    "fecha na caixa": ABERTO + CARGA + _na_caixa(paragrafo(FIM)),
    "separa na caixa": INICIO + instrucao("x") + _na_caixa(paragrafo(MEIO)) + CARGA + FIM,
    "abre na equacao": f"<m:oMath {M}>{ABERTO}</m:oMath>{CARGA}{FIM}",
    "fecha no ruby": f"{ABERTO}<w:r><w:ruby><w:rt>{FIM}</w:rt></w:ruby></w:r>",
    "abre no simples": _simples("MERGEFIELD x", ABERTO) + CARGA + FIM,
    "fecha no simples": ABERTO + _simples("MERGEFIELD x", FIM) + CARGA,
    "abre no que sai": f"<w:r><w:control>{ABERTO}</w:control></w:r>{CARGA}{FIM}",
    "fecha no que sai": f"{ABERTO}{CARGA}<w:r><w:control>{FIM}</w:control></w:r>",
    "abre no estranho": f"<x:a xmlns:x='x'>{ABERTO}</x:a>{CARGA}{FIM}",
    "fecha no estranho": f"{ABERTO}{CARGA}<x:a xmlns:x='x'>{FIM}</x:a>",
    "abre na marca": INICIO.replace("/></w:r>", f">{ABERTO}</w:fldChar></w:r>") + MEIO + FIM,
}


@pytest.mark.parametrize("corpo", ATRAVESSA.values(), ids=ATRAVESSA)
def test_campo_que_atravessa_o_texto_a_parte_rejeita(tmp_path, corpo):
    """Cada editor o fecha num lugar. A pipe não tem como saber o que a pessoa vê."""
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        _ler(tmp_path, corpo)


@pytest.mark.parametrize("corpo", [instrucao("a"), campo("x", instrucao("a"))])
def test_instrucao_fora_do_lugar_rejeita(tmp_path, corpo):
    """O LibreOffice a mostra na página como texto."""
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        _ler(tmp_path, corpo)


@pytest.mark.parametrize("corpo", [instrucao(" "), FIM, MEIO, FIM + campo("x", trecho("b"))])
def test_sobra_de_campo_no_texto_principal_e_aceita(tmp_path, corpo):
    """O LibreOffice a deixa ao gravar um sumário que a revisão excluiu."""
    assert _ler(tmp_path, trecho("a") + corpo)[0] in ("a", "ab")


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
@NOS_DOIS_JEITOS
def test_o_campo_vale_em_todo_lugar_do_texto(tmp_path, volta, montar):
    corpo = trecho("a") + volta.format(montar("DATE", CARGA) + trecho("b"))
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
    documento.corpo.append(bloco.format(paragrafo(trecho("a") + campo("DATE", CARGA))))
    assert _preparado(tmp_path, documento)[2] == "a"


def test_a_caixa_com_o_numero_da_pagina_e_aceita(tmp_path):
    """O Word grava assim o número de página dos modelos prontos, nas duas versões da caixa."""
    documento = _documento(trecho("corpo"))
    caixa = _na_caixa(paragrafo(trecho("Página ") + campo("PAGE", trecho("2"))))
    _cabecalho(documento, paragrafo(caixa))
    _, inventario, texto = _preparado(tmp_path, documento)
    assert texto.splitlines() == ["corpo", "Página 2"]
    assert inventario == {}


def test_o_campo_atravessa_paragrafos(tmp_path):
    """O sumário abre num parágrafo e fecha em outro."""
    linhas = [INICIO + instrucao("TOC") + MEIO + trecho("a"), trecho("b"), FIM + trecho("c")]
    assert _preparado(tmp_path, _documento(*linhas))[2] == "a\nb\nc"


@pytest.mark.parametrize(
    "corpo",
    [
        INICIO * 10_000 + instrucao("PAGE") + CARGA + FIM * 10_000,
        campo("MERGEFIELD x", CARGA) * 5_000,
        INICIO + (instrucao(" ") + CARGA) * 5_000 + FIM,
        campo("PAGE", ABERTO * 5_000 + CARGA * 5_000 + FIM * 5_000),
        campo("SEQ x", trecho("7")) * 5_000,
    ],
    ids=["um dentro do outro", "em fila", "instrucao longa", "abertos no resultado", "numeros"],
)
def test_o_custo_cresce_com_o_tamanho(tmp_path, corpo):
    antes = time.process_time()
    _ler(tmp_path, corpo)
    assert time.process_time() - antes < 5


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


CODIGOS = [
    *sorted(campos._SEM_TEXTO_LIVRE | campos._DA_MAQUINA | campos._SEM_RESULTADO | campos._ATIVOS),
    *("", "INVENTADO", "QUOTE", "FILLIN", "CITATION", "SUBJECT", "DOCVARIABLE x", "FORMTEXT"),
    *("= 1+1", "IF 1 = 1 a b", "IF 1 = 2 a b", "DOCPROPERTY Title", "REF x", "HYPERLINK x"),
]
JEITOS = {
    "sozinho": lambda codigo: campo(codigo, CARGA),
    "simples": lambda codigo: _simples(codigo, CARGA),
    "dentro de outro": lambda codigo: campo("MERGEFIELD x", CARGA + campo(codigo, trecho("7"))),
    "com outro dentro": lambda codigo: campo(codigo, campo("MERGEFIELD x", CARGA)),
    "com data dentro": lambda codigo: campo(codigo, CARGA + _travado("DATE", trecho("1/2/24"))),
}


@pytest.mark.skipif(shutil.which("soffice") is None, reason="sem LibreOffice; a imagem o testa")
@pytest.mark.parametrize("jeito", JEITOS)
def test_o_que_o_libreoffice_esconde_nao_passa_calado(tmp_path, jeito):
    """Passaria calado se estivesse no texto que o modelo recebe e também na página desenhada."""
    originais, preparados, lidos = {}, {}, {}
    for i, codigo in enumerate(CODIGOS):
        corpo = trecho("antes ") + JEITOS[jeito](codigo) + trecho(" depois")
        documento = _documento(corpo)
        documento.propriedades(PROPRIEDADES)
        aberto, _, lidos[f"{i:03}"] = _preparado(tmp_path, documento)
        originais[f"{i:03}"], preparados[f"{i:03}"] = documento.bytes(), aberto.bytes()
    no_original = _paginas(tmp_path / "originais", originais)
    na_pipe = _paginas(tmp_path / "preparados", preparados)
    escondidos = [i for i, pagina in no_original.items() if "carga" not in pagina]
    calados = [CODIGOS[int(i)] for i in escondidos if "carga" in lidos[i] and "carga" in na_pipe[i]]
    assert calados == []
    assert escondidos


@pytest.mark.skipif(shutil.which("soffice") is None, reason="sem LibreOffice; a imagem o testa")
def test_o_numero_e_a_data_aparecem_como_foram_gravados(tmp_path):
    """Sozinho, o LibreOffice daria outra soma, outra sequência e a data com dia e mês trocados."""
    corpos = {
        "soma": campo("=SUM(ABOVE)", trecho("1.100")),
        "sequencia": campo("SEQ x", trecho("12")),
        "data": _travado('DATE \\@ "dd/MM/yyyy"', trecho("03/01/2020")),
    }
    preparados = {
        nome: _preparado(tmp_path, _documento(corpo))[0].bytes() for nome, corpo in corpos.items()
    }
    paginas = _paginas(tmp_path / "preparados", preparados)
    lidas = {nome: pagina.strip() for nome, pagina in paginas.items()}
    assert lidas == {"soma": "1.100", "sequencia": "12", "data": "03/01/2020"}
