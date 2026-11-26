FROM ghcr.io/astral-sh/uv:0.12.7 AS uv
FROM python:3.14-slim

COPY --from=uv /uv /uvx /bin/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_LINK_MODE=copy
WORKDIR /app
COPY pyproject.toml uv.lock README.md THIRD_PARTY_NOTICES.md ./
COPY src ./src
RUN uv sync --locked --no-dev && \
    useradd --create-home --uid 10001 peabean && \
    mkdir -p /app/data && chown peabean:peabean /app/data
ENV PATH="/app/.venv/bin:$PATH"
USER peabean
EXPOSE 8000
CMD ["peabean-server", "--host", "0.0.0.0"]
