# 1 つのサービスで画面（Next.js）・API（FastAPI）・ワーカーを動かすイメージ（Railway の既定）
#   docker build -t estateos .
# 公開するのは画面（PORT）だけ。API は同じコンテナ内の 127.0.0.1:8400 で動き、画面の /api から中継される。
# サービスを分けて動かす場合は backend/Dockerfile・frontend/Dockerfile と railway/*.json を使う（README 参照）。

FROM node:22-slim AS web
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ .
RUN npm run build

FROM node:22-slim AS node

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 NODE_ENV=production
COPY --from=node /usr/local/bin/node /usr/local/bin/node
WORKDIR /srv/backend
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ .
COPY --from=web /app/.next/standalone /srv/web
COPY --from=web /app/.next/static /srv/web/.next/static
COPY --from=web /app/public /srv/web/public
COPY deploy/start.sh /usr/local/bin/start-estateos
RUN sed -i 's/\r$//' /usr/local/bin/start-estateos && chmod 755 /usr/local/bin/start-estateos && useradd --uid 10001 --create-home app
USER app
EXPOSE 3000
CMD ["start-estateos"]
