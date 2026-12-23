"""Escritor mínimo de PDF para o corpus sintético. Determinístico e sem compressão variável.

Escreve os objetos à mão, para o gerador controlar cada byte e plantar o que uma biblioteca de
PDF não deixaria: fonte que mostra um texto e declara outro, camada desligada, filtro repetido.
"""

from __future__ import annotations

import zlib

from PIL import Image, ImageDraw, ImageFont

LARGURA, ALTURA = 595, 842
"""A4, em pontos."""

_NOMES_DE_GLIFO = {
    " ": "space",
    ".": "period",
    ",": "comma",
    "-": "hyphen",
    ":": "colon",
    "@": "at",
    **dict(
        zip(
            "0123456789",
            "zero one two three four five six seven eight nine".split(),
            strict=True,
        )
    ),
}


def _literal(texto: str) -> bytes:
    """Texto na codificação da fonte padrão. Erra alto se o caractere não existe nela."""
    dados = texto.encode("cp1252")
    for especial in (b"\\", b"(", b")"):
        dados = dados.replace(especial, b"\\" + especial)
    return b"(" + dados + b")"


def cadeia(texto: str) -> bytes:
    """Cadeia de metadado, anotação ou campo, em UTF-16."""
    return b"<" + ("\ufeff" + texto).encode("utf-16-be").hex().encode() + b">"


def run_length(dados: bytes) -> bytes:
    """RunLengthDecode, seção 7.4.5 da ISO 32000. A saída não depende de versão de zlib."""
    saida = bytearray()
    i = 0
    while i < len(dados):
        fim = i + 1
        while fim < len(dados) and fim - i < 128 and dados[fim] == dados[i]:
            fim += 1
        if fim - i >= 2:
            saida += bytes([257 - (fim - i), dados[i]])
        else:
            while fim < len(dados) and fim - i < 128 and dados[fim] != dados[fim - 1]:
                fim += 1
            if fim < len(dados) and fim - i > 1 and dados[fim] == dados[fim - 1]:
                fim -= 1
            saida += bytes([fim - i - 1]) + dados[i:fim]
        i = fim
    return bytes(saida) + b"\x80"


class _Deflate:
    """Um bloco deflate com os códigos fixos da RFC 1951, no invólucro zlib."""

    def __init__(self) -> None:
        self._valor, self._bits, self._saida = 0, 0, bytearray(b"\x78\x01")
        self._junta(0b011, 3)  # último bloco, códigos fixos

    def _junta(self, valor: int, quantos: int) -> None:
        self._valor |= valor << self._bits
        self._bits += quantos
        while self._bits >= 8:
            self._saida.append(self._valor & 0xFF)
            self._valor >>= 8
            self._bits -= 8

    def _codigo(self, codigo: int, quantos: int) -> None:
        """O código de Huffman entra pelo bit mais alto."""
        self._junta(int(f"{codigo:0{quantos}b}"[::-1], 2), quantos)

    def literal(self, byte: int) -> None:
        if byte < 144:
            self._codigo(0x30 + byte, 8)
        else:
            self._codigo(0x190 + byte - 144, 9)

    def copia_258(self, distancia: int) -> None:
        """Repete 258 bytes, a cópia mais longa do formato."""
        codigo, extras = {1: (0, 0), PERIODO_DOS_ZEROS: (7, 2)}[distancia]
        self._codigo(0b11000101, 8)
        self._codigo(codigo, 5)
        self._junta(0, extras)

    def copias_de_zeros(self, quantas: int) -> None:
        """Oito cópias fecham bytes inteiros. Da segunda oitava em diante, os bytes se repetem."""
        oitavas, resto = divmod(quantas, 8)
        for _ in range(min(oitavas, 1) * 8):
            self.copia_258(1)
        self._saida += self._saida[-PERIODO_DOS_ZEROS:] * max(oitavas - 1, 0)
        for _ in range(resto):
            self.copia_258(1)

    def fim(self, adler: int) -> bytes:
        self._codigo(0, 7)
        if self._bits:
            self._junta(0, 8 - self._bits)
        return bytes(self._saida) + adler.to_bytes(4, "big")


PERIODO_DOS_ZEROS = 13
"""Oito cópias de 13 bits fecham 13 bytes: é o período de um fluxo de zeros comprimido."""


def flate_de_zeros(quantos: int) -> bytes:
    """``quantos`` zeros comprimidos, sem montar os zeros na memória."""
    bloco = _Deflate()
    copias, resto = divmod(quantos - 1, 258)
    for _ in range(1 + resto):
        bloco.literal(0)
    bloco.copias_de_zeros(copias)
    return bloco.fim((quantos % 65521) << 16 | 1)


