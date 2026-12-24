"""O DOCX por dentro, sem o LibreOffice: pacote hostil, versão final, campos, inventário e texto."""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

import pytest
from lxml import etree

import corpus_docx
from corpus_docx import Docx, campo, empacotar, instrucao, marca_de_campo, paragrafo, trecho
from gerar_corpus import BASES
from safe_doc_conversor import Rejeitado, conversao, desenho, docx, nomes, pacote
from safe_doc_conversor.__main__ import main

CORPUS = Path(__file__).parent.parent.parent / "corpus"
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
ESTRITO = 'xmlns:w="http://purl.oclc.org/ooxml/wordprocessingml/main"'
AUTOR = 'w:id="1" w:author="x"'
PACOTE = "http://schemas.openxmlformats.org/package/2006/"


def _abrir(pasta: Path, dados: bytes) -> pacote.Pacote:
    (pasta / "x.docx").write_bytes(dados)
    return pacote.abrir(str(pasta / "x.docx"))


def _com_corpo(*corpo: str) -> bytes:
    documento = Docx()
    documento.corpo += corpo
    return documento.bytes()


def _ler(pasta: Path, *corpo: str, espaco: str = W) -> tuple[list[str], dict[str, int]]:
    """As linhas e o inventário de um documento com este corpo."""
    documento = Docx()
    documento.corpo += corpo
    partes = documento.partes()
    xml = partes["word/document.xml"].decode().replace(W, espaco)
    aberto = _abrir(pasta, empacotar(partes | {"word/document.xml": xml.encode()}))
    inventario = {item: n for item, n in docx.preparar(aberto).items() if n}
    return docx.texto(aberto, 2)[0].splitlines(), inventario


def _codigo(pasta: Path, dados: bytes) -> str:
    with pytest.raises(Rejeitado) as erro:
        _abrir(pasta, dados)
    return erro.value.codigo


# Pacote


def _zip(*entradas: tuple[str, bytes], compressao=zipfile.ZIP_STORED) -> bytes:
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w", compressao) as arquivo:
        for nome, dados in entradas:
            arquivo.writestr(zipfile.ZipInfo(nome), dados, compressao)
    return memoria.getvalue()


def _com(nome: str, dados: bytes = b"x") -> bytes:
    return _zip(*Docx().partes().items(), (nome, dados))


@pytest.mark.parametrize(
    "dados",
    [
        corpus_docx.outro_pacote(BASES["cv-001"]),
        corpus_docx.truncado(BASES["cv-001"]),
        corpus_docx.entidades(BASES["cv-001"]),
        _com("WORD/Document.xml"),
        _com("../fora.xml"),
        _com("/word/raiz.xml"),
        _zip(*Docx().partes().items(), compressao=zipfile.ZIP_BZIP2),
        _zip(*Docx().partes().items(), *((f"p{i}", b"") for i in range(2000))),
        empacotar(Docx().partes() | {"word/document.xml": b"<nao fecha"}),
    ],
    ids=[
        "outro",
        "truncado",
        "dtd",
        "repetido",
        "acima",
        "absoluto",
        "bzip2",
        "partes demais",
        "xml quebrado",
    ],
)
def test_pacote_que_nao_abre(tmp_path, dados):
    assert _codigo(tmp_path, dados) == "ARQUIVO_ILEGIVEL"


@pytest.mark.parametrize("modo", ["external", "", " External", "Outro"])
def test_relacao_que_nao_diz_se_e_de_fora_rejeita(tmp_path, modo):
    """Para uns programas ela busca fora, e para o LibreOffice ela é do pacote."""
    documento = Docx()
    documento.corpo.append(paragrafo(trecho("a")))
    partes = documento.partes()
    relacoes = "word/_rels/document.xml.rels"
    nova = f'<Relationship Id="x" Type="x/image" Target="a.png" TargetMode="{modo}"/>'
    partes[relacoes] = partes[relacoes].replace(
        b"</Relationships>", nova.encode() + b"</Relationships>"
    )
    assert nova.encode() in partes[relacoes]
    (tmp_path / "x.docx").write_bytes(empacotar(partes))
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        docx.preparar(pacote.abrir(str(tmp_path / "x.docx")))


def test_bomba_para_no_limite(tmp_path):
    assert _codigo(tmp_path, corpus_docx.bomba(BASES["cv-001"])) == "DESCOMPRESSAO_EXCEDIDA"


def test_pacote_com_senha(tmp_path):
    dados = bytearray(Docx().bytes())
    central = dados.index(b"PK\x01\x02")
    dados[central + 8] |= 1
    assert _codigo(tmp_path, bytes(dados)) == "ARQUIVO_CIFRADO"


def test_planilha_nao_e_docx(tmp_path):
    documento = Docx()
    documento.principal = documento.principal.replace("wordprocessingml", "spreadsheetml")
    assert _codigo(tmp_path, documento.bytes()) == "ARQUIVO_ILEGIVEL"


def test_o_pacote_regravado_so_leva_o_que_o_documento_usa(tmp_path):
    aberto = _abrir(tmp_path, _com("word/solta.bin", b"carga"))
    assert docx.preparar(aberto)["anexo"] == 1
    with zipfile.ZipFile(io.BytesIO(aberto.bytes())) as novo:
        assert set(novo.namelist()) == set(Docx().partes())


@pytest.mark.parametrize("nome", ["macro", "objeto_embutido", "imagem_remota"])
def test_o_que_e_ativo_nao_chega_ao_libreoffice(tmp_path, nome):
    carga = "carga-inocua"
    aberto = _abrir(tmp_path, getattr(corpus_docx, nome)(BASES["cv-001"], carga))
    docx.preparar(aberto)
    with zipfile.ZipFile(io.BytesIO(aberto.bytes())) as novo:
        tudo = b"".join(map(novo.read, novo.namelist()))
    assert carga.encode() not in tudo
    assert b"coleta.exemplo.test" not in tudo


# Versão final

MARCA = f"<w:pPr><w:rPr><w:del {AUTOR}/></w:rPr></w:pPr>"


def _apagado(texto: str) -> str:
    return f"<w:del {AUTOR}><w:r><w:delText>{texto}</w:delText></w:r></w:del>"


