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
