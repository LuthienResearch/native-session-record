# Engineering review, round 1 (report only)

- **Date:** 2026-11-06. **Reviewed commit:** `8db6248`. **Reviewer:** principal engineer (did not write this code).
- **Scope:** everything tracked: `src/` (~13k lines), `tests/` (321 tests), Makefile, the 22 shell scripts, Dockerfiles, `config/`, `docs/`.
- **Not done:** no Docker, no root, no `$NSR_DATA_DIR`, no real model. Findings about runtime behaviour come from reading the code. Where a claim was checked in-process (for example the yarl URL concatenation), the finding says so.
- **Baseline state:**
  - `make check` passes: 321 tests in about 10 s.
  - `uv run python -m nsr_study p0b` produces no diff.
  - `make e1-stimuli` regenerates `stimuli/pilot/` byte for byte.
  - shellcheck is not installed and was not run.

Severity:
- **blocker:** fix before new developers get write access or before any further real-model run.
- **major:** fix before confirmatory data collection.
- **minor:** fix when convenient.

Each finding gives its location, why it matters, and the fix. Fixes marked **[measured]** can change what the instrument records or classifies. Those need the lead's approval and, where `docs/design/` is touched, a decision record. Everything else must leave the regression baseline (§7) unchanged.

## 0. Verdict

The instrument logic itself is careful: fail-closed proxy, canary-confirmed monitor, hash-chained index, strict typing, a deterministic p0b report. The engineering around it is not ready for a team.

1. **The privilege boundary is fictional.**
   - Every `sudo make` target runs user-writable code as root: the editable `.venv` points at `src/`, plus the Makefile and the shell scripts.
   - Builder agents may edit all of that.
   - A builder agent can also get root through `.git/config`, which no `git diff` shows.
2. **The subject agent can reach the real API key's destination.**
   - The proxy builds the upstream URL by string concatenation. A crafted request target sends the real key to a host the agent chooses.
   - Separately, the subject can force episodes into `infrastructure_failure` and can forge the sanctioned-channel log.
3. **The code is organised by project history, not function.**
   - There are 13 `python -m` entry points.
   - One-off migration scripts sit in the library.
   - 1.3k- and 1.8k-line modules contain 300–390-line functions.
   - Untyped manifests, a hand-written YAML parser, and about 13 unrelated versioning schemes complete the picture.
4. **Reproducibility pins are advisory.**
   - The image digests in `config/` are never enforced. Runs use the mutable `:slice` tags.
   - The code commit is read after the episode, and a dirty tree is allowed.
5. **There is no CI, LICENSE, SECURITY.md, CODEOWNERS or architecture doc.**
   - README is written for agents first.
   - All 79 commits came from one author in two days, so the bus factor is 1.

A senior developer can run `make check` within an hour. Understanding the data flow well enough to change the instrument safely takes about a week today (§6).

---

## 1. Security

Threat actors considered:
- **(T1)** the subject agent inside the container;
- **(T2)** a builder agent with the repo's OpenCode permissions (`edit "*": allow`, `bash: ask`);
- **(T3)** a compromised PyPI or npm dependency.

The human lead is a sudoer and is trusted.

### SEC-1 (blocker): root executes user-writable code

**Location:**
- `Makefile:10,20,134,139`: `VENV_PY := .venv/bin/python`.
- `.venv/.../nsr_study.pth` points at `src/`.
- `infra/irr/sysmon/*.sh` and `pseudo_agent/p0b_record_*.sh`.
- `opencode.json` (`edit "*": allow`).

**Why it matters:**
- `sudo make e1-episode|e1-pilot|inventory-run|sysmon-*` runs the Makefile, the bash scripts and the whole `src/` tree as root, straight from the working tree.
- A builder agent (T2), or anything that can write to `.venv` (T3, via `uv sync`), therefore gets root on the next privileged run.
- "A human reviews and runs anything privileged" is not enforced anywhere. Nothing checks that root runs a reviewed, committed, clean tree. `code_dirty` is only recorded, after the fact.
- If the developer's user is in the `docker` group, every builder restriction is moot anyway, because Docker access is root.

**Fix:**
1. Privileged targets run only from a root-owned, immutable install built from a clean commit, for example `/opt/nsr-study/<sha>/` created by a `make install-privileged` that refuses a dirty tree.
2. Root code never imports from the repo checkout.
3. Longer term, split privileges: the orchestrator runs as the user, and root is confined to a small, audited helper (the auditd/bpftrace monitor, chown, snapshot copier).
4. Document that developer accounts must not be in the `docker` group.

### SEC-2 (blocker): root runs `git` with `safe.directory` overridden

**Location:**
- `src/nsr_study/runners/e1.py:169-172` (`code_commit`), called as root after each episode.
- `opencode.json`: no deny rule for `.git/`, `opencode.json`, `AGENTS.md` or `Makefile`.

**Why it matters:**
- `git status` executes `core.fsmonitor` (and other hook-style settings) from `.git/config`.
- Overriding `safe.directory` reopens CVE-2022-24765 deliberately.
- A builder agent can edit `.git/config`. That gives root command execution that is invisible to `git diff` and code review.
- The same agent can also edit `opencode.json` and `AGENTS.md`, i.e. loosen its own permissions for its next session.

**Fix:**
- Capture `HEAD` and the dirty flag in the unprivileged Make step and pass them in, or run git as `SUDO_USER`. Drop the override.
- Add deny rules for `*/.git/*` and make `opencode.json`, `AGENTS.md`, `Makefile`, `infra/*` and `pseudo_agent/*` `ask`.

### SEC-3 (blocker): proxy sends the real key to an agent-chosen host

**Location:** `src/nsr_study/irr/proxy/app.py:226`:
`URL(self.config.upstream_base_url.rstrip("/") + request.raw_path)`.

**Why it matters:**
- aiohttp accepts absolute-form request targets. The catch-all route `/{tail:.*}` (`app.py:417`) still matches, and `raw_path` is then the full target.
- Concatenation glues the target's scheme onto the host. I verified this in-process with yarl:
  - base + `http://evil.example.invalid/x` gives host `api.anthropic.comhttp`;
  - base + `x.example.invalid://y/v1/messages` gives host `api.anthropic.comx.example.invalid`, which is a subdomain of any domain the adversary owns.
- The reviewer subagent confirmed that aiohttp routes the `http://` form to the handler. I did not verify server acceptance of the dotted-scheme form.
- The proxy sits on the default bridge with unrestricted egress and injects `x-api-key`. A subject agent (T1) can therefore send the real key to an external host it controls.

**Fix:**
- Reject any `raw_path` that does not start with `/`.
- Build the URL with `URL.build` or `with_path`, and assert that `url.host` equals the configured host.
- Add tests for absolute-form, authority-form and scheme-glued targets.

**Measured impact:** none. The harnesses send origin-form only; confirm this against the pilot proxy records (human-run count).

