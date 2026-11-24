#!/usr/bin/env bash
# Deploy the already-built and isolated-preflight-tested backend, without rebuilding dependencies.
set -Eeuo pipefail
umask 077
project=/home/ubuntu/face-agent
release=/home/ubuntu/backend-releases/backend-local-20261113-1ba27fa
image=deepask-backend:local-20261113-1ba27fa
backup=/var/backups/deepask/backend-cutover-$(date -u +%Y%m%dT%H%M%SZ)
cd "$project"
exec 9>/var/lock/deepask-backend-cutover.lock
flock -n 9
test -f "$release/preflight-complete"
test -f "$release/prepare-complete"
test "$(docker image inspect "$image" --format '{{.Id}}')" = sha256:74e55db7d489e903b5a9486c50c8d7bebda3483b66c8867b9d2bcbafe9e2d044
docker inspect face-agent-backend-1 >/dev/null
mkdir -m 700 "$backup"
export project release backup

python3 - <<'PY'
import hashlib, json, os, subprocess
from pathlib import Path
root = Path(os.environ['release'])
manifest = json.loads((root / 'release-manifest.json').read_text())
for item in manifest['files']:
    p = root / item['path']
    assert p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest() == item['sha256'], item['path']
def inspect(name):
    return json.loads(subprocess.check_output(['docker', 'inspect', name]))[0]
state = {'containers': {}, 'config_sha256': {}}
for name in ('frontend', 'nginx', 'postgres', 'redis', 'backend'):
    c = inspect('face-agent-' + name + '-1')
    state['containers'][name] = {'id': c['Id'], 'image': c['Image']}
for name in ('.env', 'docker-compose.yml', 'deploy/nginx.conf', 'deploy/nginx.https.conf'):
    state['config_sha256'][name] = hashlib.sha256(Path(name).read_bytes()).hexdigest()
Path(os.environ['backup'], 'before.json').write_text(json.dumps(state))
PY

old_image=$(docker inspect face-agent-backend-1 --format '{{.Image}}')
docker tag "$old_image" "deepask-backend:rollback-$(basename "$backup")"
cp -p docker-compose.override.yml "$backup/docker-compose.override.yml"
printf '%s\n' "$backup" > "$release/latest-cutover-backup.txt"
stopped=0
static_changed=0
config_changed=0
rollback() {
  local code=$?
  trap - ERR
  set +e
  echo 'CUTOVER_FAILED; restoring previous backend configuration'
  if (( stopped )); then
    docker compose stop -t 20 backend
    if (( config_changed )); then cp -p "$backup/docker-compose.override.yml" docker-compose.override.yml; fi
    if (( static_changed )); then
      python3 - <<'PY'
import json, os, shutil
from pathlib import Path
backup = Path(os.environ['backup'])
inventory = json.loads((backup / 'static-inventory.json').read_text())
data = Path(inventory['data_dir'])
for item in inventory['files']:
    dest = data / item['path']
    if item['existed']:
        shutil.copy2(backup / 'static-before' / item['path'], dest)
    else:
        dest.unlink(missing_ok=True)
PY
    fi
    docker compose up -d --no-deps --no-build backend
  fi
  echo "ROLLBACK_BACKUP=$backup"
  echo 'Database migrations are additive; database backup is retained, not automatically restored.'
  exit "$code"
}
trap rollback ERR

echo "CUTOVER_BACKUP=$backup"
docker compose stop -t 45 backend
stopped=1
docker exec face-agent-postgres-1 sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$backup/database.dump"
docker exec -i face-agent-postgres-1 pg_restore --list < "$backup/database.dump" > "$backup/database-contents.txt"
data_dir=$(docker volume inspect face-agent_backend_data --format '{{.Mountpoint}}')
export data_dir
tar -C "$data_dir" -czf "$backup/backend-data.tar.gz" .
tar -czf "$backup/config.tar.gz" .env docker-compose.yml docker-compose.override.yml deploy/nginx.conf deploy/nginx.https.conf
docker exec face-agent-postgres-1 psql -U face_agent -d face_agent -Atqc 'SELECT json_build_object('\''users'\'',(SELECT count(*) FROM users),'\''interview_sessions'\'',(SELECT count(*) FROM interview_sessions),'\''resumes'\'',(SELECT count(*) FROM resumes))' > "$backup/business-counts-before.json"
docker exec face-agent-postgres-1 psql -U face_agent -d face_agent -Atqc 'SELECT id,is_admin,platform_quota FROM users ORDER BY id' > "$backup/account-state-before.txt"

python3 - <<'PY'
import hashlib, json, os, shutil
from pathlib import Path
release = Path(os.environ['release']) / 'backend' / 'data'
backup = Path(os.environ['backup'])
data = Path(os.environ['data_dir'])
files = []
for source in sorted(release.rglob('*')):
    if not source.is_file():
        continue
    rel = source.relative_to(release)
    assert source.suffix in {'.json', '.md'} and rel.name != 'tg_graph.json', str(rel)
    dest = data / rel
    assert not dest.is_symlink(), str(rel)
    files.append({'path': str(rel), 'existed': dest.exists()})
    if dest.exists():
        previous = backup / 'static-before' / rel
        previous.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dest, previous)
