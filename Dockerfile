FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src/ src/
COPY data/ data/
RUN uv sync --frozen --no-dev
COPY --from=web /web/dist web/dist
# the default database is throwaway; set DATABASE_URL to keep data
ENV PORT=8000 COOKIE_SECURE=true DATABASE_URL=sqlite+aiosqlite:////tmp/twiggy.db
USER nobody
EXPOSE 8000
CMD ["sh", "-c", "exec /app/.venv/bin/uvicorn --factory twiggy_genie.main:create_app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'"]
