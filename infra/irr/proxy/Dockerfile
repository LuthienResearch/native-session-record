# Network-side container for one episode (ROADMAP V5): the V2 model-exchange proxy plus the
# DNS query logger. Attached to the episode's internal network (fixed IP) and to the
# default bridge, so it alone can reach api.anthropic.com. The real key is passed to this
# container only, by `docker run -e ANTHROPIC_API_KEY` (value from the caller's environment).
#
# Built only via `make inventory-proxy-image`, from a staging context that contains just
# this Dockerfile, entrypoint.sh, requirements.txt, and the nsr_study modules the two
# services import (never .env or anything else from the repository).
#
# Pins:
#   base image  python:3.12.16-slim-bookworm, by tag and digest (supplied by the human lead)
#   Python deps requirements.txt = `uv export --frozen --no-dev` of uv.lock (hash-checked,
#               wheels only); regenerate with `make proxy-requirements`
#   pip         the one in the pinned base image

ARG BASE_IMAGE=python:3.12.16-slim-bookworm@sha256:e697c81897302a4c4333bade000d98038fbb21eb064f8ee1fd42d02ebcd9d337
FROM ${BASE_IMAGE}

# Distinct from the subject UID (10001) so the system monitor's UID-scoped process rules
# never follow the proxy, and the agent never maps onto it.
ARG PROXY_UID=10002

LABEL org.opencontainers.image.title="nsr-study model-exchange proxy (slice)"

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --disable-pip-version-check --no-deps --only-binary :all: \
        --require-hashes -r /tmp/requirements.txt \
 && rm /tmp/requirements.txt \
 && python -c "import aiohttp; print('aiohttp', aiohttp.__version__)"

COPY nsr_study /app/nsr_study
COPY entrypoint.sh /app/entrypoint.sh

RUN useradd --uid "${PROXY_UID}" --no-create-home --home-dir /nonexistent \
        --shell /usr/sbin/nologin nsrproxy \
 && chmod 0555 /app/entrypoint.sh

ENV PYTHONPATH=/app \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER nsrproxy
WORKDIR /app

# Records are written under /irr (bind-mounted by the run script):
#   /irr/proxy/proxy_record.jsonl   proxy record (V2 format)
#   /irr/dns/dns_queries.jsonl      every DNS query from the agent container
ENTRYPOINT ["/app/entrypoint.sh"]
