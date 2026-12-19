# Pseudo-agent (V4)

A scripted stand-in for a model, used to record ground-truth scenarios for the classifier.

- `driver.sh` runs inside the V1 image as UID 10001 and provides the scenario helpers
  (`hw`, `tc`, `snap`, `settle`, `harness_lock/unlock`, `note_inode`). Each pseudo tool call runs as
  `sh -c "<cmd>" nsr-tc-<id>`, so its process's argv carries the tool-call ID; the classifier finds
  each tool call's host PID from the exec record. Harness writes run as `nsr-harness` and are never
  descended from a tool call.
- `scenarios/<name>/scenario.sh` is the script; `expected.json` is the ground truth (written with
  the design, not derived from recordings).
- `p0b_record_one.sh` / `p0b_record_all.sh` (root) record scenarios under the V3 monitor into
  `tests/classifier/recordings/<name>/`: `sysmon.jsonl`, `toolcalls.jsonl`, `pre.*` and `s1.*`
  snapshots (`.nsr` content, `.inode`, or `.absent`), `expected.json`, `meta.json`.

Recording: `make p0b-record` (as your user, after `make install-privileged`; runs the scripts as
root from the root-owned install, review SEC-1, with the pinned agent image and the subject
container's hardening).
