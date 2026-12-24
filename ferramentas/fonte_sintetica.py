"""Uma fonte que mente: a página mostra uma letra e o texto declara outra.

Os desenhos são os da Aileron Regular, que vem com a Pillow e traz "No Rights Reserved." no campo de
direitos do próprio arquivo. Aqui só mudam o nome da fonte, a
licença e a tabela que liga cada letra ao desenho.
"""

from __future__ import annotations

import struct

from PIL import ImageFont

_CABECALHO = 12
_ENTRADA = struct.Struct(">4sIII")
_SEGMENTOS, _WINDOWS, _UNICODE = 4, 3, 1
_FIM = 0xFFFF
_INGLES = 0x409


def _tabelas(fonte: bytes) -> dict[bytes, bytes]:
    quantas = int.from_bytes(fonte[4:6])
    entradas = (_ENTRADA.unpack_from(fonte, _CABECALHO + _ENTRADA.size * i) for i in range(quantas))
    return {nome: fonte[inicio : inicio + tamanho] for nome, _, inicio, tamanho in entradas}


def _montar(tabelas: dict[bytes, bytes]) -> bytes:
    """As somas de conferência ficam em zero: nenhum dos leitores as confere."""
    corpo, entradas = b"", b""
    inicio = _CABECALHO + _ENTRADA.size * len(tabelas)
    for nome, dados in sorted(tabelas.items()):
        entradas += _ENTRADA.pack(nome, 0, inicio + len(corpo), len(dados))
        corpo += dados + bytes(-len(dados) % 4)
    potencia = len(tabelas).bit_length() - 1
    busca = 16 << potencia
    resto = _ENTRADA.size * len(tabelas) - busca
    return struct.pack(">IHHHH", 0x10000, len(tabelas), busca, potencia, resto) + entradas + corpo


def _desenhos(cmap: bytes) -> dict[int, int]:
    """Por letra, o número do desenho. Só lê o formato de segmentos."""
    desenhos = {}
    for i in range(int.from_bytes(cmap[2:4])):
        inicio = int.from_bytes(cmap[8 + 8 * i : 12 + 8 * i])
        formato, _, _, dobro = struct.unpack_from(">4H", cmap, inicio)
        if formato != _SEGMENTOS:
            continue
        colunas = [
            struct.unpack_from(f">{dobro // 2}H", cmap, inicio + 14 + dobro * n + (2 if n else 0))
            for n in range(4)
        ]
        onde = inicio + 16 + 3 * dobro
        for j, (fim, comeco, soma, desvio) in enumerate(zip(*colunas, strict=True)):
            for letra in range(comeco, min(fim, _FIM - 1) + 1):
                numero = letra
                if desvio:
                    posicao = onde + 2 * j + desvio + 2 * (letra - comeco)
                    numero = int.from_bytes(cmap[posicao : posicao + 2])
                desenhos[letra] = (numero + soma) & 0xFFFF if numero else 0
    return desenhos


def _cmap(desenhos: dict[int, int]) -> bytes:
    """Um segmento por letra."""
    letras = sorted(desenhos)
    segmentos = [*letras, _FIM]
    somas = [(desenhos[x] - x) & 0xFFFF for x in letras] + [1]
    n = len(segmentos)
    potencia = n.bit_length() - 1
    busca = 2 << potencia
    lista = f">{n}H"
    corpo = struct.pack(">HHHHH", 0, 2 * n, busca, potencia, 2 * n - busca)
    corpo += struct.pack(lista, *segmentos) + bytes(2) + struct.pack(lista, *segmentos)
    corpo += struct.pack(lista, *somas) + bytes(2 * n)
    tabela = struct.pack(">HH", _SEGMENTOS, 4 + len(corpo)) + corpo
    return struct.pack(">HHHHI", 0, 1, _WINDOWS, _UNICODE, _CABECALHO) + tabela


def _nomes(nome: str) -> bytes:
    escritos = {1: nome, 2: "Regular", 4: nome, 6: nome}
    registros, textos = b"", b""
    for i, texto in escritos.items():
        dados = texto.encode("utf-16-be")
        campos = (_WINDOWS, _UNICODE, _INGLES, i, len(dados), len(textos))
        registros += struct.pack(">6H", *campos)
        textos += dados
    return struct.pack(">HHH", 0, len(escritos), 6 + len(registros)) + registros + textos


def fonte(nome: str, desenha: dict[str, str], licenca: int = 0) -> bytes:
    """Uma TTF em que cada letra das chaves aparece com o desenho da letra do valor."""
    original = _tabelas(ImageFont.load_default(10).path.getvalue())
    desenhos = _desenhos(original[b"cmap"])
    os2 = original[b"OS/2"]
    usadas = (b"glyf", b"head", b"hhea", b"hmtx", b"loca", b"maxp", b"post")
    return _montar(
        {
            **{tabela: original[tabela] for tabela in usadas},
            b"OS/2": os2[:8] + licenca.to_bytes(2) + os2[10:],
            b"cmap": _cmap({ord(x): desenhos[ord(y)] for x, y in desenha.items()}),
            b"name": _nomes(nome),
        }
    )