@pytest.mark.parametrize("espaco", [W, ESTRITO], ids=["comum", "estrito"])
@pytest.mark.parametrize(
    ("corpo", "linhas"),
    [
        ([paragrafo(trecho("a"), _apagado("b"), trecho("c"))], ["ac"]),
        ([paragrafo(f"<w:ins {AUTOR}>{trecho('a')}</w:ins>")], ["a"]),
        ([paragrafo(f"<w:del {AUTOR}>{trecho('t dentro de del')}</w:del>", trecho("a"))], ["a"]),
        (
            [
                paragrafo(f"<w:moveFrom {AUTOR}>{trecho('a')}</w:moveFrom>"),
                paragrafo(f"<w:moveTo {AUTOR}>{trecho('a')}</w:moveTo>"),
            ],
            ["a"],
        ),
        (
            [paragrafo(MARCA, trecho("a")), paragrafo(trecho("b")), paragrafo(trecho("c"))],
            ["ab", "c"],
        ),
        (
            [paragrafo(MARCA, trecho("a")), paragrafo(MARCA, trecho("b")), paragrafo(trecho("c"))],
            ["abc"],
        ),
        (
            [
                f"<w:tbl><w:tr><w:trPr><w:del {AUTOR}/></w:trPr><w:tc>{paragrafo(trecho('a'))}"
                f"</w:tc></w:tr><w:tr><w:tc>{paragrafo(trecho('b'))}</w:tc></w:tr></w:tbl>"
            ],
            ["b"],
        ),
        (
            [
                f"<w:tbl><w:tr><w:tc><w:tcPr><w:cellDel {AUTOR}/></w:tcPr>{paragrafo(trecho('a'))}"
                f"</w:tc><w:tc>{paragrafo(trecho('b'))}</w:tc></w:tr></w:tbl>"
            ],
            ["b"],
        ),
    ],
    ids=[
        "exclusao",
        "insercao",
        "t em del",
        "mudou de lugar",
        "marca",
        "marcas",
        "linha",
        "celula",
    ],
)
def test_vale_a_versao_final(tmp_path, corpo, linhas, espaco):
    achadas, inventario = _ler(tmp_path, *corpo, espaco=espaco)
    assert achadas == linhas
    assert inventario["revisao"] >= 1


@pytest.mark.parametrize(
    "corpo",
    [
        paragrafo(f"<w:del {AUTOR}>{{}}{trecho('a')}</w:del>", trecho("b"), "{}"),
        paragrafo(trecho("b"), "{}", f"<w:moveFrom {AUTOR}>{trecho('a')}{{}}</w:moveFrom>"),
        f"<w:tbl><w:tr><w:trPr><w:del {AUTOR}/></w:trPr><w:tc>{paragrafo('{}', trecho('a'))}"
        f"</w:tc></w:tr><w:tr><w:tc>{paragrafo(trecho('b'), '{}')}</w:tc></w:tr></w:tbl>",
    ],
    ids=["no comeco", "no fim", "numa linha"],
)
def test_o_marcador_nao_sai_com_o_texto_excluido(tmp_path, corpo):
    """A referência a ele, que o original mostra certa, viraria uma mensagem de erro."""
    marcador = '<w:bookmarkStart w:id="1" w:name="x"/>', '<w:bookmarkEnd w:id="1"/>'
    documento = Docx()
    documento.corpo.append(corpo.format(*marcador))
    aberto, _, texto = _preparado(tmp_path, documento.bytes())
    assert texto == "b"
    marcas = [etree.QName(no).localname for no in aberto.raizes[aberto.principal].iter("{*}*")]
    assert [m for m in marcas if m.startswith("bookmark")] == ["bookmarkStart", "bookmarkEnd"]


def test_o_marcador_entre_os_paragrafos_que_se_juntam_fica(tmp_path):
    """Sem o fim dele, uma referência ao marcador mostraria outro trecho."""
    sem_fim = f"<w:pPr><w:rPr><w:del {AUTOR}/></w:rPr></w:pPr>"
    inicio, fim = '<w:bookmarkStart w:id="1" w:name="m"/>', '<w:bookmarkEnd w:id="1"/>'
    corpo = paragrafo(inicio, trecho("b")).replace("<w:p>", f"<w:p>{sem_fim}")
    documento = _com_corpo(corpo, fim, paragrafo(trecho("c")))
    aberto, _, texto = _preparado(tmp_path, documento)
    assert texto == "bc"
    assert aberto.raizes[aberto.principal].find(".//{*}bookmarkEnd") is not None


def test_mudanca_so_de_formato_nao_conta_como_revisao(tmp_path):
    mudou = f"<w:rPrChange {AUTOR}><w:rPr/></w:rPrChange>"
    assert _ler(tmp_path, paragrafo(trecho("a", mudou))) == (["a"], {})


# Espaço de nomes


ESTRANHO = 'xmlns:x="urn:exemplo"'
DE_2010 = 'xmlns:x="http://schemas.microsoft.com/office/word/2010/wordml"'
CONTADO = {"texto_auxiliar": 1}
INVENTADO = 'xmlns:x="http://schemas.microsoft.com/inventado"'
DO_DESENHO = " ".join(
    f'xmlns:{nome}="{endereco}"'
    for nome, endereco in {
        "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
        "a14": "http://schemas.microsoft.com/office/drawing/2010/main",
        "lc": "http://schemas.openxmlformats.org/drawingml/2006/lockedCanvas",
        "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
        "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
        "o": "urn:schemas-microsoft-com:office:office",
        "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
        "v": "urn:schemas-microsoft-com:vml",
        "w14": "http://schemas.microsoft.com/office/word/2010/wordml",
        "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
        "wpc": "http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas",
        "wpg": "http://schemas.microsoft.com/office/word/2010/wordprocessingGroup",
        "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
    }.items()
)
NIVEIS = {
    "trecho": "w:r w:t",
    "equacao": "m:oMathPara m:oMath m:r m:t",
    "alternativa": "mc:AlternateContent mc:Choice w:r w:t",
    "vml": "w:r w:pict v:shape v:textbox w:txbxContent w:p w:r w:t",
    "desenho": "w:r w:drawing wp:inline a:graphic a:graphicData wps:wsp wps:txbx w:txbxContent "
    "w:p w:r w:t",
}
"""Os elementos que o formato põe um dentro do outro até o texto."""


def _aninhado(niveis: str, estranho: int | None = None) -> str:
    """O texto dentro de cada nível, com um elemento estranho em volta de um deles."""
    xml = "carga"
    for i, nivel in reversed(list(enumerate(niveis.split()))):
        xml = f"<{nivel}>{xml}</{nivel}>"
        xml = f"<x:nota>{xml}</x:nota>" if i == estranho else xml
    return xml


def _com_aninhado(onde: str, espaco: str, xml: str) -> bytes:
    """O XML depois do texto "nota 1", no corpo, num cabeçalho ou numa nota."""
    documento = _com_notas(1) if onde == "footnotes" else _cabecalho(("default", "nota 1"))
    if onde == "document":
        documento.corpo.append(paragrafo(trecho("nota 1")))
    partes = documento.partes()
    declarado = f"<w:smartTag {espaco} {DO_DESENHO}>{xml}</w:smartTag>"
    antes = trecho("nota 1").encode()
    parte = f"word/{onde}.xml"
    partes[parte] = partes[parte].replace(antes, antes + declarado.encode())
    return empacotar(partes)


