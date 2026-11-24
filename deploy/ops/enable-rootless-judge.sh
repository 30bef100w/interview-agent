#!/usr/bin/env bash
# Backend-only wiring after the isolated compiler/resource checks pass.
set -Eeuo pipefail
umask 077
test "$(id -u)" = 0
cd /home/ubuntu/face-agent
exec 9>/var/lock/deepask-backend-cutover.lock
flock -n 9
backup=/var/backups/deepask/judge-enable-$(date -u +%Y%m%dT%H%M%SZ)
mkdir -m 700 "$backup"
export backup
test -S /var/lib/deepask-judge/run/docker.sock
runuser -u deepask-judge -- env DOCKER_HOST=unix:///var/lib/deepask-judge/run/docker.sock \
  docker image inspect deepask-code-runner:release-20261116 >/dev/null
cp -p docker-compose.override.yml "$backup/docker-compose.override.yml"
docker exec face-agent-postgres-1 sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$backup/database.dump"
docker exec -i face-agent-postgres-1 pg_restore --list < "$backup/database.dump" > "$backup/database-contents.txt"
python3 - <<'PY'
import hashlib,json,os,subprocess
from pathlib import Path
before = {'containers': {}, 'config': {}}
for name in ('frontend','nginx','postgres','redis','backend'):
    c = json.loads(subprocess.check_output(['docker','inspect','face-agent-'+name+'-1']))[0]
    before['containers'][name] = {'id': c['Id'], 'image': c['Image']}
for name in ('.env','docker-compose.yml','deploy/nginx.https.conf'):
    before['config'][name] = hashlib.sha256(Path(name).read_bytes()).hexdigest()
Path(os.environ['backup'],'before.json').write_text(json.dumps(before))
PY
rollback() {
  code=$?
  trap - ERR
  set +e
  cp -p "$backup/docker-compose.override.yml" docker-compose.override.yml
  docker compose up -d --no-deps --no-build backend
  echo "JUDGE_ENABLE_FAILED; backend configuration restored. Backup=$backup"
  exit "$code"
}
trap rollback ERR
python3 - <<'PY'
import os
from pathlib import Path
path = Path('docker-compose.override.yml')
source = path.read_text()
assert source.count('  backend:\n') == 1
start = source.index('  backend:\n')
end = len(source)
for pos, line in enumerate(source[start:].splitlines(keepends=True)):
    if pos and line.startswith('  ') and not line.startswith('   ') and line.strip():
        end = start + len(''.join(source[start:].splitlines(keepends=True)[:pos]))
        break
block = source[start:end]
assert 'CODE_RUNNER_BACKEND:' not in block and '    volumes:\n' not in block
assert block.count('    environment:\n') == 1
block = block.replace('  backend:\n', '''  backend:
    volumes:
      - /usr/bin/docker:/usr/local/bin/docker:ro
      - /var/lib/deepask-judge/run:/run/deepask-judge:ro
''', 1)
block = block.replace('    environment:\n', '''    environment:
      CODE_RUNNER_BACKEND: docker
      CODE_RUNNER_IMAGE: deepask-code-runner:release-20261116
      DOCKER_HOST: unix:///run/deepask-judge/docker.sock
''', 1)
updated = path.with_name(path.name+'.judge-tmp')
updated.write_text(source[:start]+block+source[end:])
stat = path.stat()
updated.chmod(stat.st_mode & 0o777)
os.chown(updated,stat.st_uid,stat.st_gid)
updated.replace(path)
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
from app.services.code_runner import available_languages,run_code
assert set(available_languages()) == {'python','java','cpp','go'}
result = run_code('class Solution:\n def solve(self,x): return x+1',[{'args':[2]}])
assert not result['error'] and result['results'] == [{'ok':True,'result':3}], result
print('PRODUCTION_SANDBOX_EXECUTION_PASSED')
PY
python3 - <<'PY'
import hashlib,json,os,subprocess
from pathlib import Path
before=json.loads(Path(os.environ['backup'],'before.json').read_text())
for name in ('frontend','nginx','postgres','redis'):
    c=json.loads(subprocess.check_output(['docker','inspect','face-agent-'+name+'-1']))[0]
    assert c['Id']==before['containers'][name]['id'],name
backend=json.loads(subprocess.check_output(['docker','inspect','face-agent-backend-1']))[0]
assert backend['Image']==before['containers']['backend']['image']
assert not any(m['Source']=='/var/run/docker.sock' for m in backend['Mounts'])
for name,sha in before['config'].items():
    assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==sha,name
print('FRONTEND_AND_APPLICATION_IMAGE_UNCHANGED')
PY
printf '%s\n' "$backup" > /var/backups/deepask/judge-latest-backup.txt
echo "JUDGE_ENABLED; BACKUP=$backup"
trap - ERR