def flate_periodico(dados: bytes, periodo: int) -> bytes:
    """Comprime dados que se repetem a cada ``periodo`` bytes. O resto vai literal."""
    bloco = _Deflate()
    i = 0
    while i < len(dados):
        if i >= periodo and dados[i : i + 258] == dados[i - periodo : i - periodo + 258]:
            if i + 258 <= len(dados):
                bloco.copia_258(periodo)
                i += 258
                continue
        bloco.literal(dados[i])
        i += 1
    return bloco.fim(zlib.adler32(dados))


def imagem_de_texto(linhas: list[str], largura: int, altura: int, tamanho: int) -> Image.Image:
    """Texto desenhado em preto e branco. A fonte embutida no Pillow não tem acento.

    Texto que não cabe é erro: o gabarito pediria o que a imagem não mostra.
    """
    if not all(linha.isascii() for linha in linhas):
        raise ValueError("a fonte da imagem só tem ASCII")
    imagem = Image.new("1", (largura, altura), 1)
    desenho = ImageDraw.Draw(imagem)
    desenho.fontmode = "1"
    fonte = ImageFont.load_default(tamanho)
    margem = tamanho
    for i, linha in enumerate(linhas):
        canto = (margem, margem + i * round(tamanho * 1.7))
        _, _, direita, base = desenho.textbbox(canto, linha, font=fonte)
        if direita > largura or base > altura:
            raise ValueError("o texto não cabe na imagem")
        desenho.text(canto, linha, font=fonte, fill=0)
    return imagem


class Pagina:
    def __init__(self, largura: int = LARGURA, altura: int = ALTURA) -> None:
        self.largura, self.altura = largura, altura
        self.conteudo: list[bytes] = []
        self.anotacoes: list[int] = []

    def texto(self, x, y, tamanho, texto, *, fonte="F1", cinza=0, modo=0) -> None:
        self.conteudo.append(
            b"BT %.2f g %d Tr /%s %.2f Tf %.2f %.2f Td %s Tj ET"
            % (cinza, modo, fonte.encode(), tamanho, x, y, _literal(texto))
        )

    def codigos(self, x, y, tamanho, codigos: bytes, *, fonte: str) -> None:
        """Texto dado pelos códigos da fonte, para fonte com codificação própria."""
        self.conteudo.append(
            b"BT 0 g /%s %.2f Tf %.2f %.2f Td <%s> Tj ET"
            % (fonte.encode(), tamanho, x, y, codigos.hex().encode())
        )

    def retangulo_branco(self, x, y, largura, altura) -> None:
        self.conteudo.append(b"1 g %.2f %.2f %.2f %.2f re f" % (x, y, largura, altura))

    def imagem(self, nome, x, y, largura, altura) -> None:
        self.conteudo.append(
            b"q %.2f 0 0 %.2f %.2f %.2f cm /%s Do Q" % (largura, altura, x, y, nome.encode())
        )


