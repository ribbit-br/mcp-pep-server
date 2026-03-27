FROM python:3.12-slim-bookworm

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FASTMCP_TRANSPORT=stdio \
    FASTMCP_SHOW_SERVER_BANNER=false

COPY pyproject.toml README.md ./
COPY src ./src

RUN pip install .

RUN useradd --create-home --uid 1000 appuser
USER appuser

CMD ["pep-mcp-server"]
