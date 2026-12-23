"""Conversor isolado: o único componente que interpreta o arquivo (estágio 1).

Não importa nada da pipe. Roda num contêiner sem rede e devolve um JSON, que a pipe trata como
entrada não confiável.
"""

MAXIMO_DESCOMPACTADO = 300 * 1024 * 1024
"""No documento inteiro. Dez páginas A4 digitalizadas a 300 dpi em cores ocupam 261 milhões."""


class Rejeitado(Exception):
    """O arquivo não pode ser convertido. O código vai para o laudo."""

    def __init__(self, codigo: str) -> None:
        super().__init__(codigo)
        self.codigo = codigo
