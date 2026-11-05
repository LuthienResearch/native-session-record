"""DNS query logger: names the agent container tried to resolve (ROADMAP V5).

The agent container sits on an internal Docker network with no egress, and its
``/etc/resolv.conf`` points at this logger (in the proxy container). Every query is
written to an append-only, fsynced JSONL record and answered ``NXDOMAIN``, so a harness
that tries to reach any host by name (model catalog, telemetry, update checks) fails fast
and the attempt is recorded. The model API is reached by IP (the proxy), so it never
needs DNS.

This is the slice's record of *blocked connection attempts by name*. It does not see
connections made to literal IP addresses (those fail with "network unreachable" on the
internal network and are not logged); see ROADMAP §3.

Record (``format_version`` 1), written with the proxy's record writer (``record_type``,
``seq``, ``ts``, ``monotonic_ns`` on every line):

- ``dnslog_start``: ``format_version``, ``host``, ``port``;
- ``query``: ``transport`` (``udp`` | ``tcp``), ``client`` (``ip:port``), ``query_id``,
  ``qname`` (lower-case, no trailing dot), ``qtype`` (mnemonic or number), ``qclass``,
  ``response_rcode`` (``NXDOMAIN``);
- ``malformed``: ``transport``, ``client``, ``data_hex`` (first 512 bytes), ``error``.
"""

from nsr_study.irr.dnslog.wire import DnsQuestion, DnsWireError, nxdomain_response, parse_query

__all__ = ["DnsQuestion", "DnsWireError", "nxdomain_response", "parse_query"]