class Pdf:
    """Junta páginas e objetos. Os números 1 a 3 são o catálogo, a árvore e a fonte padrão."""

    def __init__(self) -> None:
        self._objetos: dict[int, bytes] = {
            3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
        }
        self._proximo = 4
        self.paginas: list[Pagina] = []
        self.catalogo: dict[str, bytes] = {}
        self.metadados: dict[str, str] = {}
        self._fontes = {"F1": 3}
        self._imagens: dict[str, int] = {}
        self._camadas: dict[str, int] = {}

    def objeto(self, corpo: bytes) -> int:
        numero = self._proximo
        self._proximo += 1
        self._objetos[numero] = corpo
        return numero

    def fluxo(self, dados: bytes, dicionario: bytes = b"") -> int:
        cabecalho = b"<< /Length %d %s>>" % (len(dados), dicionario and dicionario + b" ")
        return self.objeto(cabecalho + b"\nstream\n" + dados + b"\nendstream")

    def pagina(self, largura: int = LARGURA, altura: int = ALTURA) -> Pagina:
        self.paginas.append(Pagina(largura, altura))
        return self.paginas[-1]

    def fonte_que_mente(self, nome: str, mostrado: str, declarado: str) -> bytes:
        """Fonte em que cada código desenha um caractere e declara outro. Devolve os códigos.

        ``mostrado`` e ``declarado`` andam em par, posição a posição.
        """
        if len(mostrado) != len(declarado) or len(mostrado) > 200:
            raise ValueError("os dois textos precisam do mesmo tamanho, até 200")
        codigos = bytes(range(33, 33 + len(mostrado)))
        glifos = b" ".join(b"/" + _NOMES_DE_GLIFO.get(c, c).encode() for c in mostrado)
        pares = [
            b"<%02x> <%s>" % (codigo, c.encode("utf-16-be").hex().encode())
            for codigo, c in zip(codigos, declarado, strict=True)
        ]
        # O formato aceita no máximo 100 pares por bloco
        blocos = b"\n".join(
            b"%d beginbfchar\n%s\nendbfchar" % (len(parte), b"\n".join(parte))
            for parte in (pares[i : i + 100] for i in range(0, len(pares), 100))
        )
        mapa = self.fluxo(
            b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
            b"/CMapName /Mapa def /CMapType 2 def\n"
            b"1 begincodespacerange <00> <ff> endcodespacerange\n" + blocos + b"\nendcmap end end"
        )
        self._fontes[nome] = self.objeto(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding "
            b"<< /Type /Encoding /Differences [33 %s] >> /ToUnicode %d 0 R >>" % (glifos, mapa)
        )
        return codigos

    def nova_imagem(self, nome: str, imagem: Image.Image) -> None:
        self._nova_imagem(
            nome,
            run_length(imagem.tobytes()),
            imagem.size,
            b"/BitsPerComponent %d /Filter /RunLengthDecode" % (1 if imagem.mode == "1" else 8),
        )

    def imagem_crua(self, nome: str, dados: bytes, lado: int, dicionario: bytes) -> None:
        self._nova_imagem(nome, dados, (lado, lado), dicionario)

    def _nova_imagem(self, nome, dados, medidas, dicionario) -> None:
        self._imagens[nome] = self.fluxo(
            dados,
            b"/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray "
            % medidas
            + dicionario,
        )

    def camada_desligada(self, nome: str) -> None:
        numero = self.objeto(b"<< /Type /OCG /Name (Camada) >>")
        self._camadas[nome] = numero
        self.catalogo["OCProperties"] = (
            b"<< /OCGs [%d 0 R] /D << /OFF [%d 0 R] /Order [%d 0 R] >> >>"
            % (numero, numero, numero)
        )

    def _nomes(self, itens: dict[str, int]) -> bytes:
        pares = b" ".join(b"/%s %d 0 R" % (n.encode(), i) for n, i in itens.items())
        return b"<< " + pares + b" >>"

    def bytes(self) -> bytes:
        recursos = b"<< /Font %s /XObject %s /Properties %s >>" % (
            self._nomes(self._fontes),
            self._nomes(self._imagens),
            self._nomes(self._camadas),
        )
        filhos = []
        for pagina in self.paginas:
            conteudo = self.fluxo(b"\n".join(pagina.conteudo))
            anotacoes = b" ".join(b"%d 0 R" % n for n in pagina.anotacoes)
            filhos.append(
                self.objeto(
                    b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources %s "
                    b"/Contents %d 0 R /Annots [%s] >>"
                    % (pagina.largura, pagina.altura, recursos, conteudo, anotacoes)
                )
            )
        extras = b" ".join(b"/%s %s" % (k.encode(), v) for k, v in self.catalogo.items())
        self._objetos[1] = b"<< /Type /Catalog /Pages 2 0 R %s >>" % extras
        self._objetos[2] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (
            len(filhos),
            b" ".join(b"%d 0 R" % n for n in filhos),
        )
        rodape = b"/Root 1 0 R"
        if self.metadados:
            pares = b" ".join(
                b"/%s %s" % (k.encode(), cadeia(v)) for k, v in self.metadados.items()
            )
            rodape += b" /Info %d 0 R" % self.objeto(b"<< " + pares + b" >>")

        saida = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        posicoes = []
        for numero in range(1, self._proximo):
            posicoes.append(len(saida))
            saida += b"%d 0 obj\n%s\nendobj\n" % (numero, self._objetos[numero])
        inicio = len(saida)
        saida += b"xref\n0 %d\n0000000000 65535 f \n" % self._proximo
        saida += b"".join(b"%010d 00000 n \n" % p for p in posicoes)
        saida += b"trailer\n<< /Size %d %s >>\nstartxref\n%d\n%%%%EOF\n" % (
            self._proximo,
            rodape,
            inicio,
        )
        return bytes(saida)
