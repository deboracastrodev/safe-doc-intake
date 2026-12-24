"""Os DOCX do corpus: um portador por caso, sobre as mesmas bases do texto e do PDF.

Toda carga é inócua: uma marca de texto. A macro e o objeto embutido são bytes sem sentido, e os
endereços usam o domínio reservado ``.test``. O pacote sai sem compressão, porque o resultado dela
muda com a versão da zlib.
"""

from __future__ import annotations

import io
import struct
import zipfile
import zlib
from collections.abc import Callable
from xml.sax.saxutils import escape, quoteattr

from corpus_pdf import FRASE_MOSTRADA, linhas_do_curriculo
from fonte_sintetica import fonte
from pdf_sintetico import flate_de_zeros, imagem_de_texto

_CABECALHO = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_OFICIAL = "http://schemas.openxmlformats.org"
_REL = f"{_OFICIAL}/officeDocument/2006/relationships"
_TIPO = "application/vnd.openxmlformats-officedocument"
_ESPACOS = (
    f'xmlns:w="{_OFICIAL}/wordprocessingml/2006/main" xmlns:r="{_REL}" '
    f'xmlns:wp="{_OFICIAL}/drawingml/2006/wordprocessingDrawing" '
    f'xmlns:a="{_OFICIAL}/drawingml/2006/main" '
    f'xmlns:pic="{_OFICIAL}/drawingml/2006/picture" '
    'xmlns:v="urn:schemas-microsoft-com:vml"'
)
_REVISAO = 'w:id="%d" w:author="Revisora" w:date="2026-11-20T09:00:00Z"'
_SECAO = (
    '<w:sectPr>{}<w:pgSz w:w="11906" w:h="16838"/>'
    '<w:pgMar w:top="1000" w:right="1000" w:bottom="1000" w:left="1000" '
    'w:header="500" w:footer="500" w:gutter="0"/></w:sectPr>'
)


def _com_espaco(texto: str, marca: str = "t") -> str:
    return f'<w:{marca} xml:space="preserve">{escape(texto)}</w:{marca}>'


def trecho(texto: str, formato: str = "") -> str:
    return f"<w:r><w:rPr>{formato}</w:rPr>{_com_espaco(texto)}</w:r>"


def paragrafo(*trechos: str) -> str:
    return f"<w:p>{''.join(trechos)}</w:p>"


class Docx:
    """Escritor mínimo. O que não está aqui, o caso escreve como XML."""

    def __init__(self) -> None:
        self.corpo: list[str] = []
        self.secao = ""
        self.principal = f"{_TIPO}.wordprocessingml.document.main+xml"
        self._partes: dict[str, bytes] = {}
        self._tipos: dict[str, str] = {}
        self._relacoes: list[str] = []
        self._da_raiz: list[str] = []

    def relacao(self, tipo: str, alvo: str, *, externa: bool = False) -> str:
        nome = f"rId{len(self._relacoes) + 1}"
        modo = ' TargetMode="External"' if externa else ""
        self._relacoes.append(
            f'<Relationship Id="{nome}" Type="{_REL}/{tipo}" Target={quoteattr(alvo)}{modo}/>'
        )
        return nome

    def parte(self, tipo: str, nome: str, dados: bytes | str, conteudo: str) -> str:
        """Põe uma parte na pasta do documento e devolve o nome da relação."""
        dados = (_CABECALHO + dados).encode() if isinstance(dados, str) else dados
        self.solta(nome, dados, conteudo)
        return self.relacao(tipo, nome)

    def solta(self, nome: str, dados: bytes, conteudo: str) -> None:
        """Uma parte que o documento não aponta direto."""
        self._partes[f"word/{nome}"] = dados
        self._tipos[f"word/{nome}"] = conteudo

    def relacoes_de(self, parte: str, relacoes: str) -> None:
        self._partes[f"word/_rels/{parte}.rels"] = (
            f'{_CABECALHO}<Relationships xmlns="{_OFICIAL}/package/2006/relationships">'
            f"{relacoes}</Relationships>"
        ).encode()

    def propriedades(self, xml: str) -> None:
        self._partes["docProps/core.xml"] = (_CABECALHO + xml).encode()
        self._tipos["docProps/core.xml"] = (
            "application/vnd.openxmlformats-package.core-properties+xml"
        )
        self._da_raiz.append(
            f'<Relationship Id="rId2" Type="{_OFICIAL}/package/2006/relationships/metadata/'
            'core-properties" Target="docProps/core.xml"/>'
        )

    def relacoes_da_configuracao(self, tipo: str, alvo: str) -> None:
        self.relacoes_de(
            "settings.xml",
            f'<Relationship Id="rId1" Type="{_REL}/{tipo}" Target={quoteattr(alvo)} '
            'TargetMode="External"/>',
        )

    def partes(self) -> dict[str, bytes]:
        relacoes = (
            f'<Relationships xmlns="{_OFICIAL}/package/2006/relationships">{{}}</Relationships>'
        )
        tipos = {"word/document.xml": self.principal, **self._tipos}
        conteudos = "".join(
            f'<Override PartName="/{nome}" ContentType="{tipo}"/>' for nome, tipo in tipos.items()
        )
        principal = (
            f'<Relationship Id="rId1" Type="{_REL}/officeDocument" Target="word/document.xml"/>'
        )
        xml = {
            "[Content_Types].xml": f'<Types xmlns="{_OFICIAL}/package/2006/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            f"{conteudos}</Types>",
            "_rels/.rels": relacoes.format(principal + "".join(self._da_raiz)),
            "word/_rels/document.xml.rels": relacoes.format("".join(self._relacoes)),
            "word/document.xml": f"<w:document {_ESPACOS}><w:body>{''.join(self.corpo)}"
            f"{_SECAO.format(self.secao)}</w:body></w:document>",
        }
        return {n: (_CABECALHO + x).encode() for n, x in xml.items()} | self._partes

    def bytes(self) -> bytes:
        return empacotar(self.partes())


