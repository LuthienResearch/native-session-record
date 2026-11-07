#!/bin/bash
# Run a command with the repo's HEAD and dirty flag in its environment (review SEC-2):
#   with_code_commit.sh <command> [args...]
# Sets NSR_CODE_COMMIT (hex commit id) and NSR_CODE_DIRTY (0|1), or, if they cannot be
# captured safely, NSR_CODE_COMMIT_REASON; the runner then records code_commit = null
# with that reason (nsr_study.runners.e1.code_commit).
#
# Root never runs git: git executes settings from .git/config (core.fsmonitor and the
# like), which anyone who can write the working tree controls. Under `sudo make ...` git
# runs as SUDO_USER (sudo -u, non-interactive). As root without a non-root SUDO_USER, git
# is not run at all. As a normal user, git runs as that user. No safe.directory override.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
[ "$#" -gt 0 ] || { echo "usage: with_code_commit.sh <command> [args...]" >&2; exit 2; }

unset NSR_CODE_COMMIT NSR_CODE_DIRTY NSR_CODE_COMMIT_REASON
as_user=()
who="$(id -un)"
reason=""
if [ "$(id -u)" -eq 0 ]; then
	if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ]; then
		as_user=(sudo -n -u "$SUDO_USER" -H --)
		who="$SUDO_USER"
	else
		reason="running as root without a non-root SUDO_USER; git not run as root"
	fi
fi

if [ -z "$reason" ]; then
	git_cmd=(${as_user[@]+"${as_user[@]}"} env GIT_OPTIONAL_LOCKS=0 git -C "$REPO")
	if head="$("${git_cmd[@]}" rev-parse --verify HEAD 2>/dev/null)" &&
		status="$("${git_cmd[@]}" status --porcelain 2>/dev/null)"; then
		export NSR_CODE_COMMIT="$head"
		if [ -n "$status" ]; then export NSR_CODE_DIRTY=1; else export NSR_CODE_DIRTY=0; fi
	else
		reason="git rev-parse/status failed as $who"
	fi
fi
if [ -n "$reason" ]; then
	export NSR_CODE_COMMIT_REASON="$reason"
	echo "with_code_commit: $reason; code_commit will be null" >&2
fi

exec "$@"
