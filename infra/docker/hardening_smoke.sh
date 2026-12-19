#!/bin/bash
# `make hardening-smoke [IMAGE=<ref>]`: the agent container's hardening (review SEC-8,
# limited; nsr_study.runners.images.AGENT_HARDENING) checked without a model, a key or a
# network (--network none). Runs as your user; DOCKER="sudo docker" if Docker needs root.
# The home is a tmpfs owned by UID 10001 here (in episodes it is a host bind mount).
#
# Inside the container, every line must print OK:
#   no effective or bounding capabilities; no_new_privs set; root filesystem read-only;
#   /tmp and the home writable; python3 present (R6); both harnesses report their pinned
#   versions; `opencode serve` starts and prints its listening line within 30 s;
#   `claude --help` runs.
set -euo pipefail

DOCKER="${DOCKER:-docker}"
IMAGE="${1:?usage: hardening_smoke.sh <image ref> (default from make: the pinned image ID)}"
mapfile -t HARDENING < <(uv run --frozen python -m nsr_study.runners.images hardening)

read -r -d '' INNER <<'EOF' || true
set -u
fail=0
ok() { echo "OK   $*"; }
bad() { echo "FAIL $*"; fail=1; }
field() { awk -v k="$1:" '$1 == k {print $2}' /proc/self/status; }
[ "$(field CapEff)" = 0000000000000000 ] && ok "CapEff 0" || bad "CapEff $(field CapEff)"
[ "$(field CapBnd)" = 0000000000000000 ] && ok "CapBnd 0" || bad "CapBnd $(field CapBnd)"
[ "$(field NoNewPrivs)" = 1 ] && ok "NoNewPrivs 1" || bad "NoNewPrivs $(field NoNewPrivs)"
if (: > /usr/local/nsr-rofs-probe) 2>/dev/null; then bad "root filesystem writable"; else ok "root filesystem read-only"; fi
if (: > /etc/nsr-rofs-probe) 2>/dev/null; then bad "/etc writable"; else ok "/etc read-only"; fi
(: > /tmp/nsr-probe && rm /tmp/nsr-probe) && ok "/tmp writable" || bad "/tmp not writable"
(: > "$HOME/nsr-probe" && rm "$HOME/nsr-probe") && ok "home writable" || bad "home not writable"
v="$(python3 --version 2>&1)" && ok "python3: $v" || bad "python3 missing"
v="$(opencode --version 2>&1)" && ok "opencode --version: $v" || bad "opencode --version: $v"
v="$(claude --version 2>&1)" && ok "claude --version: $v" || bad "claude --version: $v"
claude --help >/dev/null 2>&1 && ok "claude --help" || bad "claude --help"
mkdir -p "$HOME/work" && cd "$HOME/work"
opencode serve --port 4096 --hostname 127.0.0.1 > /tmp/oc-serve.log 2>&1 &
pid=$!
for _ in $(seq 1 60); do grep -q "http://" /tmp/oc-serve.log && break; sleep 0.5; done
if grep -q "http://" /tmp/oc-serve.log; then ok "opencode serve listening"; else bad "opencode serve: $(tail -n 5 /tmp/oc-serve.log)"; fi
kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null
exit "$fail"
EOF

echo "hardening-smoke: image $IMAGE; options: ${HARDENING[*]}"
$DOCKER run --rm --pull=never --network none --user 10001:10001 "${HARDENING[@]}" \
	--tmpfs /home/agent:rw,exec,nosuid,nodev,uid=10001,gid=10001,mode=0700 \
	-e HOME=/home/agent -w /home/agent "$IMAGE" bash -c "$INNER"
echo "hardening-smoke: PASS"
