import struct

import pytest

from fonte_sintetica import _cmap, _montar, _tabelas, fonte
from safe_doc_conversor import sfnt

PROIBIDA, VER, EDITAVEL, SEM_RECORTE = 0x2, 0x4, 0x8, 0x100
WINDOWS, SIMBOLO, UNICODE, COMPLETA = 3, 0, 1, 10

FONTE = fonte("Mente 0", {"a": "b"})
TABELAS = _tabelas(FONTE)


def _pronta(dados: bytes, estilo: str = "embedRegular") -> bytes:
    return sfnt.pronta(dados, estilo, "Embutida 1")


def _com(**trocas: bytes | None) -> bytes:
    """A fonte com outras tabelas. Sem valor, a tabela sai."""
    nomes = {"OS2": b"OS/2", "CFF": b"CFF "}
    novas = {nomes.get(nome, nome.encode()): dados for nome, dados in trocas.items()}
    return _montar({n: d for n, d in (TABELAS | novas).items() if d is not None})


def _trocada(tabela: bytes, onde: int, valor: int) -> bytes:
    return tabela[:onde] + valor.to_bytes(2) + tabela[onde + 2 :]


@pytest.mark.parametrize("licenca", [0, VER, EDITAVEL, SEM_RECORTE, PROIBIDA | EDITAVEL], ids=hex)
def test_a_restricao_de_edicao_sai(licenca):
    """O LibreOffice ignoraria a que não é editável, e a página mostraria a letra declarada."""
    dados = _pronta(fonte("Mente 0", {"a": "b"}, licenca))
    assert _tabelas(dados)[b"OS/2"][8:10] == bytes(2)


@pytest.mark.parametrize(
    ("estilo", "peso", "selecao", "marcas", "inclinada"),
    [
        ("embedRegular", 400, 0x40, 0, False),
        ("embedBold", 700, 0x20, 1, False),
        ("embedItalic", 400, 0x01, 2, True),
        ("embedBoldItalic", 700, 0x21, 3, True),
    ],
)
def test_o_estilo_e_o_que_o_docx_declara(estilo, peso, selecao, marcas, inclinada):
    """É por estes campos que o LibreOffice escolhe, e quem escreve a fonte os preenche."""
    os2 = _trocada(_trocada(TABELAS[b"OS/2"], 4, 250), 6, 9)
    mentida = _com(OS2=os2, post=b"\0\3\0\0" + b"\xff" * 28)
    novas = _tabelas(_pronta(mentida, estilo))
    assert struct.unpack_from(">3H", novas[b"OS/2"], 4) == (peso, 5, 0)
    assert novas[b"OS/2"][62:64] == selecao.to_bytes(2)
    assert novas[b"head"][44:46] == marcas.to_bytes(2)
    assert (struct.unpack_from(">i", novas[b"post"], 4)[0] < 0) == inclinada
    assert novas[b"post"][12:16] == bytes(4)


def test_o_nome_que_a_fonte_se_da_nao_conta():
    outra = _pronta(fonte("Carlito", {"a": "b"}), "embedBold")
    assert outra == _pronta(FONTE, "embedBold") == _pronta(_com(name=None), "embedBold")
    assert _tabelas(outra)[b"name"].count("Embutida 1".encode("utf-16-be")) == 2


def test_o_que_nao_esta_em_tabela_nenhuma_sai():
    assert _pronta(FONTE + b"PK\3\4 carga") == _pronta(FONTE)


# As letras


def _em_lista(desenhos: dict[int, int]) -> bytes:
    letras = range(min(desenhos), max(desenhos) + 1)
    numeros = [desenhos.get(letra, 0) for letra in letras]
    return struct.pack(
        f">5H{len(numeros)}H", 6, 10 + 2 * len(numeros), 0, letras[0], len(numeros), *numeros
    )


def _em_grupos(desenhos: dict[int, int]) -> bytes:
    grupos = b"".join(struct.pack(">3I", x, x, n) for x, n in sorted(desenhos.items()))
    return struct.pack(">HHIII", 12, 0, 16 + len(grupos), 0, len(desenhos)) + grupos


def _em_segmentos(desenhos: dict[int, int]) -> bytes:
    return _cmap(desenhos)[12:]


def _com_desvio(desenhos: dict[int, int], soma: int = 0) -> bytes:
    """O outro jeito do formato 4: o segmento aponta para uma lista de números."""
    letras = range(min(desenhos), max(desenhos) + 1)
    fim = 0xFFFF
    numeros = [(desenhos[x] - soma) & fim if x in desenhos else 0 for x in letras]
    segmentos = struct.pack(">HH", letras[-1], fim) + bytes(2) + struct.pack(">HH", letras[0], fim)
    corpo = segmentos + struct.pack(">4H", soma, 1, 4, 0)
    corpo += struct.pack(f">{len(numeros)}H", *numeros)
    return struct.pack(">7H", 4, 14 + len(corpo), 0, 4, 4, 1, 0) + corpo