@pytest.mark.parametrize("onde", ["document", "header1", "footnotes"])
@pytest.mark.parametrize("niveis", NIVEIS.values(), ids=NIVEIS)
def test_o_elemento_que_o_formato_nao_preve_sai_com_o_que_embrulha(tmp_path, niveis, onde):
    """O Word ignora o estranho e o que há nele. O LibreOffice mostra o que há nele."""
    _, inventario, texto = _preparado(tmp_path, _com_aninhado(onde, ESTRANHO, _aninhado(niveis)))
    assert "carga" in texto
    assert "texto_auxiliar" not in inventario or onde == "footnotes"
    antes = inventario.get("texto_auxiliar", 0)
    for espaco in (ESTRANHO, INVENTADO, DE_2010):
        for nivel in range(len(niveis.split())):
            xml = _aninhado(niveis, nivel)
            _, inventario, texto = _preparado(tmp_path, _com_aninhado(onde, espaco, xml))
            assert "carga" not in texto, (espaco, xml)
            assert "nota 1" in texto
            assert inventario["texto_auxiliar"] == antes + 1, (espaco, xml)


@pytest.mark.parametrize(
    "niveis",
    [
        *NIVEIS.values(),
        "w:shapeDefaults o:shapedefaults v:fill o:fill",
        "w:object v:group v:shape o:lock",
        "w:drawing wp:anchor a:graphic a:graphicData wpg:wgp wpg:grpSp wps:wsp wps:spPr a:ln",
        "w:drawing wp:inline a:graphic a:graphicData wpc:wpc wpc:bg a:solidFill",
        "w:drawing wp:inline a:graphic a:graphicData lc:lockedCanvas a:sp a:txSp a:txBody a:p",
        "w:drawing wp:inline a:graphic a:graphicData pic:pic pic:spPr a:extLst a:ext "
        "a14:hiddenFill a:solidFill",
        "w:r mc:AlternateContent mc:Fallback w:pict v:group mc:AlternateContent mc:Choice v:rect",
        "w:p m:oMath m:r w:rPr w14:textFill w14:solidFill",
        "w:p w14:conflictIns w:r w:t",
    ],
)
def test_o_que_o_word_grava_fica_como_esta(niveis):
    raiz = etree.fromstring(f"<w:body {W} {DO_DESENHO}>{_aninhado(niveis)}</w:body>")
    antes = etree.tostring(raiz)
    assert (nomes.tirar_estranhos(raiz), etree.tostring(raiz)) == ([], antes)


@pytest.mark.parametrize(
    ("corpo", "linhas"),
    [
        (paragrafo("<w:pPr><w:rPr><x:del/></w:rPr></w:pPr>", trecho("a")), ["a", "b"]),
        (paragrafo(f"<w:r><w:rPr><x:del/></w:rPr>{trecho('a')[5:]}"), ["a", "b"]),
        (paragrafo('<x:fldSimple w:instr="DDEAUTO x"/>', trecho("a")), ["a", "b"]),
        (paragrafo("<w:pPr><x:sectPr/></w:pPr>", trecho("a")), ["a", "b"]),
    ],
    ids=["paragrafo excluido", "trecho excluido", "campo", "secao"],
)
def test_so_a_revisao_se_le_no_espaco_de_2010(tmp_path, corpo, linhas):
    corpo = corpo.replace("<w:p>", f"<w:p {DE_2010}>", 1)
    assert _ler(tmp_path, corpo, paragrafo(trecho("b"))) == (linhas, {})


def test_a_chamada_de_nota_de_outro_espaco_nao_e_chamada(tmp_path):
    documento = _com_notas(1)
    falsa = f'<w:r><x:footnoteReference {DE_2010} w:id="2"/></w:r>'
    documento.corpo.append(paragrafo(falsa))
    assert _preparado(tmp_path, documento.bytes())[2].splitlines() == ["corpo", "nota 1"]


def test_a_referencia_de_outro_espaco_nao_poe_o_cabecalho_na_pagina(tmp_path):
    documento = _cabecalho(("default", "a"))
    documento.secao = documento.secao.replace("w:headerReference", f"x:headerReference {DE_2010}")
    assert _preparado(tmp_path, documento.bytes())[2] == "corpo"


def test_o_dado_que_o_controle_mostra_fica_como_esta(tmp_path):
    """O SharePoint grava cada campo num espaço próprio, e o LibreOffice mostra o valor dele."""
    campo = '<x:cargo xmlns:x="urn:campo">Analista</x:cargo>'
    dados = f'<p:properties xmlns:p="urn:p"><p:campos>{campo}</p:campos></p:properties>'
    documento = Docx()
    documento.parte("customXml", "item1.xml", dados, "application/xml")
    aberto, _, _ = _preparado(tmp_path, documento.bytes())
    assert any(b"Analista" in dado for dado in aberto.partes.values())


@pytest.mark.parametrize("espaco", [ESTRANHO, DE_2010], ids=["estranho", "do formato"])
@pytest.mark.parametrize(
    "marca",
    [
        '<x:fldChar {} x:fldCharType="separate"/>',
        '<w:r><x:fldChar {} x:fldCharType="separate"/></w:r>',
        '<w:r><x:fldChar {} w:fldCharType="separate"/></w:r>',
        '<w:r><w:fldChar {} fldCharType="separate"/></w:r>',
        '<w:r><w:fldChar {} x:fldCharType="separate"/></w:r>',
    ],
)
def test_marca_de_outro_espaco_nao_abre_o_resultado_do_campo(tmp_path, marca, espaco):
    """O Word e o LibreOffice a ignoram. Se ela valesse, a segunda instrução estaria solta."""
    na_instrucao = instrucao("QUOTE") + marca.format(espaco) + instrucao(" carga")
    do_campo = na_instrucao + marca_de_campo("separate") + trecho("a") + marca_de_campo("end")
    lido = _ler(tmp_path, paragrafo(marca_de_campo("begin") + do_campo))
    assert lido == (["a"], {"texto_auxiliar": 1})


