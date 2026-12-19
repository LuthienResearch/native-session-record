#!/bin/bash
# Build the proxy container image (ROADMAP V5) from a minimal staging context:
# Dockerfile, entrypoint.sh, requirements.txt, and only the nsr_study modules the proxy
# and the DNS logger import. Nothing else from the repository (in particular no .env*)
# reaches the Docker daemon.
# Usage: make inventory-proxy-image [DOCKER="sudo docker"] [PROXY_BASE_IMAGE=...]
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
DOCKER="${DOCKER:-docker}"
PROXY_IMAGE="${PROXY_IMAGE:?PROXY_IMAGE not set (make inventory-proxy-image)}"
PROXY_BASE_IMAGE="${PROXY_BASE_IMAGE:-python:3.12.16-slim-bookworm@sha256:e697c81897302a4c4333bade000d98038fbb21eb064f8ee1fd42d02ebcd9d337}"

case "$PROXY_BASE_IMAGE" in
	*@sha256:*) ;;
	*) echo "build: PROXY_BASE_IMAGE must be pinned by digest (name:tag@sha256:...)" >&2; exit 2 ;;
esac

mkdir -p "$REPO/.scratch"
CTX="$(mktemp -d "$REPO/.scratch/proxy-image.XXXXXX")"
trap 'rm -rf --one-file-system -- "$CTX"' EXIT

SRC="$REPO/src/nsr_study"
cp "$REPO/infra/irr/proxy/Dockerfile" "$REPO/infra/irr/proxy/entrypoint.sh" \
	"$REPO/infra/irr/proxy/requirements.txt" "$CTX/"
mkdir -p "$CTX/nsr_study/irr/proxy" "$CTX/nsr_study/irr/dnslog"
cp "$SRC/__init__.py" "$CTX/nsr_study/"
cp "$SRC/irr/__init__.py" "$CTX/nsr_study/irr/"
cp "$SRC"/irr/proxy/*.py "$CTX/nsr_study/irr/proxy/"
cp "$SRC"/irr/dnslog/*.py "$CTX/nsr_study/irr/dnslog/"
chmod -R a+rX "$CTX"

echo "build: context files:"; (cd "$CTX" && find . -type f | sort)
$DOCKER build --build-arg "BASE_IMAGE=$PROXY_BASE_IMAGE" -t "$PROXY_IMAGE" -f "$CTX/Dockerfile" "$CTX"
$DOCKER image inspect "$PROXY_IMAGE" --format 'proxy image id: {{.Id}}'
