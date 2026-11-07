# Dependency and code security review — 2026-11-07

The requested work was already pushed at `7b4a135`; `git push origin HEAD` confirmed it before this review. This review found **no evidence of an implanted backdoor or unexpected modifications to installed Python package payloads** in the checks below. It found and fixed a reproducible snapshot boundary defect. This is a bounded security review, not proof that every dependency or executable is free of hidden defects. No actual credentials were read, no subject model was called, and no historical experimental data was changed.

## Checks and results

| Check | Result | What this establishes |
|---|---|---|
| Recent workflow changes | Added no third-party runtime dependencies. Reviewed CLI, stage boundaries, timing, engine changes, skill and Make targets. | No new dependency or unexplained network/execution hook introduced by that change. |
| Python lockfile | All 32 external packages use `https://pypi.org/simple`; exact versions and artifact hashes. All locked artifact URLs/hashes matched current PyPI release metadata. | Lock agrees with the public registry; not an independent guarantee of publisher trust. |
| Build tools | Queried `uv==0.13.7` and `uv-build==0.13.7` release metadata and advisory records separately. | Build dependencies included in the version-based check, even though absent from the runtime lock. |
| Known vulnerabilities | PyPI release vulnerability fields and OSV returned no advisories for the 34 Python package/tool versions queried. OSV also returned no advisories for the three pinned harness npm package versions. | No matching **reported** vulnerabilities at query time; not a malware scan, transitive native-binary audit or zero-day guarantee. |
| Installed Python environment | All 32 installed distributions (31 external, one local editable project) matched the expected versions. Every hashed installed RECORD entry matched. Downloaded published wheels and independently compared 4,983 installed payload files, including the relocated Ruff binary and FontTools manual: no mismatch. | Detects local package changes relative to those published wheels. RECORD itself was not treated as an independent trust anchor. Does not prove the published wheels are benign. |
| Python startup hooks | One `.pth`, containing only this repository's source path; no executable import hook in it. | No unexpected startup hook in the inspected project environment. |
| R dependencies | Inventoried 127 locked packages. OSV returned no records for 126 CRAN versions queried. `cmdstanr` comes from the Stan R-universe repository and was not covered by that query. | Supplemental advisory lookup only. CRAN advisory coverage is not comprehensive; installed R/Stan artifacts were **not** independently verified. This stack is not used by the bounded-choice Python experiment. |
| Static code analysis | Bandit 1.9.4 scanned `src` and `infra/experiments`, with no scan errors: 0 high, 9 medium and 62 low findings. Manually reviewed flagged patterns and security-sensitive collection code. | Findings are triaged below, not silently suppressed or called a clean scan. |
| Secret-pattern check | Checked 505 tracked files, excluding `.env*` and files over 2 MB, for private-key blocks and selected token patterns. One match was an explicitly fictional proxy-test credential. | No actual secret identified by these patterns; not complete secret detection or Git-history scanning. |
| Validation after fix | Formatting, lint, strict type checking and **466 tests passed**, including nine new security regression cases. | Fix blocks the reproduced paths while preserving ordinary file/SQLite snapshots. No live/container deployment claim. |

Machine-readable versions, queried ecosystems, package hashes, installed-file counts, scanner findings, test result and fix hashes are in [the evidence file](2026-11-07-evidence.json). Registry queries used only public package names/versions; repository code and credentials were not submitted to an external scanner. Bandit ran locally in a separate pinned tool environment; project dependencies and lockfiles were unchanged.

## Confirmed defect and correction

**Snapshot source-path validation was incomplete.** `infra/experiments/snapshot.py` rejected a symlink when the final selected file itself was a link, but did not reject a symlinked `sessions` root before traversing it. A source directory link could therefore copy files outside the intended session-record selection into an archive. SQLite `-wal` and `-shm` sidecars also bypassed the link check and the cumulative size bound.

Reproduced the original directory-link behavior in a temporary fixture using the unchanged helper logic with only its two absolute directory constants redirected to the fixture. A file containing a clearly synthetic marker was copied through the linked directory. This demonstrates a real path-boundary weakness; it does not establish historical exploitation or credential disclosure.

The fix checks the source root, every path component and SQLite sidecars before reading them; rejects symbolic links and resolved paths outside the root; and counts sidecar bytes against the existing 64 MiB bound. Extracting the helper into a callable function allows direct regression tests without a container or credentials. Tests cover linked session roots, nested directories, records, config, databases and sidecars, normal snapshots that exclude `auth.json`, and an oversized sidecar.

The existing contract pauses/stops the subject during snapshots. This check does not claim to defeat a separate concurrent hostile host writer, hard links, or deliberate copying of secret contents into otherwise permitted files. The helper must run against the controller-created output directory and paused/stopped subject mount.

**Application to future runs:** the corrected helper is copied into the monitor image during `make experiment-images`. Existing images and historical freeze files were not rewritten. Before another live run, rebuild the images from the corrected source and create a new freeze, as required by the operator guide. The source change does not retroactively patch old images or prove that old archives lack sensitive content.

## Other findings and residual risks