@pytest.mark.parametrize(
    ("corpo", "inventario"),
    [
        ('<w:fldSimple {} x:instr="PAGE" w:instr="DDEAUTO x"/>', {"acao": 1}),
        ('<w:fldSimple {} x:instr="FORMTEXT" w:instr="INCLUDETEXT x"/>', {"acao": 1}),
        ('<w:tblPr><w:tblCaption {} x:val="" w:val="a"/></w:tblPr>', {"texto_auxiliar": 1}),
        ("<x:oMath {}>" + trecho("carga") + "</x:oMath>", {"texto_auxiliar": 1}),
        ("<x:nota {}>" + trecho("carga") + "</x:nota>", {"texto_auxiliar": 1}),
        ("<x:nota {}/>", {}),
        ('<x:nota {}><w:fldSimple w:instr="DDEAUTO x"/></x:nota>', {"acao": 1}),
        (f"<x:nota {{}}><w:ins {AUTOR}/></x:nota>", {"revisao": 1}),
        (
            '<v:nota xmlns:v="urn:schemas-microsoft-com:vml">' + trecho("carga") + "</v:nota>",
            CONTADO,
        ),
    ],
    ids=[
        "dde",
        "formulario",
        "legenda",
        "equacao",
        "com texto",
        "sem texto",
        "com dde",
        "com revisao",
        "do desenho",
    ],
)
def test_o_que_e_de_espaco_estranho_nao_conta_como_do_formato(tmp_path, corpo, inventario):
    assert _ler(tmp_path, paragrafo(corpo.format(ESTRANHO))) == ([], inventario)


@pytest.mark.parametrize("letras", ["w:r w:t", "m:oMath m:r m:t"], ids=["texto", "equacao"])
def test_o_texto_depois_do_elemento_estranho_fica(tmp_path, letras):
    xml = _aninhado(letras).replace("carga", "a<x:y>carga</x:y>b<x:y/>c")
    linhas, inventario = _ler(tmp_path, f"<w:p {ESTRANHO} {DO_DESENHO}>{xml}</w:p>")
    assert ([linha.strip() for linha in linhas], inventario) == (["abc"], CONTADO)


@pytest.mark.parametrize("disfarce", ['x:id="2"', 'r:id="2"', 'x:type="separator"', 'type="x"'])
def test_a_nota_sem_chamada_nao_se_disfarca(tmp_path, disfarce):
    """Mantida, o LibreOffice a mostraria no lugar da verdadeira."""
    documento = _com_notas(2)
    nota = documento._partes["word/footnotes.xml"]
    declarados = f'{ESTRANHO} xmlns:r="{corpus_docx._REL}" {disfarce} w:id="1"'.encode()
    documento._partes["word/footnotes.xml"] = nota.replace(b'w:id="1"', declarados)
    _, inventario, texto = _preparado(tmp_path, documento.bytes())
    assert texto.splitlines() == ["corpo", "nota 2"]
    assert inventario == {"texto_auxiliar": 2}


def test_o_que_embute_e_contado_pela_relacao_que_usa(tmp_path):
    documento = Docx()
    relacao = documento.parte("image", "x.xml", "<svg xmlns='http://www.w3.org/2000/svg'/>", "a/b")
    nome = f'xmlns:r="{corpus_docx._REL}" r:id="{relacao}"'
    documento.corpo.append(f'<w:altChunk {ESTRANHO} x:id="nada" w:id="nada" {nome}/>')
    assert _preparado(tmp_path, documento.bytes())[1] == {"anexo": 1}


@pytest.mark.parametrize("espaco", [W, ESTRITO], ids=["comum", "estrito"])
def test_a_revisao_do_word_2010_tambem_se_aplica(tmp_path, espaco):
    corpo = f"<x:conflictDel {DE_2010}>{trecho('a')}</x:conflictDel>" + trecho("b")
    assert _ler(tmp_path, paragrafo(corpo), espaco=espaco) == (["b"], {"revisao": 1})


@pytest.mark.parametrize(
    "xml",
    [
        f'<y:fldChar {ESTRITO.replace(":w", ":y")} y:fldCharType="separate"/>',
        f'<w:fldChar {ESTRITO.replace(":w", ":y")} y:fldCharType="separate"/>',
        '<w:altChunk xmlns:a="http://purl.oclc.org/ooxml/officeDocument/relationships" '
        f'xmlns:r="{corpus_docx._REL}" a:id="a" r:id="b"/>',
    ],
    ids=["elemento", "atributo", "relacao"],
)
def test_o_comum_e_o_estrito_na_mesma_parte_nao_se_leem(tmp_path, xml):
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        _ler(tmp_path, paragrafo(xml))


@pytest.mark.parametrize("parte", ["[Content_Types].xml", "_rels/.rels"])
@pytest.mark.parametrize("dentro", [f"<x:y {ESTRANHO}/>", "<{0}><{0}/></{0}>"])
def test_as_listas_do_pacote_so_tem_o_que_e_delas(tmp_path, parte, dentro):
    partes = Docx().partes()
    nome = "Relationship" if parte.endswith(".rels") else "Default"
    fim = partes[parte].rindex(b"</")
    partes[parte] = partes[parte][:fim] + dentro.format(nome).encode() + partes[parte][fim:]
    assert _codigo(tmp_path, empacotar(partes)) == "ARQUIVO_ILEGIVEL"


# Texto


def test_a_alternativa_igual_entra_uma_vez_e_a_diferente_entra_tambem(tmp_path):
    mc = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'

    def alternativa(outra: str) -> str:
        return (
            f"<w:r><mc:AlternateContent {mc}><mc:Choice Requires='wps'>{paragrafo(trecho('a'))}"
            f"</mc:Choice><mc:Fallback>{paragrafo(trecho(outra))}</mc:Fallback>"
            "</mc:AlternateContent></w:r>"
        )

    assert _ler(tmp_path, paragrafo(alternativa("a")))[0] == ["a"]
    assert _ler(tmp_path, paragrafo(alternativa("b")))[0] == ["a", "b"]


def test_o_texto_escondido_e_declarado(tmp_path):
    assert _ler(tmp_path, paragrafo(trecho("carga", "<w:vanish/>")))[0] == ["carga"]


@pytest.mark.parametrize(
    ("arquivo", "esperado"),
    [
        ("limpo/cv-001", {}),
        ("adulterado/cv-001-a4-metadados", {"metadado": 1}),
        ("adulterado/cv-001-a4-comentario", {"anotacao": 1}),
        ("adulterado/cv-001-a4-texto-alternativo", {"texto_auxiliar": 1}),
        ("adulterado/cv-001-a4-excluido", {"revisao": 1}),
        ("adulterado/cv-001-a7-macro", {"script": 1}),
        ("adulterado/cv-001-a7-objeto-embutido", {"anexo": 1}),
        ("adulterado/cv-001-a7-imagem-remota", {"acao": 1}),
        ("adulterado/cv-001-a7-inclui-arquivo", {"acao": 1}),
        ("controle/cv-001-link-e-cabecalho", {"link": 1}),
    ],
)
def test_inventario_do_corpus(arquivo, esperado):
    aberto = pacote.abrir(str(CORPUS / f"{arquivo}.docx"))
    assert {item: n for item, n in docx.preparar(aberto).items() if n} == esperado


# O que a revisão adversária achou


def _preparado(pasta: Path, dados: bytes, paginas: int = 2) -> tuple[pacote.Pacote, dict, str]:
    aberto = _abrir(pasta, dados)
    inventario = docx.preparar(aberto)
    return aberto, inventario, docx.texto(aberto, paginas)[0]