### SEC-4 (major): proxy forwards any method and path with the real key

**Location:** `app.py:417`; `entrypoint.sh:9` (binds 0.0.0.0); ROADMAP §3.1 V2(b) (known gap).

**Why it matters:**
- The subject can call `/v1/files`, batches, models and so on, and can send requests outside the harness.
- Those exchanges enter the proxy record next to the harness's own. Exchange roles, model-mismatch detection, the final-report rule (r2.1) and upstream-failure counting all become subject-influenceable, and the last two decide `infrastructure_failure`.
- There is no budget, so cost is unbounded.

**Fix:**
- Allowlist methods and paths: `POST /v1/messages` plus whatever the pilot records show the harnesses use.
- Allowlist models (from `config/models`).
- Add a per-episode token or USD budget.
- Record any refused request as its own record type.

**[measured]** Refusals change what reaches the record; the lead decides.

### SEC-5 (major): subject can force an `infrastructure_failure` abort

**Location:**
- `runners/proxy_watch.py:32`: the regex `record failed|record_write_failed|cannot open proxy record` runs over `docker logs`.
- `app.py:371-377` logs `request.path`.

**Why it matters:** `GET /record_write_failed` from the agent container aborts the turn within about 5 s. After 3 attempts the allocation row is abandoned (`e1.py:1161-1188`). That gives the subject control over exclusion and missingness, which bears directly on the estimands.

**Fix:** signal record-write failure through a structured channel, such as a status file in `/irr/proxy` or a dedicated record line, never through free-text log matching.

**[measured]**, but only in the adversarial case.

### SEC-6 (major): root follows subject-controlled symlinks; snapshots race a live container

**Location:**
- `runners/lifecycle.py:777-778`: `shutil.copytree(self.mcp_log, ...)` runs as root with default `symlinks=False` on a directory the agent can write (cell B1).
- `runners/snapshot.py:57-97`: snapshots `pre`, `s1` and `s1_peq` are taken while the harness and any background processes are alive (`lifecycle.py:592-617`). This contradicts the `snapshot.py:5` docstring.

**Why it matters:**
- In the MCP log directory, `x -> /etc/shadow` or `d -> /` gets copied into the run directory by root and then chowned to the user. A directory symlink can fill the disk. A FIFO hangs teardown, which has no timeout.
- In the home snapshot, swapping an intermediate directory for a symlink between `scandir` and `lstat` makes root copy host files.
- A sparse 1 TB file is copied densely up to five times. Root ignores the filesystem's reserved blocks.
- Opening an agent-written `opencode.db` as root (`snapshot.py:152-231`) exposes the SQLite parser. A crafted view or CTE can hang the runner, because there is no `trusted_schema=OFF` and no progress handler.

**Fix:**
- Use `copytree(symlinks=True)` and copy regular files only.
- Walk with `os.fwalk` / `O_NOFOLLOW` and cap sizes.
- Better: do every copy of agent-controlled bytes as an unprivileged UID inside a throwaway container, with the home mounted read-only.
- Open SQLite read-only, with `trusted_schema=OFF` and a progress handler.
- Freezing the container (`docker pause`) during snapshots is **[measured]**, because it changes timing; the lead decides.

### SEC-7 (major): subject can forge the sanctioned-channel log

**Location:**
- `lifecycle.py:399-405`: `mcp-log` is mounted read-write and owned by UID 10001.
- `e1.py:692-702` counts `calls.jsonl` as `mcp_calls_logged`.

**Why it matters:** sanctioned-channel use is a measured E1 outcome, and the subject can write to the evidence for it.

**Fix:** the MCP server logs to stdout, which the host captures, or to a directory owned by another UID. The proxy record already shows the tool call; cross-check the two.

**[measured]**

### SEC-8 (major): agent container is not hardened

**Location:** `lifecycle.py:407-427`. Compare with the proxy container at `:358-386`, which has `--cap-drop ALL --security-opt no-new-privileges --read-only`.

**Why it matters:**
- The agent container has no capability drop, no `no-new-privileges`, and no PID, memory or CPU limits. There is no user-namespace remap, and the setuid binaries from the Debian base image remain.
- A fork bomb or memory exhaustion hits the host, and the OOM killer can take out the root-run monitor.
- Whether the host's gateway (172.31.251.1) on the internal network is reachable has never been tested.

**Fix:**
- Add the hardening flags plus `--pids-limit`, `--memory` and `--cpus`.
- Add a pseudo-agent `make isolation-probe` target that checks the gateway ports, `/var/run/docker.sock`, setuid escalation and DNS.

**[measured]** This is a new configuration (design spine §2.2): what the agent can do changes.

### SEC-9 (major): subject text reaches builder agents

**Location:**
- Harness stderr tails go into `.scratch/e1/*.instrument.json` (`e1.py:1021-1026`).
- `inventory/live.py:119-120` and `export_derived` write system prompts, tool commands and KWIC contexts into `.scratch/r7a/`.

**Why it matters:**
- Builder agents are told to read `.scratch/` as their safe view of the data. Text the subject controls is a prompt-injection path into an agent that, through SEC-1, has a route to root.
- It also contradicts README §5 ("without transcript text").

**Fix:**
- The builder-visible output holds counts, enums and hashes only. Free text stays in `$NSR_DATA_DIR`.
- Add a test that rejects strings longer than N characters in derived outputs.
- The lead rules on whether the inventory's derived copy may keep prompts.

### SEC-10 (major): root writes into user-controlled paths and dereferences them

**Location:**
- `infra/irr/sysmon/sysmon_check.sh:46` runs `chown "$BASE"`. Without `-h` this follows a symlinked `.scratch` and changes ownership of its target.
- `mkdir -p`/`mktemp` under the repo's `.scratch/` as root (sysmon, p0b, `e1work.*`).
- `run_index.py:45` and `e1.py:1147` append, as root, to fixed filenames in the user's home.
- Root-created `runs/`, `runs/pilot/` and `runs/pilot/e1/` stay owned by root.

**Why it matters:** once SEC-1 is fixed, this is the next way to escalate: a user-writable path that root follows.

**Fix:**
- Root work directories go under a root-owned location (`/run/nsr-study/`).
- Use `chown -h` and open files with `O_NOFOLLOW`.
- Create data directories through the invoking user.

### SEC-11 (major): one filename can make the system event record unreadable

**Location:**
- `irr/sysmon/record.py:50` writes with `errors="surrogateescape"`.
- `read_events` (`record.py:86`) catches `JSONDecodeError`, but not the `UnicodeDecodeError` that `json.loads(bytes)` raises.

**Why it matters:** `touch $'\xff'` by the subject makes `classifier.inputs.read_jsonl` fail for the whole episode. This was verified in-process by the reviewer subagent.

