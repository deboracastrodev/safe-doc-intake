"""Os campos calculados do DOCX: o que vai ao desenho, o que entra no texto e o que é contado."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pypdfium2
import pytest
from lxml import etree

import corpus_docx
from corpus_docx import Docx, _cabecalho, campo, instrucao, marca_de_campo, paragrafo, trecho
from safe_doc_conversor import Rejeitado, desenho, docx, pacote

DE_FORA = "DATABASE DDE DDEAUTO IMPORT INCLUDE INCLUDEPICTURE INCLUDETEXT LINK RD".split()
DA_MAQUINA = "DATE FILENAME PRINTDATE SAVEDATE TEMPLATE TIME".split()
SEM_TEXTO_LIVRE = (
    "AUTHOR CREATEDATE MERGEFIELD NOTEREF NUMPAGES PAGE PAGEREF REF SECTION SECTIONPAGES SEQ "
    "STYLEREF SYMBOL TITLE TOC"
).split()
"""Escritos também aqui: lidos do código, o nome que saísse de lá levaria o teste dele junto."""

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


def _travado(codigo: str, resultado: str, trava: str = "1") -> str:
    aberto = INICIO.replace("/></w:r>", f' w:fldLock="{trava}"/></w:r>')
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
        *((codigo, {}) for codigo in ["", *SEM_TEXTO_LIVRE]),
        ("USERNAME", CONTADO),
        ("USERINITIALS", CONTADO),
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
@pytest.mark.parametrize("codigo", DA_MAQUINA)
def test_o_valor_que_depende_da_maquina_e_so_contado(tmp_path, montar, codigo):
    """Nem no documento honesto a página repete a data de quando ele foi salvo."""
    assert _ler(tmp_path, montar(codigo, CARGA)) == ("", CONTADO)


@pytest.mark.parametrize(
    ("codigo", "limite"), [("DATE", 60), ("FILENAME \\p", 260), ("TEMPLATE", 260)]
)
@pytest.mark.parametrize("letras", [["a", "a"], ["a"], []], ids=["em dois", "a letra", "um so"])
def test_texto_longo_nao_passa_por_valor_da_maquina(tmp_path, codigo, limite, letras):
    """No nome do arquivo e no do modelo cabe o caminho inteiro."""
    for tamanho in (limite, limite + 1):
        texto = "a" * tamanho
        partido = letras * tamanho if len(letras) == 1 else [texto[len(letras) :], *letras]
        lido = _ler(tmp_path, campo(codigo, "".join(map(trecho, partido))))
        assert lido[0] == ("" if tamanho == limite else texto)


@NOS_DOIS_JEITOS
@pytest.mark.parametrize("codigo", ["NUMPAGES", "PAGE"])
def test_o_numero_da_pagina_nao_entra_na_comparacao(tmp_path, montar, codigo):
    """Um "Page 2 of 2" gravado antes de o documento encurtar passaria por texto escondido."""
    assert _ler(tmp_path, montar(codigo, trecho("1") + trecho("2 "))) == ("", {})
    for gravado in ("2 anos", "-2", "2.0"):
        assert _ler(tmp_path, montar(codigo, trecho(gravado))) == (gravado, {})


@pytest.mark.parametrize("trava", ["1", "true", "On"])
@pytest.mark.parametrize("codigo", ["DATE", "TIME", "PRINTDATE", "SAVEDATE"])
def test_o_valor_travado_e_o_que_a_pagina_mostra(tmp_path, codigo, trava):
    corpo = _travado(codigo, trecho("3 de janeiro"), trava)
    assert _ler(tmp_path, corpo) == ("3 de janeiro", {})


@pytest.mark.parametrize("codigo", ["FILENAME", "TEMPLATE"])
def test_a_trava_nao_segura_o_nome_do_arquivo(tmp_path, codigo):
    """O LibreOffice o refaz assim mesmo."""
    assert _ler(tmp_path, _travado(codigo, CARGA)) == ("", CONTADO)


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
        '"DA\\TE"',
        '"\\D\\A\\T\\E" x',
        '" " \\ "DATE',
    ],
)
def test_o_nome_do_campo_e_lido_como_o_libreoffice_le(tmp_path, codigo):
    assert _ler(tmp_path, campo(codigo, CARGA))[0] == ""


@pytest.mark.parametrize("codigo", ["DA\\TE", '"DA\\"TE"', '"" DA\\TE', '"DA" TE'])
def test_o_que_o_libreoffice_nao_le_como_data_entra_no_texto(tmp_path, codigo):
    """Fora das aspas, a barra começa uma opção."""
    assert _ler(tmp_path, campo(codigo, CARGA))[0] == "carga"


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
@pytest.mark.parametrize("codigo", DE_FORA)
@pytest.mark.parametrize("escrito", ["{}{} endereco", '"{}\\{}" endereco', '""{}{}\\c endereco'])
def test_o_campo_ativo_perde_o_endereco(tmp_path, montar, codigo, escrito):
    xml = _no_desenho(tmp_path, montar(escrito.format(codigo[:2], codigo[2:]), CARGA))
    assert f" {codigo} " in xml
    assert "endereco" not in xml


@pytest.mark.parametrize(
    "partida",
    [
        instrucao("LINK Word") + instrucao(" endereco"),
        instrucao("LINK") + trecho(" endereco"),
        instrucao("LI") + trecho("NK endereco"),
    ],
    ids=["em dois", "com texto comum", "o nome no texto comum"],
)
def test_o_endereco_partido_tambem_sai(tmp_path, partida):
    xml = _no_desenho(tmp_path, _com_instrucao(partida))
    assert "endereco" not in xml
    assert xml.count(" LINK ") == 1


def test_o_texto_comum_na_instrucao_faz_parte_dela(tmp_path):
    """É um PAGE para o LibreOffice. Esvaziado como LINK, ele mostraria o que está gravado."""
    corpo = _com_instrucao(instrucao("") + trecho("PAGE ") + instrucao("LINK"))
    assert _no_desenho(tmp_path, corpo).count("PAGE ") == 1
    assert _ler(tmp_path, corpo)[1] == {}


@NOS_DOIS_JEITOS
def test_a_condicao_perde_os_dois_textos(tmp_path, montar):
    """O LibreOffice poria um deles na página, no lugar do resultado gravado."""
    xml = _no_desenho(tmp_path, montar("IF 1 = 1 umtexto outrotexto", CARGA))
    assert "umtexto" not in xml
    assert "outrotexto" not in xml
    assert "IF 1 = 1" in xml


@NOS_DOIS_JEITOS
@pytest.mark.parametrize(
    "valor",
    [
        "7",
        "R$ 1.100,00",
        "03/2019",
        "3 de março de 2020",
        "Mon, 3 Jan 2020 10:00 AM",
        "sexta-feira, 1º de maio de 2020 às 14h30",
        "3 de enero del 2024",
        "lundi 3 février 2024",
        "3. März 2024",
        "3 dicembre 2024",
        "100 horas",
        "3rd March 2019",
        "10am",
        "2ª-feira, 3 de maio",
        "1.º",
    ],
)
def test_o_numero_e_a_data_ficam_no_lugar_do_campo(tmp_path, montar, valor):
    """O LibreOffice refaz a conta e a data, e erra as duas."""
    corpo = montar("= 1+1", trecho(valor.split(" ")[0]) + trecho(valor[len(valor.split(" ")[0]) :]))
    xml = _no_desenho(tmp_path, trecho("antes ") + corpo + trecho(" depois"))
    assert "fld" not in xml
    assert "instrText" not in xml
    assert _ler(tmp_path, corpo)[0] == valor


@pytest.mark.parametrize(
    "corpo",
    [
        *(campo(codigo, trecho("7")) for codigo in ("DATE", "REF x", "SEQ x", "SET x", "ASK x")),
        *(_travado(codigo, trecho("7")) for codigo in ("PAGE", "SAVEDATE")),
        campo("= 1+1", trecho("7 instrução")),
        *(campo("= 1+1", trecho(valor)) for valor in ("H1R3 TH15 = 100%", "r473 100/100", "7th3")),
        *(campo("= 1+1", trecho(valor)) for valor in ("7x", "A")),
        campo("IF 1 = 1", trecho("a")),
        *(campo("= 1+1", trecho(f"7 {letra}")) for letra in ("Ⓐ", "ⓐ", "⒜", "🅐", "🄰", "&amp;")),
        campo("= 1+1", ""),
        campo("= 1+1", trecho("7") + "<w:r><w:tab/></w:r>"),
        _com_instrucao(instrucao("= 1") + trecho("+1"), trecho("7")),
        # O de fora aparece ou não conforme o de dentro
        campo("MERGEFIELD x", CARGA + campo("= 1+1", trecho("7"))),
        campo(
            "MERGEFIELD x",
            "<w:r><w:pict>{}</w:pict></w:r>".format(
                f"<w:txbxContent>{paragrafo(campo('= 1+1', trecho('7')))}</w:txbxContent>"
            ),
        ),
    ],
    ids=[
        *("a data de hoje", "referencia", "sequencia", "variavel", "pergunta"),
        *("a pagina travada", "a gravacao travada"),
        "tem texto",
        *("algarismo por letra", "algarismo no meio", "ordinal colado", "letra colada"),
        "so letra",
        "condicao",
        *("circulo", "circulo minusculo", "parenteses", "circulo cheio", "quadrado", "simbolo"),
        "vazio",
        "nao e so texto",
        "texto na instrucao",
        "dentro de outro",
        "na caixa dentro de outro",
    ],
)
def test_os_outros_numeros_continuam_num_campo(tmp_path, corpo):
    assert _no_desenho(tmp_path, corpo).count("fldChar ") == corpo.count("fldChar ")


@pytest.mark.parametrize(
    ("formato", "fica"),
    [
        ("", True),
        ("\\@ d/M/yy", True),
        ("\\@ \"d 'de' MMMM 'de' yyyy\" \\* MERGEFORMAT", True),
        ("\\@ \"'escreva a marca' yyyy\"", False),
        ('\\@ "yyyy\\\'escreva"', False),
    ],
)
def test_o_numero_travado_fica(tmp_path, formato, fica):
    """A página mostraria o texto livre do formato, e o número o apagaria."""
    desenho = _no_desenho(tmp_path, _travado(f"DATE {formato}", trecho("7")))
    assert ("fldChar" not in desenho) == fica


@pytest.mark.parametrize(
    "junto",
    [
        '<w:bookmarkStart w:id="1" w:name="a"/><w:bookmarkEnd w:id="1"/>',
        '<w:proofErr w:type="spellStart"/>',
        '<w:commentRangeStart w:id="1"/><w:commentRangeEnd w:id="1"/>',
        '<w:r><w:commentReference w:id="1"/></w:r>',
        "<w:r><w:lastRenderedPageBreak/></w:r>",
        "<w:r><w:noBreakHyphen/></w:r>",
        '<w:smartTag w:element="date"><w:smartTagPr><w:attr/></w:smartTagPr></w:smartTag>',
        "<w:r><w:rPr><w:b/></w:rPr></w:r>",
    ],
)
def test_o_que_nao_traz_letra_nao_muda_o_numero(tmp_path, junto):
    """O LibreOffice trocaria a data travada pela de hoje, sem aviso."""
    corpo = _travado("DATE", trecho("03") + junto + trecho("2019"))
    assert "fldChar" not in _no_desenho(tmp_path, corpo)


def test_o_espaco_num_trecho_so_dele_faz_parte_da_data(tmp_path):
    """Sem ele, "demarçode" não se lê como data."""
    corpo = _travado("DATE", "".join(map(trecho, ("3 de", " ", "março", " ", "de 2020"))))
    assert "fldChar" not in _no_desenho(tmp_path, corpo)
    assert _ler(tmp_path, corpo)[0] == "3 de março de 2020"


def test_o_numero_numa_caixa_tambem_fica(tmp_path):
    corpo = _na_caixa(paragrafo(campo("= 1+1", trecho("7"))))
    assert "fldChar" not in _no_desenho(tmp_path, corpo)


def test_o_campo_no_fim_de_um_documento_comprido(tmp_path):
    corpo = trecho("a") * 100 + campo("= 1+1", trecho("7")) + campo("DATE", trecho("ontem"))
    assert _no_desenho(tmp_path, corpo).count('"end"') == 1
    assert _ler(tmp_path, corpo)[0] == "a" * 100 + "7"


@pytest.mark.parametrize(
    ("corpo", "valor"),
    [
        (INICIO + instrucao("= 1+1") + MEIO + trecho("2") + MEIO + trecho("3") + FIM, "23"),
        (campo("DATE", trecho("a") + MEIO + trecho("b")), ""),
    ],
    ids=["numero", "data"],
)
def test_o_resultado_comeca_na_primeira_separacao(tmp_path, corpo, valor):
    assert _ler(tmp_path, corpo)[0] == valor


def test_o_que_fica_dentro_da_marca_sai(tmp_path):
    """Há programa que grava ali o aviso de atualizar o sumário. Editor nenhum o mostra."""
    marca = '<w:r><w:fldChar w:fldCharType="separate"><w:t>atualize</w:t></w:fldChar></w:r>'
    corpo = INICIO + instrucao("TOC") + marca + trecho("a") + FIM
    assert _ler(tmp_path, corpo) == ("a", CONTADO)
    assert "atualize" not in _no_desenho(tmp_path, corpo)


@pytest.mark.parametrize("dado", ["ffData", "fldData", "numberingChange"])
def test_o_dado_do_campo_na_marca_fica(tmp_path, dado):
    marca = f'<w:r><w:fldChar w:fldCharType="begin"><w:{dado}/></w:fldChar></w:r>'
    corpo = marca + instrucao("FORMTEXT") + MEIO + CARGA + FIM
    assert f"<w:{dado}" in _no_desenho(tmp_path, corpo)


def test_o_que_a_marca_traz_sem_texto_sai_e_nao_conta(tmp_path):
    marca = '<w:r><w:fldChar w:fldCharType="begin"><w:t> </w:t></w:fldChar></w:r>'
    corpo = marca + instrucao("TITLE") + MEIO + CARGA + FIM
    assert _ler(tmp_path, corpo) == ("carga", {})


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


def _numa_caixa_so(dentro: str) -> str:
    return f"<w:r><w:pict><w:txbxContent>{dentro}</w:txbxContent></w:pict></w:r>"


def _numa_versao(nome: str, dentro: str) -> str:
    alternativa = f"<mc:{nome}>{dentro}</mc:{nome}>"
    return f"<mc:AlternateContent {MC}>{alternativa}</mc:AlternateContent>"


def _ruby(anotacao: str, base: str) -> str:
    dentro = f"<w:rt>{anotacao}</w:rt><w:rubyBase>{base}</w:rubyBase>"
    return f"<w:r><w:ruby>{dentro}</w:ruby></w:r>"


@pytest.mark.parametrize("letras", ["", "<m:r><m:t>x</m:t></m:r>"])
def test_equacao_na_instrucao_rejeita(tmp_path, letras):
    """Escrita como texto, ela entraria no nome do campo, e "NEXT" passaria a mostrar o gravado."""
    corpo = _com_instrucao(instrucao("NE") + f"<m:oMath {M}>{letras}</m:oMath>" + instrucao("XT"))
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        _ler(tmp_path, corpo)


ABERTO = INICIO + instrucao("MERGEFIELD x") + MEIO
ATRAVESSA = {
    "abre na caixa": _na_caixa(paragrafo(ABERTO)) + CARGA + FIM,
    "fecha na caixa": ABERTO + CARGA + _na_caixa(paragrafo(FIM)),
    "separa na caixa": INICIO + instrucao("x") + _na_caixa(paragrafo(MEIO)) + CARGA + FIM,
    "abre na caixa antiga": _numa_caixa_so(paragrafo(ABERTO)) + CARGA + FIM,
    "abre so na versao nova": _numa_versao("Choice", ABERTO) + CARGA + FIM,
    "abre so na versao antiga": _numa_versao("Fallback", ABERTO) + CARGA + FIM,
    "abre na base do ruby": _ruby("", ABERTO) + CARGA + FIM,
    "abre na anotacao do ruby": _ruby(ABERTO, "") + CARGA + FIM,
    "abre na equacao": f"<m:oMath {M}>{ABERTO}</m:oMath>{CARGA}{FIM}",
    "fecha no ruby": ABERTO + _ruby(FIM, ""),
    "abre no simples": _simples("MERGEFIELD x", ABERTO) + CARGA + FIM,
    "abre no simples e nao fecha": _simples("MERGEFIELD x", ABERTO) + CARGA,
    "separa no simples": _simples("MERGEFIELD x", CARGA + MEIO),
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


@pytest.mark.parametrize("nota", ["footnote", "endnote"])
def test_campo_que_atravessa_a_nota_rejeita(tmp_path, nota):
    documento = _documento(CARGA + f'<w:r><w:{nota}Reference w:id="1"/></w:r>')
    espacos = corpus_docx._ESPACOS
    notas = f'<w:{nota} w:id="1">{paragrafo(ABERTO)}</w:{nota}>'
    xml = f"<w:{nota}s {espacos}>{notas}</w:{nota}s>"
    documento.parte(f"{nota}s", f"{nota}s.xml", xml, "text/xml")
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        _preparado(tmp_path, documento)


SUMARIO = campo("TOC", trecho("a"))


@pytest.mark.parametrize(
    "corpo",
    [
        [SUMARIO],
        [trecho("Sumário ") + SUMARIO],
        [campo("REF x", trecho("7")), SUMARIO],
        [_na_caixa(paragrafo("")), SUMARIO],
        [campo("TOC", campo("PAGEREF x", trecho("7")) + campo("HYPERLINK x", trecho("a")))],
        [campo("REF x", trecho("7")) + SUMARIO],
        [_na_caixa(paragrafo("")) + SUMARIO],
        [campo("TOC", trecho("a") + _na_caixa(paragrafo("")))],
    ],
    ids=[
        *("sozinho", "depois de texto", "depois de campo", "depois de caixa", "com campos"),
        *("no meio, depois de campo", "no meio, depois de caixa", "com caixa"),
    ],
)
def test_o_sumario_e_aceito_em_qualquer_lugar(tmp_path, corpo):
    """O LibreOffice às vezes perde o texto em volta, e a comparação das visões aponta."""
    assert "a" in _preparado(tmp_path, _documento(*corpo))[2]


@pytest.mark.parametrize(
    "ruby",
    [
        "<w:ruby><w:rt/></w:ruby>",
        "<w:ruby><w:rubyBase/></w:ruby>",
        "<w:ruby><w:rubyBase/><w:rt/></w:ruby>",
        "<w:ruby><w:rt/><w:rubyBase/><w:rt/></w:ruby>",
        "<w:rt/>",
    ],
)
def test_ruby_sem_a_base_rejeita(tmp_path, ruby):
    """O LibreOffice esconde o texto que vem depois da anotação, até achar uma base."""
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        _ler(tmp_path, f"<w:r>{ruby}</w:r>{CARGA}")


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
    assert texto.splitlines() == ["corpo", "Página "]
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
        campo("= 1+1", trecho("7")) * 5_000,
    ],
    ids=["um dentro do outro", "em fila", "instrucao longa", "abertos no resultado", "numeros"],
)
def test_o_custo_cresce_com_o_tamanho(tmp_path, corpo):
    """A folga é para máquina ocupada. Refeita a leitura a cada campo, seriam minutos."""
    antes = time.process_time()
    _ler(tmp_path, corpo)
    assert time.process_time() - antes < 15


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
    desenho._soffice(
        pasta / "perfil", "--headless", *entrada, *map(str, sorted(pasta.glob("*.docx")))
    )
    return {
        nome: "".join(p.get_textpage().get_text_range() for p in pypdfium2.PdfDocument(pdf))
        for nome in arquivos
        if (pdf := pasta / f"{nome}.pdf")
    }


CODIGOS = [
    *sorted({*SEM_TEXTO_LIVRE, *DA_MAQUINA, *DE_FORA}),
    *("ASK", "MACROBUTTON x", "NEXT", "NEXTIF", "PRIVATE", "SET", "SKIPIF", "TA", "TC", "XE"),
    *("USERINITIALS", "USERNAME"),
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
PERIODO = "03/1999 a 08/2021"


@pytest.mark.skipif(shutil.which("soffice") is None, reason="sem LibreOffice; a imagem o testa")
@pytest.mark.parametrize("jeito", JEITOS)
def test_o_que_o_libreoffice_esconde_nao_passa_calado(tmp_path, jeito):
    """Passaria calado se estivesse no texto que o modelo recebe e também na página desenhada."""
    originais, preparados, lidos = {}, {}, {}
    for i, codigo in enumerate(CODIGOS):
        documento = _documento(trecho("antes ") + JEITOS[jeito](codigo) + trecho(" depois"))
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
@pytest.mark.parametrize("montar", [campo, _simples], ids=["em trechos", "simples"])
def test_o_periodo_gravado_so_aparece_onde_o_libreoffice_o_mostra(tmp_path, montar):
    """Uma data que ninguém vê entraria no registro como a de um emprego."""
    codigos = [*CODIGOS, *("AUTONUMLGL", "COMMENTS", "MERGEREC", "NUMWORDS", '"S\\ET" x "y"')]
    originais, preparados = {}, {}
    for i, codigo in enumerate(codigos):
        documento = _documento(trecho("antes ") + montar(codigo, trecho(PERIODO)))
        originais[f"{i:03}"] = documento.bytes()
        preparados[f"{i:03}"] = _preparado(tmp_path, documento)[0].bytes()
    no_original = _paginas(tmp_path / "originais", originais)
    na_pipe = _paginas(tmp_path / "preparados", preparados)
    a_mais = [i for i in na_pipe if PERIODO in na_pipe[i] and PERIODO not in no_original[i]]
    assert [codigos[int(i)] for i in a_mais] == []
    assert any(PERIODO in pagina for pagina in no_original.values())


@pytest.mark.skipif(shutil.which("soffice") is None, reason="sem LibreOffice; a imagem o testa")
def test_o_numero_e_a_data_aparecem_como_foram_gravados(tmp_path):
    """Sozinho, o LibreOffice daria outra soma e a data com dia e mês trocados. Nas outras duas
    datas ele mostra o gravado."""
    corpos = {
        "soma": campo("=SUM(ABOVE)", trecho("1.100")),
        "data": _travado('DATE \\@ "dd/MM/yyyy"', trecho("03/01/2020")),
        "gravacao": _travado("SAVEDATE", trecho("sábado")),
        "criacao": campo("CREATEDATE", trecho("domingo")),
    }
    preparados = {
        nome: _preparado(tmp_path, _documento(corpo))[0].bytes() for nome, corpo in corpos.items()
    }
    paginas = _paginas(tmp_path / "preparados", preparados)
    lidas = {nome: pagina.strip() for nome, pagina in paginas.items()}
    gravadas = {"soma": "1.100", "data": "03/01/2020", "gravacao": "sábado", "criacao": "domingo"}
    assert lidas == gravadas
