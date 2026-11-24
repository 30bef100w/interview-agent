#!/usr/bin/env bash
# Root-only provisioning. No changes to production containers or credentials.
set -euo pipefail
test "$(id -u)" = 0
for tool in newuidmap newgidmap slirp4netns dockerd-rootless.sh; do command -v "$tool" >/dev/null; done
judge_user=deepask-judge
judge_home=/var/lib/deepask-judge
if ! id "$judge_user" >/dev/null 2>&1; then
  useradd --create-home --user-group --home-dir "$judge_home" --shell /usr/sbin/nologin "$judge_user"
fi
test "$(getent passwd "$judge_user" | cut -d: -f6)" = "$judge_home"
judge_uid=$(id -u "$judge_user")
test "$judge_uid" -ge 1000
if id -nG "$judge_user" | tr ' ' '\n' | grep -qxE 'docker|sudo'; then
  echo 'Judge account must not belong to docker or sudo groups' >&2
  exit 1
fi
grep -q "^$judge_user:" /etc/subuid
grep -q "^$judge_user:" /etc/subgid
chmod 700 "$judge_home"
install -d -o "$judge_user" -g "$judge_user" -m 700 \
  "$judge_home/run" "$judge_home/.config" "$judge_home/.config/docker"
install -d -m 755 "/etc/systemd/system/user@${judge_uid}.service.d" "/etc/systemd/system/user-${judge_uid}.slice.d"
cat > "/etc/systemd/system/user@${judge_uid}.service.d/deepask-judge.conf" <<'CONF'
[Service]
Delegate=cpu cpuset io memory pids
CONF
cat > "/etc/systemd/system/user-${judge_uid}.slice.d/deepask-judge.conf" <<'CONF'
[Slice]
MemoryMax=1500M
CPUQuota=150%
TasksMax=768
CONF
config="$judge_home/.config/docker/daemon.json"
if [ ! -e "$config" ]; then
  cat > "$config" <<CONF
{
  "hosts": ["unix://$judge_home/run/docker.sock"],
  "data-root": "$judge_home/docker-data",
  "log-driver": "local",
  "log-opts": {"max-size": "5m", "max-file": "2"}
}
CONF
  chown "$judge_user:$judge_user" "$config"
  chmod 600 "$config"
fi
systemctl daemon-reload
loginctl enable-linger "$judge_user"
systemctl start "user@${judge_uid}.service"
as_judge() {
  runuser -u "$judge_user" -- env XDG_RUNTIME_DIR="/run/user/$judge_uid" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$judge_uid/bus" \
    DOCKER_HOST="unix://$judge_home/run/docker.sock" "$@"
}
if [ ! -f "$judge_home/.config/systemd/user/docker.service" ]; then
  # The vendor helper probes /run/user/<uid>/docker.sock, while this service
  # deliberately uses a persistent, dedicated socket directory. Verify that
  # configured endpoint before accepting a nonzero helper exit.
  if ! as_judge /usr/bin/dockerd-rootless-setuptool.sh install --force; then
    as_judge docker info >/dev/null
  fi
fi
as_judge systemctl --user enable --now docker.service
for attempt in $(seq 1 30); do
  if as_judge docker info --format '{{json .SecurityOptions}} {{.CgroupVersion}} {{.CgroupDriver}}' 2>/dev/null; then
    printf 'ROOTLESS_JUDGE_READY uid=%s socket=%s/run/docker.sock\n' "$judge_uid" "$judge_home"
    exit 0
  fi
  sleep 1
done
as_judge journalctl --user -u docker.service -n 30 --no-pager
exit 1
