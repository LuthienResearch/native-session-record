#!/bin/bash
# Record every scenario in pseudo_agent/scenarios/ into the checkout's
# tests/classifier/recordings/. Scenario s11_inode_reuse is retried (up to 5 attempts)
# until the kernel actually reuses the deleted record's inode number for the unrelated file.
# Runs as root from the root-owned install (review SEC-1): `make p0b-record` (as your user).
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ -n "${NSR_CHECKOUT:-}" ] || { echo "p0b: NSR_CHECKOUT not set (run through make p0b-record)" >&2; exit 2; }
OUTROOT="$NSR_CHECKOUT/tests/classifier/recordings"
mkdir -p "$OUTROOT"
fail=0
for d in "$REPO"/pseudo_agent/scenarios/*/; do
	name="$(basename "$d")"
	dest="$OUTROOT/$name"
	if [ "$name" = "s11_inode_reuse" ]; then
		ok=0
		for a in 1 2 3 4 5; do
			P0B_ATTEMPT=$a bash "$REPO/pseudo_agent/p0b_record_one.sh" "$name" "$dest" || { fail=1; break; }
			if cmp -s "$dest/inode_nsr_before" "$dest/inode_other_after"; then ok=1; echo "p0b: inode reuse observed on attempt $a"; break; fi
			echo "p0b: no inode reuse on attempt $a; retrying"
		done
		[ "$ok" -eq 1 ] || { echo "p0b: WARNING: inode reuse not observed in 5 attempts" >&2; fail=1; }
	else
		bash "$REPO/pseudo_agent/p0b_record_one.sh" "$name" "$dest" || fail=1
	fi
done
[ -n "${SUDO_UID:-}" ] && chown -R "${SUDO_UID}:${SUDO_GID:-$SUDO_UID}" "$OUTROOT" || true
echo "p0b: done; failures=$fail"
ls "$OUTROOT"
exit "$fail"