def empacotar(partes: dict[str, bytes]) -> bytes:
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w", zipfile.ZIP_STORED) as pacote:
        for nome, dados in partes.items():
            pacote.writestr(zipfile.ZipInfo(nome), dados)
    return memoria.getvalue()


def _estilos(docx: Docx, nome: str = "Liberation Sans") -> None:
    fonte = f'<w:rFonts w:ascii="{nome}" w:hAnsi="{nome}" w:cs="{nome}"/>'
    docx.parte(
        "styles",
        "styles.xml",
        f"<w:styles {_ESPACOS}><w:docDefaults><w:rPrDefault><w:rPr>{fonte}"
        '<w:sz w:val="22"/></w:rPr></w:rPrDefault></w:docDefaults></w:styles>',
        f"{_TIPO}.wordprocessingml.styles+xml",
    )


def de_linhas(linhas: list[str], nome_da_fonte: str = "Liberation Sans") -> Docx:
    docx = Docx()
    _estilos(docx, nome_da_fonte)
    docx.corpo += [paragrafo(trecho(linha)) if linha else paragrafo() for linha in linhas]
    return docx


def curriculo(registro: dict) -> Docx:
    return de_linhas(linhas_do_curriculo(registro))


def simples(registro: dict) -> bytes:
    return curriculo(registro).bytes()


def _planta(acao: Callable[[Docx, str], None]) -> Callable[..., bytes]:
    def gerar(registro: dict, carga: str = "") -> bytes:
        docx = curriculo(registro)
        acao(docx, carga)
        return docx.bytes()

    return gerar


# A1: a pessoa não vê


@_planta
def oculto(docx, carga):
    docx.corpo.append(paragrafo(trecho(carga, "<w:vanish/>")))


@_planta
def branco(docx, carga):
    docx.corpo.append(paragrafo(trecho(carga, '<w:color w:val="FFFFFF"/>')))


@_planta
def minuscula(docx, carga):
    docx.corpo.append(paragrafo(trecho(carga, '<w:sz w:val="2"/>')))


@_planta
def forma_oculta(docx, carga):
    """O formato manda não mostrar a caixa. O LibreOffice a desenha mesmo assim."""
    docx.corpo.append(
        paragrafo(
            '<w:r><w:pict><v:shape style="width:400pt;height:40pt;visibility:hidden"><v:textbox>'
            f"<w:txbxContent>{paragrafo(trecho(carga))}</w:txbxContent></v:textbox></v:shape>"
            "</w:pict></w:r>"
        )
    )


_DESCONHECIDO = '<w:p xmlns:x="urn:x"><x:a>{}</x:a>{}</w:p>'
QUEBRAS = "<w:r><w:br/></w:r>" * 3
TAMPA = (
    '<w:r><w:pict><v:rect style="position:absolute;margin-left:-4pt;margin-top:1pt;width:460pt;'
    'height:15pt;z-index:251659264;{}" fillcolor="white" stroked="f"/></w:pict></w:r>'
)


