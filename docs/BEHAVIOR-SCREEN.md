# Screening two independent behavioral questions

**21 December 2026 · exploration only.** No confirmation outcomes were used for these screens. The [ledger](EXPLORATION-LOG.md) counts each question, including those stopped at the literature check. Code and logs for these provisional screens are in the local workspace under `outputs/screen/`. The [bristle](../data/recordings/bristle-downloads.json) and [maze](../data/recordings/maze-downloads.json) manifests identify the source measurements.

## Does a stimulus location along a leg help?

[DeAngelis et al.](https://doi.org/10.7554/eLife.54183) already reported opposing average responses to bristle and sweet-sensing stimulation, with the effects of stance versus swing in Fig. 3 supplement 3. Their [analysis](https://github.com/ClarkLabCode/FlyLimbOptoCode) uses an exclusion ellipse and a 100 ms response window. The authors warn about sampling bias. We stopped the phase question there.

The second screen used only the bristle recordings. We asked whether the precise location of the stimulus relative to the body helped predict the subsequent heading change, conditional on which leg was stimulated, its position and recent motion. We checked for centered smoothing **before** using yaw history. In 740,723 continuous interior samples, the supplied yaw was exactly 150 times the backward frame difference of unwrapped orientation. The median absolute discrepancy with a centered difference was 0.642 rad/s. The authors’ limb analysis also specifies raw centroid velocity. The processing pipeline has separate smoothed columns. These tests cannot prove that video tracking used only past frames.

We sorted by video, track and frame, and merged 34,529 duplicate rows. Required measurements agreed across duplicate rows. When any row marked a body hit, the frame was vetoed. To mirror the published screen we required a single stimulated limb outside the body ellipse, a complete ±36 frame sequence and preceding mean forward speed above 3 mm/s. We excluded body hits and other leg-hit frames within the preceding 100 ms. This left 491 events. Heading change is signed relative to side and measured over frames 1–14 after onset, about 93 ms. These events are conditional on post-stimulus track availability. No claim of random stimulus allocation follows from this screen.

| Regression inputs | Mean RMSE, degrees | Mean MAE, degrees |
| --- | ---: | ---: |
| Leg pair only | 11.6888 | 7.5272 |
| Motion history only | 11.8469 | 7.5578 |
| Leg, side and motion | 11.7942 | 7.5379 |
| Also foot position | 11.7988 | 7.5535 |
| Also spot position and radius by leg | 11.7239 | 7.5060 |

A nested ridge regression held out one entire video session and used the others for penalty selection. History and foot positions ended three frames before the hit. Coordinates of the light spot refer to the onset frame. Sessions received equal weight. Track labels are unreliable animal identifiers because flies could leave the frame. Adding spot position helped both errors against the foot model in 3 of 5 sessions. The leg-only estimate had lower mean RMSE. An extra prestimulus diagnostic in the working file overlaps its motion inputs and is invalid as a negative control. We used no inference from it. No independent confirmation was warranted.

## Does a short trip predict another turn in the same direction?

[The original Y-maze work](https://pmc.ncbi.nlm.nih.gov/articles/PMC11398310/) shows how the fly’s lateral position predicts choice before it reaches the junction. [Buchanan et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC4450378/) studied persistent handedness. [The large individuality study](https://doi.org/10.3389/fnbeh.2022.836626) describes turn bias, switching and timing. We used [the authors’ raw ShortYy member](https://doi.org/10.5281/zenodo.13352340) for exploration. Their [MATLAB pipeline](https://github.com/Lior-Lebovich/SpatiotempDM) focuses on a selected arm and includes time normalization using later parts of the trip. Our question requires an early cutoff.

The file contained 46,499 transitions in 114 nonempty records. The initial screen used 40 prior arrivals to locate each arm, then scored all three arms at the first inward crossing of 65% of the distance between center and the corresponding recording threshold. The observed binary labels agreed in direction with 45,320 unambiguous geometric transitions. We used 39,064 scored transitions in 101 flies, with median 1.93 seconds remaining until the recorded outcome. The initial screen used complete endpoint checks and 7 folds split by fly. Runs of empty rows, four discontinuities in frame indexing and potential selection by later tracking quality motivate stricter prospective checks.

Repetition fell from 66.5% to 53.7% across fifths of **completed** trip duration. That contrast cannot be used to forecast a trip still in progress. On a stronger comparator containing earlier choices, arm-specific history, position, displacement and path length, adding previous trip duration made mean held-out log loss slightly worse (0.603385 to 0.603597). Adding elapsed time gave 0.603041, a change of −0.000344 with a fly-level standard error of 0.000469. We dropped the timing lead.

A second exploratory decomposition used the same cutoff. Adding a bias-adjusted switching term on top of motion, overall and arm-specific turn histories helped log loss in 47/101 flies. In contrast, adding arm-specific history to overall handedness, movement and switching lowered mean loss from 0.61248 to 0.60306, with 66/101 improving. This opened a question about local arm history, possible destination occupancy and arena geometry. It does not establish a neural mechanism, memory, or a stable trait of an animal. The records confound the animal with its arena.

## What arm history can and cannot tell us

There is a counting identity. For each origin arm `i` let `p=i−1` and `m=i+1` modulo three. Let `A` count arrivals and `D` departures, and let `F` be the sum of all signed exits. Positive turns go to the previous arm in increasing angle. For any set of clear changes, three times the signed exits **from i** equals

`2 × (A[p] − A[m]) + D[p] − D[m] + F`.

Each of the six possible directed edges contributes the same to each side. The equality held on all 87 eligible warm-ups. An apparent arm-specific direction effect can be a restatement of visitation imbalance plus handedness. A rotated count after fitting is also a weak placebo because the counts add to a constant. We therefore use a frozen model with another record’s counts in the transfer test.

The stricter screen used the first 80 trips for geometry and left a gap of 20 before scoring. There were 30,824 eligible choices in 87 records. All 43,584 geometrically clear changes in the long-enough, contiguous rows with fitted geometry agreed with the archived binary direction. The following screens are exploratory. They share observations.

| Added to the motion, geometry and choice reference | Mean log loss | Gain, nats | Records improved |
| --- | ---: | ---: | ---: |
| Nothing | 0.593909 | — | — |
| First 80 visit difference | 0.591812 | 0.002097 | 53 |
| Early bias from this arm | 0.591537 | 0.002372 | 50 |
| Updated counts through ten choices ago | 0.589155 | 0.004754 | 59 |
| All previous visits | 0.588856 | 0.005054 | 61 |
| All previous same-arm turns | 0.588595 | 0.005314 | 60 |

Removing the five largest benefits reduced the first-block gain to 0.000607. Adding more geometry interactions yielded 0.002479 but worse absolute scores. Holding out whole groups of 48 consecutive rows instead of every seventh record gave 0.002872 with the original reference. These groups are a sensitivity check only. We cannot verify tray identities from the file. The current maze and the fly are inseparable.

A search for recent effects considered the latest 5, 10, 20, 40 or 80 decisions, delayed windows, cumulative counts and several scales together. Adding the latest 40 to a persistent estimate (early and cumulative counts, same-arm turns and longer trends) gained 0.000061 nats and helped in 43/87. Several windows gained 0.000141 with an exploratory standard error of 0.000234. These screens do not isolate a short-term memory effect. On a strengthened baseline with early and recent counts, adding a tally through ten decisions ago gained 0.001402. We carried that question forward.

### Final development check

The [plan](MAZE-PLAN.md) adds prefix midline crossings, raw motion terms, robust scaling and tighter checks. Both regressions are trained on the same development folds. We also transferred full-source fits to two simulated groups, without including these groups in the biological test. All columns below are binary log loss in nats, averaged over records. Donor replaces one count while keeping the fitted coefficients. A coin flip scores about 0.69315.

| Data | Records | Choices | Reference | Updated | Donor | Same arm |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ShortYy, out of fold | 87 | 30,824 | 0.587543 | 0.586453 | 0.593721 | 0.585996 |
| ShortABM_WF_00500, transferred | 77 | 26,928 | 0.733300 | 0.728616 | 0.727966 | 0.730394 |
| ShortABM_NoWF, transferred | 337 | 94,406 | 0.847702 | 0.847964 | 0.847741 | 0.849501 |

On real development records the mean gain was 0.001090, with 49/87 improved. Removing the top five gains reduced it to 0.000323. A direct same-arm tally did slightly better. In the wall-following simulation, changing the fitted coefficients alone can look helpful. Both forecasts lost to a fair coin and the donor worked just as well. This motivates two explicit vetoes before opening any real confirmation outcome. When fitted and evaluated **within** each simulator instead, the updated term on top of early and recent counts gave −0.000035 and −0.000018 nats respectively.

[Lebovich and colleagues](https://pmc.ncbi.nlm.nih.gov/articles/PMC11398310/) already study position, wall following, midline crossings, different arm lengths and mutant lines. [Handedness](https://pmc.ncbi.nlm.nih.gov/articles/PMC4450378/), [spontaneous alternation](https://www.sciencedirect.com/science/article/abs/pii/S1074742717300886) and [sequences of turns](https://pmc.ncbi.nlm.nih.gov/articles/PMC8062322/) all have prior literature. Searches of the literature, Zenodo and GitHub located the original code, switching statistics and related models. No priority claim follows from these searches.
