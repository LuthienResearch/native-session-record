#!/bin/bash
# Root-owned install of HEAD for the privileged targets (review SEC-1, PR-08):
#   make install-privileged          (as your user; never under sudo)
#
# 1. Refuses to run as root and refuses a dirty working tree (tracked changes or untracked
#    files). If $NSR_PRIVILEGED_BASE/<HEAD> (default /opt/nsr-study/<HEAD>) exists already,
#    it is only re-verified (step 5): an install is never changed in place.
# 2. Stages, as your user, in a fresh temporary directory: `git archive HEAD` (committed
#    content only); a copy of the project's pinned Python (the uv-managed, relocatable
#    CPython 3.12 that .venv uses); the locked runtime dependencies from uv.lock
#    (`uv export --frozen --no-dev`, installed with --require-hashes, wheels only) into
#    that interpreter's site-packages; a relative .pth line pointing it at <install>/src;
#    INSTALL.json. Then imports the package with the staged interpreter as a check.
# 3. Calls sudo only for coreutils (install, rm, cp, chown, chmod, mv): the staged tree is
#    copied to <base>/<HEAD>.partial, made root-owned and not group/other-writable, and
#    renamed to <base>/<HEAD>. No code from the working tree or the stage runs as root.
# 4. Removes the stage.
# 5. As your user: every file of HEAD is compared with the install (git blob hashes and
#    executable bits; nothing extra), and the install's ownership and modes are checked
#    (python -m nsr_study.privileged verify-install).
# Needs: git, uv (the pinned version), network or uv's cache for the wheels.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BASE="${NSR_PRIVILEGED_BASE:-/opt/nsr-study}"
die() { echo "install-privileged: $*" >&2; exit 2; }

[ "$(id -u)" -ne 0 ] || die "run as your user (make install-privileged); it calls sudo itself only to copy the staged tree"
cd "$REPO"
git_cmd=(env GIT_OPTIONAL_LOCKS=0 git -C "$REPO")
status="$("${git_cmd[@]}" status --porcelain)" || die "git status failed"
if [ -n "$status" ]; then
	echo "$status" | head -n 20 >&2
	die "working tree is dirty; commit or stash first (the install is built from HEAD)"
fi
commit="$("${git_cmd[@]}" rev-parse --verify HEAD)" || die "git rev-parse failed"
DEST="$BASE/$commit"

verify() {
	uv run --frozen python -I -B -m nsr_study.privileged verify-install --root "$DEST" --commit "$commit"
}

if [ -e "$DEST" ]; then
	echo "install-privileged: $DEST exists; verifying it (installs are never changed in place)"
	verify
	echo "install-privileged: $DEST"
	exit 0
fi

STAGE="$(mktemp -d "${TMPDIR:-/tmp}/nsr-stage.XXXXXX")"
trap 'rm -rf -- "$STAGE"' EXIT
echo "install-privileged: staging $commit in $STAGE"
"${git_cmd[@]}" archive --format=tar "$commit" | tar -x -C "$STAGE"

pybase="$(uv run --frozen python -I -c 'import sys; print(sys.base_prefix)')"
case "$pybase" in
	"$HOME"/.local/share/uv/python/*) ;;
	*) die "the project interpreter is not uv-managed ($pybase); expected ~/.local/share/uv/python/..." ;;
esac
cp -a -- "$pybase" "$STAGE/python"
PY="$STAGE/python/bin/python3"
purelib="$("$PY" -I -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
case "$purelib" in "$STAGE"/python/*) ;; *) die "staged interpreter is not relocatable (purelib $purelib)" ;; esac

req="$(mktemp "${TMPDIR:-/tmp}/nsr-req.XXXXXX")"
(cd "$STAGE" && uv export --frozen --no-dev --no-emit-project --format requirements-txt -o "$req" >/dev/null)
uv pip install --python "$PY" --target "$purelib" --no-deps --require-hashes --only-binary :all: -r "$req"
rm -f -- "$req"
uv run --frozen python -I -B -m nsr_study.privileged stage-finish \
	--stage "$STAGE" --commit "$commit" --purelib "$purelib"
"$PY" -I -B -m nsr_study.privileged check-stage --stage "$STAGE"

echo "install-privileged: copying to $DEST (sudo: coreutils only)"
sudo -- install -d -o root -g root -m 0755 -- "$BASE"
sudo -- rm -rf --one-file-system -- "$DEST.partial"
sudo -- cp -a --no-preserve=ownership -- "$STAGE" "$DEST.partial"
sudo -- chown -R -h root:root -- "$DEST.partial"
sudo -- chmod -R u+rwX,go+rX,go-w -- "$DEST.partial"
sudo -- mv -T -- "$DEST.partial" "$DEST"
rm -rf -- "$STAGE"
trap - EXIT

verify
echo "install-privileged: $DEST"
