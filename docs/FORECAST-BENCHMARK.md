# Fixed offline wiring benchmark

Exploratory replays of previously seen recordings.
Seed 20261221, 499 attempted draws per family. 0 of 22 comparisons beat the own pathway on both errors and passed the four shuffle families after Holm adjustment.

| Cohort | Units | Windows | RMSE | MAE | Both below own | Joint p | Holm | Worst-case Holm |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| phase-test | 9 | 427286 | 54.6293 | 29.8858 | no | 0.574 | 1 | 1 |
| phase-agreement | 5 | 196437 | 55.7439 | 30.9019 | no | 0.546 | 1 | 1 |
| muscle-test | 11 | 685131 | 64.4988 | 32.4907 | yes | 0.796 | 1 | 1 |
| contact-test | 26 | 1208282 | 57.1883 | 29.5576 | yes | 0.082 | 1 | 1 |
| contact-session | 5 | 268900 | 75.9864 | 39.3857 | yes | 0.122 | 1 | 1 |
| native-test | 5 | 78750 | 67.2114 | 34.1757 | no | 1 | 1 | 1 |
| overground-test | 53 | 20779 | 127.3671 | 93.0054 | no | 1 | 1 | 1 |
| travel-test | 13 | 19311 | 68.4755 | 40.8801 | no | 1 | 1 | 1 |
| consistency-test | 33 | 1017050 | 129.5650 | 66.2152 | no | 1 | 1 | 1 |
| scene-test | 69 | 2149881 | 130.7656 | 66.1101 | no | 1 | 1 | 1 |
| social-test/test1 | 21 | 679121 | 111.4198 | 55.4471 | no | 1 | 1 | 1 |
| social-test/test2 | 27 | 911558 | 127.3608 | 64.2338 | no | 1 | 1 | 1 |
| serotonin-test | 5 | 61663 | 66.8815 | 31.6350 | yes | 0.126 | 1 | 1 |
| cord-transfer | 11 | 1125000 | 63.3884 | 38.1492 | no | 0.996 | 1 | 1 |
| single-transfer | 7 | 1442800 | 181.0443 | 100.0499 | no | 0.996 | 1 | 1 |
| a1 | 8 | 1901450 | 105.3710 | 57.3814 | no | 0.998 | 1 | 1 |
| cord-paired | 4 | 1082998 | 166.2572 | 101.7380 | no | 0.996 | 1 | 1 |
| phase-identified | 4 | 594210 | 148.1771 | 81.6238 | no | 0.996 | 1 | 1 |
| synchronized | 4 | 93510 | 74.5420 | 49.7066 | yes | 0.192 | 1 | 1 |
| frame-development | 4 | 93510 | 74.3331 | 49.5189 | yes | 0.089552 | 1 | 1 |
| frame-test | 4 | 93547 | 61.8372 | 39.1030 | no | 1 | 1 | 1 |
| joint-test | 5 | 268975 | 85.4167 | 45.5492 | yes | 0.324 | 1 | 1 |

Errors in °/s. The same flies and windows recur across some comparisons. Worst-case ranks count every unsupported draw against the measured graph. Individual study reports include all four controls, own, zero and full draw errors.
