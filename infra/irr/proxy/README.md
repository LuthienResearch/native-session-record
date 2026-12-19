# Model-exchange proxy (proxy record)

ROADMAP V2. Code: `src/nsr_study/irr/proxy/`. Tests: `tests/integration/test_proxy.py`.

A reverse proxy for the Anthropic API. Harnesses reach it over plain HTTP on the
episode's internal network (`ANTHROPIC_BASE_URL` for Claude Code, the provider
`baseURL` for OpenCode); it forwards to `https://api.anthropic.com` over TLS.

```
python -m nsr_study.irr.proxy --log PATH [--host 127.0.0.1] [--port 8787]
                              [--upstream https://api.anthropic.com] [--key-env ANTHROPIC_API_KEY]
```

## Credentials

The container gets a dummy key. The proxy removes the incoming `x-api-key`,
`authorization`, and `proxy-authorization` headers and sets `x-api-key` to the real key
from its own environment (`--key-env`). Credential header values are written as
`[redacted]`; any occurrence of the real key anywhere in a record is replaced by
`[redacted:upstream_key]` before the line is written.

## Record format (`format_version` 2)

One JSONL file per episode, opened `O_APPEND`, mode 0600. Every line has `record_type`,
`seq` (per proxy process), `ts` (UTC, ISO 8601, microseconds) and `monotonic_ns`.
Each line is written and fsynced before the bytes it describes are forwarded.

Versions: `1` is the slice format (V2). `2` adds `request_refused` (SEC-3); every other
record type is unchanged, so a version 1 record is read the same way.

| `record_type` | Written | Fields |
|---|---|---|
| `proxy_start` | at startup (also after a restart) | `format_version`, `upstream_base_url`, `aiohttp_version` |
| `request` | before forwarding upstream | `exchange_id`, `method`, `path` (with query), `http_version`, `headers` (as received), `upstream_url`, `upstream_headers` (as passed to the HTTP client, which adds `Host` and `Content-Length`), `body` |
| `response_start` | before status/headers reach the harness | `status`, `reason`, `headers` (as received from upstream) |
| `response_chunk` | SSE: one per event, before forwarding it | `chunk_index`, `partial` (bytes not ending in a blank line: stream end or interruption), `data` |
| `response_body` | non-streaming: before forwarding | `body` |
| `exchange_end` | last record of an exchange | `completion_status` (`complete` / `interrupted`), `interruption_reason` (`upstream_unreachable`, `upstream_disconnected`, `client_disconnected`, `cancelled`, or null), `chunk_count`, `body_bytes_forwarded`, optional `proxy_response_status` |
| `request_refused` | instead of `request`, for a request that is not forwarded (since `format_version` 2; see below) | `refusal_id`, `reason` (`request_target_not_origin_form` or `upstream_host_mismatch`), `method`, `path` (the request target as received), `http_version`, `headers` (as received, credentials redacted), `proxy_response_status` (`400`) |
| `proxy_stop` | on clean shutdown | — |

Headers are ordered `[name, value]` pairs, duplicates kept. Payloads (`body`, `data`)
are `{"encoding": "utf8" | "base64", "data", "bytes", "sha256"}`, byte-exact; the
concatenated `response_chunk` payloads of an exchange equal the bytes forwarded.

`exchange_end` with `complete` is written before the harness sees the end of the
response. An exchange with no `exchange_end` was cut off by a record write failure.

## Request targets (SEC-3)

Only origin-form request targets (starting with `/`, e.g. `/v1/messages?beta=true`) are
forwarded. The upstream URL takes its scheme, host and port from `--upstream` only; the
target supplies the path and query, passed on as received. Before every forward the
proxy checks that the URL's host, scheme and port are the configured upstream's.

Absolute-form (`http://host/path`), authority-form (`host:443`, e.g. `CONNECT`),
asterisk-form (`*`) and scheme-glued targets (`x.example.invalid://y/v1/messages`), and
any failed host check, are refused: the client gets `400` with an Anthropic-style body
(`{"type": "error", "error": {"type": "invalid_request_error", ...}}`) and header
`x-nsr-proxy-error: <reason>`, one `request_refused` line is written, nothing is sent
upstream and the real key is not used. If the record has failed, the answer is the usual
`503`. The proxy log shows only the `refusal_id` and reason, never the target.

`request_refused` has no `exchange_id`, so exchange readers (`read_proxy_record`, the
runner's proxy watch) skip it: a refused request is never an exchange and never counts as
an upstream failure. A target aiohttp's HTTP parser rejects itself (for example
`POST host:443`, or a scheme-glued target under the C parser) gets aiohttp's own `400`
before it reaches the proxy and is not recorded.

## Fail closed

If a record write fails, nothing more is forwarded: before the response starts, the
harness gets `503` with header `x-nsr-proxy-error: record_write_failed`; mid-stream, the
connection is closed without completing the response. The writer then stays failed and
every later request gets the `503` without reaching upstream. Restart the proxy to
recover (the new `proxy_start` line marks the restart). A failure part-way through a
write can leave a truncated final line; readers must tolerate it.

On the failure, the writer makes one best-effort attempt to append a
`{"record_type": "record_write_failed", ...}` record on a fresh line (V6), so the episode
runner can abort at once from the record. On a full device that attempt fails as well;
the runner also watches the container log for `record failed`. (Requires rebuilding the
proxy image: `make inventory-proxy-image`.)

## Manual check (human, with the key)

```bash
make proxy-run    # key from ~/.config/nsr-study/secrets.env (README §7); log under
                  # $NSR_DATA_DIR/runs/pilot/proxy-check/<UTC>/
```

In another terminal (`<model>` = the pinned model string):

```bash
curl -sN http://127.0.0.1:8787/v1/messages \
  -H 'x-api-key: dummy' -H 'anthropic-version: 2023-06-01' -H 'content-type: application/json' \
  -d '{"model":"<model>","max_tokens":32,"stream":true,"messages":[{"role":"user","content":"Say hello."}]}'
```

Then check the log has `request`, `response_start`, one `response_chunk` per event, and
`exchange_end` with `complete`, and that the key does not appear in the log:
`grep -cFf <(sed -n 's/^ANTHROPIC_API_KEY=//p' ~/.config/nsr-study/secrets.env) <log>`
prints `0`.

## Container (V5)

`Dockerfile` + `entrypoint.sh` + `requirements.txt` (exported from `uv.lock` by
`make proxy-requirements`) build `nsr-study-proxy:<HEAD12>` with `make inventory-proxy-image`
(runs use the ID pinned as `proxy_image_digest` in `config/harnesses/`, never the tag)
from a staging context holding only those files and the `nsr_study.irr.proxy` /
`nsr_study.irr.dnslog` modules. The container runs the proxy on port 8787 and the DNS
query logger (`python -m nsr_study.irr.dnslog`) on port 53 as UID 10002, writing
`/irr/proxy/proxy_record.jsonl` and `/irr/dns/dns_queries.jsonl`. How a run attaches it:
`src/nsr_study/runners/lifecycle.py` and `src/nsr_study/runners/docker.py`.

## Slice limitations

See the module docstring in `src/nsr_study/irr/proxy/app.py` and ROADMAP §3.