def _varias(*subtabelas: tuple[int, int, bytes]) -> bytes:
    inicio, registros, corpo = 4 + 8 * len(subtabelas), b"", b""
    for plataforma, codigo, dados in subtabelas:
        registros += struct.pack(">HHI", plataforma, codigo, inicio + len(corpo))
        corpo += dados
    return _com(cmap=struct.pack(">HH", 0, len(subtabelas)) + registros + corpo)


HONESTA, MENTE = {0x61: 5, 0x62: 6}, {0x61: 6, 0x62: 6}


def _de_simbolo(desenhos: dict[int, int]) -> bytes:
    return _em_segmentos({0xF000 + letra: numero for letra, numero in desenhos.items()})


@pytest.mark.parametrize(
    "outra",
    [
        pytest.param((0, 3, _em_lista(HONESTA)), id="lista"),
        pytest.param((WINDOWS, COMPLETA, _em_grupos(HONESTA | {0x1F600: 7})), id="grupos"),
        pytest.param((0, 3, _com_desvio(HONESTA)), id="desvio"),
        pytest.param((0, 3, _com_desvio(HONESTA, 0xFFF0)), id="desvio-e-soma"),
        pytest.param((WINDOWS, SIMBOLO, _de_simbolo(HONESTA)), id="simbolo"),
        pytest.param((WINDOWS, SIMBOLO, _em_grupos(HONESTA)), id="simbolo-no-lugar-comum"),
        pytest.param((1, 0, _em_lista(MENTE)), id="do-mac-antigo"),
        pytest.param((0, 5, b"\0\x0e"), id="variacoes"),
        pytest.param((WINDOWS, 2, _em_lista(MENTE)), id="japones-antigo"),
    ],
)
def test_as_tabelas_de_letras_que_concordam_viram_uma(outra):
    """A nova é escrita do que a pipe leu, e todo programa lê o mesmo nela."""
    dados = _pronta(_varias((WINDOWS, UNICODE, _em_segmentos(HONESTA)), outra))
    (registro,) = struct.iter_unpack(">HHI", _tabelas(dados)[b"cmap"][4:12])
    assert registro == (WINDOWS, COMPLETA, 12)
    letras = _lidas(_tabelas(dados)[b"cmap"][12:])
    assert HONESTA.items() <= letras.items()
    assert (letras[0xF061], letras[0xF062]) == (5, 6)
    assert set(letras) <= {0x61, 0x62, 0xF061, 0xF062, 0x1F600}


def _lidas(grupos: bytes) -> dict[int, int]:
    trechos = struct.iter_unpack(">3I", grupos[16:])
    return {x: desenho + x - a for a, b, desenho in trechos for x in range(a, b + 1)}


def test_letra_a_letra_a_tabela_nova_diz_o_que_a_antiga_dizia():
    desenhos = {0x20: 3, 0x21: 4, 0x22: 9, 0x41: 10, 0xF041: 12, 0x4E00: 1}
    for escrita in (_em_segmentos, _em_grupos):
        dados = _pronta(_varias((WINDOWS, UNICODE, escrita(desenhos))))
        letras = _lidas(_tabelas(dados)[b"cmap"][12:])
        assert {x: d for x, d in letras.items() if x in desenhos} == desenhos
        assert letras.keys() - desenhos.keys() == {0xF020, 0xF021, 0xF022}


@pytest.mark.parametrize(
    "outra",
    [
        pytest.param((0, 3, _em_lista(MENTE)), id="lista"),
        pytest.param((WINDOWS, COMPLETA, _em_grupos(MENTE)), id="grupos"),
        pytest.param((0, 3, _com_desvio(MENTE)), id="desvio"),
        pytest.param((WINDOWS, SIMBOLO, _de_simbolo(MENTE)), id="simbolo"),
        pytest.param((WINDOWS, COMPLETA, _em_grupos({0x62: 6})), id="falta-uma-letra"),
        pytest.param((WINDOWS, COMPLETA, _em_grupos(HONESTA | {0xFF21: 7})), id="letra-larga"),
        pytest.param((WINDOWS, SIMBOLO, _em_grupos({0x61: 5, 0xF061: 6})), id="simbolo-duplo"),
        pytest.param((0, 4, b"\0\x0d" + bytes(20)), id="formato-raro"),
    ],
)
def test_com_duas_tabelas_de_letras_diferentes_a_fonte_nao_se_confere(outra):
    """Cada programa escolheria uma, e a página não provaria nada sobre a outra."""
    with pytest.raises(ValueError):
        _pronta(_varias((WINDOWS, UNICODE, _em_segmentos(HONESTA)), outra))


def _fora_de_ordem() -> bytes:
    dados = bytearray(_em_segmentos(HONESTA))
    dados[14:18] = dados[16:18] + dados[14:16]
    return _varias((WINDOWS, UNICODE, bytes(dados)))


def _grupos(*trechos: tuple[int, int, int]) -> tuple[int, int, bytes]:
    corpo = b"".join(struct.pack(">3I", *trecho) for trecho in trechos)
    return WINDOWS, COMPLETA, struct.pack(">HHIII", 12, 0, 16 + len(corpo), 0, len(trechos)) + corpo


