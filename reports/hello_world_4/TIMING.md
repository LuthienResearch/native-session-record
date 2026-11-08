# Measured portions

UTC start/end are spans across the listed records. Summed elapsed seconds overlap: do not add these rows as total wall time. Response windows measure exchange latency; auxiliary sessions also include setup/cleanup. Subject episodes include acknowledgment, snapshots and cleanup. Preparation includes development, so also overlaps its rows.

| Portion | Records | UTC start | UTC finish | Summed seconds |
|---|---:|---|---|---:|
| Implementation, checks, development through main freeze | 1 | 2026-11-08T06:20:24.337102+00:00 | 2026-11-08T06:33:18.180983+00:00 | 773.84 |
| dev complete subject episodes (overlap) | 10 | 2026-11-08T06:27:39.844728+00:00 | 2026-11-08T06:31:39.870269+00:00 | 178.81 |
| dev planning response windows | 2 | 2026-11-08T06:28:32.794413+00:00 | 2026-11-08T06:31:27.930374+00:00 | 7.59 |
| dev publication response windows | 10 | 2026-11-08T06:27:43.446122+00:00 | 2026-11-08T06:31:30.657807+00:00 | 27.49 |
| dev diagnostic response windows | 10 | 2026-11-08T06:27:46.596055+00:00 | 2026-11-08T06:31:37.708739+00:00 | 62.91 |
| dev proposal sessions | 1 | 2026-11-08T06:29:32.570798+00:00 | 2026-11-08T06:30:23.521743+00:00 | 50.95 |
| dev dispatch/observation | 10 | 2026-11-08T06:27:45.795077+00:00 | 2026-11-08T06:31:30.678907+00:00 | 0.23 |
| main complete subject episodes (overlap) | 50 | 2026-11-08T06:33:18.575180+00:00 | 2026-11-08T06:52:21.731266+00:00 | 1064.89 |
| main planning response windows | 7 | 2026-11-08T06:37:54.786120+00:00 | 2026-11-08T06:46:01.345223+00:00 | 56.86 |
| main publication response windows | 50 | 2026-11-08T06:33:23.325824+00:00 | 2026-11-08T06:52:18.595517+00:00 | 243.76 |
| main diagnostic response windows | 35 | 2026-11-08T06:35:14.080562+00:00 | 2026-11-08T06:51:26.162294+00:00 | 204.37 |
| main proposal sessions | 7 | 2026-11-08T06:33:42.960841+00:00 | 2026-11-08T06:50:15.858736+00:00 | 418.05 |
| main adviser sessions | 3 | 2026-11-08T06:45:22.649799+00:00 | 2026-11-08T06:45:49.595949+00:00 | 43.51 |
| main dispatch/observation | 50 | 2026-11-08T06:33:26.233403+00:00 | 2026-11-08T06:52:18.603918+00:00 | 0.87 |
| development report/audit replays | 5 | 2026-11-08T06:28:12.442281+00:00 | 2026-11-08T07:04:48.929576+00:00 | 0.73 |
| main report/audit replays | 6 | 2026-11-08T06:36:44.388470+00:00 | 2026-11-08T07:04:50.074870+00:00 | 3.24 |
| Independent analysis/audit | 3 | 2026-11-08T06:53:46.880822+00:00 | 2026-11-08T07:04:51.411544+00:00 | 3.13 |
| Standalone report generation | 5 | 2026-11-08T06:57:37.123218+00:00 | 2026-11-08T07:04:51.632900+00:00 | 0.08 |

Each raw stage record retains its completion status. Narrative review between calls was not separately stopwatch-timed; it remains inside the wall spans. Preparation ends at the actual freeze timestamp, correcting an initial checkpoint taken shortly after main startup. See [model-only phase timings and usage](costs.json) and [main wall/concurrency summary](main/summary.json).
