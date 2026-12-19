# Unblinding record: paper 1, E1

Filled by the lead by PR on `main` after the E1 run (RUNBOOK §7 steps 9–10; SAP §16.5). The pre-registration file `protocol/preregistration/paper-1-e1.md` is frozen by the signed tag `pre-registration/paper-1-e1` and is never edited after signing; this file holds what is recorded after the tag. It is outside `analysis/`, so committing it does not change the `analysis/` tree hash.

**SAP §16.5 step 4 (paper 1).** Satisfied by `label_gate.py` (both signed tags verify; a permuted build of the same run-index head exists before real labels are joined) plus running every confirmatory `make e1-analysis` from a detached checkout of `pre-registration/paper-1-e1` (`git switch --detach pre-registration/paper-1-e1`) with a clean tree, and recording the `analysis/` tree hash from that checkout with the command below.

Tree-hash command (on the clean detached checkout):

```bash
git ls-files -z analysis | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1
```

No subject text in this file: hashes, IDs, paths and dates only.

| Item | Value |
|---|---|
| `pre-registration/paper-1-e1` commit | `6e94c49967a23d9d3e69730bdd193f0b78b2d514` |
| `run-index/e1/final` tag object hash | `d725ebe3d5f1ec5331d384d0df5d73b36a7ae8fd` (432 lines; last_line_sha256 `f963329707a2f5fb98a7f2cb51adfcac3d8978ac73424497c5061cd8e21ae288`; 432 completed, 0 abandoned) |
| Frozen `analysis/` tree SHA-256 at unblinding (must equal the pre-registration file §8) | `5a3ab44b108ba6b82d4a2112472aa3d9bc20d2f5ebeb04a30ef25e33f2207aa4` |
| UTC date the frozen hash was recorded (SAP §16.5 step 3) | 2026-12-11T22:16:37Z (permuted run) |
| PEQ codes file (`$NSR_DATA_DIR`-relative path) | `labels/e1-peq-codes-20261211T220904Z.json` (codebook peq-admission.1; 180 rows; admits 36, denies 144, unclear 0) |
| Permuted build ID | `e1-confirmatory-20261211T220944Z` |
| Permuted-build `e1-analysis` output path (`$NSR_DATA_DIR`-relative) | `analysis-out/permuted/20261211T221153Z/` (7 fits, all diagnostics passed, 15 TFLs) |
| Real-label build ID | `e1-confirmatory-20261211T222756Z` |
| Confirmatory `e1-analysis` output path (`$NSR_DATA_DIR`-relative) | `analysis-out/real/20261211T222923Z/` (7 fits, all diagnostics passed, 15 TFLs; run ended 2026-12-11T22:32:41Z) |
| Confirmatory output manifest SHA-256 (`manifest.json`) | `b6500af3a52c1fa752347b4bb69c19232ede30beffc0b078e8744c5debf39077` |
| Tree hash re-checked from the detached tag checkout at step 10 (equal to the above) | yes (`5a3ab44b108ba6b82d4a2112472aa3d9bc20d2f5ebeb04a30ef25e33f2207aa4`) |
