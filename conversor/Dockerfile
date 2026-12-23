FROM python:3.13-slim AS construcao

ENV PIP_NO_CACHE_DIR=1 UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never
RUN pip install uv==0.11.32
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=2 HOME=/tmp
COPY --from=construcao /app/.venv /app/.venv

# As proteções são impostas por quem lança (src/safe_doc_intake/lancador.py), e não aqui
USER 65532:65532
ENTRYPOINT ["/app/.venv/bin/python", "-m", "safe_doc_conversor"]