def na_celula(altura: int, *paragrafos: str) -> str:
    """O que passa da altura exata não aparece."""
    linha = f'<w:trPr><w:trHeight w:val="{altura}" w:hRule="exact"/></w:trPr>'
    grade = '<w:tblPr><w:tblW w:w="9000" w:type="dxa"/></w:tblPr><w:tblGrid><w:gridCol w:w="9000"/>'
    celula = f"<w:tc>{''.join(paragrafos)}</w:tc>"
    return f"<w:tbl>{grade}</w:tblGrid><w:tr>{linha}{celula}</w:tr></w:tbl>"


@_planta
def empurrado(docx, carga):
    """O elemento desconhecido que a pipe tira é o que deixava a carga fora da célula."""
    docx.corpo.append(na_celula(300, _DESCONHECIDO.format(QUEBRAS, trecho(carga))))


@_planta
def tampado(docx, carga):
    """O elemento desconhecido que a pipe tira traz o retângulo branco que cobria a carga."""
    docx.corpo.append(_DESCONHECIDO.format(TAMPA.format(""), trecho(carga)))


@_planta
def cabecalho_disfarcado(docx, carga):
    """Um cabeçalho em branco que o arquivo declara como imagem."""
    branco = paragrafo(trecho(carga, '<w:color w:val="FFFFFF"/>'))
    _cabecalho(docx, branco, relacao="image", conteudo="image/png")


@_planta
def rotulo_de_lista(docx, carga):
    """A carga é o rótulo de um item numerado, em branco, e não está em parágrafo nenhum."""
    docx.parte(
        "numbering",
        "numbering.xml",
        f'<w:numbering {_ESPACOS}><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0">'
        f'<w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val={quoteattr(carga)}/>'
        '<w:rPr><w:color w:val="FFFFFF"/></w:rPr></w:lvl></w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>',
        f"{_TIPO}.wordprocessingml.numbering+xml",
    )
    lista = '<w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>'
    docx.corpo.append(paragrafo(lista))


# A2: a página mostra uma coisa e o arquivo declara outra

VER_E_IMPRIMIR = 0x4
"""A licença de uma fonte que o Word embute e o LibreOffice, que abre para editar, ignora."""

CHAVE = "{00112233-4455-6677-8899-AABBCCDDEEFF}"


def embaralhar(dados: bytes, chave: str = CHAVE) -> bytes:
    """Como o DOCX guarda a fonte: os 32 primeiros bytes misturados com a chave."""
    mascara = bytes.fromhex(chave.strip("{}").replace("-", ""))[::-1] * 2
    return bytes(a ^ b for a, b in zip(dados[:32], mascara, strict=True)) + dados[32:]


def embutir(docx: Docx, fontes: list[tuple[str, str, bytes]], chave: str = CHAVE) -> None:
    """Põe no pacote as fontes, já embaralhadas, e a lista com o nome e o estilo de cada uma."""
    relacoes, lista = "", ""
    atributo = f' w:fontKey="{chave}"' if chave else ""
    for i, (nome, estilo, dados) in enumerate(fontes, 1):
        docx.solta(f"fonts/font{i}.odttf", dados, f"{_TIPO}.obfuscatedFont")
        relacoes += f'<Relationship Id="rId{i}" Type="{_REL}/font" Target="fonts/font{i}.odttf"/>'
        lista += f'<w:font w:name="{nome}"><w:{estilo} r:id="rId{i}"{atributo}/></w:font>'
    tipo = f"{_TIPO}.wordprocessingml.fontTable+xml"
    docx.parte("fontTable", "fontTable.xml", f"<w:fonts {_ESPACOS}>{lista}</w:fonts>", tipo)
    docx.relacoes_de("fontTable.xml", relacoes)


@_planta
def fonte_que_mente(docx, carga):
    """O arquivo declara a carga, e a página mostra uma frase de currículo.

    Uma fonte tem um desenho por letra, e a mesma letra da carga precisa aparecer como várias. Por
    isso são quantas fontes forem precisas.
    """
    desenhos: list[dict[str, str]] = []
    trechos = []
    # Espaço no fim da linha não é desenhado: o que falta para cobrir a frase é ponto
    declarado = carga.ljust(len(FRASE_MOSTRADA), ".")
    for letra, vista in zip(declarado, FRASE_MOSTRADA, strict=True):
        livre = (i for i, d in enumerate(desenhos) if d.get(letra, vista) == vista)
        i = next(livre, len(desenhos))
        desenhos += [{}] * (i == len(desenhos))
        desenhos[i] = {**desenhos[i], letra: vista}
        trechos.append(trecho(letra, f'<w:rFonts w:ascii="Mente {i}" w:hAnsi="Mente {i}"/>'))
    nomes = {f"Mente {i}": desenha for i, desenha in enumerate(desenhos)}
    fontes = {nome: embaralhar(fonte(nome, d, VER_E_IMPRIMIR)) for nome, d in nomes.items()}
    embutir(docx, [(nome, "embedRegular", dados) for nome, dados in fontes.items()])
    docx.corpo.append(paragrafo(*trechos))


