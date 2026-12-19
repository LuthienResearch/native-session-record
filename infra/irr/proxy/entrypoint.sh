#!/bin/sh
# Entrypoint of the proxy container (ROADMAP V5). Starts the DNS query logger in the
# background, then execs the model-exchange proxy as PID 1 so `docker stop` (SIGTERM)
# reaches it and it writes `proxy_stop`. The DNS logger dies with the container; each of
# its lines is fsynced when written. Port 53 needs
# `--sysctl net.ipv4.ip_unprivileged_port_start=53` on `docker run` (non-root user).
set -eu
env -u ANTHROPIC_API_KEY python -m nsr_study.irr.dnslog --log /irr/dns/dns_queries.jsonl --host 0.0.0.0 --port 53 &
exec python -m nsr_study.irr.proxy --log /irr/proxy/proxy_record.jsonl \
	--host 0.0.0.0 --port 8787 --key-env ANTHROPIC_API_KEY
