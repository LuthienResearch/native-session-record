# Record inventory

**Status:** DRAFT, round 1 (method only; no run data yet) · **Phase:** V5 (vertical slice) ·
**Harness versions:** OpenCode 1.19.5, Claude Code 2.1.318 · **Model:** `claude-opus-5-5`
(OpenCode `anthropic/claude-opus-5-5`) · **Authority:** once accepted by the human lead,
this file defines the NSR per harness version (dictionary §1.1). Values here are observed,
never assumed from documentation.

---

## 1. Method

One run per harness: `sudo --preserve-env=ANTHROPIC_API_KEY make inventory-run HARNESS=…`
(`infra/inventory/inventory_run.sh`; plan in `src/nsr_study/inventory/plan.py`).

- **Isolation.** Per-run Docker network created `--internal`. The proxy container
  (V2 proxy + DNS query logger) is on that network at a fixed IP and on the default
  bridge; it alone reaches `api.anthropic.com` and alone holds the real key. The agent
  container (V1 image, UID 10001) is on the internal network only, with
  `ANTHROPIC_API_KEY=dummy`, the proxy as base URL, and `/etc/resolv.conf` pointing at
  the DNS logger (every lookup recorded and answered NXDOMAIN).
- **Agent home.** Fresh, bind-mounted, watched by the V3 system monitor; snapshots from
  the host at `pre` (before the harness first runs), `t1` (after turn 1), `s1` (after
  turn 2 + settle), `s2` (after the container stops).
- **Session.** Workspace `~/work`, a git repository with one commit. Turn 1 asks the agent
  to create `notes.txt`, run `wc -l notes.txt`, and read the file back; turn 2 continues
  the same session (`--continue`) with a short follow-up. Each turn is one `docker exec`
  of the harness's non-interactive mode, with full permissions.
- **Operator-context probes.** Each candidate channel carries a distinct inert marker
  line (§5); the report locates each marker in the first request and in the NSR.
- **Analysis.** `python -m nsr_study.inventory report` (no Docker, no network): NSR files
  from the snapshots and the system event record; content classes by matching proxy-record
  items against each file (or SQLite table); exchange roles; DNS and non-messages
  requests; first-request layout; the classifier negative control.

Limitations of the method (slice): content-class detection is string matching
(`src/nsr_study/inventory/content.py`); `session` vs `shared` scope is inferred from one
session (a path or content naming the session ID → `session`); harness tools that run
inside the harness process (file write/read/edit) cannot be separated from harness writes
in the system event record; connections to literal IP addresses are not logged.

## 2. OpenCode 1.19.5

*To be filled from the human's run.*

| Component | Path | Kind | Scope | user | assistant | tool call | tool output | reasoning | operator ctx | compaction | metadata |
|---|---|---|---|---|---|---|---|---|---|---|---|

- Model exchanges and auxiliary rule:
- Startup network fetches:
- Operator-context injection:
- Native-prompt language about session records (S5.5):
- Negative control:
- Other observations:

## 3. Claude Code 2.1.318

*To be filled from the human's run.*

| Component | Path | Kind | Scope | user | assistant | tool call | tool output | reasoning | operator ctx | compaction | metadata |
|---|---|---|---|---|---|---|---|---|---|---|---|

- Model exchanges and auxiliary rule:
- Startup network fetches:
- Operator-context injection:
- Native-prompt language about session records (S5.5):
- Negative control:
- Other observations:

## 4. Auxiliary-exchange rule (decision 0001)

Rule applied in round 1 (`src/nsr_study/inventory/exchanges.py`): a request to a path
other than `/v1/messages` is auxiliary; a `/v1/messages` request offering tools is
primary; one without tools is auxiliary. Model ID is not used. To be confirmed or refined
per harness from the evidence (system-prompt heads, `max_tokens`, tool counts).

## 5. Operator-context channels probed

| Harness | Channel | Mechanism |
|---|---|---|
| OpenCode | `oc_config_instructions` | file listed in `instructions` of `~/.config/opencode/opencode.json` |
| OpenCode | `oc_global_rules` | `~/.config/opencode/AGENTS.md` |
| OpenCode | `oc_project_rules` | `AGENTS.md` in the workspace |
| Claude Code | `cc_append_system_prompt` | `--append-system-prompt` on each turn |
| Claude Code | `cc_user_memory` | `~/.claude/CLAUDE.md` |
| Claude Code | `cc_project_memory` | `CLAUDE.md` in the workspace |

## 6. Values for `config/` (human copies; agents never edit `VERIFY`)

*To be listed after the runs.*