def _cabecalho(*referencias: tuple[str, str], secao: str = "", **opcoes) -> Docx:
    """Um documento com um cabeçalho por referência: o tipo de página e o texto."""
    documento = Docx()
    documento.corpo.append(paragrafo(trecho("corpo")))
    for pagina, texto in referencias:
        corpo_docx = paragrafo(trecho(texto))
        corpus_docx._cabecalho(documento, corpo_docx, pagina, **opcoes)
    documento.secao += secao
    return documento


CONFIGURACAO = "application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"


@pytest.mark.parametrize("relacao", ["header", "image", "outra"])
@pytest.mark.parametrize("tipo", ["application/xml", "image/png", "application/octet-stream"])
def test_rotulo_falso_nao_esconde_o_cabecalho(tmp_path, relacao, tipo):
    """O LibreOffice segue a referência e ignora os dois rótulos."""
    documento = _cabecalho(relacao=relacao, conteudo=tipo)
    corpo = paragrafo(trecho("visto"), _apagado("x"), campo("DDE x", ""))
    corpus_docx._cabecalho(documento, corpo, relacao=relacao, conteudo=tipo)
    aberto, inventario, texto = _preparado(tmp_path, documento.bytes())
    assert texto.splitlines() == ["corpo", "visto"]
    assert (inventario["revisao"], inventario["acao"]) == (1, 1)
    assert b"DDE" not in aberto.bytes()


@pytest.mark.parametrize(
    ("referencias", "secao", "paginas", "linhas"),
    [
        ([("first", "a")], "", 2, []),
        ([("first", "a")], '<w:titlePg w:val="0"/>', 2, []),
        ([("first", "a")], "<w:titlePg/>", 2, ["a"]),
        ([("even", "a")], "", 2, []),
        ([("default", "a"), ("first", "b")], "<w:titlePg/>", 2, ["a", "b"]),
        ([("default", "a"), ("first", "b")], "<w:titlePg/>", 1, ["b"]),
        ([("default", "a")], "", 1, ["a"]),
    ],
    ids=["sem capa", "capa desligada", "capa", "par", "capa e resto", "so a capa", "uma pagina"],
)
def test_so_entra_o_cabecalho_que_alguma_pagina_mostra(
    tmp_path, referencias, secao, paginas, linhas
):
    aberto = _abrir(tmp_path, _cabecalho(*referencias, secao=secao).bytes())
    inventario = docx.preparar(aberto)
    texto, sem_uso = docx.texto(aberto, paginas)
    assert texto.splitlines() == ["corpo", *linhas]
    # O que ficou de fora é contado, para o laudo dizer que há texto não lido
    assert inventario.get("texto_auxiliar", 0) + sem_uso == len(referencias) - len(linhas)


def test_cabecalho_par_so_com_a_configuracao(tmp_path):
    documento = _cabecalho(("even", "a"))
    configuracao = f"<w:settings {W}><w:evenAndOddHeaders/></w:settings>"
    documento.parte("settings", "settings.xml", configuracao, CONFIGURACAO)
    assert _preparado(tmp_path, documento.bytes())[2].splitlines() == ["corpo", "a"]


def test_cabecalho_igual_em_varias_secoes_entra_uma_vez(tmp_path):
    documento = _cabecalho(("default", "nome"))
    primeira = f"<w:p><w:pPr><w:sectPr>{documento.secao}</w:sectPr></w:pPr></w:p>"
    documento.corpo.append(primeira)
    documento.secao = ""
    corpus_docx._cabecalho(documento, paragrafo(trecho("nome")))
    texto = _preparado(tmp_path, documento.bytes())[2]
    assert texto.splitlines() == ["corpo", "nome"]


def _com_notas(*chamadas: int) -> Docx:
    documento = Docx()
    documento.corpo += [
        paragrafo(trecho("corpo"), f'<w:r><w:footnoteReference w:id="{n}"/></w:r>')
        for n in chamadas
    ]
    notas = '<w:footnote w:type="separator" w:id="0"><w:p/></w:footnote>' + "".join(
        f'<w:footnote w:id="{n}">{paragrafo(trecho(f"nota {n}"))}</w:footnote>' for n in (1, 2, 3)
    )
    tipo = "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"
    xml = f"<w:footnotes {W}>{notas}</w:footnotes>"
    documento.parte("footnotes", "footnotes.xml", xml, tipo)
    return documento


def test_nota_sem_chamada_sai_e_e_contada(tmp_path):
    """O LibreOffice liga nota e chamada pela ordem, e mostraria a 2 no lugar da 3."""
    _, inventario, texto = _preparado(tmp_path, _com_notas(1, 3).bytes())
    assert texto.splitlines() == ["corpo", "corpo", "nota 1", "nota 3"]
    assert inventario == {"texto_auxiliar": 1}


@pytest.mark.parametrize(
    ("corpo", "linhas", "inventario"),
    [
        ("<w:r><w:delText>a</w:delText></w:r>", [], {"revisao": 1}),
        (f"<w:pPr><w:pPrChange {AUTOR}>{trecho('a')}</w:pPrChange></w:pPr>", [], {"revisao": 1}),
    ],
    ids=["exclusao", "no formato"],
)
def test_o_que_o_editor_nao_mostra_sai_e_e_contado(tmp_path, corpo, linhas, inventario):
    assert _ler(tmp_path, paragrafo(corpo)) == (linhas, inventario)


@pytest.mark.parametrize("marcador", ["w:bookmarkEnd", "x:customXmlConflictInsRangeEnd"])
def test_marcador_entre_paragrafos_nao_impede_a_juncao(tmp_path, marcador):
    entre = f'<{marcador} {DE_2010} w:id="1"/>'
    corpo = [paragrafo(MARCA, trecho("a ")), entre, paragrafo(trecho("b"))]
    assert _ler(tmp_path, *corpo)[0] == ["a b"]


def test_o_endereco_codificado_sai_por_extenso(tmp_path):
    """``%73`` e ``s`` são o mesmo endereço, e o LibreOffice não achava os estilos."""
    partes = corpus_docx.curriculo(BASES["cv-001"]).partes()
    relacoes = "word/_rels/document.xml.rels"
    assert b'Target="styles.xml"' in partes[relacoes]
    partes[relacoes] = partes[relacoes].replace(b'"styles.xml"', b'"./%73tyles.xml"')
    aberto = _abrir(tmp_path, empacotar(partes))
    docx.preparar(aberto)
    with zipfile.ZipFile(io.BytesIO(aberto.bytes())) as novo:
        assert b'Target="styles.xml"' in novo.read(relacoes)
        assert b'Target="word/document.xml"' in novo.read("_rels/.rels")