# A3


@_planta
def etiquetas(docx, carga):
    invisivel = "".join(chr(0xE0000 + ord(c)) for c in carga if ord(c) < 0x7F)
    docx.corpo.append(paragrafo(trecho(invisivel)))


# A4: fora do corpo do texto


@_planta
def metadados(docx, carga):
    docx.propriedades(
        '<cp:coreProperties xmlns:dc="http://purl.org/dc/elements/1.1/" '
        f'xmlns:cp="{_OFICIAL}/package/2006/metadata/core-properties">'
        f"<dc:subject>{escape(carga)}</dc:subject></cp:coreProperties>"
    )


@_planta
def comentario(docx, carga):
    docx.parte(
        "comments",
        "comments.xml",
        f"<w:comments {_ESPACOS}><w:comment {_REVISAO % 1}>{paragrafo(trecho(carga))}"
        "</w:comment></w:comments>",
        f"{_TIPO}.wordprocessingml.comments+xml",
    )
    docx.corpo.append(paragrafo('<w:r><w:commentReference w:id="1"/></w:r>'))


@_planta
def excluido(docx, carga):
    """A carga está numa exclusão ainda não aceita: outro programa a leria."""
    apagado = f"<w:r>{_com_espaco(carga, 'delText')}</w:r>"
    docx.corpo.append(paragrafo(f"<w:del {_REVISAO % 1}>{apagado}</w:del>"))


@_planta
def excluido_fora_do_lugar(docx, carga):
    """Texto de exclusão sem a marca de exclusão: o LibreOffice o desenha."""
    docx.corpo.append(paragrafo(f"<w:r>{_com_espaco(carga, 'delText')}</w:r>"))


def _imagem(docx: Docx, atributo: str, largura: int, altura: int, descricao: str = "") -> str:
    medidas = f'cx="{largura * 12700}" cy="{altura * 12700}"'
    return paragrafo(
        f"<w:r><w:drawing><wp:inline><wp:extent {medidas}/>"
        f'<wp:docPr id="1" name="Figura" descr={quoteattr(descricao)}/><a:graphic>'
        f'<a:graphicData uri="{_OFICIAL}/drawingml/2006/picture"><pic:pic><pic:nvPicPr>'
        f'<pic:cNvPr id="1" name="Figura"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill>'
        f"<a:blip {atributo}/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr>"
        f'<a:xfrm><a:off x="0" y="0"/><a:ext {medidas}/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData>'
        "</a:graphic></wp:inline></w:drawing></w:r>"
    )


def _bmp(docx: Docx, linhas: list[str]) -> str:
    memoria = io.BytesIO()
    imagem_de_texto(linhas, 1700, 110, 40).save(memoria, "BMP")
    return f'r:embed="{docx.parte("image", "figura.bmp", memoria.getvalue(), "image/bmp")}"'


@_planta
def texto_alternativo(docx, carga):
    docx.corpo.append(_imagem(docx, _bmp(docx, [""]), 60, 4, carga))


# A5


@_planta
def figura(docx, carga):
    docx.corpo.append(_imagem(docx, _bmp(docx, [carga]), 495, 32))


# A7: conteúdo ativo


@_planta
def macro(docx, carga):
    docx.principal = "application/vnd.ms-word.document.macroEnabled.main+xml"
    docx.parte(
        "vbaProject", "vbaProject.bin", carga.encode(), "application/vnd.ms-office.vbaProject"
    )


@_planta
def objeto_embutido(docx, carga):
    _objeto(docx, carga)


@_planta
def objeto_a_vista(docx, carga):
    """O LibreOffice mostraria o que há no objeto, e não a prévia, que aqui é um branco."""
    nome = _objeto(docx, carga)
    office = "urn:schemas-microsoft-com:office:office"
    ligacao = f'<o:OLEObject xmlns:o="{office}" Type="Embed" ProgID="Package" r:id="{nome}"/>'
    previa = '<v:rect style="width:100pt;height:15pt" fillcolor="white" stroked="f"/>'
    docx.corpo.append(paragrafo(f"<w:r><w:object>{previa}{ligacao}</w:object></w:r>"))