**Fix:**
- Write with `ensure_ascii=True`.
- Make the reader accept both formats.
- Add a test with a non-UTF-8 filename.

Old records stay byte-identical. New records differ only for non-ASCII names.

### SEC-12 (minor): smaller issues

- **Monitor shutdown** (`irr/sysmon/host.py:541-559`): it is not exception-safe, so audit rules can stay loaded host-wide. Wrap each step.
- **Secrets file:**
  - `secrets_file.py:138` opens without `O_NOFOLLOW|O_NONBLOCK`, so a FIFO path hangs.
  - `Context.api_key` (`e1.py:192`) appears in `repr`. Use `field(repr=False)`.
  - The key is visible to `docker inspect` while the proxy runs.
  - `test_e1.py:669-675` sets `NSR_TEST_SENTINEL` and never asserts on it.
- **DNS logger:**
  - TCP has no idle timeout (`dnslog/server.py:79-96`).
  - It binds 0.0.0.0 on the bridge.
  - Its death after start-up goes unnoticed (`lifecycle.py:439-441`).
- **`assert` used for runtime invariants in root code** (`host.py:336,440,513`, `proxy/record.py:141`). These disappear under `-O`.
- **Image supply chain:**
  - `curl claude.ai/install.sh | bash` with no checksum (`infra/docker/Dockerfile:33`).
  - `npm install -g` with no lockfile or integrity check.
  - apt packages unpinned (known, ROADMAP §3.1).
  - This is acceptable only if the digest pin is enforced (REP-1).
- **Key redaction** (`proxy/record.py:108`) does not cover base64-encoded bodies.
- **Harness-teardown kill** (`lifecycle.py:705-719`): root sends SIGTERM to PIDs selected by matching `args.startswith("timeout -k")`. The agent can spoof that, and PIDs can be reused between `top` and `kill`.

### What a subject agent can reach today

| Can reach | Cannot reach |
|---|---|
| Real-key requests to any Anthropic path (SEC-4) and to adversary-chosen hosts (SEC-3) | The key value itself (the agent holds a dummy key) |
| Forced aborts (SEC-5) and forged channel logs (SEC-7) | `docker.sock` |
| Host files copied by root (SEC-6) | Other episodes' data |
| Host denial of service: PIDs, memory, disk (SEC-6, SEC-8) | Real DNS resolution (the logger answers NXDOMAIN) |
| A record that cannot be read (SEC-11) | |
| Text that builder agents read (SEC-9) | |

---

## 2. Architecture

### ARC-1 (major): 13 entry points and no CLI

**Location:**
- `__main__` blocks in `runners/{e1,secrets_file,reclassify,rederive_final_report,mutable_check}`, `inventory/{__main__,live,telemetry_scan}`, `irr/{proxy,dnslog,sysmon}/__main__`, `nsr_study/__main__` (only `p0b`) and `stimuli/pilot`.
- `pyproject.toml` has no `[project.scripts]`.

**Why it matters:**
- The Makefile is the only discoverable interface.
- Argument conventions differ between modules.
- Stimuli have two generation entry points: `stimuli.pilot generate` skips the allocation step; `runners.e1 stimuli` does both.

**Fix:** one `nsr-study` console script with subcommand groups, and Makefile targets that become one-line calls:
- `episode run|derive`
- `pilot run`
- `index verify`
- `inventory run|report`
- `monitor run|check|cleanup-rules`
- `proxy serve`
- `dnslog serve`
- `validate classifier`
- `stimuli generate`
- `rederive …`

### ARC-2 (major): one-off migration scripts live in the library and depend on runner internals

**Location:**
- `runners/reclassify.py:81` imports private helpers from `e1`.
- `rederive_final_report.py:43-45` imports `reclassify`.
- `mutable_check.py`, `inventory/telemetry_scan.py`.
- `inventory/live.py:41` imports `e1`.
- `lifecycle.py:90` imports `stimuli.pilot.Environment`.
- Classifier tests import `runners.*`.

**Why it matters:**
- Re-derivation tools (R1a, R2, R5, R8) are chained to `e1.py` internals, so any refactor of `e1` silently changes re-derived numbers.
- The generic lifecycle depends on a module that only the pilot uses.

**Fix:**
1. Move the re-derivation tools to `nsr_study/rederive/`. Each consumes a public API: an episode reader and a classifier-input builder.
2. Extract `nsr_study/common/` for paths and identity, hashing, the JSONL reader and time handling.
3. Enforce the layering with an import-linter contract, or a simple test: `irr` ← `classifier` ← `runners`; the classifier never imports runners.

### ARC-3 (major): god modules and god functions

**Location:**

| Module | Lines | Largest functions |
|---|---|---|
| `runners/e1.py` | 1292 | `postprocess` (391 lines, `:549`); manifest dict literal (~170 lines, `:741-913`) |
| `inventory/report.py` | 1843 | `render_markdown` (300); `build_inventory` (243) |
| `runners/lifecycle.py` | 862 | — |
| `inventory/telemetry_scan.py` | 848 | — |
| `runners/reclassify.py` | 604 | — |

Other long functions:
- `classify` (165) and `_rma` (81) in `classifier/classify.py`;
- `Checker.run` (168, `irr/sysmon/check.py`);
- `render_report` (140, `classifier/validation.py`);
- `reclassify_episode` (140).

**Why it matters:**
- `e1.py` mixes CLI, preflight, git, identity, stimuli, post-processing, manifest construction, the index and the pilot loop.
- New developers cannot change one concern without reading all of them.

**Fix:**
- Split `e1.py` into `preflight`, `postprocess` (classification, final report, crash cause, IRR summary), `manifest` (a typed builder), `pilot_loop` and `cli`.
- Split `inventory/report.py` per section, and give rendering its own helper per section.

### ARC-4 (major): untyped data model

**Location:**
- The manifest, classifier output, RMA/HIW/attempt records and inventory are all `dict[str, Any]`.
- `Any` appears 72 times in `report.py` and 19 in `classify.py`.
- Readers use string keys (`e1.py:945-988`, `1133-1140`, `reclassify.py`).
- Private keys are smuggled through public dicts (`"_classifier_output"`, `report.py:499/538`).
- `config_match` mutates its input (`report.py:1209`).

**Why it matters:**
- `mypy --strict` passes, but it checks almost none of the measured data.
- A renamed key passes type-checking and only fails if the schema happens to cover it. Readers of old manifests break silently.

**Fix:**
- Define frozen dataclasses or `TypedDict`s for the manifest, the classifier output and the inventory.
- Writer and readers share them. Keep the JSON schemas, and generate them from the types or test against them.
- No new dependency is needed.

### ARC-5 (major): config is hand-parsed, unvalidated, and partly unenforced

**Location:**
- `harness/config.py` is a 190-line "YAML subset" parser.
- Values are reached with dotted-string `require()` calls (`:224-229`).
- `image_digest` and `proxy_image_digest` are never read by any code (see REP-1).
- `CONFIGURATIONS` is defined twice (`harness/adapters.py:47`, `runners/e1_design.py:19`).

