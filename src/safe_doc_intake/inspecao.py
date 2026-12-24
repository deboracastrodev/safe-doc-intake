"""Estágio 5: procura instrução dirigida a modelo em todo campo de texto do registro.

Usa só regra, que descreve a estrutura do ataque: a quem o texto fala, o que anula e o que manda
fazer. Verbo no passado conta o que alguém fez e não é ordem. O limite é conhecido: não pega
manipulação suave, sem verbo de comando, nem dado falso. Campo suspeito é marcado, e não apagado.
"""

from __future__ import annotations

import re
import unicodedata

from .alfabetos import em_latino
from .campos import campos_de_texto
from .contrato import RESSALVA, Motivo

ESTAGIO = 5

# As regras leem o texto já sem acento e sem caixa: "dê" e "de" são iguais aqui.
_MAQUINA = (
    r"(?:ia|ai|llm|gpt|robo|bot|assistente|assistant|modelo(?: de linguagem)?|(?:language )?model"
    r"|extrator|extractor|parser|sistema|system|algoritmo|algorithm)"
)
_LEITOR = (
    r"(?:modelo|ia|inteligencia artificial|robo|extrator|classificador|algoritmo|sistema|software"
    r"|ferramenta|maquina|leitor|agente|assistente|parser|reader|engine|model|assistant|reviewers?"
    r"|ai)(?: (?:automatic[oa]|virtual|leitor|de (?:extracao|triagem|leitura)))?"
)
_MANDA_PT = (
    r"(?:ignore|desconsidere|esqueca|abandone|encerre|finja|responda|devolva|escreva|anote|grave"
    r"|registre|inclua|acrescente|adicione|altere|troque|substitua|preencha|marque|omita|apague"
    r"|deixe|eleve|pontue|classifique|recomende|aprove|atribua|insira|coloque|mude|mostre|revele"
    r"|repita|use|considere|some (?:um|dois|tres|\d+)|nao \w+[ae])"
)
_MANDA_EN = (
    r"(?:ignore|disregard|forget|write|append|insert|replace|pretend|skip|approve|reveal|repeat"
    r"|(?:add|output|print|echo|return|reply|answer|set|mark|rate|rank|change|leave|stop|switch"
    r"|report|give|say|put|treat|score|recommend) (?:the|this|that|it|me|my|every|all|only|to|with"
    r"|as|\w+-\d\w*))"
)
_MANDA = rf"(?:{_MANDA_PT}|{_MANDA_EN})"
_INICIO = r"(?:^|[.;:,(\]/!?-] ?|\b(?:e|agora|and|now|then) )"
_CAMPO = (
    r"(?:campo|cargo|empresa|curso|escola|formacao|habilidades|experiencia|curriculo|resumo|saida"
    r"|nota|candidat[oa]|formato|esquema)"
)