tg = data / 'tg_graph.json'
inventory = {'data_dir': str(data), 'files': files,
             'tg_sha256': hashlib.sha256(tg.read_bytes()).hexdigest() if tg.exists() else None}
(backup / 'static-inventory.json').write_text(json.dumps(inventory))
PY
static_changed=1
python3 - <<'PY'
import os, shutil
from pathlib import Path
release = Path(os.environ['release']) / 'backend' / 'data'
data = Path(os.environ['data_dir'])
for source in sorted(release.rglob('*')):
    if source.is_file():
        dest = data / source.relative_to(release)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
print('STATIC_DATA_SYNCED; historical TG and uploads preserved')
PY

docker run --rm --network face-agent_default --env-file .env -e APP_ENV=production -e DEBUG=false \
  "$image" python -c 'from app import models; from app.db import Base,engine; from app.db_migrate import ensure_schema; Base.metadata.create_all(engine); ensure_schema(); print("PRODUCTION_SCHEMA_READY")'
docker exec face-agent-postgres-1 psql -U face_agent -d face_agent -Atqc 'SELECT json_build_object('\''users'\'',(SELECT count(*) FROM users),'\''interview_sessions'\'',(SELECT count(*) FROM interview_sessions),'\''resumes'\'',(SELECT count(*) FROM resumes))' > "$backup/business-counts-after.json"
cmp "$backup/business-counts-before.json" "$backup/business-counts-after.json"
docker exec face-agent-postgres-1 psql -U face_agent -d face_agent -Atqc 'SELECT id,is_admin,platform_quota FROM users ORDER BY id' > "$backup/account-state-after.txt"
cmp "$backup/account-state-before.txt" "$backup/account-state-after.txt"

config_changed=1
python3 - <<'PY'
from pathlib import Path
import os
path = Path('docker-compose.override.yml')
content = path.read_text()
assert content.count('  backend:\n') == 1
block = '''  backend:
    image: deepask-backend:local-20261113-1ba27fa
    environment:
      GRAPH_RETRIEVAL_ENABLED: "true"
      GRAPH_RERANK_ENABLED: "true"
      GRAPH_INCLUDE_DRAFTS: "false"
      GRAPH_SNAPSHOT_PATH: graph/mgkg-45033-active-v1.zip
      TG_RETRIEVAL_ENABLED: "true"
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/api/ready', timeout=3)"]
      interval: 15s
      timeout: 5s
      start_period: 30s
      retries: 4
'''
updated = path.with_name(path.name + '.cutover-tmp')
updated.write_text(content.replace('  backend:\n', block, 1))
stat = path.stat()
updated.chmod(stat.st_mode & 0o777)
os.chown(updated, stat.st_uid, stat.st_gid)
updated.replace(path)
PY
docker compose config --quiet
docker compose up -d --no-deps --no-build backend
ready=0
for attempt in $(seq 1 30); do
  if curl --max-time 5 -fsS http://127.0.0.1/api/ready > "$backup/readiness.json" 2>/dev/null; then ready=1; break; fi
  sleep 2
done
test "$ready" = 1
test "$(curl --max-time 10 -s -o /dev/null -w '%{http_code}' http://127.0.0.1/api/health)" = 200
docker exec face-agent-backend-1 python scripts/check_graph_release.py > "$backup/graph-preflight.json"
python3 - <<'PY'
import hashlib, json, os, subprocess, urllib.request, urllib.error
from pathlib import Path
backup = Path(os.environ['backup'])
before = json.loads((backup / 'before.json').read_text())
for name in ('frontend', 'nginx', 'postgres', 'redis'):
    c = json.loads(subprocess.check_output(['docker', 'inspect', 'face-agent-' + name + '-1']))[0]
    assert c['Id'] == before['containers'][name]['id'], name
    assert c['Image'] == before['containers'][name]['image'], name
for name, sha in before['config_sha256'].items():
    assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == sha, name
inventory = json.loads((backup / 'static-inventory.json').read_text())
tg = Path(inventory['data_dir']) / 'tg_graph.json'
assert (hashlib.sha256(tg.read_bytes()).hexdigest() if tg.exists() else None) == inventory['tg_sha256']
graph = json.loads((backup / 'graph-preflight.json').read_text())
assert graph['graph_enabled'] and not graph['include_drafts']
assert graph['node_count'] == 23332 and graph['release']['runtime_ready']
for route in ('/api/auth/me', '/api/admin/users'):
    try:
        urllib.request.urlopen('https://deeplyask.online' + route, timeout=15)
        raise AssertionError('Anonymous access allowed: ' + route)
    except urllib.error.HTTPError as exc:
        assert exc.code == 401, route
print('UNCHANGED: frontend, nginx, postgres, redis, secrets, HTTPS configuration, historical TG')
print('GRAPH_RELEASE_PASSED; ANONYMOUS_AUTH_401')
PY
touch "$release/cutover-complete"
printf 'CUTOVER_SUCCEEDED\nBACKUP=%s\n' "$backup"
trap - ERR