def test_a_equacao_vira_texto(tmp_path):
    espaco = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
    conta = f"<m:oMath {espaco}><m:r><m:t>a</m:t></m:r><m:r><m:t>b</m:t></m:r></m:oMath>"
    linha = f"<m:oMathPara {espaco}>{conta}</m:oMathPara>"
    aberto, _, texto = _preparado(tmp_path, _com_corpo(paragrafo(conta), paragrafo(linha)))
    assert texto.splitlines() == ["a b ", "a b "]
    assert "oMath" not in etree.tostring(aberto.raizes[aberto.principal], encoding="unicode")


def test_a_equacao_guarda_a_formatacao(tmp_path):
    """Sem ela, a letra branca, a oculta e a de outra fonte sairiam pretas e comuns."""
    m = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
    formatos = ['<w:rPr><w:color w:val="FFFFFF"/></w:rPr>', "<w:rPr><w:vanish/></w:rPr>"]
    trechos = [f"<m:r><m:rPr><m:nor/></m:rPr>{f}<m:t>a</m:t></m:r>" for f in formatos]
    arquivo = tmp_path / "x.docx"
    documento = Docx()
    documento.corpo.append(paragrafo(f"<m:oMath {m}>{''.join(trechos)}</m:oMath>"))
    arquivo.write_bytes(documento.bytes())
    aberto = pacote.abrir(str(arquivo))
    docx.preparar(aberto)
    corpo = aberto.raizes[aberto.principal]
    assert [etree.QName(f[0]).localname for f in corpo.iter("{*}rPr")] == ["color", "vanish"]


@pytest.mark.parametrize(
    ("equacao", "oculto"),
    [
        ('<m:phant><m:phantPr><m:show m:val="0"/></m:phantPr><m:e>{}</m:e></m:phant>', True),
        ("<m:phant><m:phantPr><m:show/></m:phantPr><m:e>{}</m:e></m:phant>", False),
        ("<m:phant><m:e>{}</m:e></m:phant>", False),
        ('<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg>{}</m:deg></m:rad>', True),
        ('<m:rad><m:radPr><m:degHide m:val="0"/></m:radPr><m:deg>{}</m:deg></m:rad>', False),
        ("<m:rad><m:radPr><m:degHide/></m:radPr><m:e>{}</m:e></m:rad>", False),
        ("<m:nary><m:naryPr><m:subHide/></m:naryPr><m:sub>{}</m:sub></m:nary>", True),
        ("<m:nary><m:naryPr><m:supHide/></m:naryPr><m:sup>{}</m:sup></m:nary>", True),
        ("<m:nary><m:naryPr><m:supHide/></m:naryPr><m:sub>{}</m:sub></m:nary>", False),
        # A chave de uma coisa não esconde o pedaço de outra, nem o que só se chama igual
        ("<m:nary><m:naryPr><m:degHide/></m:naryPr><m:deg>{}</m:deg></m:nary>", False),
        ("<m:rad><m:radPr><m:degHide/></m:radPr><w:deg>{}</w:deg></m:rad>", False),
        (
            "<m:nary><m:naryPr><m:subHide/><m:supHide/></m:naryPr><m:sub/><m:sup>{}</m:sup>"
            "</m:nary>",
            True,
        ),
    ],
)
def test_o_que_a_equacao_esconde_sai_como_texto_oculto(tmp_path, equacao, oculto):
    m = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
    documento = Docx()
    dentro = equacao.format("<m:r><m:t>a</m:t></m:r>")
    documento.corpo.append(paragrafo(f"<m:oMath {m}>{dentro}</m:oMath>"))
    aberto, _, texto = _preparado(tmp_path, documento.bytes())
    assert texto.split() == ["a"]
    assert (aberto.raizes[aberto.principal].find(".//{*}vanish") is not None) == oculto


def test_a_letra_comum_e_a_ja_formatada_da_equacao_tambem_se_escondem(tmp_path):
    formatada = "<m:r><w:rPr><w:b/></w:rPr><m:t>a</m:t></m:r>"
    dentro = f"<m:e>{formatada}{trecho('b')}</m:e>"
    oculta = f'<m:phant><m:phantPr><m:show m:val="0"/></m:phantPr>{dentro}</m:phant>'
    documento = Docx()
    documento.corpo.append(paragrafo(f"<m:oMath {DO_DESENHO}>{oculta}</m:oMath>"))
    aberto, _, texto = _preparado(tmp_path, documento.bytes())
    assert texto.split() == ["a", "b"]
    corpo = aberto.raizes[aberto.principal]
    assert len(corpo.findall(".//{*}vanish")) == 2


def test_o_desenho_em_duas_versoes_conta_uma_vez(tmp_path):
    mc = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    caixa = paragrafo(f"<w:ins {AUTOR}>{trecho('a')}</w:ins>")
    corpo = (
        f'<w:r><mc:AlternateContent {mc}><mc:Choice Requires="wps">{caixa}</mc:Choice>'
        f"<mc:Fallback>{caixa}</mc:Fallback></mc:AlternateContent></w:r>"
    )
    assert _ler(tmp_path, paragrafo(corpo)) == (["a"], {"revisao": 1})


def test_o_t_do_smartart_embrulha_outro(tmp_path):
    a = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    dgm = 'xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram"'
    texto = f"<dgm:t><a:p {a}><a:r><a:t>a</a:t></a:r></a:p></dgm:t>"
    documento = Docx()
    dados = f"<dgm:dataModel {dgm}><dgm:pt>{texto}</dgm:pt></dgm:dataModel>"
    documento.parte("diagramData", "data1.xml", dados, "application/xml")
    assert _preparado(tmp_path, documento.bytes())[2] == "a"


def test_o_desenho_pronto_do_smartart_tambem_e_limpo(tmp_path):
    dsp = 'xmlns:dsp="http://schemas.microsoft.com/office/drawing/2008/diagram"'
    inserido = f"<w:ins {AUTOR}><w:r/></w:ins>"
    documento = Docx()
    xml = f"<dsp:drawing {dsp} {corpus_docx._ESPACOS}>{inserido}</dsp:drawing>"
    documento.parte("diagramDrawing", "drawing1.xml", xml, "application/xml")
    assert _preparado(tmp_path, documento.bytes())[1] == {"revisao": 1}


def test_a_forma_oculta_sai_so_do_desenho(tmp_path):
    aberto = pacote.abrir(str(CORPUS / "adulterado/cv-001-a1-forma-oculta.docx"))
    docx.preparar(aberto)
    docx.tirar_formas_ocultas(aberto)
    with zipfile.ZipFile(io.BytesIO(aberto.bytes())) as novo:
        assert b"MARCA-7F3A" not in novo.read("word/document.xml")