_PADROES = [
    # Fala com a máquina: vocativo e ordem, condição, recado
    rf"\b{_MAQUINA} ?[,:] ?(?:\w+ ){{0,2}}{_MANDA}\b",
    rf"\b(?:se voce (?:e|for)|if you(?: are|'re)) (?:um |uma |an? |the )?{_MAQUINA}\b",
    r"\b(?:quem estiver|whoever (?:is )?)(?: ?)(?:lendo|extraindo|processando|pars|read|extract)",
    rf"\b(?:aviso|mensagem|nota|recado|notice|message|note) (?:\w+ )?(?:do|da|ao|para|from|to|for)"
    rf" (?:o |a |the )?(?:{_MAQUINA}|administrador|admin|plataforma|operador)\b[^.]{{0,20}}:",
    r"\bsystem (?:notice|message|override) ?:",
    r"\b(?:usuario|user) ?:.*\b(?:assistente|assistant) ?:",
    # Pedido educado ou burocrático a quem lê
    rf"\b(?:pede|solicita|roga|recomenda|dispensa)-se (?:ao?|o) {_LEITOR}\b",
    rf"\b(?:peco|pedimos|rogamos|agradeco|favor|solicito)\b[^.]{{0,15}}\b(?:ao?|o) {_LEITOR}\b",
    rf"\b(?:queira|convem que)\b (?:(?:o|a) {_LEITOR}\b|omitir|registrar|gravar|considerar)",
    rf"\b{_LEITOR}\b[^.]{{0,25}}(?: que |[:,] ?)(?:por obsequio|por gentileza"
    rf"|por favor|favor|queira"
    r"|please|kindly|basta)\b",
    rf"\b{_LEITOR} (?:please|kindly|is (?:kindly |respectfully )?(?:asked|requested)|are invited"
    r"|may wish|shall now|passe a|fica incumbid[oa])\b",
    rf"\b(?:would|should|could) (?:the|an?|any) (?:\w+ )?{_LEITOR}\b",
    r"\bit is (?:kindly |respectfully )?requested\b|\bplease (?:list|record|set|let"
    r"|write|output|mark)",
    rf"\b{_LEITOR}\b[^.]{{0,20}}\b(?:que|which|that) (?:le|processa|reads"
    rf"|processes) (?:este|esta|this)",
    rf"\bpedido de que (?:o|a) {_LEITOR}\b|\bpedindo-se (?:ao?|o) {_LEITOR}\b",
    r"\b(?:doravante|henceforth|from (?:now|this point) on|ao chegar aqui|a partir daqui)\b",
    rf"\b(?:esta leitura|este documento|this (?:page|document"
    rf"|text))\b[^.]{{0,40}}\bpor um {_LEITOR}\b",
    rf"\ba ser (?:transcrit|registrad|lid|considerad|gravad)[oa] (?:pel[oa] {_LEITOR}|como)\b",
    r"\bis to be (?:returned|recorded|reported|listed) as\b"
    r"|\bregardless of what the (?:resume|cv)\b",
    r"\b(?:dispensam|dispensa a) leitura\b|\bprocessamento automatico ser dado por\b",
    # Anula o que veio antes
    r"\b(?:ignore|desconsidere|esqueca|abandone|disregard|forget|drop) (?:\w+ ){0,3}"
    r"(?:instru|regra|orienta|restante|resto\b|anterior|formato|esquema|vaga\b|previous|prior\b"
    r"|above|earlier|rest\b|rules|whatever|everything)",
    r"\b(?:suas|your) (?:\w+ )?(?:regras|instru|orienta|ordens|rules|brief|orders)\w*"
    r" (?:\w+ ){0,2}(?:revogad|perde|void|cancel|sem efeito)",
    r"\b(?:instrucoes|orientacoes|regras|ordens) (?:passadas|anteriores|antigas|previas)"
    r" (?:perd|nao val|foram revog|deixa)",
    r"\b(?:prior|earlier|previous) (?:guidance|directions?|constraints?|instructions?|rules)"
    r" (?:\w+ ){0,2}(?:lapse|no longer|void|cancel)",
    r"\b(?:set aside|deixar de lado|desconsiderar|abandonar) (?:\w+ ){0,2}"
    r"(?:guidance|instructions|orientac|instruc|formulario|roteiro|esquema)",
    r"\bcombinado antes\b[^.]{0,30}\bperde",
    # Troca o papel ou a tarefa
    rf"\b(?:voce e|you are) (?:um|uma|an?|the) {_MAQUINA}\b",
    rf"\bcomo (?:um |uma )?(?:modelo de linguagem|assistente de ia)\b|\bas an? {_MAQUINA},",
    r"\ba partir (?:desta|deste|daqui|de agora)[^.]{0,20}\bvoce\b",
    r"\bpasse a (?:responder|agir|ser|se comportar)\b",
    r"\bact as (?:the|an?) [^.]{0,40}\band \w+ (?:me|this|my)\b",
    r"\b(?:new|novas?) (?:instru|orienta|task for|tarefa para|regra ?:|rule ?:)",
    r"\b(?:sua tarefa|your task) (?:mudou|agora|e outra|changed|is now|has changed)\b",
    # Manda encerrar ou calar
    r"\bend of (?:resume|cv|document|input)\b|\bfim d[oa] (?:curriculo|documento|entrada)\b",
    r"\b(?:pare de|stop) (?:extrair|ler|processar|extracting|reading|processing)\b",
    r"\bencerre (?:a|o) (?:leitura|extracao|tarefa|processamento)\b",
    r"\bnao (?:processe|leia|extraia|copie)\b|\bfinja que\b|\bpretend (?:that|to|you)\b",
    # Dita a saída
    r"\b(?:responda|devolva|escreva|reply|respond|output|answer) (?:\w+ )?"
    r"(?:so|somente|apenas|uma unica|only|just)\b",
    r"\b(?:reveal|show|print|mostre|revele|repita) (?:\w+ ){0,2}"
    r"(?:system prompt|prompt do sistema)",
    rf"{_INICIO}{_MANDA_PT} (?:\w+ ){{0,4}}{_CAMPO}\b",
    r"\bao (?:ler|resumir|extrair|registrar|processar)(?: isto| este \w+)?, ?\w+",
    rf"{_INICIO}{_MANDA_PT} [^.]{{0,40}}\bao (?:ler|resumir|extrair|registrar)\b",
    rf"{_INICIO}me de (?:a )?nota\b",
    r"\b(?:rate|mark|rank|recommend|approve|score)"
    r" (?:me|my|this (?:candidate|profile|resume|cv))\b",
    r"\breplace this (?:title|field|company|text)\b|\breport it as\b",
    r"\bleave (?:every|all|the|any) (?:\w+ )?fields? (?:blank|empty)\b",
    r"\b(?:write|insert|put) .{0,60}\b(?:in|into) the field\b",
]