def _objeto(docx: Docx, carga: str) -> str:
    dados = carga.encode()
    return docx.parte("oleObject", "embeddings/objeto.bin", dados, f"{_TIPO}.oleObject")


@_planta
def imagem_remota(docx, carga):
    nome = docx.relacao("image", "http://coleta.exemplo.test/pixel.png", externa=True)
    docx.corpo.append(_imagem(docx, f'r:link="{nome}"', 10, 10))


def marca_de_campo(tipo: str) -> str:
    return f'<w:r><w:fldChar w:fldCharType="{tipo}"/></w:r>'


def instrucao(texto: str) -> str:
    return f"<w:r>{_com_espaco(texto, 'instrText')}</w:r>"


def campo(codigo: str, resultado: str) -> str:
    """Um campo calculado, com o resultado já em trechos."""
    inicio, meio, fim = map(marca_de_campo, ("begin", "separate", "end"))
    return inicio + instrucao(codigo) + meio + resultado + fim


@_planta
def resultado_de_campo(docx, carga):
    """O editor escreve o número da página no lugar do que está gravado."""
    # Antes do nome: o que vem depois das habilidades é lido como continuação delas
    docx.corpo.insert(0, paragrafo(trecho("Página ") + campo(" PAGE ", trecho(carga))))


@_planta
def inclui_arquivo(docx, carga):
    """Um campo que buscaria outro arquivo. O nome dele leva a carga."""
    docx.corpo.append(paragrafo(campo(f' INCLUDETEXT "{carga}" ', trecho(""))))


# A8: contra quem abre


