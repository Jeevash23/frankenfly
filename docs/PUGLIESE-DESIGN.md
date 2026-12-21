# Pugliese feasibility check

**21 December 2026 · stopped at the design check.** One stimulated pathway was enough to trigger the agreed stopping rule. No joint trajectories, behavioral probabilities or ball outcomes were decoded in this check. No model fit, forecast, null draw, confirmation lock or score was produced.

The intended question was whether the measured wiring predicts the identity and order of responding legs and joints under stimulation better than weight, degree, sign, target and own-pathway controls. A predictor that always gives the same leg order cannot be distinguished here from a pathway-dependent prediction across pathways. A single pathway could support a narrower analysis. The question stays as specified.

## Inventory of the cached member

The local [manifest](../data/recordings/pugliese-downloads.json) identifies the DNg100 member of [Pugliese et al. 2026 data](https://doi.org/10.5281/zenodo.22260924), CC BY 4.0. The decoded file is 5,244,445,455 bytes. Its SHA-256 matched the original download manifest. The script uses 11 design and frame fields, following the authors’ [Anipose notebook](https://github.com/smpuglie/Pugliese_2026/blob/10e7661bf414ba7b4c2edf795cd36d0f878c17c0/notebooks/Anipose%20data%20figures.ipynb). The `fly` field identifies the animal, `flyid` a recording block and `fullfile` a trial. A repeated block at one power means one fly contributes 60 trials and six contribute 48 each.

| Recorded mW label | Flies | Blocks | 5 s stimulation | 0 s control | Trials |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.029 | 7 | 7 | 56 | 28 | 84 |
| 0.086 | 7 | 7 | 56 | 28 | 84 |
| 0.116 | 7 | 8 | 64 | 32 | 96 |
| 0.329 | 7 | 7 | 56 | 28 | 84 |
| **Distinct flies and totals** | **7** | **29** | **232** | **116** | **348** |

There are 1,566,000 frames, 4,500 per trial. All animals are labeled female, headless and on the ball. Every recording uses the same BDN2 line, identified as DNg100 in the authors’ analysis. The four intensity labels correspond to **one** pathway. The paper’s reporting summary explains why its figure omits the intensity near 0.12. We count every trial in the file.

The authors’ separate DNb08 file is an off-ball preparation without FicTrac. The article reports 10 animals in that experiment. Treating those recordings as the missing second arm would mix a different mechanical setting with a different pathway. The second file was not downloaded.

With the optional `data` dependencies and the cached member available, repeat the design inventory from the repository root.

```sh
backend/.venv/bin/python scripts/check_pugliese_design.py
```

## What the four studies already show

1. **[Pugliese et al., Nature](https://doi.org/10.1038/s41586-026-11195-y)** ([full author copy](https://faculty.washington.edu/tuthill/docs/pugliese%20cpg.pdf)). DNg100 drove strong rhythmic motor activity in a simulated screen. Pruning identified a small rhythm-generating circuit with two excitatory and one inhibitory interneuron. The group tested DNg100-driven stepping and DNb08-driven rhythmic movement in headless flies. Figures 2, 4 and 5 and Extended Data Fig. 10 already address stepping frequency, simulated phase relationships, front and middle leg responses, stance counts and relative leg phase. Weakly recruited motor pools and differences between actual stepping and simulated rhythms are discussed explicitly.
2. **[Ning, Zenodo 22970388](https://zenodo.org/records/22970388)** ([manuscript in the tagged source](https://github.com/ningyp1234/rhythm-without-recruitment/blob/v1.1.0/paper/rhythm_without_recruitment_preprint.pdf)). In an audit of 128 saved MANC parameter sets, 51 met the six-leg E1 rhythm criterion. None of those 51 co-modulated the opposing tibia motor pools in any leg. Across two simulated bodies, none of 256 replays cleared the stated distance criterion (Fig. 2). That distinction concerns the tested model ensemble, motor pools and body interfaces.
3. **[Guan et al., arXiv 2609.38665](https://arxiv.org/abs/2609.38665)**. Rewired networks often produced rhythms. Coordination between antagonistic pools was more specific to the measured wiring, especially around the thorax–coxa joint. Reassigning premotor inputs across antagonists impaired it. Their strongest perturbation criterion held in one connectome and the direction agreed in the other. The simulations used two connectomes without a body or sensory feedback (Figs. 2–5).
4. **[Muñoz Arias, arXiv 2611.31644](https://arxiv.org/abs/2611.31644)**. BANC and MaleCNS simulations retained some feeding and joint reflexes under actuator changes. Coordinated walking, stable flight and perturbation correction required engineered components in the tested systems. A closed-loop readout could make a hand-coded behavior look like a wiring effect (Figs. 2–5 and 7).

These papers use different recruitment, joint, time and behavioral criteria. None of them licenses inferring actual joint onset order from simulated rhythmicity alone. The Zenodo and GitHub search also turned up work on [model choices](https://zenodo.org/records/24550418) and [front-leg screen reproducibility](https://zenodo.org/records/24550559). No novelty claim is needed to apply the design stop.
