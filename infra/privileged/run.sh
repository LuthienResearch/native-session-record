#!/bin/bash
# Start a privileged target from the root-owned install of HEAD (review SEC-1, PR-08).
# Called by the make targets, as the invoking user (never under sudo):
#   run.sh [--key] module <python module> [args...]     python -I -B -m <module> as root
#   run.sh [--key] script <install-relative path> [args...]   /bin/bash <script> as root
# --key: through nsr_study.runners.secrets_file exec (the API key from the secrets file,
#        README §7; NSR_SECRETS_FILE=<path> selects another file).
#
# Refuses: running as root; a dirty working tree (tracked changes or untracked files);
# a HEAD with no install under $NSR_PRIVILEGED_BASE (default /opt/nsr-study; make
# install-privileged). Then `sudo` is called on exactly one of: the install's interpreter
# (isolated, -I -B) or /bin/bash with a script inside the install. Root never executes the
# working tree, the Makefile or this script. git runs here, as the user (review SEC-2);
# HEAD and the clean flag are passed in as NSR_CODE_COMMIT / NSR_CODE_DIRTY=0, and the
# root side refuses a run whose HEAD is not the installed commit (nsr_study.privileged).
# Also passed: NSR_SCRATCH_DIR and NSR_CHECKOUT (this checkout, for builder-visible derived
# files and re-recorded fixtures), NSR_DATA_DIR if set, and NSR_PREREG_TAG /
# NSR_PREREG_COMMIT if set (confirmatory runs). Nothing else from your environment reaches
# root.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BASE="${NSR_PRIVILEGED_BASE:-/opt/nsr-study}"
die() { echo "privileged: $*" >&2; exit 2; }

[ "$(id -u)" -ne 0 ] || die "do not run make under sudo: run 'make <target>' as your user; it calls sudo only on the root-owned install"
key=0
if [ "${1:-}" = --key ]; then key=1; shift; fi
[ "$#" -ge 2 ] || die "usage: run.sh [--key] module|script <target> [args...]"
kind="$1"; target="$2"; shift 2

git_cmd=(env GIT_OPTIONAL_LOCKS=0 git -C "$REPO")
status="$("${git_cmd[@]}" status --porcelain)" || die "git status failed"
if [ -n "$status" ]; then
	echo "$status" | head -n 20 >&2
	die "working tree is dirty; privileged runs need a clean, committed tree (commit or stash, then make install-privileged)"
fi
commit="$("${git_cmd[@]}" rev-parse --verify HEAD)" || die "git rev-parse failed"
ROOT="$BASE/$commit"
[ -f "$ROOT/INSTALL.json" ] || die "no privileged install of HEAD $commit in $BASE; run 'make install-privileged' first"
PY="$ROOT/python/bin/python3"

case "$kind" in
	module) cmd=("$PY" -I -B -m "$target" "$@") ;;
	script)
		case "$target" in /* | *..*) die "script must be a path inside the install: $target" ;; esac
		cmd=(/bin/bash "$ROOT/$target" "$@")
		;;
	*) die "unknown kind '$kind' (module|script)" ;;
esac
if [ "$key" -eq 1 ]; then
	secrets=()
	if [ -n "${NSR_SECRETS_FILE:-}" ]; then secrets=(--file "$NSR_SECRETS_FILE"); fi
	cmd=("$PY" -I -B -m nsr_study.runners.secrets_file exec "${secrets[@]}" -- "${cmd[@]}")
fi
envs=(
	"NSR_CODE_COMMIT=$commit"
	"NSR_CODE_DIRTY=0"
	"NSR_SCRATCH_DIR=$REPO/.scratch"
	"NSR_CHECKOUT=$REPO"
)
if [ -n "${NSR_DATA_DIR:-}" ]; then envs+=("NSR_DATA_DIR=$NSR_DATA_DIR"); fi
# Confirmatory runs (make e1-run / e2-run): the pre-registration tag and its commit, checked
# by the unprivileged gate (nsr_study.runners.confirmatory gate) before this script; the root
# side refuses unless the commit is this install's (decision 0016 ruling 5).
if [ -n "${NSR_PREREG_TAG:-}" ]; then envs+=("NSR_PREREG_TAG=$NSR_PREREG_TAG"); fi
if [ -n "${NSR_PREREG_COMMIT:-}" ]; then envs+=("NSR_PREREG_COMMIT=$NSR_PREREG_COMMIT"); fi

mkdir -p "$REPO/.scratch"
echo "privileged: running from $ROOT as root" >&2
cd "$ROOT"
exec sudo -- /usr/bin/env "${envs[@]}" "${cmd[@]}"