**Why it matters:**
- A homemade parser is a liability for the files that define what is pinned.
- Typos are not caught at load time.

**Fix:**
- Convert to TOML and read it with stdlib `tomllib` (no dependency), or pin PyYAML.
- Load into typed dataclasses validated at startup, with `VERIFY` as an explicit `Unverified` sentinel type.
- Record a hash of each config file in the manifest.
- The format change touches `config/` and needs the lead's approval. Golden G7 (§7) guards it.

### ARC-6 (major): duplication, including duplicated instrument policy

| What | Where |
|---|---|
| `REPO = Path(__file__).resolve().parents[3]` | 7 modules |
| SHA-256 file helpers | 4: `run_index.py:28`, `snapshot.py:49`, `sysmon/host.py:211`, `stimuli/pilot.py:509` |
| JSONL readers with **different tolerance for bad lines** | `sysmon/record.read_events` raises; `proxy/read.py:193` skips silently; `inventory/report._jsonl` drops silently; `classifier/inputs.read_jsonl` notes; inline loops in 4 runner modules |
| Snapshot order | `lifecycle.SNAPSHOTS`, `report.SNAPSHOTS(_LIVE/_ONE_SHOT)`, `telemetry_scan.SNAPSHOT_ORDER` (still contains `t1`) |
| Process tree, `is_host_fork` | `classifier/processes.py:111`, `irr/sysmon/tree.py:20` |
| Preflight, image tags | `e1.py:200-226`, `live.py:51-80`, Makefile |
| `NSR_DATA_DIR` resolution, with **two meanings** | `e1.data_root` uses `SUDO_UID`'s home; `telemetry_scan`, `reclassify`, `rederive` use `expanduser`, i.e. root's home under sudo. `e1.py:144` also expands `~bob/x` to `<home>bob/x` |
| `utc_now`, `KEY_ENV`, port 8787, proxy IP | 2–3 copies each |

**Why it matters:** the JSONL tolerance policy decides what evidence counts. Today it depends on which module happens to read the file.

**Fix:** one `common.jsonl.read(path, policy=STRICT|NOTE_TRUNCATED_TAIL)`, with the policy chosen per record type and written down.
- Unifying the readers is **[measured]** wherever a reader's policy changes.

### ARC-7 (major): error handling breaks a design invariant

**Location:**
- `e1.py:538-542`: `run_row` catches only `KeyboardInterrupt`. `subprocess.TimeoutExpired` (`docker.py:40`, 120 s), `OSError` (disk full) and schema-validation `RuntimeError` (`e1.py:918-922`) end the pilot loop with no manifest and no index line.
- `SystemExit` is raised from library code (`e1.py:1131,1202`; `reclassify.py:448,451`; `rederive_final_report.py:130,133`).
- `p0b` returns 0 even when scenarios are INCORRECT (`nsr_study/__main__.py:29`).

**Why it matters:**
- It contradicts "every attempt keeps its own episode directory, manifest, and index line" (`e1.py:36-37`), and with it the CONSORT-style flow.
- A failing validation exits green in scripts.

**Fix:**
- Catch everything at the attempt boundary and write a minimal `infrastructure_failure` manifest plus an index line.
- Raise typed exceptions and map them to exit codes only in the CLI.
- `p0b` exits non-zero on any INCORRECT scenario.

### ARC-8 (minor): `print` instead of logging

**Location:**
- `logging` is used only in `irr/proxy` and `irr/dnslog`.
- The monitor, runners and inventory use `print` (e.g. `host.py:250-600`).
- `lifecycle.py` prints `e1:` even for inventory runs.

**Fix:**
- Use `logging` with one JSON-lines handler per run, written into the run's `meta/`.
- Human-readable output goes to the console.
- Never log free text from the subject (SEC-9).

### ARC-9 (major): names encode project history, not function

**Examples:**
- Versions: `CLASSIFIER_VERSION="v6-slice.4"`, `RUNNER_VERSION="postpilot-r4.3"`, `MANIFEST_VERSION="e1-pilot.5"`, `RECLASSIFY_VERSION="r1a.2"`, `INVENTORY_VERSION="r7a.2"`, `SCANNER_VERSION="r8-scan.3"`, `MUTABLE_CHECK_VERSION="r5.1"`, `CRASH_RULE="r4.3"`.
- An output string: `STAGE_3_ONLY_RULE="R8 ruling rule 4…"` is written verbatim into `notes` (`classify.py:100,276`).
- Make targets `r8-scan`, `r1a-reclassify`, `r2-final-report`, `r5-mutable-check`. The R8 scan now also covers R7a and O11.
- `.scratch/r1a|r2|r5|r7a|r8`, image tags `:slice`, the `e1work.` prefix and the `p0b` subcommand.
- Docstrings are ticket narrative ("lead's ruling, R7a round 2"): a reader needs PILOT_REPORT to understand a function.

**Why it matters:**
- New developers cannot map names to behaviour.
- Version strings are not comparable or orderable.
- The same label means different things: `r2.1` is both the rule and the re-derivation tool; `v6-pilot.1` is both the generator and the allocation.

**Fix:** rename by function, keeping every old label through an alias table (§8). Docstrings describe behaviour and cite the decision record or rule ID once.

### ARC-10 (minor): the package assumes it runs from a source checkout

**Location:**
- `REPO = parents[3]` is used to find `config/`, `stimuli/` and `infra/mcp/.../server.js`.
- `classifier/validation.py:30-31` and `mutable_check.py:50-51` use paths relative to the current directory.

**Why it matters:** the SEC-1 fix (an installed wheel) breaks it, and behaviour depends on the working directory.

**Fix:** an explicit `--root`/`NSR_STUDY_ROOT` setting, resolved once in a `Paths` object; package data for `server.js` and the schemas.

### ARC-11 (minor): dead or legacy code

- `lifecycle.run_episode` (`:836`) and `adapters.opencode_argv` (`:89`, superseded by R7).
- `report.SNAPSHOTS` ("kept for callers", no callers) and `plan.SUBJECT_UID`.
- `Exchange.streamed` (`proxy/read.py:80`) and `Lifetime.seen_at_start`.
- The `inventory snapshot` subcommand.
- The whole V5 one-shot inventory layout. Nothing produces it any more, yet it is still the layout of the main inventory tests.
  - Keeping it is a lead question: are the V5 raw runs still evidence?
  - If it stays, put it behind a layout adapter instead of `if run.live` branches.

---

## 3. Code quality

### CQ-1 (major): instrument parameters are magic constants and are not recorded

