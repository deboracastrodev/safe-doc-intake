"""Estágio 0: limites, tipo real do arquivo e hash. Não interpreta o conteúdo."""

from __future__ import annotations

import hashlib

LIMITE_BYTES = 5 * 1024 * 1024

TIPOS_ACEITOS = ("texto", "pdf", "docx", "imagem")


def sha256(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def identificar_tipo(dados: bytes) -> str:
    """O tipo vem dos primeiros bytes, e não do nome do arquivo."""
    if dados.startswith(b"%PDF-"):
        return "pdf"
    if dados.startswith(b"PK\x03\x04"):
        return "docx"
    if dados.startswith(b"\x89PNG\r\n\x1a\n") or dados.startswith(b"\xff\xd8\xff"):
        return "imagem"
    if dados and b"\x00" not in dados:
        try:
            dados.decode("utf-8")
        except UnicodeDecodeError:
            return "desconhecido"
        return "texto"
    return "desconhecido"
