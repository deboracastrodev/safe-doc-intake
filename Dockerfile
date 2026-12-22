FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-compile . && rm -rf /app

# Sem privilégio. Quem roda a imagem desliga a rede e monta o arquivo como somente leitura:
# docker run --rm --network none --read-only --cap-drop ALL -v "$PWD/doc.txt:/entrada/doc.txt:ro" IMAGEM /entrada/doc.txt
USER 65532:65532
WORKDIR /entrada
ENTRYPOINT ["python", "-m", "safe_doc_intake"]