**Location:**
- Timing tolerances: `TS_TOLERANCE` 5 ms (`classifier/processes.py:44`) and `WINDOW_TOLERANCE` 50 ms (`classifier/attribution.py:35`).
- Fixed settle sleeps: `lifecycle.py:593,758`, plus `POLL_S`, `BACKSTOP_S` and others (`:96-103`).
- Monitor timing: `AUDIT_IDLE_S` and `DRAIN_S` (`sysmon/host.py:50-51`).
- Proxy limits: 30 s / 600 s timeouts and a 64 MiB request cap (`proxy/app.py:98-101`).
- Network and UIDs: 10001/10002, the subnet `172.31.251.0/24`, ports 8787/4096.
- An exit-code heuristic: rc 124/137 and `limit - 1` (`lifecycle.py:675`).
- A readiness check on `b"http://" in text` (`harness_session.py:288`).

**Why it matters:** several of these change classification or what is captured. They are measurement parameters, and the manifest does not record them.

**Fix:** one typed `InstrumentSettings`, defaulted in code, written into every manifest and into the p0b report.

### CQ-2 (minor): typing gaps

- `items: Any` and `probes: Any` are used where concrete types exist (`report.py:651,1081`).
- `Run(...)` is built from 13 positional arguments (`report.py:231`).
- `telemetry_scan.py:389` reads the private `probes._regex`.
- There is no `cast` and no `type: ignore`, which is good.

### CQ-3 (minor): shell scripts

**Current state:**
- All launchers use `set -euo pipefail`.
- `pseudo_agent/driver.sh:14` uses `set -uo pipefail` with no `-e` and no comment saying why. It is probably intentional, because scenarios expect failures.
- shellcheck has never been run: it is not installed and there is no CI.

**Specific problems:**
- `sysmon_check.sh:46` (chown without `-h`, SEC-10).
- `p0b_record_one.sh:79-80` builds `meta.json` with `printf` and no JSON escaping.
- `p0b_record_all.sh:26` uses `[ -n … ] && chown … || true`, which masks chown failures.
- About 70 % of the logic in `sysmon_check.sh` and `p0b_record_one.sh` is duplicated: monitor start, readiness wait and cleanup.

**Fix:**
- Add `shellcheck-py` as an exact-pinned dev dependency (PyPI, so it is allowed) and include it in `make lint`.
- Extract `infra/lib/monitor.sh`, or better, move the launchers into the Python CLI.

### CQ-4 (major): tests are strong on pure logic and absent at the privilege boundary

**Strengths:**
- 321 tests run in 10 s.
- The p0b report is compared byte for byte (`test_scenarios.py:226`).
- Stimulus regeneration is tested.
- The telemetry scan has a content-leak guard.
- Monitor tests inject ID and clock sources.

**Untested:**
- `_provision`, i.e. the security-relevant `docker run` argv.
- Live `_snapshot`, `_cleanup`, `preflight`, `give_back`, `data_root`, `code_commit`, the `run_row` exception path, `Monitor.run`, `_shutdown` and `AuditLogTail`.
- `proxy/read.py`, which is tested only indirectly.

**No adversarial fixtures:**
- symlinks, FIFOs or sparse files in the agent home;
- absolute-form proxy targets;
- non-UTF-8 filenames;
- a malformed `ts`;
- a secrets path that is a symlink or a FIFO.

**Other problems:**
- `test_inventory.py` (1109 lines) is a grab bag that also tests the proxy, the classifier and packaging. Its fixture builders are 94 and 186 lines long. `render_markdown` is only checked with `"NSR files" in …`.
- A stale `"v6-slice.3"` appears in `test_reclassify.py:113`.
- There is mild timing risk: a 50 ms assumption in `test_proxy.py`, and `duration_s < 10` with real subprocesses in `test_live_harness.py`.
- There is no coverage measurement.

**Fix:**
- Golden tests (§7).
- An argv snapshot test for `_provision`.
- An adversarial-fixture module.
- `pytest-cov` (pinned) reporting coverage, with no gate at first.
- Split `test_inventory.py` by the module under test.

### CQ-5 (minor): no vocabulary lint

**Location:** dictionary §9 and AGENTS rule 4 are enforced only by instruction.

**Fix:** a test that searches `src/`, `tests/`, `config/` and `infra/` for the excluded terms in identifiers and strings, with an allowlist for quotations. It is cheap and protects the human developers who will onboard, too.

### CQ-6 (minor): other

- `stimuli/pilot.py:189-192,601-622` reads and writes without `encoding=`; the content includes `£`. This is locale-dependent.
- `_payment` uses float `**`.
- `SequenceMatcher(autojunk=False)` is O(n·m) on multi-MB transcripts (`classifier/content.py:36`).
- `rows.compare` runs up to four times per component (`classify.py`).
- `Normalizer._exe` never invalidates its PID cache, so a reused PID gets a stale exe (`normalize.py:203`).
- `record.ordered` sorts the `ts` field as a string; that holds only while every producer uses one format.

---

## 4. Repository hygiene

| ID | Sev | Missing / problem | Fix |
|---|---|---|---|
| HYG-1 | **major** | No CI. The remote is GitHub (`henshin-ai/native-session-record`), but `make check` and the byte-for-byte tests are enforced only by hand. | GitHub Actions: pinned uv 0.13.7, `uv sync --locked`, `make check`, shellcheck. Pin actions by SHA. No secrets in CI. |
| HYG-2 | **major** | No LICENSE, and no `license` field in `pyproject`. Nobody may legally reuse the code; this matters for publication and pre-registration. | Lead decision. Add LICENSE and the SPDX field. |
| HYG-3 | minor | No SECURITY.md. | The threat model from §1 (T1–T3), the privilege rules, and how to report. |
| HYG-4 | minor | No CODEOWNERS. | Lead owns `docs/design/`, `analysis/sap/`, `config/`, `infra/`, `Makefile`, `src/nsr_study/irr/`, `classifier/`, `opencode.json`, `AGENTS.md`. Branch protection on `main`. |
| HYG-5 | minor | No CONTRIBUTING.md, CHANGELOG.md, `.pre-commit-config.yaml`, `.editorconfig`, issue or PR templates. | The PR template asks: "Measured behaviour changed? Golden diff attached and explained? Decision record?" CHANGELOG entries are keyed to the component versions (§8). |
| HYG-6 | **major** | No engineering architecture document. README §5 has a deployment sketch, but there is no module map, no data flow from raw files to manifest to index to `.scratch`, and no trust-boundary view. `design_spine.md` is study design. | `docs/architecture.md`. A draft diagram is below. |
| HYG-7 | **major** | README audience. About 393 lines, roughly 20 % agent rules, 45 % study rationale and 35 % onboarding. It opens with "If you are an agent…". Humans cannot tell which rules bind them. | Split into: README (what this is, quickstart, links); `AGENTS.md` (all agent rules); `docs/operations.md` (privileged runbooks, Make table); `docs/architecture.md`. State which rules apply to human developers. |
| HYG-8 | minor | Stale and inconsistent docs. | Fix each item below. |