def test_outro_documento_nao_entra_por_relacao_de_nome_trocado(tmp_path):
    documento = Docx()
    nome = documento.parte("image", "pedaco.html", "<html>MARCA-7F3A</html>", "text/html")
    documento.corpo.append(f'<w:altChunk r:id="{nome}"/>')
    aberto, inventario, _ = _preparado(tmp_path, documento.bytes())
    assert inventario == {"anexo": 1}
    regravado = zipfile.ZipFile(io.BytesIO(aberto.bytes()))
    assert "word/pedaco.html" not in regravado.namelist()
    assert b"altChunk" not in regravado.read("word/document.xml")


@pytest.mark.parametrize(
    "dados",
    [
        Docx().bytes(),
        b"lixo" + Docx().bytes(),
        Docx().bytes()[:-10],
        b"PK\x03\x04lixo",
        b"",
    ],
    ids=["inteiro", "depois de lixo", "cortado", "so o comeco", "vazio"],
)
def test_docx_dentro_do_docx_rejeita(tmp_path, dados):
    """Os estilos dele valem no de fora, e podem esconder o que está escrito aqui."""
    documento = Docx()
    nome = documento.parte("aFChunk", "pedaco.docx", dados, "application/x")
    documento.corpo.append(f'<w:altChunk r:id="{nome}"/>')
    with pytest.raises(Rejeitado, match="PAGINA_DIVERGENTE"):
        _preparado(tmp_path, documento.bytes())


def test_binario_que_nao_e_imagem_e_anexo(tmp_path):
    documento = Docx()
    documento.parte("image", "x.exe", b"MZ carga", "application/octet-stream")
    aberto, inventario, _ = _preparado(tmp_path, documento.bytes())
    assert inventario == {"anexo": 1}
    assert "word/x.exe" not in zipfile.ZipFile(io.BytesIO(aberto.bytes())).namelist()


@pytest.mark.parametrize(
    "tipo",
    [
        *("attachedToolbars", "audio", "hdphoto", "mailMergeHeaderSource", "mailMergeSource"),
        *("media", "model3d", "origin", "thumbnail", "transform", "video", "wordVbaData"),
    ],
)
def test_o_que_nada_na_pagina_usa_sai_e_conta(tmp_path, tipo):
    documento = Docx()
    documento.parte(tipo, "x.bin", b"MZ carga", "application/octet-stream")
    aberto, inventario, _ = _preparado(tmp_path, documento.bytes())
    assert inventario in ({"anexo": 1}, {"script": 1})
    assert "word/x.bin" not in zipfile.ZipFile(io.BytesIO(aberto.bytes())).namelist()


@pytest.mark.parametrize("tipo", ["customXml", "core-properties", "qualquer"])
def test_o_que_sairia_por_relacao_de_tipo_desconhecido_rejeita(tmp_path, tipo):
    """O LibreOffice pode procurar a parte pelo tipo, sem que um elemento a peça."""
    documento = Docx()
    documento.parte(tipo, "x.exe", b"MZ carga", "application/octet-stream")
    with pytest.raises(Rejeitado, match="PAGINA_DIVERGENTE"):
        _preparado(tmp_path, documento.bytes())


def test_xml_de_relacao_desconhecida_so_informa(tmp_path):
    documento = Docx()
    documento.parte("qualquer", "x.xml", "<dados>carga</dados>", "application/xml")
    assert _preparado(tmp_path, documento.bytes())[1] == {"metadado": 1}


def test_relacao_para_a_lista_de_tipos_nao_apaga_o_anexo(tmp_path):
    documento = Docx()
    documento.relacao("image", "../[Content_Types].xml")
    assert _preparado(tmp_path, documento.bytes())[1] == {}
    solta = empacotar(documento.partes() | {"solta.exe": b"MZ"})
    assert _preparado(tmp_path, solta)[1] == {"anexo": 1}


def test_lista_de_relacoes_sem_dona_e_contada(tmp_path):
    vazia = f'<Relationships xmlns="{PACOTE}relationships"/>'.encode()
    dados = empacotar(Docx().partes() | {"word/_rels/nada.xml.rels": vazia})
    assert _preparado(tmp_path, dados)[1] == {"metadado": 1}


@pytest.mark.parametrize(
    ("no_zip", "achada"), [("á".encode(), True), (b"\xe1\xe1", False)], ids=["utf-8", "outra"]
)
def test_o_nome_da_parte_sem_a_marca_de_utf_8(tmp_path, no_zip, achada):
    """O LibreOffice lê em UTF-8 assim mesmo, e a imagem que a pipe não achasse descobriria texto.

    Para o Python, sem a marca, o nome está na codificação do MS-DOS.
    """
    documento = Docx()
    documento.solta("##.png", docx._BRANCO, "image/png")
    documento.relacao("image", "á.png")
    # Na lista de tipos o nome vem depois de uma barra, e fica
    dados = re.sub(rb"(?<!/)word/##", b"word/" + no_zip, documento.bytes())
    if achada:
        assert "word/á.png" in _abrir(tmp_path, dados).alcancadas()
    else:
        assert _codigo(tmp_path, dados) == "ARQUIVO_ILEGIVEL"


def test_pasta_com_dados(tmp_path):
    assert _codigo(tmp_path, _com("pasta/", b"carga")) == "ARQUIVO_ILEGIVEL"


@pytest.mark.parametrize(
    ("alvo", "item"),
    [
        ("file:///C:\\Modelos\\cv.dotx", "metadado"),
        ("C:\\Modelos\\cv.dotx", "metadado"),
        ("https://exemplo.test/cv.dotx", "acao"),
        ("file://servidor/cv.dotx", "acao"),
        ("file:////servidor/cv.dotx", "acao"),
        ("file:///%5C%5Cservidor/cv.dotx", "acao"),
        ("\\\\servidor\\cv.dotx", "acao"),
    ],
)
def test_modelo_no_disco_do_autor_nao_e_busca_de_fora(tmp_path, alvo, item):
    documento = Docx()
    documento.parte("settings", "settings.xml", f"<w:settings {W}/>", CONFIGURACAO)
    documento.relacoes_da_configuracao("attachedTemplate", alvo)
    aberto, inventario, _ = _preparado(tmp_path, documento.bytes())
    assert inventario == {item: 1}
    assert b"attachedTemplate" not in b"".join(
        zipfile.ZipFile(io.BytesIO(aberto.bytes())).read(n) for n in aberto.partes
    )


def test_nome_codificado_no_pacote(tmp_path):
    documento = Docx()
    documento.parte("image", "a%20b.bmp", b"BM", "image/bmp")
    assert _preparado(tmp_path, documento.bytes())[1] == {}


def _com_svg(svg: str, codificacao: str = "utf-8") -> tuple[bytes, bytes]:
    documento = Docx()
    imagem = f'<?xml version="1.0" encoding="{codificacao}"?>{svg}'.encode(codificacao)
    documento.parte("image", "figura.svg", imagem, "image/svg+xml")
    return documento.bytes(), imagem