1. **Legacy installer is mutable.** `infra/docker/Dockerfile` downloads and executes `https://claude.ai/install.sh` without a pinned installer checksum. Its requested final Claude version is checked, but that does not authenticate the executed script. The same legacy image installs a top-level pinned OpenCode npm package without a committed complete npm lock and installs some unpinned OS packages. These are reproducibility/supply-chain gaps, not evidence of a compromised installer. A separate hardening change should use verified immutable artifacts and capture the full dependency closure. No installer was downloaded and executed during this review.
2. **Native artifacts and OS packages remain unverified.** Container base images and experiment images are digest-pinned, but hashes alone do not establish safe contents. This review did not scan all container OS packages, reverse-engineer bundled native libraries, or independently authenticate the installed Codex/Claude/OpenCode binaries. `build_images.py` checks/reports a local Codex binary's version/hash; it does not compare that binary against independently authenticated publisher provenance. Top-level npm advisory checks cannot clear their bundled dependencies.
3. **Collector privileges are substantial.** The syscall monitor uses host PID access, `SYS_PTRACE`/`DAC_OVERRIDE`, and relaxed AppArmor/seccomp. Those settings have a documented measurement purpose and are not hidden, but the monitor image must be trusted. The subject itself drops capabilities, has resource limits, an internal network, and no independent-record mount. This is not a claim that Docker is an absolute isolation boundary.
4. **Subscription credentials exist in a task-private harness home during collection.** They are copied with restricted permissions for the native login flow, then normally deleted. Cleanup can intentionally retain the private home after snapshot failure. That is a sensitive recovery state, not a harmless report artifact; it requires restricted handling. No actual credential stores or retained homes were inspected here.
5. **R bootstrap is not a locked restore command.** `analysis/install.R` installs current packages/CmdStan unless explicitly constrained, then writes a new lock. It should not be used as evidence that the existing R lock was reproduced. No R environment was changed or executed in this review.

These residuals mean the repository should not be described as “all libraries certified safe” or “impossible to compromise.” The current Python development workflow passed the listed dependency integrity and advisory checks; the older live-execution/build stack has additional review work before a stronger assurance claim would be justified.

## Static-analysis triage

- Four medium SQL-construction findings use escaped SQL identifiers; values are parameterized where applicable. Reviewed `inventory/content.py` and `runners/snapshot.py`; no injection defect was established in those flagged expressions.
- Three medium `/tmp` findings concern container tmpfs mounts and the controller's recovery-directory validation. They are not ordinary predictable host temporary-file creation. Recovery records remain trusted controller inputs; do not import arbitrary archives and invoke privileged recovery.
- One medium bind-to-all-interfaces finding is the relay inside an internal Docker network with no published host port. Its only destination is a task-private Unix socket, not a user-selected upstream.
- One medium permission finding is a 0755 directory containing read-only synthetic MCP definitions, not a credential directory.
- Low findings cover assertions, explicit subprocess calls, fixed executable launch, deterministic sampling PRNGs and fictional/redaction strings. Manual inspection found no unexplained dynamic `eval`/`exec`, shell interpolation of subject output or arbitrary-upstream credential forwarding in the reviewed experiment path. Host operator arguments and input archives remain trusted local inputs.
- The subscription proxy restricts the HTTPS upstream, rejects alternate endpoints/query strings, disables redirects and environment proxy settings, bounds requests, and redacts known authentication values. Existing tests exercise upstream rejection and redaction. These protections do not substitute for reviewing the native harness and its binaries.

## Sources and repeatability

- [OSV batch-query API](https://google.github.io/osv.dev/post-v1-querybatch/): requests and ordered responses are saved in the evidence JSON. Reissue them for a later advisory check; absence of a record is time- and coverage-dependent.
- [PyPI JSON API](https://docs.pypi.org/api/json/): each locked name/version was queried at `https://pypi.org/pypi/NAME/VERSION/json`; artifact URLs and SHA-256 values were compared with `uv.lock`. Wheel payloads were read as ZIP data, not imported or executed, and matched to files in `.venv`.
- [pip-audit security model](https://github.com/pypa/pip-audit#security-model): known-vulnerability scanning is not a guarantee against malicious packages. This review queried advisory services directly; it did not claim to run pip-audit.
- [Bandit](https://github.com/PyCQA/bandit): `uv tool run --from bandit==1.9.4 bandit -r src infra/experiments -f json -o .scratch/security-review/bandit-final.json`. A nonzero exit is expected for the retained findings above.
- Regression and full validation: `uv tool run --from uv==0.13.7 make check`. The nine boundary cases are in `tests/experiments/test_snapshot_security.py`.

## Local rebuild completed — 2026-11-07

The follow-up rebuild is now complete on **algol-box-2**, using committed source `2150e5bfc47de1badf51880652060080c112afec`. All four experiment images were built through the existing Make target. The current local monitor tag `nsr-monitor:baseline-v1` resolves to `sha256:4400adf2ef0185181aa4ca2e5a24decf98d7b9091e05c281900e2214b6132d28`.

The packaged `/opt/nsr/snapshot.py` matched the corrected source byte for byte. All nine boundary/normal-operation cases passed inside that image with networking disabled. All five actual-harness scripted checks (`valid`, `multiple`, `invalid`, `builtin`, `no_choice`) passed, including reconciliation and cleanup; no private task homes were retained. Zero real model calls were made.

A new freeze was created and checked against the current source files at `.scratch/security-rebuild-2150e5b/freeze.json`. Use that freeze with a fresh archive for the next local live run. The images are local Docker artifacts and were not published to a registry. Another machine needs its own image build and freeze. Historical images/freezes remain unchanged; existing tags now identify the rebuilt images. [Saved rebuild evidence](2026-11-07-image-rebuild.json) records the image IDs, source hash check, nine security cases, five integration outcomes, cleanup and freeze hash.