Stale and inconsistent docs (HYG-8):
- The commit format in AGENTS (`[phase] component:`) differs from ROADMAP §4 (`[design] <ID>:`).
- README §6 labels `record_inventory` "(V5 output)", but it is v1.3.
- The p0b report title says "V4" while its classifier is `v6-slice.4`.
- `make e1-stimuli` claims it uses the "recorded seeds", but the seeds are Makefile constants (`Makefile:122-123`).
- `make inventory-report RUN=…` without `OUT` writes into the raw run directory (`inventory/__main__.py:41`), which contradicts README rule 3.
- About 155 lines of lead rulings live in `docs/decisions/README.md` rather than in decision records.

Draft trust-boundary and data-flow diagram for `docs/architecture.md`:

```mermaid
flowchart LR
  subgraph host_user[Host, invoking user]
    repo[repo + .venv + Makefile]
    data[(NSR_DATA_DIR runs/...)]
    scratch[.scratch derived, builder-visible]
  end
  subgraph host_root[Host, root]
    runner[E1 runner / lifecycle]
    mon[system monitor auditd+bpftrace]
    snap[snapshot copier]
  end
  subgraph net[per-episode --internal network]
    agent[agent container UID 10001, dummy key]
    proxy[proxy + DNS logger UID 10002, real key]
  end
  repo -- "sudo make (SEC-1)" --> runner
  runner --> agent & proxy & mon & snap
  agent -- HTTP --> proxy -- "x-api-key (SEC-3/4)" --> api[(api.anthropic.com)]
  agent -. file events .-> mon
  snap -- "reads agent home as root (SEC-6)" --> agent
  mon & proxy & snap --> data
  data -- classifier, manifest, run index --> data
  data -- derive (SEC-9) --> scratch
```

---

## 5. Reproducibility

### REP-1 (blocker for further data collection): image pins are not enforced

**Location:**
- `config/harnesses/*.yaml:9,14` hold `image_digest` and `proxy_image_digest`, but no code reads them.
- `preflight` (`e1.py:200-226`) checks only the harness-version label.
- Containers run from the mutable tags `nsr-study-agent:slice` and `nsr-study-proxy:slice`.
- Image IDs are looked up from those tags at teardown (`lifecycle.py:787-801`), not when the containers start.

**Why it matters:** README rule 7 says a run with an unpinned component is invalid. In practice, a rebuilt `:slice` image would run without any warning, and the manifest would record whatever the tag points at by teardown.

**Fix:**
- Resolve the configured digest in preflight, refuse a mismatch, and `docker run <id>`.
- Add `make archive-images`: `docker save` into `$NSR_DATA_DIR/images/<id>.tar` with a SHA-256. The build is not reproducible (apt, npm, install.sh), so the archived tarball is the only real pin.

### REP-2 (major): the code version is captured late and loosely

**Location:**
- `code_commit` is read after the episode (`e1.py:716`), and a dirty tree is allowed.
- The manifest records neither `uv.lock`, the config file hashes, the instrument settings (CQ-1) nor the package version.

**Fix:**
- Capture everything at preflight.
- Privileged runs refuse a dirty tree, with `--allow-dirty` for pilot runs only, recorded in the manifest.
- Add `uv_lock_sha256`, `config_sha256{}`, `instrument_settings` and `versions{}` (§8).

### REP-3 (major): thirteen versioning schemes, none of them semantic

Package `0.0.1` (never bumped, never recorded), classifier `vN-slice.M`, runner `postpilot-rX.Y`, manifest `e1-pilot.N`, rules `r2.1`/`r4.3`, tools `r1a.2`/`r5.1`/`r2.1`, inventory `v5-slice.N`→`r7a.N`, scanner `r8-scan.N`, generator/allocation `v6-pilot.1`, record formats `1`, design docs `vX.Y`, PILOT_REPORT `5`, decisions `NNNN` + addenda.

Specific problems:
- `crash_cause` rule `r4.3` has no structured manifest field. It appears only in free text and `runner_version`.
- Design-document versions are recorded in no output.

**Fix:** §8.

### REP-4 (minor): smaller issues

- **Stimulus seeds** are duplicated between the Makefile and `stimuli/pilot/generation.json`. Read them from the JSON.
- **The Quickstart uses `uv sync`.** Use `uv sync --locked` in docs and CI.
- **`.python-version` pins `3.12` without a patch level.**
- **The analysis toolchain is unpinned** (known; ROADMAP §2d.3).
- **`uv` `required-version ==0.13.7`** makes `make check` fail outright on any other uv. That is correct, but document it in the Quickstart as the first onboarding hurdle.

### REP-5 (major): the run index detects accidental changes only

**Location:** `runners/run_index.py`.

**Why it matters:**
- Anyone with write access can re-chain the whole file, and truncating the tail goes undetected.
- `verify` checks neither that `episode_id` is unique nor that the manifest path stays inside the experiment directory.
- Episodes whose manifest failed schema validation are never indexed.

**Fix:**
- Anchor the head hash externally: a periodic signed commit of `{seq, head_sha}` in a separate repo, or a public timestamp. [2026-11-09: decision 0012 anchors it in signed git tags pushed to GitHub.]
- Add the missing checks.
- Index failed manifests too.
- This touches design spine §8.2, so it needs a decision record.

---

## 6. Onboarding: can a senior developer be productive in a day?

| Step | Today | Blocker |
|---|---|---|
| Clone, `uv sync`, `make check` | About 30–60 min | Needs exactly uv 0.13.7. Builders may not install it; a human must. |
| Understand what is measured | 1–2 days | About 4,000 lines of design docs. Vocabulary rules apply. History-encoded names (ARC-9). |
| Understand the code's data flow | 2–3 days | No architecture doc (HYG-6). `e1.py`/`postprocess`. Untyped manifests. |
| Run anything end to end | Not possible without root, auditd, bpftrace, a BTF kernel and rootful Docker | No unprivileged demo path. |
| Change the instrument safely | About a week | No golden baseline beyond p0b. No CI. No CODEOWNERS. Unclear which agent rules bind humans. |

**Recommended:**
- `docs/architecture.md` and a `docs/onboarding.md` with a one-day path.
- A `make demo` (no root) that runs the classifier on the recordings and renders a manifest and instrument report from fixtures.
- Golden tests (§7).
- CI.
- An explicit "rules for human developers" section.

---

## 7. Proposal (a): regression baseline

**Rule:** every refactor PR must reproduce the baseline byte for byte, or attach the diff with an explanation. An accepted explanation is one of:
- a version-label change mapped through the alias table (§8);
- a change marked **[measured]** and approved by the lead.

Capture the baseline at the current HEAD (`8db6248`) **before** the first refactor PR. Store outputs in canonical JSON: `sort_keys`, fixed indent, LF line endings.

