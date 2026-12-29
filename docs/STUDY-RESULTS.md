# Study results

What the studies with recorded flies and wiring reconstructions found. Each has its plan, its controls and its result on a page of its own. Most missed their own criteria.

These sections opened [STATUS](../STATUS.md) and the [research guide](RESEARCH.md) until December 2026. Their wording is unchanged.

> **Correction · 21 December 2026.** The steering studies linked below form an exploratory benchmark. The wider controls found no reproducible advantage specific to BANC wiring, and stronger motion features removed the Howard calcium lead. Consult the [timing warnings](DATA-WARNINGS.md) before using processed signals. [Audit and controls](FORECAST-AUDIT.md)

## Research workflows

The [navigation timing audit](PLUME-PILOT.md) found that 14,357 of 18,066 displayed imaging samples still required a later plane timestamp at +150 ms in the first fly. Use `imaging-clock` for exposure estimates and a configurable buffer. Earlier completed images did not improve both steering errors against movement history. No other imaging fly was scored.

The [signed relay comparison](RELAY-RESULTS.md) passed all seven locked checks across BANC and MaleCNS. Errors fell 4.26% and 6.21% against raw contact counts. Both improved in 39 of 71 types against counts and 51 against zero. The lead over raw contact counts is not secure, because the 95% intervals for both gains include zero. Read the result as a wiring pattern that repeats between two animals. This concerns two wiring diagrams with related annotations. It gives no new evidence about live turning. `relay-map` verifies the saved transfer. `relay-map --development` compares sides of BANC only.

The [150 ms PFL3 transfer](PFL3-RESULTS.md) failed the strongest-control test. The frozen forecast lowered both errors against matched motion in all five new flies. It missed the best RMSE by 0.023°/s and the best MAE by 0.137°/s. `pfl3-steering` verifies saved totals or reruns only the early day. The recordings do not test the VNC.

[Spike timing](PFL3-SPIKES.md) reproduces the released marks and rate bins on two July recordings. `spike-latency` checks four explicit reporting delays. The single-cell forecast did not consistently improve both errors beyond movement and timing controls.

The [repeated movement comparison](PASSIVE-RESULTS.md) and [vibration test](VIBRATION-RESULTS.md) both failed their locked rules. Reports, the CLI and the agent tools expose `leg-voltage` and `leg-vibration`. The verify commands named on this page read saved result files that are not in the repository, so in a fresh clone they stop with a missing file message. The committed checksums only identify those files. The separate development option reads early IDs only.

The [odor comparison](ODOR-RESULTS.md) failed on nine new flies. The gain of 0.091 percentile points missed the planned 0.1 and the interval included zero. The [separate transfer](ODOR-TRANSFER-RESULTS.md) also failed on six Campbell recordings. `odor-rank` checks the original saved errors or reruns early development. Use `--cross-study` to select the transfer.

[Right-leg response test](LEG-RESULTS.md) failed on 29 new flies across five lines. The signed projection scored 0.413, behind direct contacts at 0.530 and a simple grooming prediction at 0.695. The agent command `leg-response` verifies local receipts or runs the four pilots.

The [maze transfer](MAZE-RESULTS.md) is inconclusive. One of three files scored before the second failed its structural check. The toolkit and MCP verify the saved partial result and failure without opening recordings.

[The Pugliese design check](PUGLIESE-DESIGN.md) stopped at one eligible pathway. No kinematic score was calculated. The [ledger](EXPLORATION-LOG.md) includes this stop.

[Matched wiring controls](FORECAST-CONTROLS.md) now accompany BANC point forecasts in the CLI, Reports, Notebook and agent summaries. Replaying all 22 primary comparisons with 99 draws per family produced zero joint passes. The default is suitable for screening. The combined benchmark uses 499 per family to resolve the Holm threshold.

**21 December 2026 · correction.** See the [audit of 22 comparisons](FORECAST-AUDIT.md), [timing and zero-motion warnings](DATA-WARNINGS.md) and [exploration ledger](EXPLORATION-LOG.md) before reading the original summaries below. The historical scores reproduce. They do not establish a transferable advantage from BANC wiring. A stronger motion-only comparator removed the Howard calcium lead. All of these cohorts now count as exploration data.

A [motion-only transfer test](BALL.md) applied the arena speed correction to another lab’s nine ball recordings. All nine flies improved on event probability and conditional 80% coverage. The overall distribution score improved in seven, with a paired interval spanning zero. The gains came from near-rest periods. Neither point forecast reproduced observed sizes.