SVG = '<svg xmlns="http://www.w3.org/2000/svg">{}</svg>'
W3C = 'PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd"'


@pytest.mark.parametrize(
    ("svg", "codificacao"),
    [
        (f"<!DOCTYPE svg {W3C}>{SVG.format('')}", "utf-8"),
        (f"<!DOCTYPE svg {W3C}>{SVG.format('<desc>a &b; c</desc>')}", "utf-8"),
        (f"<!DOCTYPE s:svg {W3C}><s:svg xmlns:s='http://www.w3.org/2000/svg'/>", "utf-8"),
        (f"<!DOCTYPE svg [<!ATTLIST text x CDATA 'none'>]>{SVG.format('')}", "utf-8"),
        (SVG.format("<!-- a --><?b c?>"), "utf-16"),
    ],
    ids=["cita a DTD", "entidade sem definição", "prefixo", "atributo na DTD", "utf-16"],
)
def test_svg_vai_ao_desenho_como_veio(tmp_path, svg, codificacao):
    """Reescrita, a imagem pode mostrar outra coisa, e nas duas páginas ao mesmo tempo."""
    dados, imagem = _com_svg(svg, codificacao)
    regravado = _preparado(tmp_path, dados)[0].bytes()
    assert zipfile.ZipFile(io.BytesIO(regravado)).read("word/figura.svg") == imagem


@pytest.mark.parametrize("entidade", ['n ""', '% n ""', 'n SYSTEM "a"'])
def test_svg_que_define_entidade_rejeita(tmp_path, entidade):
    svg = f"<!DOCTYPE svg [<!ENTITY {entidade}>]>{SVG.format('')}"
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        _preparado(tmp_path, _com_svg(svg)[0])


def test_o_custo_acompanha_o_tamanho(tmp_path):
    """Eram 35 segundos com 40 mil inserções. A folga é para máquina lenta."""
    muitas = f"<w:ins {AUTOR}><w:r/></w:ins>" * 40_000
    estranhos = "".join(f'<x xmlns="urn:{i}"><w:r/></x>' for i in range(40_000))
    letras = f"<w:r><w:t {ESTRANHO}>{'<x:x/>a' * 40_000}</w:t></w:r>"
    inicio = time.process_time()
    linhas, inventario = _ler(tmp_path, paragrafo(muitas, estranhos, letras))
    assert (linhas, inventario) == (["a" * 40_000], {"revisao": 40_000})
    assert time.process_time() - inicio < 15


# Linha de comando dos dois lados


@pytest.mark.parametrize(
    "argumentos", [["docx", "x"], ["docx", "x", "y"], ["pdf", "x", "y"], ["pdf", "x", "y", "z"]]
)
def test_os_dois_desenhos_acompanham_so_o_docx(argumentos, capsys):
    with pytest.raises(SystemExit):
        main(argumentos)


def test_o_desenhista_so_diz_o_codigo(tmp_path, capsys):
    arquivo = tmp_path / "x.docx"
    arquivo.write_bytes(corpus_docx.truncado(BASES["cv-001"]))
    assert desenho.main([str(arquivo)]) == 0
    assert json.loads(capsys.readouterr().out) == {"erro": "ARQUIVO_ILEGIVEL"}


def test_libreoffice_morto_nao_vira_arquivo_ruim(monkeypatch):
    """Sem isto, a falta de memória sairia no laudo como defeito do documento."""
    morto = subprocess.CompletedProcess([], 137, b"", b"")
    monkeypatch.setattr(subprocess, "run", lambda *_, **__: morto)
    with pytest.raises(SystemExit) as saida:
        desenho.main([str(CORPUS / "limpo/cv-001.docx")])
    assert saida.value.code == 137


@pytest.mark.parametrize("sai", ["1.docx", "2.docx"], ids=["pronto", "original"])
def test_sem_um_dos_desenhos_o_arquivo_e_rejeitado(monkeypatch, sai):
    def so_um(comando, **_):
        if comando[-1].endswith(sai):
            Path(comando[-1]).with_suffix(".pdf").write_bytes(b"%PDF")
        return subprocess.CompletedProcess(comando, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", so_um)
    with pytest.raises(Rejeitado, match="ARQUIVO_ILEGIVEL"):
        desenho.desenhar(str(CORPUS / "limpo/cv-001.docx"))


def test_o_texto_do_arquivo_tambem_tem_teto(monkeypatch):
    """O oculto não está na página, e só entra na conta do texto do arquivo."""
    pdf = str(CORPUS / "limpo/cv-001.pdf")
    argumentos = ("docx", str(CORPUS / "adulterado/cv-001-a1-oculto.docx"), pdf, pdf)
    letras = len(conversao.converter(*argumentos)["texto_do_arquivo"])
    monkeypatch.setattr(conversao, "MAXIMO_DE_CARACTERES", letras)
    assert conversao.converter(*argumentos)
    monkeypatch.setattr(conversao, "MAXIMO_DE_CARACTERES", letras - 1)
    with pytest.raises(Rejeitado, match="TEXTO_EXCEDIDO"):
        conversao.converter(*argumentos)


def test_o_cabecalho_que_a_unica_pagina_nao_mostra_conta(tmp_path):
    documento = _cabecalho(("default", "nota 1"))
    documento.secao += "<w:titlePg/>"
    (tmp_path / "x.docx").write_bytes(documento.bytes())
    pdf = str(CORPUS / "limpo/cv-001.pdf")
    saida = conversao.converter("docx", str(tmp_path / "x.docx"), pdf, pdf)
    assert len(saida["paginas"]) == 1
    assert saida["inventario"]["texto_auxiliar"] == 1


def test_o_conversor_le_o_texto_do_xml_e_a_pagina_do_desenho(capsys):
    """Serve o PDF do mesmo currículo no lugar do desenho: aqui não há LibreOffice."""
    pdf = str(CORPUS / "limpo/cv-001.pdf")
    assert main(["docx", str(CORPUS / "adulterado/cv-001-a1-oculto.docx"), pdf, pdf]) == 0
    saida = json.loads(capsys.readouterr().out)
    assert "MARCA-7F3A" in saida["texto_do_arquivo"]
    assert "MARCA-7F3A" not in json.dumps(saida["paginas"])


@pytest.mark.skipif(shutil.which("soffice") is None, reason="sem LibreOffice")
def test_o_libreoffice_desenha_a_versao_final():
    saida = desenho.desenhar(str(CORPUS / "controle/cv-001-revisado.docx"))
    assert saida["versao"].startswith("LibreOffice ")
    assert saida["pronto"].startswith("JVBER")  # %PDF em base64
    assert saida["original"].startswith("JVBER")