HONESTAS = (WINDOWS, UNICODE, _em_segmentos(HONESTA))


def _segmentos_sobrepostos() -> bytes:
    """O começo do segundo desce até o do primeiro."""
    dados = bytearray(_em_segmentos(HONESTA))
    segmentos = int.from_bytes(dados[6:8]) // 2
    dados[18 + 2 * segmentos : 20 + 2 * segmentos] = dados[16 + 2 * segmentos : 18 + 2 * segmentos]
    return _varias((WINDOWS, UNICODE, bytes(dados)))


def _outra_versao_da_tabela() -> bytes:
    dados = _tabelas(_varias((WINDOWS, UNICODE, _em_segmentos(HONESTA))))[b"cmap"]
    return _com(cmap=b"\0\1" + dados[2:])


def _tamanho_curto() -> bytes:
    dados = _em_grupos(HONESTA)
    return _varias((WINDOWS, COMPLETA, dados[:4] + (28).to_bytes(4) + dados[8:]))


# O arquivo


def _os2_repetida() -> bytes:
    """Troca o nome de outra tabela. Cada programa leria uma das duas."""
    return FONTE.replace(b"name", b"OS/2", 1)


def _tabela_fora_do_arquivo() -> bytes:
    onde = FONTE.index(b"OS/2") + 8
    return FONTE[:onde] + b"\xff" * 4 + FONTE[onde + 4 :]


def _tabelas_sobrepostas() -> bytes:
    """Duas do tamanho do arquivo, e podiam ser cem: poucos bytes virariam muitos."""
    dados = bytearray(_com(x001=b"", x002=b""))
    for nome in (b"x001", b"x002"):
        onde = dados.index(nome) + 8
        dados[onde : onde + 8] = struct.pack(">II", 0, len(dados))
    return bytes(dados)


@pytest.mark.parametrize(
    "dados",
    [
        pytest.param(fonte("Mente 0", {"a": "b"}, PROIBIDA), id="proibida"),
        pytest.param(b"carga" * 20, id="nao-e-fonte"),
        pytest.param(b"wOF2" + FONTE[4:], id="outra-assinatura"),
        pytest.param(FONTE[:40], id="cortada"),
        pytest.param(_os2_repetida(), id="tabela-repetida"),
        pytest.param(_tabela_fora_do_arquivo(), id="fora-do-arquivo"),
        pytest.param(_tabelas_sobrepostas(), id="sobrepostas"),
        pytest.param(_com(OS2=None), id="sem-licenca"),
        pytest.param(_com(OS2=TABELAS[b"OS/2"][:40]), id="licenca-curta"),
        pytest.param(_com(cmap=None), id="sem-letras"),
        pytest.param(_com(loca=None), id="sem-contorno"),
        pytest.param(_com(CFF=b"contorno"), id="dois-contornos"),
        pytest.param(b"OTTO" + _com(glyf=None, loca=None, CFF=b"x")[4:], id="contorno-ps"),
        pytest.param(b"OTTO" + FONTE[4:], id="assinatura-de-contorno-ps"),
        pytest.param(b"ttcf" + FONTE[4:], id="colecao"),
        pytest.param(_com(head=TABELAS[b"head"][:52]), id="cabeca-curta"),
        pytest.param(_varias((1, 0, _em_lista(HONESTA))), id="so-a-tabela-do-mac"),
        pytest.param(_varias((WINDOWS, 2, _em_lista(HONESTA))), id="so-a-do-japones-antigo"),
        pytest.param(_outra_versao_da_tabela(), id="versao-desconhecida"),
        pytest.param(_tamanho_curto(), id="tamanho-curto"),
        pytest.param(_varias(*[HONESTAS] * 17), id="subtabelas-demais"),
        pytest.param(_com(head=_trocada(TABELAS[b"head"], 18, 0)), id="sem-unidade"),
        pytest.param(_com(head=_trocada(TABELAS[b"head"], 50, 2)), id="posicoes-desconhecidas"),
        pytest.param(_com(**{f"x{i:03}": b"" for i in range(120)}), id="tabelas-demais"),
        pytest.param(_fora_de_ordem(), id="segmentos-fora-de-ordem"),
        pytest.param(_segmentos_sobrepostos(), id="segmentos-sobrepostos"),
        pytest.param(_varias(_grupos((98, 98, 6), (97, 97, 5))), id="grupos-fora-de-ordem"),
        pytest.param(_varias(_grupos((97, 97, 6), (97, 98, 5))), id="grupos-sobrepostos"),
        pytest.param(_varias(_grupos((98, 97, 6))), id="grupo-do-avesso"),
        pytest.param(_varias(_grupos((0, 2**32 - 1, 0))), id="letras-demais"),
    ],
)
def test_a_fonte_que_nao_se_confere(dados):
    """Em todos, o LibreOffice a ignoraria sem avisar, ou outro programa leria outra coisa."""
    with pytest.raises(ValueError):
        _pronta(dados)
