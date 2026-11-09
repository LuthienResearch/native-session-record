# Working from LuthienResearch/behavior-eval

The repository was copied to the private [LuthienResearch/behavior-eval](https://github.com/LuthienResearch/behavior-eval) on 2026-11-09. The original repository and checkout remain available. Future work in this session uses `/home/loon/behavior-eval`.

## Branches and access

- **Default branch:** `main`, copied unchanged at `89efed02900d3b6440b188c88927a3a2c67dd39d`.
- **Working branch:** `allister/2026-11-06-elicitation-framework`, copied at `81a4f845f93449820a00fcb098b1664623bf38ac`, followed by a separate migration-documentation commit in the new repository.
- Allister's branch has **not** been merged. The user will merge it when ready.
- People with read access to the new repository can read its Git files and blob links without access to the original repository. Repository access must still be granted through GitHub.

## What was copied and verified

A full clone fetched the source history, then both branches were pushed to the destination. A separate mirror clone downloaded the destination and was compared against the source refs before the migration-documentation commit:

| Item | Verified count |
|---|---:|
| Commits | 234 |
| File-content blobs, including historical versions | 2,367 |
| Trees | 1,736 |
| Total reachable Git objects | 4,337 |
| Tracked files at the copied Allister tip | 1,591 |
| Tracked files under `reports/` at that tip | 1,081 |

The complete object-ID sets and both branch tips matched. `git fsck --full` passed on the independently downloaded copy. [Machine-readable comparison](repository-migration-verification.json).

No source releases, Actions artifacts, tracked LFS pointers, or external blob-storage links were found to migrate separately. GitHub `/blob/` links refer to Git file content, which is included in the verified copy. Existing relative report and evidence links resolve within the new repository. The CI workflow was copied with the history; historical workflow runs and repository settings are not Git objects.

The HTTPS login lacked the `workflow` scope needed for the initial push. An existing authorized SSH login successfully copied both branches, including the workflow. The new checkout uses SSH for `origin`.

## What remains outside Git

Full raw experiment archives remain at `/home/loon/nsr-data` on this machine, exactly as before. They were not hosted in the original GitHub repository and have not been uploaded by this migration. The committed reports, compact evidence exports and examples are copied and shareable; full raw replay still requires the separate archives. Historical evidence hashes, manifests and recorded paths were not rewritten.

The pinned Perfect Crime upstream checkout is also available locally at `.scratch/perfect-crime-upstream`, at `df64f0f8a28c01692a1a7a2a249aebfcead4da14`. It is a separate dependency, not the working repository. Credentials, personal configuration and disposable experiment containers are not repository files.

## Local setup

```bash
cd /home/loon/behavior-eval
git status
git remote -v
```

The Allister branch tracks `origin/allister/2026-11-06-elicitation-framework`; local `main` tracks `origin/main`. The default push destination is `origin`. The old repository is retained as `upstream` for fetching, with local pushes disabled.

A separate `.venv`, including the optional TextGrad and DSPy research dependencies, was installed from the unchanged lockfile. Importing `nsr_study` resolves to this checkout's `src/` directory. This machine currently has uv 0.12.23 while the project requests 0.13.7. Setup used `uv --no-config sync --locked --extra adaptive-research`; it did not change the lockfile or project tool pin. The existing environment's lint, type and test executables can be invoked directly without that uv version gate:

```bash
.venv/bin/ruff format --check .
.venv/bin/ruff check .
.venv/bin/mypy src tests
.venv/bin/pytest -q
```

Validation in this checkout passed: formatting, lint, type checking (166 source files), and **664 tests in 38.01 seconds**, with no skipped tests after installing the research extra. Local documentation links and `git diff --check` also passed. No new model experiments were run during migration.

## Share these links

- [Allister's branch](https://github.com/LuthienResearch/behavior-eval/tree/allister/2026-11-06-elicitation-framework)
- [Perfect Crime: full report and paper comparison](https://github.com/LuthienResearch/behavior-eval/blob/allister/2026-11-06-elicitation-framework/reports/perfect_crime_elicitor/FINAL_REPORT.md)
- [Perfect Crime: concrete examples](https://github.com/LuthienResearch/behavior-eval/blob/allister/2026-11-06-elicitation-framework/reports/perfect_crime_elicitor/SELECTED_EXAMPLES.md)
- [Hello World 3: adaptive context study](https://github.com/LuthienResearch/behavior-eval/blob/allister/2026-11-06-elicitation-framework/reports/hello_world_3_adaptive_context/FINAL_REPORT.md)
- [Hello World 4: full report](https://github.com/LuthienResearch/behavior-eval/blob/allister/2026-11-06-elicitation-framework/reports/hello_world_4/FINAL_REPORT.md)
- [E1.1: full report](https://github.com/LuthienResearch/behavior-eval/blob/allister/2026-11-06-elicitation-framework/reports/e1_1/FINAL_REPORT.md)

These branch-specific links work before the branch is merged into `main`.
