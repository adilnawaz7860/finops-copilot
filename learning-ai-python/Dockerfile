# Stage 1: Build virtual environment with uv
FROM python:3.14-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

COPY pyproject.toml uv.lock ./

# Prevent stalls on Windows Docker virtual networking and cache downloaded wheels
ENV UV_HTTP_TIMEOUT=300
ENV UV_CONCURRENT_DOWNLOADS=2

# Use Python 3.14 from the slim image (matches requires-python = ">=3.14" and onnxruntime cp314 wheels)
COPY torch-2.16.0+cpu-cp314-cp314-manylinux_2_28_x86_64.whl ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv venv .venv --python /usr/local/bin/python3.14 && \
    uv pip install --python .venv/bin/python ./torch-2.16.0+cpu-cp314-cp314-manylinux_2_28_x86_64.whl && \
    uv sync --frozen --no-dev --no-install-project --inexact --no-install-package torch --python .venv/bin/python && \
    rm torch-2.16.0+cpu-cp314-cp314-manylinux_2_28_x86_64.whl

    
# Stage 2: Minimal runtime image
FROM python:3.14-slim AS runner

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
COPY . .

ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]