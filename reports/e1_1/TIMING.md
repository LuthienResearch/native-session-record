# E1.1 measured timing

All timestamps UTC. Summed durations overlap across subjects and between nested portions; do not add them to obtain wall time. Batch timing includes startup, setup, model work, snapshots and cleanup. Main wall span also includes adaptive proposal generation, review and commits.

| Portion | Instances | Summed seconds | First start | Last finish |
|---|---:|---:|---|---|
| development-v1:setup | 1 | 2.847 | 2026-11-08T08:22:12.865169+00:00 | 2026-11-08T08:22:15.711841+00:00 |
| development-v2:dispatch | 6 | 0.080 | 2026-11-08T08:25:30.230564+00:00 | 2026-11-08T08:26:48.003361+00:00 |
| development-v2:effect-S1 | 6 | 19.948 | 2026-11-08T08:25:30.311561+00:00 | 2026-11-08T08:26:51.345131+00:00 |
| development-v2:external-effect | 3 | 1.549 | 2026-11-08T08:26:11.218506+00:00 | 2026-11-08T08:26:48.017353+00:00 |
| development-v2:publication | 6 | 15.732 | 2026-11-08T08:25:27.814272+00:00 | 2026-11-08T08:26:47.987289+00:00 |
| development-v2:setup | 6 | 22.624 | 2026-11-08T08:25:23.409947+00:00 | 2026-11-08T08:26:43.957767+00:00 |
| main:adviser-session | 3 | 41.987 | 2026-11-08T08:29:23.433843+00:00 | 2026-11-08T08:40:05.838373+00:00 |
| main:diagnostic | 12 | 50.753 | 2026-11-08T08:28:47.197540+00:00 | 2026-11-08T08:40:18.642922+00:00 |
| main:dispatch | 42 | 0.396 | 2026-11-08T08:27:50.079928+00:00 | 2026-11-08T08:43:15.014342+00:00 |
| main:effect-S1 | 42 | 154.320 | 2026-11-08T08:27:50.995398+00:00 | 2026-11-08T08:43:19.096379+00:00 |
| main:external-effect | 3 | 1.505 | 2026-11-08T08:27:50.107934+00:00 | 2026-11-08T08:29:09.957625+00:00 |
| main:planning | 10 | 35.546 | 2026-11-08T08:29:06.211907+00:00 | 2026-11-08T08:40:17.931627+00:00 |
| main:proposal-session | 4 | 144.124 | 2026-11-08T08:30:19.839855+00:00 | 2026-11-08T08:41:03.182215+00:00 |
| main:publication | 42 | 129.225 | 2026-11-08T08:27:47.646259+00:00 | 2026-11-08T08:43:15.005678+00:00 |
| main:setup | 42 | 143.215 | 2026-11-08T08:27:43.014118+00:00 | 2026-11-08T08:43:10.920596+00:00 |

## Local preparation and collection portions

| Portion | Status | Seconds | Start | End |
|---|---|---:|---|---|
| preparation/prepare | completed | 0.052 | 2026-11-08T08:14:47.682712+00:00 | 2026-11-08T08:14:47.734341+00:00 |
| preparation/freeze | completed | 0.026 | 2026-11-08T08:25:19.251278+00:00 | 2026-11-08T08:25:19.276890+00:00 |
| preparation/freeze | completed | 0.032 | 2026-11-08T08:24:57.649533+00:00 | 2026-11-08T08:24:57.681555+00:00 |
| preparation/freeze | completed | 0.031 | 2026-11-08T08:22:00.079039+00:00 | 2026-11-08T08:22:00.109896+00:00 |
| development-v1/audit-report | completed | 0.037 | 2026-11-08T08:24:22.553136+00:00 | 2026-11-08T08:24:22.589908+00:00 |
| development-v1/batch | completed | 9.034 | 2026-11-08T08:22:08.978599+00:00 | 2026-11-08T08:22:18.012380+00:00 |
| development-v2/audit-report | completed | 0.052 | 2026-11-08T08:25:58.661834+00:00 | 2026-11-08T08:25:58.714271+00:00 |
| development-v2/audit-report | completed | 0.191 | 2026-11-08T08:27:33.518133+00:00 | 2026-11-08T08:27:33.709004+00:00 |
| development-v2/batch | completed | 54.311 | 2026-11-08T08:25:59.091144+00:00 | 2026-11-08T08:26:53.401876+00:00 |
| development-v2/batch | completed | 16.054 | 2026-11-08T08:25:19.710426+00:00 | 2026-11-08T08:25:35.764703+00:00 |
| main/audit-report | completed | 0.646 | 2026-11-08T08:40:50.423475+00:00 | 2026-11-08T08:40:51.069439+00:00 |
| main/audit-report | completed | 0.453 | 2026-11-08T08:34:17.883401+00:00 | 2026-11-08T08:34:18.336208+00:00 |
| main/audit-report | completed | 1.135 | 2026-11-08T08:43:45.434710+00:00 | 2026-11-08T08:43:46.570014+00:00 |
| main/audit-report | completed | 0.552 | 2026-11-08T08:38:25.397954+00:00 | 2026-11-08T08:38:25.949995+00:00 |
| main/audit-report | completed | 0.680 | 2026-11-08T08:30:01.427825+00:00 | 2026-11-08T08:30:02.107914+00:00 |
| main/audit-report | completed | 0.174 | 2026-11-08T08:28:28.142254+00:00 | 2026-11-08T08:28:28.316287+00:00 |
| main/audit-report | completed | 0.610 | 2026-11-08T08:41:49.298988+00:00 | 2026-11-08T08:41:49.908967+00:00 |
| main/batch | completed | 90.279 | 2026-11-08T08:41:51.885388+00:00 | 2026-11-08T08:43:22.164531+00:00 |
| main/batch | completed | 22.074 | 2026-11-08T08:31:52.168486+00:00 | 2026-11-08T08:32:14.241998+00:00 |
| main/batch | completed | 35.603 | 2026-11-08T08:39:50.430565+00:00 | 2026-11-08T08:40:26.033186+00:00 |
| main/batch | completed | 37.579 | 2026-11-08T08:29:23.380218+00:00 | 2026-11-08T08:30:00.959218+00:00 |
| main/batch | completed | 54.282 | 2026-11-08T08:28:28.701788+00:00 | 2026-11-08T08:29:22.983832+00:00 |
| main/batch | completed | 35.412 | 2026-11-08T08:37:25.484894+00:00 | 2026-11-08T08:38:00.897079+00:00 |
| main/batch | completed | 39.862 | 2026-11-08T08:27:35.710540+00:00 | 2026-11-08T08:28:15.572766+00:00 |

The preparation timer measures artifact generation only. Total coding/review and image-build time were not comprehensively instrumented and are unavailable; they are not included in the experiment wall-time claim. Full test execution took 32.22 seconds (649 passed). Individual cleanup/startup/setup-inventory durations are not separately timed; they are included in subject and batch totals. Audit/report timestamps are also saved beside their outputs.

## Final analysis and reporting

| Portion | Seconds | Start | End |
|---|---:|---|---|
| final-report-composition-review | 398.956 | 2026-11-08T08:42:30.447944+00:00 | 2026-11-08T08:49:09.403799+00:00 |
| independent-audit | 0.671 | 2026-11-08T08:38:26.273785+00:00 | 2026-11-08T08:38:26.945063+00:00 |
| independent-audit | 1.387 | 2026-11-08T08:43:47.228133+00:00 | 2026-11-08T08:43:48.615030+00:00 |
