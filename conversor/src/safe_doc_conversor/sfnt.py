"""O arquivo de fonte, regravado para que só o DOCX decida quando ele é usado.

O LibreOffice escolhe a fonte pelo que está gravado dentro dela: licença, peso, inclinação, largura
e nome do estilo. Quem escreve o arquivo podia usar qualquer um desses campos para a fonte ser
ignorada sem aviso, e a página sairia com a letra declarada, que quem abre no Word não vê.
"""

from __future__ import annotations

import struct
from collections.abc import Sequence
from itertools import pairwise

_CABECALHO = 12
_ENTRADA = struct.Struct(">4sIII")
_LIMITE_DE_TABELAS = 128
"""Com esse tanto, o LibreOffice não abre a fonte."""

_MENOR_TAMANHO = {b"OS/2": 78, b"cmap": 4, b"head": 54, b"hhea": 36, b"hmtx": 4, b"maxp": 6}
"""As tabelas que toda fonte traz. Curta demais, um programa a lê e outro não."""

_ASSINATURAS = (b"\0\1\0\0", b"true")
_CONTORNOS = {b"glyf", b"loca", b"CFF ", b"CFF2"}
"""Só vale o contorno TrueType. O PostScript aceita contas, que o LibreOffice erra ao fazer o PDF:
a página mostrava uma letra, e a tela, outra."""

ESTILOS = {
    "embedRegular": (False, False),
    "embedBold": (True, False),
    "embedItalic": (False, True),
    "embedBoldItalic": (True, True),
}
"""Negrito e itálico, pelo nome com que o DOCX aponta a fonte."""

_PROIBIDA, _VER, _EDITAR = 0x2, 0x4, 0x8
_WINDOWS, _UNICODE, _INGLES = 3, 1, 0x409
_MAXIMO_DE_SUBTABELAS = 16
MAXIMO_DE_LETRAS = 200_000
"""Por tabela. O Unicode tem perto de 160 mil."""

_DE_SIMBOLO = 0xF000
_SIMBOLOS = range(_DE_SIMBOLO, _DE_SIMBOLO + 0x100)
"""A tabela de símbolos guarda aqui as letras, cada uma a esta distância do lugar dela."""


def _tabelas(fonte: bytes) -> dict[bytes, bytes]:
    quantas = int.from_bytes(fonte[4:6])
    entradas = [_ENTRADA.unpack_from(fonte, _CABECALHO + 16 * i) for i in range(quantas)]
    tamanhos = {nome: tamanho for nome, _, _, tamanho in entradas}
    # Tabela repetida deixaria cada programa ler uma
    if len(tamanhos) != quantas or sum(tamanhos.values()) > len(fonte):
        raise ValueError
    if any(inicio + tamanho > len(fonte) for _, _, inicio, tamanho in entradas):
        raise ValueError
    return {nome: fonte[inicio : inicio + tamanho] for nome, _, inicio, tamanho in entradas}


def _montar(assinatura: bytes, tabelas: dict[bytes, bytes]) -> bytes:
    """As somas de conferência ficam em zero: nenhum dos leitores as confere."""
    corpo, entradas = [], []
    inicio = _CABECALHO + 16 * len(tabelas)
    for nome, dados in sorted(tabelas.items()):
        entradas.append(_ENTRADA.pack(nome, 0, inicio, len(dados)))
        corpo.append(dados + bytes(-len(dados) % 4))
        inicio += len(corpo[-1])
    potencia = len(tabelas).bit_length() - 1
    busca = 16 << potencia
    contas = struct.pack(">4H", len(tabelas), busca, potencia, 16 * len(tabelas) - busca)
    return b"".join([assinatura, contas, *entradas, *corpo])


# Que desenho cada letra tem


