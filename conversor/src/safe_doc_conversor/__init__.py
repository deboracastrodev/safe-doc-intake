"""Conversor isolado: o único componente que interpreta o arquivo (estágio 1).

Não importa nada da pipe. Roda num contêiner sem rede e devolve um JSON, que a pipe trata como
entrada não confiável.
"""


class Rejeitado(Exception):
    """O arquivo não pode ser convertido. O código vai para o laudo."""

    def __init__(self, codigo: str) -> None:
        super().__init__(codigo)
        self.codigo = codigo
