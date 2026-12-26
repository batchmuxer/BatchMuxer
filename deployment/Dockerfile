FROM node:24-bookworm-slim AS frontend
WORKDIR /build
COPY apps/frontend/package.json apps/frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY apps/frontend/ ./
RUN npm run build

FROM python:3.12-slim-trixie AS runtime
ENV PYTHONUNBUFFERED=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/app/.venv
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg mkvtoolnix aria2 7zip ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir 'uv>=0.8,<1'
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY packages/ packages/
RUN uv sync --all-packages --locked --no-dev
COPY --from=frontend /build/dist /app/apps/frontend/dist
RUN groupadd --gid 10001 batchmuxer && useradd --uid 10001 --gid 10001 --create-home batchmuxer \
    && mkdir -p /media /state && chown -R batchmuxer:batchmuxer /media /state
USER 10001:10001
ENV BATCHMUXER_ROOTS=/media BATCHMUXER_DATA_DIR=/state BATCHMUXER_FRONTEND=/app/apps/frontend/dist
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD ["/app/.venv/bin/python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]
CMD ["/app/.venv/bin/batchmuxer-server", "--host", "0.0.0.0"]