The [arena study](SCENE.md) held the wall correction fixed across leg models in 69 separate videos. Dynamic lowered both mean errors versus matched static and zero, including all seven date averages. Measured motion with the same wall cue scored better. The primary point reached 12.57% of mean size. Speed-dependent intervals covered 79.99% at a nominal 80%, although event rates remained too high.

The [native-clock study](NATIVE.md) beat matched static and zero on both errors in 15 later sessions of five previously tested flies. A simple 30 ms filter lowered both means further. [Calibration limits](MAGNITUDE.md) show why rescaling alone is insufficient. A [quiet-only update](QUIET.md) did not transfer to Chen. Across 37 [Howard recordings](SEROTONIN.md), green fluorescence slightly improved range forecasts against motion, red and older optical controls. This gain disappeared against a stronger motion model. The effect is small after movement matching and the five-fly sign tests are inconclusive after adjustment.

[Steering from foot motion](FOOTHOLD.md) passed the two error comparisons on 26 previously unused Chen flies. The static margin was small and the prediction scale failed. Five separate sessions improved on zero but missed the RMSE comparison with static. Recent support helped place uncertainty around the point estimate in both datasets. The range analysis is exploratory.

[Freely moving flies](OVERGROUND.md) tested transfer in 53 new flies and then 13 courtship pairs. Dynamic improved on static, but neither test passed both comparisons against zero. [Neural controls](STRIDE.md) show why leg phase, prior turning and the response threshold matter when interpreting HS recordings. These are offline analyses. See the [cohort list and local commands](USAGE.md#turning-and-neural-recordings).

[Walking speed](PERSISTENCE.md) changed the persistence of turn direction. In [two additional groups](DIRECTION.md) the 1 to below 3 mm/s band had the highest excess sign agreement in all 18 sessions and 52 of 57 flies. A fixed speed-dependent forecast reduced both mean errors in both groups, with only 16–18% of measured mean absolute yaw. These are body-motion experiments from one wind tunnel.

[Path controls](KINETICS.md) found that a direct signal and one opposing relay approximate the simulated output closely. [Applying the speed rule to the legs](TAPER.md) reduced the two mean errors against both references in three of four previously seen groups. The courtship MAE margin versus zero was under .001°/s. None met the size requirement.

[Social recordings](SOCIAL.md) reproduced the moderate-speed direction advantage in 48 videos. On [another 33 videos](CONSISTENCY.md), the consistency-weighted rule improved both average errors against matched static and zero. A measured-motion forecast beat it on both. The [voltage test](VOLTAGE.md) missed its joint criterion, with a different sensitivity to event threshold between cell populations.

The first eleven CLI replays matched their saved scores in the installed checkout. Notebook comparisons and MCP replays of the running and neural studies were exercised. At `13eeec2` the full check passed the backend suite including physics (1,278 passed, 8 skipped), all 228 frontend tests, formatting, build, type generation check and TypeScript type checking.

[Muscle and neural forecasts](STEERING.md#muscle-and-neural-forecasts) tested eleven more real flies at 150 ms. The dynamic model beat the previous static model on both means. Matched static scored slightly better on both, and zero had lower MAE. Predicted mean absolute speed reached only 3.4% of measured speed. The offline study includes separate checks of force scale, inhibitory relays and future fluorescence. Run `motor-study --cohort muscle-test`.

[Sensory and phase replay](STEERING.md#sensory-pathways-and-gait-phase-at-150-ms) adds BANC afferents, phase-dependent motor state and three 150 ms checks. Dynamic improved both errors against matched static in all nine initial and five follow-up animals. Zero retained slightly lower average MAE in both. The bilateral DNa02 check uses four older flies without joint tracking.

[Independent joint replay](STEERING.md#independent-joint-replay) tested tracked legs and population activity in five new flies. At 150 ms the frozen dynamic VNC lost to static and zero on both mean errors. At 60 ms both beat zero, with static ahead. Use `motor-study --cohort joint-test`. The readout estimates rotation from claw motion and infers support. No live defaults changed.

[DNa01 update replay](STEERING.md#dna01-updates-and-movement-confidence) compares the two sessions from each of four animals. The fixed decoder beat zero on both mean errors in the second sessions. Both errors improved for 3 of four flies. The model issued a nonzero prediction on 27.3% of the grid and averaged 1.16°/s in absolute magnitude, compared with 39.15°/s measured.

[Simultaneous DNa01 replay](STEERING.md#simultaneous-neural-leg-and-steering-replay) uses four flies from an additional study. The dynamic cord with a leg-video proxy narrowly beat static on both errors. Zero turn and a time-shifted control scored better. Foot contacts were unavailable. The corrected flow clock and the original diagnostic are reported together.

[Timing controls and stance feedback](STEERING.md#timing-controls-and-stance-feedback) cover 26 neural recordings, 3 walking traces and 24 matched FlyGym walks. Dynamic DNa02 timing accounted for most of the old static advantage. The new stance rule remains optional. The fixed DNa01 test missed the joint error criterion.

The [seven-fly test](STEERING.md#seven-unseen-flies-and-joint-feedback) reduced equal-fly RMSE by 0.77% and MAE by 0.56% versus zero without refitting. The static threshold control scored slightly better. Separate optional joint feedback improved one simulated seed and worsened the other. All 47 browser scenarios passed.

The 0.9 to 0.11 work was first published in 0.12. See the [study guide](STUDIES.md) for the research notebook, 57 MCP tools in total, temporal and cross-circuit analysis, frozen prediction checks, uncertainty sampling and optional interventions. The electrical exchange and motor relay are engineered approximations. The transfer score tests one mapping from neural activity to turning. The BANC pathways support a static projection and a recurrent leg subnetwork. Independent validation of whole-animal behaviour remains open.

### Dynamic cord and frozen transfer on 19 December 2026

The optional `steering-dynamic` preset drives a six-pool display in Live circuit. [Frozen transfer](STEERING.md#dynamic-cord-and-frozen-transfer) from recorded DNa02 reduced RMSE from 65.41 to 63.39°/s on 11 previously inspected flies with no target fitting. MAE rose from 37.46 to 38.15°/s. A simple static rate contrast reached 63.045°/s RMSE. Removing recurrence changed RMSE by under 0.01°/s. Simulation-trained filters averaged 65.72°/s over two seeds. These recordings cannot establish a benefit of recurrence or validate muscle activity.

### Joint steering follow-up on 19 December 2026

See [the full protocol](STEERING.md#joint-calibration-and-nerve-cord-paths). Across seeds 3 and 4, joint spiking calibration reduced simulation-trained RMSE from 194.29 to 147.74°/s on the three non-calibration recordings, close to 147.59°/s for zero. On eleven motion-pulse flies, adding BANC weights reduced the two-seed mean from 86.85 to 78.94°/s. Zero scored 65.41°/s. An exploratory offline filter refitted on the other ten motion-pulse flies averaged 60.99°/s. This is a separate within-study result. Visual annotations have no expert adjudication.

The regression run passed 145 tests including replay, motor path, notebook, agent and physics checks. The expanded joint tests were also run separately. Browser checks loaded and stepped both new presets. Existing defaults are unchanged.

### Local checks on 19 December 2026

All 46 Chromium workflows passed, including notebook history, mobile layout, measured windows, export and mapped comparisons. The first full backend run caught a historical circuit description change when the new motor relay was disabled. The original format 1–3 fingerprint test passed after omitting that setting from descriptions at zero. Two larval traces matched their earlier results at all 501 samples.

The frozen DNa02 readout from spiking run `20261013T032804-95d78bac` predicted turns on `rayshubskiy2025-a2_d_13.mat` with RMSE 150.06°/s versus 146.77°/s for zero turn (R² −0.082, 52,398 samples). This mapping failed to beat the simple baseline on that recording. The samples are from one recording. See the [transfer procedure](STUDIES.md).

The timing correction beat zero on all three held-out flies. Mean RMSE fell from 165.55°/s to 162.47°/s, compared with 163.34°/s for zero and 162.34°/s for the simulated offset alone. The secondary recording-trained filter averaged 161.28°/s and beat zero on two flies. The simulated motor delay remains optional. See the [four-fly comparison](RESEARCH.md#testing-a-delay-on-separate-flies) for the protocol, limits and per-fly scores.

The [steering study](STEERING.md) adds a spike audit, two 22-setting calibrations, eight 30 s FlyGym trials and tests on four additional flies. With training-only threshold selection the bilateral recording-trained decoder averaged 148.84°/s RMSE versus 159.03°/s for zero. Same-side DNa02 alone scored 165.87°/s versus 169.63°/s with DNa01 added. The rate calibration did not improve simulated transfer over the earlier delayed run. All 134 targeted backend tests and 46 Chromium workflows passed. Each of four new presets was also loaded and stepped in the FlyGym Workbench.

## Timing in the odor-plume recordings

Use `imaging-clock` to audit frame order, interpolation and late information on one development fly. [The pilot](PLUME-PILOT.md) found that the current aligned image cannot be treated as an available input. The earlier completed images did not improve both errors over a flexible movement model. The five other imaging folders are unused.

## Straight walking and short-range foot motion

The [foot-motion screen](FOOT-MOTION-SCREEN.md) found a small gain from joint orientation with quadratic regression. The nonlinear reference using the six feet alone had lower errors in development. No second-day flies were used.

## Relay patterns in anatomical reconstructions

The [BANC mirror screen](RELAY-DEVELOPMENT.md) asks where the sign balance differs across leg nerves for 71 named descending types. Its [transfer plan](RELAY-PLAN.md) freezes all six coordinates before inspecting the second graph. A value above zero means a more positive balance than expected from that pathway’s unsigned destinations and total sign mix. It does not measure movement or the sign of an actual motor response. The [one anatomical transfer](RELAY-RESULTS.md) passed all seven checks. For 39 of 71 types both errors improved over raw contact counts. The lead over raw contact counts is not secure, because the 95% intervals for both gains include zero. Read the result as a wiring pattern that repeats between two animals.

## Bilateral steering, single cells and spike availability

The [bilateral imaging comparison](PFL3-RESULTS.md) tested one angular-velocity forecast roughly 150 ms ahead against 1,404 prespecified controls. The [locked criterion](PFL3-PLAN.md) failed even though all five flies improved both errors relative to matched motion. The [development history](PFL3-DEVELOPMENT.md) describes how motion, visual history and one-sided optical measurements narrowed the early advantage. The split separates all flies and sessions on each of two dates. This measurement does not test the wiring of a circuit.

The [PFL3 screen](PFL3-SPIKES.md) uses recording dates to separate development fits and checks the effect of replacing current activity with older activity. The spike audit separates the time of a voltage peak from the time it becomes detectable.

## Passive leg position

The [vibration study](VIBRATION-RESULTS.md) measured the 400 Hz voltage component during 200 Hz stimulation. Six of ten held recordings exceeded the largest of five controls. The median margin and phase consistency missed the [locked criteria](VIBRATION-PLAN.md). The [duplicate file warnings](DATA-WARNINGS.md) explain why the pre-treatment arrays cannot count as additional records.

[Whole-cell recordings during repeated tibia movements](PROPRIOCEPTION-SCREEN.md) test whether voltage distinguishes very small angle changes and how well the responses repeat. These experiments use an externally imposed joint angle. They do not measure natural steering. The [repeatability test](PASSIVE-RESULTS.md) failed. Copying the earlier change beat the fitted model. The [decision rule](PASSIVE-PLAN.md) includes a timing shift, controls that move responses between recordings, and a separate comparison once the new response has started. `scripts/toolkit.py leg-voltage` checks saved errors. `--development` uses only the seven earlier recordings.

## Odor responses

[Two retrospective matching screens](ODOR-SCREEN.md) stopped after a stimulus-order baseline beat calcium-based identification in the earlier flies. The result is a warning about designing a decoder. The published study tested a different question.

The [repeat-response test](ODOR-RESULTS.md) failed its [decision rule](ODOR-PLAN.md) after strong same-odor and local optical comparisons. The [screens](ODOR-SCREEN.md) also document why presentation order is essential when evaluating odor identification. `scripts/toolkit.py odor-rank` verifies the completed test using saved errors only.

The [portable test](ODOR-TRANSFER-PLAN.md) [failed on six Campbell recordings](ODOR-TRANSFER-RESULTS.md). The two attempts close this line. The toolkit flag `odor-rank --cross-study` reads the stored comparison and `--development` reruns only source-date folds.

## Descending stimulation and movement

The [five-line study](LEG-DESIGN.md) [failed the planned comparison](LEG-RESULTS.md). It maps bilateral descending types to three right-leg motor pools. The test compares an entire spatial pattern of motion changes across stimulated lines. Its [decision rule](LEG-PLAN.md) requires beating simple movement and direct-drive baselines, the unsigned projection and all shuffled controls. It says nothing about a firing-rate decoder, turning latency or force. `scripts/toolkit.py leg-response` checks saved data and `--development` reruns only the four pilots.

## Completed arm changes

The [Y-maze forecast](MAZE-PLAN.md) compares probabilities at a fixed inward crossing. It uses one physical record per fly and arena. Read the [screens](BEHAVIOR-SCREEN.md) for why another record’s count and the same arm’s prior direction are both important comparisons. `scripts/toolkit.py maze-study --development` requires only the local ShortYy file. Without that flag, the command verifies saved results. Neither option opens a confirmation recording. The [interrupted transfer](MAZE-RESULTS.md) has one completed cohort and no three-file decision.

## Dynamic cord and external recordings

The [frozen steering study](STEERING.md#dynamic-cord-and-frozen-transfer) scores recorded DNa02 activity with fixed settings, recurrence removed, static contrast and a wrong-trial control. The primary model beat zero by 3.09% on RMSE. MAE increased. The 11 flies had been inspected in earlier work. New recordings are needed for independent confirmation.