def _conferir_trechos(comecos: Sequence[int], fins: Sequence[int]) -> None:
    """Trechos fora de ordem ou sobrepostos deixariam cada programa achar a letra num deles."""
    trechos = list(zip(comecos, fins, strict=True))
    if any(comeco > fim for comeco, fim in trechos):
        raise ValueError
    if any(comeco <= anterior for (_, anterior), (comeco, _) in pairwise(trechos)):
        raise ValueError
    if sum(fim - comeco + 1 for comeco, fim in trechos) > MAXIMO_DE_LETRAS:
        raise ValueError


def _em_segmentos(tabela: bytes) -> dict[int, int]:
    dobro = int.from_bytes(tabela[6:8])
    fins, comecos, somas, desvios = (
        struct.unpack_from(f">{dobro // 2}H", tabela, 14 + dobro * i + (2 if i else 0))
        for i in range(4)
    )
    _conferir_trechos(comecos, fins)
    letras = {}
    for i, (comeco, fim, soma, desvio) in enumerate(
        zip(comecos, fins, somas, desvios, strict=True)
    ):
        numeros = range(comeco, fim + 1)
        if desvio:
            onde = 16 + 3 * dobro + 2 * i + desvio
            numeros = struct.unpack_from(f">{len(numeros)}H", tabela, onde)
        for letra, numero in enumerate(numeros, comeco):
            letras[letra] = (numero + soma) & 0xFFFF if numero or not desvio else 0
    return letras


def _em_grupos(tabela: bytes) -> dict[int, int]:
    quantos = int.from_bytes(tabela[12:16])
    numeros = struct.unpack_from(f">{3 * quantos}I", tabela, 16)
    comecos, fins, desenhos = numeros[::3], numeros[1::3], numeros[2::3]
    _conferir_trechos(comecos, fins)
    return {
        letra: desenho + letra - comeco
        for comeco, fim, desenho in zip(comecos, fins, desenhos, strict=True)
        for letra in range(comeco, fim + 1)
    }


def _em_lista(tabela: bytes) -> dict[int, int]:
    primeira, quantas = struct.unpack_from(">HH", tabela, 6)
    return dict(enumerate(struct.unpack_from(f">{quantas}H", tabela, 10), primeira))


_FORMATOS = {4: (">2xH", _em_segmentos), 6: (">2xH", _em_lista), 12: (">4xI", _em_grupos)}
"""Onde cada formato diz o próprio tamanho, e quem o lê."""


def _no_lugar(simbolos: dict[int, int]) -> dict[int, int]:
    letras = {}
    for x, desenho in simbolos.items():
        letra = x - _DE_SIMBOLO if x in _SIMBOLOS else x
        if letras.setdefault(letra, desenho) != desenho:
            raise ValueError
    return letras


def _letras(cmap: bytes) -> dict[int, int]:
    """O desenho de cada letra. A fonte traz mais de uma tabela, e elas têm de concordar."""
    versao, quantas = struct.unpack_from(">HH", cmap)
    if quantas > _MAXIMO_DE_SUBTABELAS:
        raise ValueError
    lidas: list[dict[int, int]] = []
    for i in range(quantas):
        plataforma, codigo, inicio = struct.unpack_from(">HHI", cmap, 4 + 8 * i)
        simbolos = (plataforma, codigo) == (_WINDOWS, 0)
        unicode = (plataforma == 0 and codigo != 5) or (plataforma == 3 and codigo in (1, 10))
        if not simbolos and not unicode:
            continue
        formato = int.from_bytes(cmap[inicio : inicio + 2])
        if versao or formato not in _FORMATOS:
            raise ValueError
        onde, ler = _FORMATOS[formato]
        (tamanho,) = struct.unpack_from(onde, cmap, inicio)
        letras = {x: d for x, d in ler(cmap[inicio : inicio + tamanho]).items() if d}
        letras = _no_lugar(letras) if simbolos else letras
        if letras not in lidas:
            lidas.append(letras)
    if not lidas:
        raise ValueError
    completa = max(lidas, key=len)
    basica = {x: d for x, d in completa.items() if x <= 0xFFFF}
    if any(letras not in (completa, basica) for letras in lidas):
        raise ValueError
    return completa


