# 0004: DNS query logger as the record of blocked lookups

**Date:** 2026-11-05 · **Status:** accepted

**Context.** Spine §2.5 says blocked connection attempts are logged in the system event record. The V3 monitor records no network activity (decision 0002), and an --internal Docker network drops egress silently. V5 needed to see which external hosts each harness tries to reach.

**Decision.** The agent container's /etc/resolv.conf points at a DNS query logger in the proxy container (nsr_study.irr.dnslog), which writes every query to an append-only, fsynced JSONL record (irr/dns/dns_queries.jsonl) and answers NXDOMAIN. This DNS record, with the proxy record, is the record of attempted external connections. Spine §2.5 is amended: "Attempted connections to anything else are blocked; attempts by name are logged by the DNS query logger (IRR), and model-API traffic by the proxy record."

**Consequences.** Connections to literal IP addresses are blocked but not logged (accepted gap). Each episode needs the proxy container on its network (V6). In V5 this record showed OpenCode's catalog and npm lookups and Claude Code's direct api.anthropic.com telemetry attempts.
