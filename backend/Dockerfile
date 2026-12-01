# ビルドのコンテキストはリポジトリのルート（Railway・docker compose 共通）
#   docker build -f backend/Dockerfile .
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv/backend
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ .
RUN useradd --uid 10001 --create-home app && mkdir -p /data && chown app /data
USER app
EXPOSE 8400
# PORT はホスティング（Railway など）が渡す値（なければ 8400）。IPv6 が使えればデュアルスタックで待ち受ける（app/serve.py）
CMD ["python", "-m", "app.serve"]
