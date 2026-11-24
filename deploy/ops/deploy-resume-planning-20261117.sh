#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
test "$(id -u)" = 0
cd /home/ubuntu/face-agent
exec 9>/var/lock/deepask-backend-cutover.lock
flock -n 9
image=deepask-backend:resume-planning-20261117
docker image inspect "$image" >/dev/null
creating=$(docker exec face-agent-postgres-1 psql -U face_agent -d face_agent -Atqc "SELECT count(*) FROM interview_sessions WHERE status='creating'")
test "$creating" = 0 || { echo 'An interview is being planned; defer backend restart until it completes'; exit 1; }
backup=/var/backups/deepask/resume-planning-$(date -u +%Y%m%dT%H%M%SZ)
mkdir -m 700 "$backup"
export backup
cp -p docker-compose.override.yml "$backup/docker-compose.override.yml"
docker exec face-agent-postgres-1 sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$backup/database.dump"
docker exec -i face-agent-postgres-1 pg_restore --list < "$backup/database.dump" > "$backup/database-contents.txt"
python3 - <<'PY'
import json,os,subprocess
from pathlib import Path
before={}
for name in ('frontend','nginx','postgres','redis'):
 c=json.loads(subprocess.check_output(['docker','inspect','face-agent-'+name+'-1']))[0]
 before[name]=c['Id']
Path(os.environ['backup'],'containers.json').write_text(json.dumps(before))
PY
rollback() {
 code=$?; trap - ERR; set +e
 cp -p "$backup/docker-compose.override.yml" docker-compose.override.yml
 docker compose up -d --no-deps --no-build backend
 echo "HOTFIX_FAILED; original backend restored; backup=$backup"
 exit "$code"
}
trap rollback ERR
docker run --rm --network face-agent_default --env-file .env -e APP_ENV=production -e DEBUG=false \
 "$image" python -c 'from app import models; from app.db import Base,engine; from app.db_migrate import ensure_schema; Base.metadata.create_all(engine); ensure_schema(); print("SCHEMA_READY")'
python3 - <<'PY'
from pathlib import Path
path=Path('docker-compose.override.yml')
source=path.read_text()
old='    image: deepask-backend:local-20261113-1ba27fa'
assert source.count(old)==1
path.write_text(source.replace(old,'    image: deepask-backend:resume-planning-20261117',1))
PY
docker compose config --quiet
docker compose up -d --no-deps --no-build backend
ready=0
for attempt in $(seq 1 40); do
 if curl --max-time 5 -fsS http://127.0.0.1/api/ready >/dev/null 2>&1; then ready=1; break; fi
 sleep 2
done
test "$ready" = 1
docker exec -i face-agent-backend-1 python - <<'PY'
from sqlalchemy import inspect
from app.db import engine
from app.services.code_runner import run_code
assert 'deleted_at' in {c['name'] for c in inspect(engine).get_columns('resumes')}
r=run_code('class Solution:\n def solve(self,x): return x+1',[{'args':[2]}])
assert r['results']==[{'ok':True,'result':3}],r
print('SCHEMA_AND_CODE_RUNNER_READY')
PY
python3 - <<'PY'
import json,os,subprocess
from pathlib import Path
for name,cid in json.loads(Path(os.environ['backup'],'containers.json').read_text()).items():
 assert subprocess.check_output(['docker','inspect','-f','{{.Id}}','face-agent-'+name+'-1'],text=True).strip()==cid,name
print('OTHER_CONTAINERS_UNCHANGED')
PY
echo "HOTFIX_DEPLOYED; BACKUP=$backup"
trap - ERR
