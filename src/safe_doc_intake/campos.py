"""Os campos de texto do registro, num lugar só.

A ancoragem e a inspeção percorrem a mesma lista. Assim, um campo novo no esquema não fica
sem uma das duas conferências.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Campo:
    ponteiro: str
    """Ponteiro JSON relativo ao registro, como ``/experiencias/0/cargo``."""

    nome: str
    """Como o laudo chama o campo. Nunca traz o valor."""

    valor: str


_DA_EXPERIENCIA = (("empresa", "empresa"), ("cargo", "cargo"), ("descricao", "descrição"))
_DA_FORMACAO = (("instituicao", "instituição"), ("curso", "curso"))


def campos_de_texto(registro: dict) -> list[Campo]:
    """Todo campo de texto preenchido. Data e enumeração não entram: não carregam frase."""
    campos = [Campo(f"/{chave}", chave, registro[chave]) for chave in ("nome", "email")]
    for lista, singular, chaves in (
        ("experiencias", "experiência", _DA_EXPERIENCIA),
        ("formacoes", "formação", _DA_FORMACAO),
    ):
        for i, item in enumerate(registro[lista]):
            campos += [
                Campo(f"/{lista}/{i}/{chave}", f"{singular} {i + 1}: {nome}", item[chave])
                for chave, nome in chaves
            ]
    campos += [
        Campo(f"/habilidades/{i}", f"habilidade {i + 1}", valor)
        for i, valor in enumerate(registro["habilidades"])
    ]
    return [campo for campo in campos if campo.valor]