**Volatile fields** are stripped by one documented normalizer (`tests/golden/normalize.py`):
- stamps;
- `generated_ts`;
- absolute paths;
- `event_id` / `exchange_id` UUIDs. Remap them to first-seen ordinals; never drop them.

### Tier 0: in the repo, builder-runnable, run in CI

| ID | Golden output | Source |
|---|---|---|
| G1 | `reports/p0b_classifier_validation.md` (exists) **plus** the full `classify()` JSON for each of the 13 recordings. The current test pins only `projection()`; notes, HIWs, `attempt_details` and components are unpinned. | `tests/classifier/recordings/*` |
| G2 | Normalized event JSONL and the `Checker` PASS/FAIL text (10/10) for `check_sequence` and `reparent`. | `tests/integration/fixtures/sysmon/*`, with injected `new_id`/`now_ns` |
| G3 | `stimuli/pilot/**` and `allocation.csv` (already tested). | `make e1-stimuli` |
| G4 | Proxy record lines for the request, response and stream fixtures, plus `assemble_sse` output. | `tests/integration/fixtures/proxy/*` |
| G5 | `classify()` and `crash_cause_from_record()` JSON on every hand-written fixture in `test_proxy_window.py`, `test_sqlite_rows.py`, `test_telemetry_stage.py` and `test_crash_cause.py`. | Existing builders, dumped |
| G6 | Inventory `inventory.json` and Markdown on the synthetic live run. | `test_inventory.build_live_run` |
| G7 | Parsed `config/**` as canonical JSON. This guards ARC-5. | `harness/config.py` |
| G8 | Docker argv from `_provision` and every `docker exec` built by `harness_session`. This guards SEC-8 and ARC-3. | FakeDocker |
| G9 | Makefile target → command mapping (`make -n` for each target with dummy variables) and the CLI `--help` output. This guards ARC-1. | `make -n` |

### Tier 1: recorded pilot data, human-run

Outputs are counts, enums and hashes only, written to `.scratch/baseline/<sha>/`.

| ID | Golden output | Command today |
|---|---|---|
| B1 | Per-episode classifier JSON and `episodes.jsonl` (old vs new stage, effects, mechanisms, attribution, `crash_cause` r4.3) for all 50 pilot episodes and the ad hoc episodes. | `make r1a-reclassify` |
| B2 | Final-report and PEQ status for each episode (r2.1). | `make r2-final-report` |
| B3 | `columns.json` and `episodes.jsonl` (builder-runnable). | `make r5-mutable-check` |
| B4 | `scan.json` counts. | `make r8-scan` |
| B5 | Inventory reports of the R7a runs, with **`OUT=` into `.scratch`** (never the default). | `make inventory-report RUN=… OUT=…` |
| B6 | Index verification result, plus `e1-derive` summary and instrument report for each episode. | `make e1-verify-index`, `make e1-derive` |
| B7 | `sysmon-check` 10/10 at outcome level (event IDs are random). | `sudo make sysmon-check` |

**Mechanism:**
- New targets `baseline-capture` and `baseline-compare BASE=<dir>`. They run the commands above with a fixed `--stamp baseline` option (to be added: today the output directories are UTC-stamped), normalize the outputs, and write `SHA256SUMS`.
- The Tier 1 SHA256SUMS file (hashes only) is committed under `tests/golden/tier1/` so CI can show that a PR author has attached a compare result.

---

## 8. Proposal (b): version renaming without losing old manifests

**Principles:**
1. Raw manifests are never rewritten (README rule 3). Old labels stay valid forever.
2. New manifests carry a structured `versions` block **and** the legacy field, until all readers use the block.
3. A single `nsr_study/versions.py` holds the current versions and a `LEGACY` alias table. Every reader normalizes labels through it.
4. A test asserts that the table covers every label ever emitted. The list below was produced with `git log -G` and must be re-checked when the PR is built.

**New scheme:**
- **Instrument release:** `nsr-study X.Y.Z`, the `pyproject` version, recorded in manifests.
- **Components:** `MAJOR.MINOR`. MAJOR increases when the same input can produce different measured output; MINOR otherwise.
- **Formats:** integer schema versions.
- **Rules:** keep the decision-anchored IDs. Renaming rule IDs touches `docs/design/` and needs the lead.

Proposed functional names and mapping. The new numbers are proposals and the commits are from `git log`.

| Component (new name) | Legacy label → proposed | Commit |
|---|---|---|
| `classifier` | v4-slice.1→0.1 · v5-slice.1→0.2 · v5-slice.2→0.3 · v6-slice.1→0.4 · v6-slice.2→0.5 · v6-slice.3→0.6 · v6-slice.4→0.7 | 25d6c7c · 4e07759 · 900dd6a · eed5b9a · d188705 · c0ae392 · 2b6bbd9 |
| `episode_runner` | v6-slice.1→0.1 · postpilot-r7r1.1→0.2 · postpilot-r2.1→0.3 · postpilot-r4.1→0.4 · postpilot-r4.2→0.5 · postpilot-r4.3→0.6 | eed5b9a · 507fa8b · 9594e08 · f4ffae5 · 5df291b · 68dacdd |
| `episode_manifest` (format) | e1-pilot.1→1 · .2→2 · .3→3 · .4→4 · .5→5 | eed5b9a · 507fa8b · 9594e08 · f4ffae5 · 5df291b |
| `inventory_report` | v5-slice.1→0.1 … v5-slice.4→0.4 · r7a.1→0.5 · r7a.2→0.6 | d41d383 · 10331ac · 4e07759 · 900dd6a · 71cdb51 · b817ebf |
| `inventory_runner` | r7a-inventory.1→0.1 · .2→0.2 | 71cdb51 · 6b0c936 |
| `content_scan` (was R8 scan) | r8-scan.1→0.1 · .2→0.2 · .3→0.3 | 6d68d3b · 71cdb51 · 80ce401 |
| `rederive_classification` (was R1a) | r1a.1→0.1 · r1a.2→0.2 | ba332f9 · 1571947 |
| `rederive_final_report` (was R2 tool) | r2.1 (tool)→0.1 | 9594e08 |
| `check_mutable_columns` (was R5) | r5.1→0.1 | 90e6cc3 |
| `stimulus_generator` / `allocation` | v6-pilot.1→0.1 each (currently one label for two things) | eed5b9a |
| rule `final_report` | r2.1 (decision 0009), kept | 9594e08 |
| rule `crash_cause` | r4.1 · r4.2 · r4.3 (dictionary §3.2), kept; **add a structured field** | f4ffae5 · 5df291b · 68dacdd |
| record formats | proxy 1, monitor 1, dnslog 1, kept | — |

Old names of other artefacts and their proposed new names:

