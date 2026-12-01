#!/bin/bash
# 1 つのコンテナで API・ワーカー・画面を起動する。どれかが止まったらコンテナごと終了し、ホスティング側の再起動に任せる。
set -u

API_PORT=8400
PUBLIC_PORT="${PORT:-3000}"

# API: コンテナ内だけで待ち受ける（外には画面だけを公開）
(cd /srv/backend && HOST=127.0.0.1 PORT="$API_PORT" exec python -m app.serve) &
API_PID=$!

# ワーカー: ポータル同期などのジョブ（デモデータの投入は API 側で行う）
(cd /srv/backend && SEED_DEMO_DATA=false exec python -m app.worker) &
WORKER_PID=$!

# 画面: ホスティングが渡す PORT で公開。/api は同じコンテナの API へ中継
(cd /srv/web && API_BASE_URL="http://127.0.0.1:${API_PORT}" PORT="$PUBLIC_PORT" HOSTNAME=0.0.0.0 exec node server.js) &
WEB_PID=$!

trap 'kill -TERM $API_PID $WORKER_PID $WEB_PID 2>/dev/null; wait; exit 0' TERM INT

wait -n $API_PID $WORKER_PID $WEB_PID
status=$?
echo "a process exited (status $status); stopping the container" >&2
kill -TERM $API_PID $WORKER_PID $WEB_PID 2>/dev/null
wait
exit 1
