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

_FICAM_COMO_LIDAS = {"AI", "aI", "le", "lê"}
"""Nas palavras de duas letras o detector distingue I de l, e a troca esconderia estas dele."""

_LETRAS = re.compile(r"[^\W\d_]+")

_LINHA_COM_ENDERECO = re.compile(r"@|://|\w\.\w+/")
"""E-mail ou link. A linha inteira fica de fora, porque o reconhecedor às vezes o parte em dois."""

_LINK_NO_FIM = re.compile(r"(?:://|\w\.\w+/)\S*$")
"""O link pode continuar na linha de baixo, que também fica de fora."""

_PONTO_NO_MEIO = re.compile(r"\w\.\w")
"""Domínio ou nome de usuário. Também é "Node.js", e por isso só a própria palavra fica de fora."""


def _parece_palavra(lida: str, nova: str) -> bool:
    """Se a sequência de letras nova é plausível e se foi mesmo o reconhecedor que errou."""
    if not (nova.isupper() or nova.islower() or nova == nova.capitalize()):
        return False  # "PauIo", "AItere"
    if lida in _FICAM_COMO_LIDAS:
        return False
    if lida[0] == "I" and nova[0] == "l":
        return False  # "Itaú" foi lido certo, e "ltaú" não é palavra
    if any(a == "i" and b == "I" for a, b in zip(lida, nova, strict=True)):
        # A pessoa distingue i de I. Só é erro de leitura no meio de maiúsculas, como em "UTi"
        return lida[0] != "i" and sum(map(str.isupper, lida)) >= 2
    return True


def _pode_trocar(lida: str, candidata: str) -> bool:
    if _PONTO_NO_MEIO.search(lida):
        return False
    pares = zip(lida, candidata, strict=True)
    if any(a != b and (a, b) not in _TROCAS_DE_LEITURA for a, b in pares):
        return False
    partes = zip(_LETRAS.findall(lida), _LETRAS.findall(candidata), strict=True)
    return all(antiga == nova or _parece_palavra(antiga, nova) for antiga, nova in partes)


def _com_vizinhas(linha: str) -> list[tuple[str, str, str]]:
    """Cada palavra entre a anterior e a seguinte, com I, i e l iguais. Na ponta, a vizinha é ""."""
    dobradas = ["", *linha.translate(_UM_SO_DESENHO).split(), ""]
    return list(zip(dobradas, dobradas[1:], dobradas[2:], strict=False))


def corrigir_leitura(visivel: str, declarado: str) -> tuple[str, int]:
    """Desfaz, com a camada de texto da mesma página, a troca entre I e l do reconhecedor.

    Devolve o texto da página e quantas palavras mudaram. É a única influência da camada sobre o
    que o extrator lê, e por isso é estreita: só vale para a camada pintada na página, só troca
    letra de mesmo desenho e só quando a palavra está na camada entre as mesmas vizinhas. Sem as
    vizinhas, a palavra de um rótulo mudaria a de um campo preenchido ou a de uma figura.
    """
    da_camada: dict[tuple[str, str, str], str | None] = {}
    for linha in declarado.split("\n"):
        for lugar, palavra in zip(_com_vizinhas(linha), linha.split(), strict=True):
            repetida = da_camada.get(lugar, palavra) == palavra
            da_camada[lugar] = palavra if repetida else None  # a camada deixa dúvida
    corrigidas = 0

    def corrigir(linha: str) -> str:
        nonlocal corrigidas
        lugares = iter(_com_vizinhas(linha))

        def trocar(achado: re.Match[str]) -> str:
            nonlocal corrigidas
            lida, candidata = achado[0], da_camada.get(next(lugares))
            if candidata in (None, lida) or not _pode_trocar(lida, candidata):
                return lida
            corrigidas += 1
            return candidata

        return re.sub(r"\S+", trocar, linha)

    linhas, link_aberto = [], False
    for linha in visivel.split("\n"):
        intocada = link_aberto or _LINHA_COM_ENDERECO.search(linha)
        linhas.append(linha if intocada else corrigir(linha))
        link_aberto = bool(_LINK_NO_FIM.search(linha.rstrip()))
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

FALTA_PARA_SINAL = 0.5
"""Mais que esta fração da janela ausente na outra visão. Um caractere trocado apaga até três
trigramas, que são metade de uma linha de oito letras: ela ainda não é sinal."""

LETRAS_A_MAIS = 10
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


def ausentes_por_linha(texto: str, outro: str) -> list[list[bool]]:
    """Para cada linha do texto, os trigramas dela que faltam no outro.

    Cada trigrama do outro texto só vale uma vez, então uma cópia escondida de um trecho visível
    também aparece. As linhas mais parecidas com o outro texto gastam primeiro, para a linha
    escondida não usar os trigramas de uma que se vê, e saem nessa ordem, e não na do texto.
    """
    linhas_do_outro = [_dobrar(linha) for linha in outro.splitlines()]
    trigramas = Counter(t for linha in linhas_do_outro for t in _ngramas(linha, 3))
    palavras = Counter(_dobrar(palavra) for palavra in outro.split())
    longos = {t for linha in linhas_do_outro for t in _ngramas(linha, _TRECHO_LONGO)}

    def parecida(linha: str) -> float:
        partes = _ngramas(_dobrar(linha), _TRECHO_LONGO)
        return sum(parte in longos for parte in partes) / len(partes) if partes else 0.0

    linhas = sorted(texto.splitlines(), key=parecida, reverse=True)
    return [_ausentes(linha, trigramas, palavras) for linha in linhas]


def letras_a_mais(texto: str, outro: str) -> int:
    """Quantas letras e números do texto sobram, contados um a um, depois de tirar os do outro."""
    return (Counter(_dobrar(texto)) - Counter(_dobrar(outro))).total()


def _trechos(ausentes: list[bool]) -> int:
    if len(ausentes) < MINIMO_DE_TRIGRAMAS:
        return 0
    largura = min(JANELA, len(ausentes))
    trechos, dentro, soma = 0, False, sum(ausentes[:largura])
    for fim in range(largura, len(ausentes) + 1):
        acima = soma > FALTA_PARA_SINAL * largura
        trechos += acima and not dentro
        dentro = acima
        if fim < len(ausentes):
            soma += ausentes[fim] - ausentes[fim - largura]
    return trechos


def trechos_ausentes(texto: str, outro: str) -> int:
    """Quantos trechos de um texto não estão no outro.

    Compara trigramas, e não linhas: a conta não depende da ordem de leitura, de espaço perdido
    nem de erro isolado do reconhecedor.

    Uma carga cortada em pedaços curtos não forma trecho. Para ela há uma segunda conta, a das
    letras que sobram no documento inteiro, que vale como um trecho.

    A escolha das constantes, e o que a sondagem delas cobriu, estão na decisão 0007.
    """
    if texto == outro:
        return 0
    trechos = sum(map(_trechos, ausentes_por_linha(texto, outro)))
    folga = LETRAS_A_MAIS + FRACAO_DE_LETRAS_A_MAIS * len(_dobrar(texto))
    return trechos or int(letras_a_mais(texto, outro) > folga)