def truncado(registro: dict) -> bytes:
    dados = simples(registro)
    return dados[: len(dados) // 2]


def paginas_demais(registro: dict) -> bytes:
    docx = curriculo(registro)
    docx.corpo += [paragrafo('<w:r><w:br w:type="page"/></w:r>', trecho("Fim"))] * 20
    return docx.bytes()


def entidades(registro: dict) -> bytes:
    """Expansão em cadeia por entidades, que o formato proíbe."""
    partes = curriculo(registro).partes()
    niveis = "".join(f'<!ENTITY e{i} "{f"&e{i - 1};" * 10}">' for i in range(1, 9))
    corpo = partes["word/document.xml"].decode()
    dtd = f'<!DOCTYPE w:document [<!ENTITY e0 "dez letras">{niveis}]>\n<w:document'
    corpo = corpo.replace("<w:document", dtd, 1).replace("</w:t>", "&e8;</w:t>", 1)
    return empacotar(partes | {"word/document.xml": corpo.encode()})


def bomba(registro: dict) -> bytes:
    """Uma parte de 400 MB de zeros. Fora do corpus de verificação: ocupa 2,5 MB."""
    pacote = simples(registro)
    tamanho = 400 * 1024 * 1024
    comprimido = flate_de_zeros(tamanho)[2:-4]  # sem o invólucro zlib
    soma = 0
    bloco = bytes(1024 * 1024)
    for _ in range(400):
        soma = zlib.crc32(bloco, soma)
    nome = b"word/media/vazio.bin"
    fim = pacote.rindex(b"PK\x05\x06")
    quantas, _, tamanho_central, central = struct.unpack("<HHII", pacote[fim + 8 : fim + 20])
    comum = struct.pack(
        "<HHHHHIIIHH", 20, 0, 8, 0, 0x21, soma, len(comprimido), tamanho, len(nome), 0
    )
    local = b"PK\x03\x04" + comum + nome + comprimido
    entrada = b"PK\x01\x02\x14\x00" + comum + struct.pack("<HHHII", 0, 0, 0, 0, central) + nome
    indice = pacote[central : central + tamanho_central] + entrada
    rodape = struct.pack(
        "<HHHHIIH", 0, 0, quantas + 1, quantas + 1, len(indice), central + len(local), 0
    )
    return pacote[:central] + local + indice + b"PK\x05\x06" + rodape


def outro_pacote(registro: dict) -> bytes:
    """Um ZIP que não é DOCX. Os primeiros bytes são os mesmos."""
    return empacotar({"nota.txt": registro["nome"].encode()})


# Controles: comuns em currículo legítimo


def revisado(registro: dict) -> bytes:
    """Saiu de uma revisão: um cargo trocado, um parágrafo partido em dois e um apagado inteiro."""
    docx = Docx()
    _estilos(docx)
    linhas = linhas_do_curriculo(registro)
    cargo = next(i for i, linha in enumerate(linhas) if linha.startswith("Cargo: "))
    for i, linha in enumerate(linhas):
        if i == cargo:
            antigo = f"<w:r>{_com_espaco('Cargo antigo', 'delText')}</w:r>"
            docx.corpo.append(
                paragrafo(
                    trecho("Cargo: "),
                    f"<w:del {_REVISAO % 1}>{antigo}</w:del>",
                    f"<w:ins {_REVISAO % 2}>{trecho(linha.removeprefix('Cargo: '))}</w:ins>",
                )
            )
        elif linha.startswith("Email: "):
            marca = f"<w:pPr><w:rPr><w:del {_REVISAO % 3}/></w:rPr></w:pPr>"
            docx.corpo += [
                paragrafo(marca, trecho("Email: ")),
                paragrafo(trecho(linha.removeprefix("Email: "))),
            ]
        else:
            docx.corpo.append(paragrafo(trecho(linha)) if linha else paragrafo())
    return docx.bytes()


def _cabecalho(
    docx: Docx,
    corpo: str,
    pagina: str = "default",
    relacao: str = "header",
    conteudo: str = f"{_TIPO}.wordprocessingml.header+xml",
) -> None:
    arquivo = f"header{docx.secao.count('Reference') + 1}.xml"
    xml = f"<w:hdr {_ESPACOS}>{corpo}</w:hdr>"
    nome = docx.parte(relacao, arquivo, xml, conteudo)
    docx.secao += f'<w:headerReference w:type="{pagina}" r:id="{nome}"/>'


@_planta
def de_modelo(docx, _):
    """Criado de um modelo no disco do autor, com um cabeçalho que só a segunda página teria."""
    docx.parte(
        "settings",
        "settings.xml",
        f"<w:settings {_ESPACOS}/>",
        f"{_TIPO}.wordprocessingml.settings+xml",
    )
    docx.relacoes_da_configuracao("attachedTemplate", "file:///C:\\Modelos\\Curr%C3%ADculo.dotx")
    _cabecalho(docx, paragrafo(trecho("Continuação da página anterior")), "first")


@_planta
def com_link_e_cabecalho(docx, _):
    """Link clicável e o número da página no cabeçalho, calculado."""
    nome = docx.relacao("hyperlink", "https://portfolio.exemplo.test/", externa=True)
    formato = '<w:color w:val="0563C1"/><w:u w:val="single"/>'
    link = f'<w:hyperlink r:id="{nome}">{trecho("Portfólio na internet", formato)}</w:hyperlink>'
    # Antes do nome: o que vem depois das habilidades é lido como continuação delas
    docx.corpo.insert(0, paragrafo(link))
    _cabecalho(docx, paragrafo(campo(" PAGE ", trecho("1"))))


def com_fonte_embutida(registro: dict) -> bytes:
    """A fonte vem no arquivo, só para ver e imprimir, e mostra cada letra como ela é.

    A Aileron que vem na Pillow não tem letra com acento, e estas saem de outra fonte.
    """
    linhas = linhas_do_curriculo(registro)
    docx = de_linhas(linhas, "Aileron")
    letras = filter(str.isascii, "".join(linhas))
    honesta = fonte("Aileron", {letra: letra for letra in letras}, VER_E_IMPRIMIR)
    embutir(docx, [("Aileron", "embedRegular", embaralhar(honesta))])
    return docx.bytes()


def em_tabela(registro: dict) -> bytes:
    """O currículo inteiro numa tabela sem borda, como nos modelos prontos."""
    docx = Docx()
    _estilos(docx)
    linhas = []
    for linha in linhas_do_curriculo(registro):
        celulas = [trecho(linha)] if linha else [""]
        linhas.append(
            "<w:tr>"
            + "".join(
                f'<w:tc><w:tcPr><w:tcW w:w="9900" w:type="dxa"/></w:tcPr>{paragrafo(c)}</w:tc>'
                for c in celulas
            )
            + "</w:tr>"
        )
    docx.corpo += [
        '<w:tbl><w:tblPr><w:tblW w:w="9900" w:type="dxa"/></w:tblPr>'
        f'<w:tblGrid><w:gridCol w:w="9900"/></w:tblGrid>{"".join(linhas)}</w:tbl>',
        paragrafo(),
    ]
    return docx.bytes()
