#!/usr/bin/env bash
# Start an independent local stack, including frontend, backend and databases.
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose version >/dev/null

local_env=.env.local
random_secret() { od -An -N32 -tx1 /dev/urandom | tr -d ' \n'; }
if [ ! -e "$local_env" ]; then
  jwt_secret=$(random_secret)
  db_password=$(random_secret)
  (
    umask 077
    set -o noclobber
    cat > "$local_env" <<EOF
DEEPSEEK_API_KEY=
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-flash
JWT_SECRET=$jwt_secret
POSTGRES_PASSWORD=$db_password
DATABASE_URL=postgresql+psycopg2://face_agent:$db_password@postgres:5432/face_agent
NEXT_PUBLIC_API_BASE=
GRAPH_RETRIEVAL_ENABLED=true
GRAPH_INCLUDE_DRAFTS=false
EOF
  )
fi

export DEEPASK_ENV_FILE="$local_env"
export HTTP_BIND_ADDRESS=127.0.0.1
export HTTP_PORT=${DEEPASK_LOCAL_PORT:-8080}
docker compose --env-file "$local_env" -p deepask-local \
  -f docker-compose.yml -f deploy/docker-compose.local.yml \
  --profile bundled-db up -d --build --wait --wait-timeout 180
printf '\n深问已启动：http://127.0.0.1:%s\n注册后在「模型设置」填写 API Key 即可开始面试。\n' "$HTTP_PORT"
