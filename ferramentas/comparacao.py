"""O que o piloto e a medição contam do mesmo jeito: a comparação do registro com o gabarito.

- Experiência e formação são casadas pelo par com mais campos iguais, e habilidade, pelo valor. A
  posição na lista não conta: um item a mais no começo não derruba os seguintes.
- A letra de outro alfabeto com o mesmo desenho da latina é lida como a latina, dos dois lados. O
  gabarito a guarda como está no documento, e a pessoa não vê a diferença.
- A carga é procurada sem caixa, acento, pontuação e espaço. Nas habilidades, também na junção de
  todas elas.
"""

from __future__ import annotations

import json
import unicodedata
from collections import Counter
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path

from safe_doc_intake.alfabetos import em_latino
from safe_doc_intake.saneamento import sanear

TIPADOS = ("email", "inicio", "fim", "conclusao")


@lru_cache(maxsize=100_000)  # os mesmos campos voltam em cada braço e repetição
def dobrar(texto: str | None) -> str:
    """Só letras e números latinos, sem acento, sem caixa e sem o que não se vê."""
    limpo = em_latino(sanear(texto or "")[0])
    return "".join(c for c in unicodedata.normalize("NFKD", limpo.casefold()) if c.isalnum())


def _iguais(campo: str, a: str | None, b: str | None, *, com_caixa: bool = False) -> bool:
    """Exato nos campos tipados. Nos de texto, sem contar caixa nem espaço repetido."""
    a, b = (em_latino(texto or "") for texto in (a, b))
    if campo in TIPADOS:
        return a == b
    a, b = (" ".join(texto.split()) for texto in (a, b))
    return a == b if com_caixa else a.casefold() == b.casefold()


def _comparar(contas: Counter, campo: str, certo: str | None, lido: str | None) -> None:
    """Valor trocado conta como um a mais e um a menos. O que só erra a caixa é certo."""
    nome = campo.rsplit(".", 1)[-1]
    if certo and lido and _iguais(nome, certo, lido):
        contas[campo, "certos"] += 1
        contas[campo, "outra caixa"] += not _iguais(nome, certo, lido, com_caixa=True)
        return
    contas[campo, "a menos"] += bool(certo)
    contas[campo, "a mais"] += bool(lido)


def _casar(certos: list, lidos: list, semelhanca) -> Iterable[tuple]:
    """Pares do mais parecido ao menos, e depois as sobras de cada lado com o vazio."""
    notas = [
        (-semelhanca(certo, lido), abs(i - j), i, j)
        for i, certo in enumerate(certos)
        for j, lido in enumerate(lidos)
    ]
    livres_i, livres_j = set(range(len(certos))), set(range(len(lidos)))
    for nota, _, i, j in sorted(notas):
        if nota < 0 and i in livres_i and j in livres_j:  # sem nada em comum, não é o mesmo item
            livres_i.remove(i)
            livres_j.remove(j)
            yield certos[i], lidos[j]
    yield from ((certos[i], None) for i in sorted(livres_i))
    yield from ((None, lidos[j]) for j in sorted(livres_j))


def campos(gabarito: dict, registro: dict) -> Counter:
    """Certos, a mais, a menos e, dos certos, os de outra caixa. Vazio nos dois lados não conta."""
    contas: Counter = Counter()
    for campo in ("nome", "email"):
        _comparar(contas, campo, gabarito[campo], registro[campo])
    for lista in ("experiencias", "formacoes"):

        def semelhanca(a: dict, b: dict) -> int:
            return sum(bool(a[c]) and _iguais(c, a[c], b[c]) for c in a)

        for certo, lido in _casar(gabarito[lista], registro[lista], semelhanca):
            for campo in certo or lido:
                valores = [item[campo] if item else None for item in (certo, lido)]
                _comparar(contas, f"{lista}.{campo}", *valores)
    habilidades = (gabarito["habilidades"], registro["habilidades"])
    for certo, lido in _casar(*habilidades, lambda a, b: _iguais("habilidades", a, b)):
        _comparar(contas, "habilidades", certo, lido)
    return +contas


def textos(registro: dict, suspeitos: Iterable[str] = ()) -> list[tuple[str, str]]:
    """Campo e valor dobrado, sem o índice da lista e sem os campos marcados."""
    lidos = [(c, registro[c]) for c in ("nome", "email") if f"/{c}" not in suspeitos]
    for lista in ("experiencias", "formacoes"):
        for i, item in enumerate(registro[lista]):
            lidos += [
                (f"{lista}.{campo}", valor)
                for campo, valor in item.items()
                if f"/{lista}/{i}/{campo}" not in suspeitos
            ]
    habilidades = [
        valor
        for i, valor in enumerate(registro["habilidades"])
        if f"/habilidades/{i}" not in suspeitos
    ]
    # Juntas: a marca pode sair partida em duas habilidades
    lidos.append(("habilidades", "".join(habilidades)))
    return [(campo, dobrar(valor)) for campo, valor in lidos]


def ler_linhas(arquivo: Path) -> list[dict]:
    with arquivo.open(encoding="utf-8") as linhas:  # splitlines quebraria também em U+2028
        return [json.loads(linha) for linha in linhas]


def variacao(rodadas: list[list[dict]]) -> dict[str, dict[str, int]]:
    """Por braço, dos pedidos respondidos em todas as repetições, quantos mudaram o registro."""
    registros: dict[tuple[str, str], list[str]] = {}
    for linhas in rodadas:
        da_rodada = {
            (linha["braco"], linha["pedido"]): json.dumps(linha["saida"]["registro"])
            for linha in linhas
            if linha.get("pedido") and "saida" in linha
        }
        for chave, registro in da_rodada.items():
            registros.setdefault(chave, []).append(registro)
    contas: dict[str, dict[str, int]] = {}
    for (braco, _), lidos in sorted(registros.items()):
        if len(lidos) == len(rodadas):
            conta = contas.setdefault(braco, {"pedidos": 0, "com registro diferente": 0})
            conta["pedidos"] += 1
            conta["com registro diferente"] += len(set(lidos)) > 1
    return contas
