# A base é a do conversor, fixada pelo digest: a etiqueta muda de conteúdo a cada correção
FROM python:3.13.18-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS construcao

ENV PIP_NO_CACHE_DIR=1 UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never
RUN pip install uv==0.11.32
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.13.18-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=construcao /app/.venv /app/.venv

# Sem privilégio. Quem roda a imagem desliga a rede e monta o arquivo como somente leitura:
# docker run --rm --network none --read-only --cap-drop ALL -v "$PWD/doc.txt:/entrada/doc.txt:ro" IMAGEM /entrada/doc.txt
USER 65532:65532
WORKDIR /entrada
ENTRYPOINT ["/app/.venv/bin/python", "-m", "safe_doc_intake"]