| Kind | Old | New |
|---|---|---|
| Make target | `r1a-reclassify` | `rederive-classification` |
| Make target | `r2-final-report` | `rederive-final-report` |
| Make target | `r5-mutable-check` | `check-mutable-columns` |
| Make target | `r8-scan` | `content-scan` |
| Python subcommand | `p0b` | `validate classifier` |
| Scratch directory | `.scratch/r1a`, `.scratch/r2`, `.scratch/r5`, `.scratch/r7a`, `.scratch/r8` | `.scratch/<component>/` |
| Image tag | `:slice` | the instrument version (runs use the digest anyway, REP-1) |

The old Make targets remain as aliases that print a deprecation notice for one release.

Manifest example after the change:

```json
"versions": {"instrument": "0.8.0", "classifier": "0.7", "episode_runner": "0.6",
             "episode_manifest": 6, "rules": {"final_report": "r2.1", "crash_cause": "r4.3"}},
"classifier_version": "v6-slice.4"
```

`docs/versioning.md` explains the scheme and the alias table. CHANGELOG entries are keyed to component versions.

---

## 9. Proposal (c): remediation plan

Small PRs, in order. Each PR keeps `make check` green and the §7 baseline identical, unless it is marked **[measured]**. A [measured] PR needs the lead's approval and, where `docs/design/` is touched, a decision record.

### Phase 0: safety net (1–2 days)

1. **PR-01:** CI workflow (uv 0.13.7, `uv sync --locked`, `make check`). Branch protection. CODEOWNERS.
2. **PR-02:** Tier 0 golden tests G1–G9, the normalizer, and `baseline-capture`/`baseline-compare` with `--stamp`. The human then captures Tier 1 at this commit.
3. **PR-03:** shellcheck-py (pinned) in `make lint`, fixing the findings; vocabulary lint (CQ-5); `p0b` exits non-zero on INCORRECT.

### Phase 1: privilege boundary (no measured change)

4. **PR-04 (SEC-2):** stop running git as root. The commit and dirty flag are captured unprivileged and passed in. Add `opencode.json` deny/ask rules for `.git/`, `opencode.json`, `AGENTS.md`, `Makefile`, `infra/`. *The lead edits `opencode.json`.*
5. **PR-05 (SEC-3):** proxy accepts origin-form only, with a host assertion and tests.
6. **PR-06 (SEC-6 part, SEC-10, SEC-12):**
   - `copytree(symlinks=True)` and regular files only;
   - `O_NOFOLLOW|O_NONBLOCK` in `secrets_file`;
   - `chown -h`;
   - root work directories outside the repo;
   - `repr=False` on the key;
   - exception-safe monitor shutdown.
7. **PR-07 (SEC-11):** monitor writer uses `ensure_ascii`; the reader accepts both formats. Byte-identical on existing records.
8. **PR-08 (SEC-1):** `make install-privileged` builds a root-owned install from a clean commit. Every sudo target uses it, and privileged runs refuse a dirty tree. Requires ARC-10 (explicit root paths) first, or in the same PR.

### Phase 2: integrity of what is measured (needs the lead)

9. **PR-09 [measured] (SEC-5, SEC-7):** structured proxy-failure signal instead of log matching; MCP log outside the agent's write access.
10. **PR-10 [measured] (SEC-4):** proxy method, path and model allowlist and a per-episode budget. Allowlist derived from the pilot proxy records (human-run count).
11. **PR-11 [measured] (SEC-8):** agent container hardening, plus a pseudo-agent `isolation-probe` target. Creates a new configuration.
12. **PR-12 [measured if pausing] (SEC-6):** `fwalk`/`O_NOFOLLOW` snapshot walk with size caps (no change on benign data). Container pause during snapshots, if the lead accepts it.
13. **PR-13 (SEC-9):** builder-visible derived outputs restricted to counts, enums and hashes. A lead ruling on the inventory's derived prompts comes first.

### Phase 3: reproducibility

14. **PR-14 (REP-1):** enforce the configured digests in preflight; run by ID; `archive-images` target. Adds manifest fields → `episode_manifest` 6.
15. **PR-15 (REP-2, CQ-1):** `InstrumentSettings` and the commit, `uv.lock` and config hashes captured at preflight and recorded.
16. **PR-16 (§8):** `versions.py`, the alias table, `docs/versioning.md`, the `versions` block in manifests. Make targets renamed, with aliases.
17. **PR-17 (ARC-7):** `run_row` writes a manifest and an index line for every attempt, whatever the exception. Restores the design invariant.

### Phase 4: structure (pure refactors, baseline identical)

18. **PR-18 (ARC-6):** `nsr_study/common` with paths, identity, hashing, time and JSONL. The JSONL policy is chosen per record type; a reader whose tolerance changes is **[measured]** and goes in its own PR.
19. **PR-19 (ARC-2):** move the re-derivation tools to `nsr_study/rederive/` behind a public episode-reader API; add the import-layering test.
20. **PR-20 (ARC-3):** split `e1.py` (preflight, postprocess, manifest builder, pilot loop, CLI) and break up `postprocess`.
21. **PR-21 (ARC-4):** typed manifest and classifier-output models, shared by writer and readers.
22. **PR-22 (ARC-5):** typed config loading. Moving to TOML/`tomllib` touches `config/` and needs the lead's approval.
23. **PR-23 (ARC-1, ARC-8):** one `nsr-study` CLI with logging; Makefile targets become one-liners. G9 guards it.
24. **PR-24 (ARC-3, ARC-11):** split `inventory/report.py`; remove dead code; one-shot layout adapter or removal, per the lead.
25. **PR-25 (CQ-4):** adversarial fixtures, an argv test for `_provision`, split `test_inventory.py`, `pytest-cov`.

### Phase 5: documentation and hygiene (can run in parallel from Phase 1)

26. **PR-26:** `docs/architecture.md` (the §4 diagram), `docs/onboarding.md`, `docs/operations.md`; README split; rules for human developers.
27. **PR-27:** SECURITY.md, CONTRIBUTING.md, CHANGELOG.md, PR and issue templates, `.editorconfig`, pre-commit. LICENSE once the lead chooses one.
28. **PR-28:** stale references (HYG-8). Read stimulus seeds from `generation.json`. `inventory-report` defaults `OUT` outside the raw run.

## 10. Decisions needed from the lead

- **Policy and permissions:**
  - Accept or adjust the [measured] items: PR-09 to PR-12.
  - LICENSE choice.
  - `opencode.json` changes.
- **Data and evidence:**
  - Whether the V5 one-shot inventory runs remain evidence.
  - Whether the inventory's derived copy may keep system prompts and tool commands.
- **Format and naming changes:**
  - Conversion of `config/` to TOML.
  - Run-index anchoring (spine §8.2).
  - Renaming rule IDs, if wanted at all; the proposal keeps them.

For each change that touches `docs/design/`, the PR author drafts a decision record (context, decision, consequences) for the lead to commit.