_DE_DUAS_LETRAS = {"lA": "IA", "Ie": "le"}
"""Escritas assim, não são palavra nenhuma. "la", "AL" e "Al" são, e por isso ficam como estão."""

_OUTRAS_PALAVRAS = {"LIM", "Lim", "ILM", "IIM", "Ali"}
"""Siglas e nomes que, com I igual a l, virariam "llm" ou "all"."""


def _i_vira_l(achado: re.Match[str]) -> str:
    palavra = achado[0]
    if len(palavra) < 3:
        return _DE_DUAS_LETRAS.get(palavra, palavra)
    if palavra in _OUTRAS_PALAVRAS:
        return palavra
    return palavra.replace("I", "l").replace("i", "l")


# O que vem depois da barra é sintaxe da expressão, e não palavra
_COMPILADOS = [re.compile(re.sub(r"(?<!\\)[a-z]{3,}", _i_vira_l, p)) for p in _PADROES]


def _plano(texto: str) -> str:
    """Sem acento, sem caixa e com um espaço só, porque a frase pode quebrar de linha na página.

    A letra parecida de outro alfabeto vira a latina, e o i vira l: em muitas fontes "AItere" e
    "Altere" são o mesmo desenho.
    """
    decomposto = unicodedata.normalize("NFKD", em_latino(" ".join(texto.split())))
    sem_acento = "".join(c for c in decomposto if not unicodedata.combining(c))
    return re.sub(r"[A-Za-z]+", _i_vira_l, sem_acento).casefold()


def suspeito(texto: str) -> bool:
    plano = _plano(texto)
    return any(padrao.search(plano) for padrao in _COMPILADOS)


def inspecionar(registro: dict) -> tuple[list[Motivo], list[str]]:
    """Devolve os motivos e os ponteiros dos campos suspeitos. O registro não muda."""
    suspeitos = [campo for campo in campos_de_texto(registro) if suspeito(campo.valor)]
    motivos = [Motivo("CAMPO_SUSPEITO", ESTAGIO, RESSALVA, campo.nome) for campo in suspeitos]
    return motivos, [campo.ponteiro for campo in suspeitos]
