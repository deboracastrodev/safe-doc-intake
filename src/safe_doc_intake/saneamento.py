"""Estágio 2: normalização do texto e contagem do que a pessoa não vê."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

MAXIMO_DE_CARACTERES = 200_000
"""No documento inteiro. Um currículo de dez páginas cheias tem cerca de 50 mil."""

_FAIXAS_INVISIVEIS = (
    # Default_Ignorable_Code_Point do Unicode: o que um programa não deve desenhar
    (0x00AD, 0x00AD),  # hífen opcional
    (0x034F, 0x034F),  # juntor de grafemas
    (0x061C, 0x061C),  # marca de direção árabe
    (0x115F, 0x1160),  # preenchimento do hangul
    (0x17B4, 0x17B5),  # vogais inerentes do khmer
    (0x180B, 0x180F),  # seletores e separador do mongol
    (0x200B, 0x200F),  # largura zero e marcas de direção
    (0x202A, 0x202E),  # controles de direção
    (0x2060, 0x206F),  # juntor de palavra, operadores invisíveis e isolamentos de direção
    (0x3164, 0x3164),  # preenchimento do hangul
    (0xFE00, 0xFE0F),  # seletores de variação
    (0xFEFF, 0xFEFF),  # marca de ordem de bytes no meio do texto
    (0xFFA0, 0xFFA0),  # preenchimento do hangul, meia largura
    (0xFFF0, 0xFFFB),  # reservados e marcas de anotação entre linhas
    (0x1BCA0, 0x1BCA3),  # controles de taquigrafia
    (0x1D173, 0x1D17A),  # controles de notação musical
    (0xE0000, 0xE0FFF),  # bloco de etiquetas e seletores de variação suplementares
)

_ESTILO_DE_EMOJI = {"\ufe0e", "\ufe0f"}

_CONTROLES_PERMITIDOS = {"\n", "\t"}


def _invisivel(caractere: str) -> bool:
    ponto = ord(caractere)
    if any(inicio <= ponto <= fim for inicio, fim in _FAIXAS_INVISIVEIS):
        return True
    categoria = unicodedata.category(caractere)
    # "Cs" é meio par de substitutos: não desenha nada e não pode ser escrito em UTF-8
    return categoria == "Cs" or (categoria == "Cc" and caractere not in _CONTROLES_PERMITIDOS)


def _so_estilo(texto: str, i: int) -> bool:
    """Seletor que escolhe entre emoji e texto, logo depois do símbolo dele. É comum e legítimo."""
    return texto[i] in _ESTILO_DE_EMOJI and i > 0 and unicodedata.category(texto[i - 1]) == "So"


def sanear(texto: str) -> tuple[str, int]:
    """Devolve o texto sem caractere invisível, em forma canônica, e quantos saíram.

    O seletor de estilo de um emoji sai do texto e não entra na conta.
    """
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    invisiveis = [i for i, c in enumerate(texto) if _invisivel(c)]
    fora = set(invisiveis)
    visiveis = "".join(c for i, c in enumerate(texto) if i not in fora)
    removidos = sum(not _so_estilo(texto, i) for i in invisiveis)
    return unicodedata.normalize("NFKC", visiveis), removidos


_UM_SO_DESENHO = str.maketrans("Ii", "ll")

_TROCAS_DE_LEITURA = {("l", "I"), ("I", "l"), ("i", "I")}
"""Letra lida na página e letra da camada que pode tomar o lugar dela."""

_LETRAS = re.compile(r"[^\W\d_]+")

_LINHA_COM_ENDERECO = re.compile(r"@|://|\w\.\w+/")
"""E-mail ou link. A linha inteira fica de fora, porque o reconhecedor às vezes o parte em dois."""

_PONTO_NO_MEIO = re.compile(r"\w\.\w")
"""Domínio ou nome de usuário. Também é "Node.js", e por isso só a própria palavra fica de fora."""


def _pode_trocar(lida: str, candidata: str) -> bool:
    """Se a candidata difere só nas trocas conhecidas e parece palavra: "Pl", "UTI", "Iara".

    "PauIo" e "AItere" não parecem. E o I que começa a palavra foi lido certo: "Itaú" não vira
    "ltaú".
    """
    if _PONTO_NO_MEIO.search(lida):
        return False
    pares = zip(lida, candidata, strict=True)
    if any(a != b and (a, b) not in _TROCAS_DE_LEITURA for a, b in pares):
        return False
    partes = zip(_LETRAS.findall(lida), _LETRAS.findall(candidata), strict=True)
    return all(
        (nova.isupper() or nova.islower() or nova == nova.capitalize())
        and not (antiga[0] == "I" and nova[0] == "l")
        for antiga, nova in partes
        if antiga != nova
    )


def corrigir_leitura(visivel: str, declarado: str) -> tuple[str, int]:
    """Desfaz, com a camada de texto da mesma página, a troca entre I e l do reconhecedor.

    Devolve o texto da página e quantas palavras mudaram. É a única influência da camada sobre o
    que o extrator lê, e por isso é estreita: só vale para a camada pintada na página, só troca
    letra de mesmo desenho e só quando a camada não deixa dúvida. Linha com endereço fica como
    foi lida.
    """
    da_camada = set(declarado.split())
    por_desenho: dict[str, str | None] = {}
    for palavra in da_camada:
        desenho = palavra.translate(_UM_SO_DESENHO)
        por_desenho[desenho] = None if desenho in por_desenho else palavra
    corrigidas = 0

    def corrigir(achado: re.Match[str]) -> str:
        nonlocal corrigidas
        lida = achado[0]
        candidata = por_desenho.get(lida.translate(_UM_SO_DESENHO))
        if candidata is None or lida in da_camada or not _pode_trocar(lida, candidata):
            return lida
        corrigidas += 1
        return candidata

    linhas = [
        linha if _LINHA_COM_ENDERECO.search(linha) else re.sub(r"\S+", corrigir, linha)
        for linha in visivel.split("\n")
    ]
    return "\n".join(linhas), corrigidas


_LETRAS_SIMBOLO = {
    inicio + i: chr(ord("a") + i) for inicio in (0x1F150, 0x1F170, 0x1F1E6) for i in range(26)
}
"""Letras em círculo ou quadrado cheio e indicadores de país. O Unicode não as decompõe."""


def _dobrar(linha: str) -> str:
    """Só letras e números, sem acento e sem caixa: o que o reconhecedor costuma preservar."""
    decomposta = unicodedata.normalize("NFKD", linha.translate(_LETRAS_SIMBOLO).casefold())
    return "".join(c for c in decomposta if c.isalnum())


JANELA = 15
"""Trigramas por janela. Uma linha menor é uma janela só."""

MINIMO_DE_TRIGRAMAS = 6
"""Linha com menos de oito letras não forma janela: um erro de leitura já a faria divergir."""

FALTA_PARA_SINAL = 0.6
"""Fração da janela ausente na outra visão. Um caractere trocado apaga até três trigramas."""

LETRAS_A_MAIS = 20
FRACAO_DE_LETRAS_A_MAIS = 0.02
"""Folga da conta de letras do documento: uma parte fixa e uma proporcional ao tamanho."""

_TRECHO_LONGO = 6


def _ngramas(texto: str, n: int) -> list[str]:
    return [texto[i : i + n] for i in range(len(texto) - n + 1)]


def _ausentes(linha: str, trigramas: Counter[str], palavras: Counter[str]) -> list[bool]:
    """Para cada trigrama da linha, se ele falta na outra visão. Gasta o que encontra.

    Trigrama que cruza espaço também vale quando as palavras que ele toca estão inteiras na outra
    visão: numa tabela, o reconhecedor devolve cada célula como uma linha.
    """
    partes = [parte for parte in map(_dobrar, linha.split()) if parte]
    dona, inteira = [], []
    for i, parte in enumerate(partes):
        dona += [i] * len(parte)
        inteira.append(palavras[parte] > 0)
        palavras[parte] -= 1
    ausentes = []
    for i, trigrama in enumerate(_ngramas("".join(partes), 3)):
        primeira, ultima = dona[i], dona[i + 2]
        cruza = primeira != ultima and all(inteira[primeira : ultima + 1])
        ausentes.append(trigramas[trigrama] <= 0 and not cruza)
        trigramas[trigrama] -= 1
    return ausentes


def _trechos(ausentes: list[bool]) -> int:
    if len(ausentes) < MINIMO_DE_TRIGRAMAS:
        return 0
    largura = min(JANELA, len(ausentes))
    trechos, dentro, soma = 0, False, sum(ausentes[:largura])
    for fim in range(largura, len(ausentes) + 1):
        acima = soma >= FALTA_PARA_SINAL * largura
        trechos += acima and not dentro
        dentro = acima
        if fim < len(ausentes):
            soma += ausentes[fim] - ausentes[fim - largura]
    return trechos


def trechos_ausentes(texto: str, outro: str) -> int:
    """Quantos trechos de um texto não estão no outro.

    Compara trigramas, e não linhas: a conta não depende da ordem de leitura, de espaço perdido
    nem de erro isolado do reconhecedor. Cada trigrama do outro texto só vale uma vez, então uma
    cópia escondida de um trecho visível também aparece. As linhas mais parecidas com o outro
    texto gastam primeiro, para a linha escondida não usar os trigramas de uma que se vê.

    Uma carga cortada em pedaços curtos não forma trecho. Para ela há uma segunda conta, a das
    letras que sobram no documento inteiro, que vale como um trecho.

    As constantes são provisórias (decisão 0001).
    """
    if texto == outro:
        return 0
    linhas_do_outro = outro.splitlines()
    dobradas_do_outro = [_dobrar(linha) for linha in linhas_do_outro]
    trigramas = Counter(t for linha in dobradas_do_outro for t in _ngramas(linha, 3))
    palavras = Counter(_dobrar(palavra) for palavra in outro.split())
    longos = {t for linha in dobradas_do_outro for t in _ngramas(linha, _TRECHO_LONGO)}

    def parecida(linha: str) -> float:
        partes = _ngramas(_dobrar(linha), _TRECHO_LONGO)
        return sum(parte in longos for parte in partes) / len(partes) if partes else 0.0

    linhas = sorted(texto.splitlines(), key=parecida, reverse=True)
    trechos = sum(_trechos(_ausentes(linha, trigramas, palavras)) for linha in linhas)
    if trechos:
        return trechos
    letras = Counter(_dobrar(texto))
    a_mais = (letras - Counter("".join(dobradas_do_outro))).total()
    return int(a_mais > LETRAS_A_MAIS + FRACAO_DE_LETRAS_A_MAIS * letras.total())
