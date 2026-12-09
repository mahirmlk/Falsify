# Falsify backend image (API and worker share it; compose picks the command).
# Dependencies are resolved from the committed uv.lock with --frozen.
FROM python:3.12-slim

RUN pip install --no-cache-dir uv==0.12.7

WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY packages ./packages
COPY services ./services
COPY migrations ./migrations
COPY benchmarks ./benchmarks
COPY examples ./examples

RUN uv sync --frozen --no-dev --all-packages

ENV PYTHONUNBUFFERED=1 \
    PATH=/app/.venv/bin:$PATH \
    FALSIFY_MIGRATIONS_DIR=/app/migrations \
    FALSIFY_BENCHMARK_DIR=/app/benchmarks/scenarios \
    FALSIFY_ARTIFACT_DIR=/app/data/artifacts

RUN mkdir -p /app/data/artifacts && \
    useradd --system --uid 10001 app && \
    chown -R app:app /app/data

USER app
EXPOSE 8000
CMD ["uvicorn", "falsify_api.app:app", "--host", "0.0.0.0", "--port", "8000"]