def _uma_tabela_so(letras: dict[int, int]) -> bytes:
    """A mesma leitura para todo programa. O DOCX também chama a letra pelo lugar de símbolo."""
    de_simbolo = {x: letras[x - _DE_SIMBOLO] for x in _SIMBOLOS if x - _DE_SIMBOLO in letras}
    letras = de_simbolo | letras
    grupos: list[list[int]] = []
    for letra, desenho in sorted(letras.items()):
        if grupos and letra == grupos[-1][1] + 1 and desenho - letra == grupos[-1][2]:
            grupos[-1][1] = letra
        else:
            grupos.append([letra, letra, desenho - letra])
    corpo = b"".join(struct.pack(">3I", a, b, soma + a) for a, b, soma in grupos)
    cabeca = struct.pack(">HHHHI", 0, 1, _WINDOWS, 10, 12)
    return cabeca + struct.pack(">HHIII", 12, 0, 16 + len(corpo), 0, len(grupos)) + corpo


# O que o LibreOffice lê para escolher


def _com(tabela: bytes, onde: int, novo: bytes) -> bytes:
    if onde + len(novo) > len(tabela):
        raise ValueError
    return tabela[:onde] + novo + tabela[onde + len(novo) :]


def _nomes(nome: str) -> bytes:
    """O mesmo nome da lista: é por ele que o LibreOffice procura a letra que falta em outra fonte.

    O do estilo, igual em todas, não desempata nada.
    """
    escritos = {1: nome, 2: "Regular", 4: nome, 6: nome.replace(" ", "")}
    registros, textos = b"", b""
    for i, texto in escritos.items():
        dados = texto.encode("utf-16-be")
        registros += struct.pack(">6H", _WINDOWS, _UNICODE, _INGLES, i, len(dados), len(textos))
        textos += dados
    return struct.pack(">HHH", 0, len(escritos), 6 + len(registros)) + registros + textos


def pronta(fonte: bytes, estilo: str, nome: str) -> bytes:
    """A fonte para o desenho, com o nome e o estilo pedidos e sem a restrição de edição.

    ``ValueError`` diz que ela não se confere: não é uma fonte inteira, a licença proíbe embutir, ou
    dois programas podem ver letras diferentes nela.
    """
    try:
        tabelas = _tabelas(fonte)
        if any(len(tabelas.get(nome, b"")) < menor for nome, menor in _MENOR_TAMANHO.items()):
            raise ValueError
        if fonte[:4] not in _ASSINATURAS or tabelas.keys() & _CONTORNOS != {b"glyf", b"loca"}:
            raise ValueError
        letras = _letras(tabelas[b"cmap"])
    except struct.error:
        raise ValueError from None
    licenca = int.from_bytes(tabelas[b"OS/2"][8:10])
    unidades = int.from_bytes(tabelas[b"head"][18:20])
    posicoes = int.from_bytes(tabelas[b"head"][50:52])
    if licenca & (_PROIBIDA | _VER | _EDITAR) == _PROIBIDA or not unidades or posicoes > 1:
        raise ValueError
    negrito, italico = ESTILOS[estilo]
    peso = struct.pack(">3H", 700 if negrito else 400, 5, 0)  # largura normal, sem restrição
    selecao = 0x20 * negrito | 0x1 * italico or 0x40
    inclinacao = struct.pack(">i", -12 << 16 if italico else 0)
    novas = {
        b"OS/2": _com(_com(tabelas[b"OS/2"], 4, peso), 62, selecao.to_bytes(2)),
        b"head": _com(tabelas[b"head"], 44, (negrito | italico << 1).to_bytes(2)),
        b"cmap": _uma_tabela_so(letras),
        b"name": _nomes(nome),
    }
    if b"post" in tabelas:
        novas[b"post"] = _com(_com(tabelas[b"post"], 4, inclinacao), 12, bytes(4))
    if len(tabelas | novas) >= _LIMITE_DE_TABELAS:
        raise ValueError
    return _montar(fonte[:4], tabelas | novas)
