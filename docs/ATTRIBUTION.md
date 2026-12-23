# Upstream attribution

[Siliciano et al. (2026)](https://doi.org/10.1038/s41586-026-10827-7) describe the [Ruta laboratory navigation data](https://zenodo.org/records/20751812) released under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [timing analysis](PLUME-PILOT.md) uses two [unchanged HDF5 files](../data/recordings/plume-clock.json) from the first imaging fly. The reconstructed image times, exposure estimates, movement predictions and summaries are derived here.

[Phelps et al. (2021)](https://doi.org/10.1016/j.cell.2020.12.013) and [Azevedo et al. (2024)](https://doi.org/10.1038/s41586-024-07389-x) describe the female adult nerve cord (FANC). We used three [CAVE v1816 annotation tables](../data/fanc/LICENSE.md) under CC BY 4.0 to check which labels were available.

[Berg, Beckett, Costa, Schlegel et al. (2026)](https://doi.org/10.1016/j.cell.2026.08.015) and the Janelia FlyEM, Cambridge Drosophila Connectomics and Google teams released [MaleCNS v1.0](https://male-cns.janelia.org/download/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [relay comparison](RELAY-PLAN.md) uses these data and [BANC v888](../data/banc/LICENSE.md) to derive relative leg-nerve profiles, with no matched interneuron IDs. See [selection and changes](../data/malecns/LICENSE.md).

[Haustein et al. (2024)](https://doi.org/10.3389/fbioe.2024.1357598) released [400 Hz body-relative leg coordinates](https://doi.org/10.7910/DVN/BBNPYX) under CC0 1.0. The development screen uses only the [twelve earlier bouts](../data/recordings/haustein-downloads.json) to derive time-ordered movement features and future displacement errors.

[Chan, Kalle Kossio and Tavosanis](https://doi.org/10.1016/j.celrep.2026.117911) shared [mushroom body imaging and analysis](https://doi.org/10.5281/zenodo.21821328). The traces are CC BY 4.0. The authors’ code is GPL v3 or later. We used the stimulus metadata, read the published methods and wrote an independent reader and comparison. See [the screening record](ODOR-SCREEN.md).

[Braun et al., 2024](https://doi.org/10.1038/s41586-024-07523-9) shared [headless-fly tracking tables and experimental design](https://doi.org/10.7910/DVN/6IL0X3) under CC0. We calculate guarded changes in speed at right-leg landmarks and compare them with modeled motor drive. The [BANC version 3.0 release](https://doi.org/10.7910/DVN/7WTH1N) includes the corresponding cell annotations, connections and reviewed FAFB matches under CC BY 4.0. See [the design](LEG-DESIGN.md) and [BANC attribution](../data/banc/LICENSE.md).

[DeAngelis, Zavatone-Veth, Gonzalez-Suarez and Clark, 2020](https://doi.org/10.7554/eLife.54183) provided [bristle stimulation data](https://doi.org/10.5061/dryad.nzs7h44nk), CC0. [Lebovich and colleagues, 2024](https://doi.org/10.1101/2024.09.04.611038) provided [Y-maze trajectories](https://doi.org/10.5281/zenodo.13352340), CC BY 4.0. We calculated new grouped prediction errors and counts. [Screening notes](BEHAVIOR-SCREEN.md) describe the changes. All analysis code here was written independently.

[Pugliese et al., 2026](https://doi.org/10.1038/s41586-026-11195-y) provided [the DNg100 dataset](https://doi.org/10.5281/zenodo.22260924) under CC BY 4.0. The [design inventory](PUGLIESE-DESIGN.md) derives only trial, stimulus and recording counts. See [their analysis code](https://github.com/smpuglie/Pugliese_2026) for the sampling units.

- **NeLy-EPFL FlyGym / NeuroMechFly 2.1.0**, Apache License 2.0. [Source and authors](https://github.com/NeLy-EPFL/flygym/tree/v2.1.0). [Local license](FLYGYM-LICENSE.txt). The body construction, reset posture and upstream controller usage in `scripts/smoke_flygym.py` and `backend/src/digitalfly/simulation/engines.py` follow [tutorial 4d](https://neuromechfly.org/tutorials/4d_turning_controller/). This project changes the ground colors and camera for display; the standard body/controller remains upstream code. Package-distributed meshes/data keep their package license and attribution. Nothing is redistributed here outside the normal installed package.
- **MuJoCo**, accessed through its installed package and FlyGym; retains its upstream license. [Official source](https://github.com/google-deepmind/mujoco).
- **Instrument Serif**, **Instrument Sans** and **IBM Plex Mono**, served from this computer (`frontend/src/fonts/`), SIL Open Font License. [Instrument Serif license](INSTRUMENT-SERIF-LICENSE.txt), [Instrument Sans license](INSTRUMENT-SANS-LICENSE.txt), [IBM Plex Mono license](IBM-PLEX-MONO-LICENSE.txt).
- **Paintings and drawings** in `frontend/src/art/`: the meadow, the fruit fly, the larva, the worm and the human brain, each with a night version, and the pen-and-ink plates. They were made for this project (then called DigitalFly) and its author's website in November and December 2026 with an image generation model, then trimmed and paired by script. They are illustrations, not data. The red of the fly's eyes and of the larva's brain is a design choice and is not drawn to scale.
- **Lucide icons**, from the installed `lucide-react` package (ISC). React, Vite and other packages retain their package licenses; versions and integrity hashes are in the frontend lockfile.

The engineered model's neural matrices, the sensor approximation, interface, worker and application code are custom engineered components. No biological neural identities or connectome weights are attributed to them. `fast_turning_controller` and `ContactForces` in `backend/src/digitalfly/simulation/engines.py` re-implement FlyGym 2.1.0's `HybridController.step`, `HybridTurningController.step` and `Simulation.get_bodysegment_contact_forces` (Apache-2.0) with precomputed lookups and the same arithmetic.

Code adapted from other projects is listed, with its copyright and license notices, in [NOTICE](../NOTICE).


## Anatomical samples added in v0.2

MaleCNS v1.0 reconstructions: FlyEM/Janelia, Cambridge, MRC LMB and Google, CC BY 4.0. Female FAFB/FlyWire reconstructions: FlyWire Consortium and original imaging/reconstruction authors, via the Bates/Lee lab compilation; public-release terms CC BY-NC 4.0. Cross-matched cell identities: authors' `flyconnectome/2025malecns` mapping (Berg et al. 2025; the repository states no license).

The navis-flybrains surface assets retain their upstream GPL-3.0 distribution notice at `data/atlas/sources/flybrains-LICENSE`. Original dataset attribution remains applicable. Every retained download has a URL, size and SHA-256 in `data/atlas/downloads.json`. `data/atlas/female.json` and `male.json` each combine simplified skeletons (CC BY-NC 4.0 or CC BY 4.0) with simplified GPL-3.0 surfaces in one file. The license of every data file, and what the combined files mean for redistribution, are in [data/atlas/LICENSE.md](../data/atlas/LICENSE.md); none of it is covered by the project's Apache-2.0 license. See [full source and license details](RESEARCH.md#licensing-and-attribution).

## Connectome data added in v0.3

`data/circuits/fafb783-dna02.json` (and, from v0.4, `fafb783-steering.json` and any circuit you build) is derived from FlyWire FAFB v783: the FlyWire Consortium's reconstruction (Dorkenwald et al. 2024, *Nature*) and annotations (Schlegel et al. 2024, *Nature*), neurotransmitter predictions by Eckstein et al. (2024, *Cell*), the Bates/Lee lab's harmonized metadata compilation ([sjcabs/fly_connectome_data_tutorial](https://github.com/sjcabs/fly_connectome_data_tutorial), code MIT) and the v783 connectivity table published with Shiu et al. (2024, *Nature*; [philshiu/Drosophila_brain_model](https://github.com/philshiu/Drosophila_brain_model), code MIT). Only their data is used, not their code. The data is CC BY-NC 4.0, for non-commercial use only. The sign rule for acetylcholine, GABA and glutamate follows Shiu et al.; the DNa02 steering direction follows Rayshubskiy et al. (2025, *eLife* 13:RP102230). Sources, sizes and hashes are in `data/circuits/downloads.json`; licensing in [data/circuits/LICENSE.md](../data/circuits/LICENSE.md).

## Spiking dynamics added in v0.4

The spiking dynamics in `backend/src/digitalfly/neural/connectome.py` re-implement in NumPy the leaky integrate-and-fire model, constants and Brian2 update order of Shiu et al.'s `model.py` ([philshiu/Drosophila_brain_model](https://github.com/philshiu/Drosophila_brain_model), Copyright (c) 2023 Philip Shiu and Nico Spiller, MIT). The notice is in [NOTICE](../NOTICE). Brian2 itself is not used.

## FlyVis eyes added in v0.5

- **FlyVis 1.2.0** (Lappalainen et al. 2024, *Nature* 634:1132–1140, [doi:10.1038/s41586-024-07939-3](https://doi.org/10.1038/s41586-024-07939-3)), MIT License, Copyright (c) 2023 Janne K. Lappalainen, Fabian D. Tschopp, Mason McGill, Jakob H. Macke, Srinivas C. Turaga. Checked in the `license` file of the 1.2.0 source distribution on PyPI and its "MIT License" classifier. It is an optional install (`backend/requirements-vision.lock`) and is not redistributed here. `backend/src/digitalfly/vision/flyvis_eyes.py` calls its API; it copies none of its code. FlyVis's own optic-lobe connectivity (from the FIB-25 and FIB-19 medulla reconstructions) ships inside the FlyVis package under FlyVis's terms.
- **FlyVis pretrained networks.** `scripts/fetch_flyvis.py` downloads the 50 networks (3,417,042 bytes, SHA-256 checked against the value FlyVis's own downloader expects) from the archive the FlyVis authors publish, into the ignored `.cache/flyvis/`. The archive carries no license file of its own, and FlyVis's documentation names no separate terms for it; Connectarium treats the networks as covered by FlyVis's MIT license. **To verify** with the FlyVis authors before redistributing the networks; Connectarium does not redistribute them.
- **PyTorch and torchvision** (BSD-style licenses) come with the optional vision lock; they are not redistributed.
- **Column mapping.** The anchored affine fit that matches FlyGym ommatidia to FlyVis columns follows FlyGym 1.x's `RetinaMapper` (Apache-2.0). The eye-orientation check follows Maisak et al. (2013, *Nature* 500:212–216).
- **FlyVis bridges** (`data/circuits/*.flyvis.json`) are FlyWire v783 synapse counts, CC BY-NC 4.0, non-commercial; see [data/circuits/LICENSE.md](../data/circuits/LICENSE.md).

## Larval connectome added after v0.7

- **Data.** The brain connectome of the first-instar *Drosophila* larva, Winding et al. 2023 (*Science* 379:eadd9330, [doi:10.1126/science.add9330](https://doi.org/10.1126/science.add9330)), supplementary Data S1 (adjacency matrices) and S2 (neuron pairs and cell types) of the author manuscript on Europe PMC ([PMC7614541](https://europepmc.org/article/PMC/PMC7614541)), CC BY 4.0. `scripts/import_connectome.py fetch larva-winding2023` downloads them into the ignored `.cache/connectomes/` and checks their hashes. They are not redistributed. Sources, sizes and hashes are in `data/connectomes/downloads.json`, licensing in [data/connectomes/LICENSE.md](../data/connectomes/LICENSE.md).
- **Transmitters for the signed larva.** `data/connectomes/tables/larva-winding2023-transmitters.csv` is the project's compilation of transmitter identities published by Eichler et al. 2017 (*Nature* 548:175), Saumweber et al. 2018 (*Nature Communications* 9:1104), Eschbach et al. 2020 (*Nature Neuroscience* 23:544), Berck et al. 2016 (*eLife* 5:e14859), Larderet et al. 2017 (*eLife* 6:e28387) and Python and Stocker 2002 (*J. Comp. Neurol.* 453:157). The sign rule cites Rohrbough and Broadie 2002 (*J. Neurophysiol.* 88:847) and Liu and Wilson 2013 (*PNAS* 110:10294). Skeleton IDs of unnamed antennal-lobe neurons were matched by neuron names in the public L1EM CATMAID of Virtual Fly Brain.
- **Cross-check.** Netzschleuder's `fly_larva` network (T. P. Peixoto, [networks.skewed.de](https://networks.skewed.de/net/fly_larva)) carries the same counts and was used only to check the import. It is not downloaded by Connectarium.

## *C. elegans* connectome added after v0.7

- **Data.** Dataset 8 (a young adult hermaphrodite's nerve ring and ventral ganglion) of Witvliet et al. 2021 (*Nature* 596:257, [doi:10.1038/s41586-021-03778-8](https://doi.org/10.1038/s41586-021-03778-8)), from the synapse tables deposited on BossDB ([bossdb.org/project/witvliet2020](https://bossdb.org/project/witvliet2020), dataset [doi:10.60533/BOSS-2020-FQI7](https://doi.org/10.60533/BOSS-2020-FQI7)), CC BY 4.0. `scripts/import_connectome.py fetch celegans-witvliet2021` downloads them into the ignored `.cache/connectomes/` and checks their hash. They are not redistributed.
- **Neuron classes and transmitters.** Compiled from Supplementary File 2 of Wang et al. 2024 (*eLife* 13:RP95402, [doi:10.7554/eLife.95402](https://doi.org/10.7554/eLife.95402), CC BY 4.0) into `data/connectomes/tables/`. The sign rule cites Brockie et al. 2001 (*J. Neurosci.* 21:1510), Hart et al. 1995 (*Nature* 378:82), Maricq et al. 1995 (*Nature* 378:78), Chalasani et al. 2007 (*Nature* 450:63), Chalasani et al. 2010 (*Nat. Neurosci.* 13:615) and Fenyves et al. 2020 (*PLoS Comput. Biol.* 16:e1007974). The touch-circuit comparison cites Chalfie et al. 1985 (*J. Neurosci.* 5:956).

## Human cortical connectome added after v0.7

- **Data.** The 68-region group consensus structural connectome of Shafiei et al. 2020 (*Biological Psychiatry* 87:727, [doi:10.1016/j.biopsych.2019.09.031](https://doi.org/10.1016/j.biopsych.2019.09.031)), Zenodo record [doi:10.5281/zenodo.3067849](https://doi.org/10.5281/zenodo.3067849), CC BY 4.0, built from the 70 participants of Griffa, Alemán-Gómez and Hagmann 2019 (Zenodo [doi:10.5281/zenodo.2872624](https://doi.org/10.5281/zenodo.2872624), CC BY 4.0). `scripts/import_connectome.py fetch human-shafiei2019-dk68` downloads it into the ignored `.cache/connectomes/` and checks its hash. It is not redistributed.
- **Methods cited.** Fibre density after Hagmann et al. 2008 (*PLoS Biology* 6:e159), the consensus rule of Betzel et al. 2019 (*Network Neuroscience* 3:475), the walk sum of Katz 1953 and communicability of Estrada and Hatano 2008, linear models of Honey et al. 2009 and Abdelnour et al. 2014, and the null-model literature of Váša and Mišić 2022 and Rubinov and Sporns 2011. No code was taken from any of them.
- **Region positions.** The 68 region coordinates in the same Zenodo record and file (`LauConsensus.Matrices{1,4}`, CC BY 4.0), read by the same recipe. The record gives no unit, and millimetres are assumed from their scale.
- **Null families for region graphs.** `strength-sa` follows the simulated-annealing algorithm of Milisav, Bazinet, Betzel and Mišić 2025 (*Nature Computational Science* 5:48, [doi:10.1038/s43588-024-00735-z](https://doi.org/10.1038/s43588-024-00735-z)) and `geometry` the length-preserving null of Betzel and Bassett 2018 (*PNAS* 115:E4880, [doi:10.1073/pnas.1720186115](https://doi.org/10.1073/pnas.1720186115)), both as implemented in netneurotools (Network Neuroscience Lab, BSD 3-Clause, [github.com/netneurolab/netneurotools](https://github.com/netneurolab/netneurotools)). The algorithms were rewritten for this project, and the notice is in [NOTICE](../NOTICE).

## Recorded-fly comparison added in v0.5

- **Data.** Four paired DNa02 recordings (flies 08, 12, 13 and 14) and four same-side DNa02/DNa01 recordings (flies 01–04) from Rayshubskiy et al. 2025 (*eLife* 13:RP102230, [doi:10.7554/eLife.102230](https://doi.org/10.7554/eLife.102230)), Harvard Dataverse [doi:10.7910/DVN/0NCLP1](https://doi.org/10.7910/DVN/0NCLP1), CC0 1.0. `scripts/fetch_recording.py` downloads the selected file into the ignored `.cache/recordings/` directory. Raw recordings stay local. See [data/recordings/LICENSE.md](../data/recordings/LICENSE.md).
- **Code.** The reference check in `digitalfly.steering.reference_voltage` follows the Wilson Lab MIT-licensed processing code and the [import notebook](https://github.com/wilson-lab/rayshubskiy_elife_102230_secondary_analysis_code/blob/main/import_preprocess_data.ipynb) identifies the channels. `detect_spikes`, `firing_rate` and `rayshubskiy_recording` in `backend/src/digitalfly/compare.py` are adapted from the authors' secondary analysis code ([wilson-lab/rayshubskiy_elife_102230_secondary_analysis_code](https://github.com/wilson-lab/rayshubskiy_elife_102230_secondary_analysis_code), Copyright (c) 2025 Wilson Lab, MIT). The notice is in [NOTICE](../NOTICE).

## Steering validation

- Bates, Phelps, Kim, Yang et al. [BANC publication data](https://doi.org/10.7910/DVN/7WTH1N), CC BY 4.0. Derived bilateral pooling weights and leg pathway scores use v888 metadata and the v3 edge list. [License and changes](../data/banc/LICENSE.md).
- Collie et al. [motion-pulse data](https://doi.org/10.5281/zenodo.15474938), CC BY 4.0. The direction convention follows the [authors' preprocessing](https://github.com/wilson-lab/CollieWilson/blob/65d72773121ffe148b56b8ba4f594a7a51c51789/Data_Analysis_Code/pipelines/preprocess_motionpulse.m#L102-L130). [License and changes](../data/recordings/LICENSE.md).

### Simultaneous DNa01 recordings

Ramdya, Pavan (2018). [DNa01 neurons](https://doi.org/10.7910/DVN/ITSOAQ), Harvard Dataverse v1.0, CC0 1.0. [Chen, Hermans et al., Nature Communications](https://doi.org/10.1038/s41467-018-06857-z). See [recording provenance](../data/recordings/LICENSE.md) and the authors' [sensor calibration and timing methods](https://github.com/NeLy-EPFL/Imaging-Drosophila-VNC-and-CC/blob/3802aa8d48765fdcb11ef45f109f627ec6b84037/ROI_selection/P4-Alignment.py). Our ROI tracker, video proxy and offline scoring implementation are independent.

The [DNa01 update test](STEERING.md#dna01-updates-and-movement-confidence) uses first and second sessions from the same four flies in that archive. The log-ratio differences and video movement gate are engineered model inputs.

### Joint and population replay

Aymanns F, Chen C-L and Ramdya P (2022), [eLife 11:e81527](https://doi.org/10.7554/eLife.81527). [Brain_only_GAL4_population_data v1.0](https://doi.org/10.7910/DVN/QQMNQK), Harvard Dataverse, CC0 1.0. Trial 001 of all five flies. We read the authors' camera-aligned fluorescence, region centers, processed leg pose, FicTrac settings and rotation files. See the [authors' preprocessing](https://github.com/NeLy-EPFL/DN_population_analysis/tree/2374d51722612d3250b1ac81feeedd65e13ab330) and [joint plan](JOINT-PLAN.md) for assumptions. The angular readout and feedback are engineered.

### Sensory and phase replay

[Chen et al. 2023](https://doi.org/10.1038/s41593-023-01281-z), [Neural and behavior data v1.0](https://doi.org/10.7910/DVN/MR7CH8), Harvard Dataverse, CC0. We follow the pair lists and optical flow units from the authors' [analysis scripts](https://github.com/NeLy-EPFL/Ascending_neuron_screen_analysis_pipeline/tree/1dd7cbdc347f5484e22ff4ab1a5f4f132b397c76/scripts_for_public). The BANC v888 v3 derivative is credited in [the cord license](../data/banc/LICENSE.md). The sensory design draws on [proprioceptor tuning](https://pmc.ncbi.nlm.nih.gov/articles/PMC6481666/), [movement-dependent inhibition](https://doi.org/10.1038/s41586-025-09554-2) and [lateral stride changes](https://doi.org/10.1016/j.cell.2024.08.033). The model's specific kinetics and motor signs are assumptions.

The muscle replay adds eleven paired lines from the same CC0 dataset. Its effective muscle parameters, gait-averaged forces and neural extrapolator are assumed. The selective suppression of movement feedback follows the qualitative finding of [Dallmann et al.](https://doi.org/10.1038/s41586-025-09554-2). The added gain and kinetics have no claim to direct physiological calibration.

### Contact and sensory replays

The [contact study](FOOTHOLD.md) uses all remaining Chen lines and the camera poses, settings and rotations from trial 002 of all five Aymanns flies under the same CC0 terms as above. We interpret the pose conventions using [df3dPostProcessing](https://github.com/NeLy-EPFL/df3dPostProcessing) and check support against [NeuroMechFly annotations](https://github.com/NeLy-EPFL/NeuroMechFly/tree/6fdc6212bcf5b71fcd47bca119876c92092c2cd6/data/joint_tracking/walking). BANC v888 is credited in the [cord license](../data/banc/LICENSE.md). Activation times are model assumptions informed by [Azevedo et al.](https://doi.org/10.7554/eLife.56754).

The [HS analysis](STRIDE.md) uses [Fujiwara, Brotas and Chiappe, Neuron (2022)](https://doi.org/10.1016/j.neuron.2022.04.008). Their [Zenodo release](https://doi.org/10.5281/zenodo.6365304) is [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We re-bin stride phases, compute voltage and leg contrasts, realign recorded events and evaluate new forecasts and controls. See the [recording license](../data/recordings/LICENSE.md) for the original archive names and checksums.

### Local 3D walking tracks

[Ispizua et al. (2026), Whole-body 3D kinematics of freely behaving Drosophila](https://doi.org/10.64898/2026.05.03.722293), preprint. The [authors’ archive](https://drive.google.com/drive/folders/1flBiyFmJYWPA6EIN4Xoh_2Lc5VT2_AoV?usp=sharing) and [processing repository](https://github.com/elliottabe/3d_tracking_dataset/tree/d346fcc50bc67e41ef57f98a44c0f53bebb2ab8f) supply the original coordinate conventions for the [overground analysis](OVERGROUND.md). We use independent code for body coordinates, contacts, signed forecasts, speed and heading measurements. Source files remain local. The download did not identify a dataset redistribution license.

### Wind-tunnel locomotion

[Gattuso et al., PNAS 2025](https://doi.org/10.1073/pnas.2407626122). The [Nagel, Gattuso, van Hassel and Freed data release](https://doi.org/10.5281/zenodo.15047774) uses [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We extracted the four empty-driver control files and derived histories, angle increments, error scores, speed comparisons and trial-conditioned direction statistics from the no-light trials. [Original MATLAB code](https://github.com/nagellab/Gattusoetal2025/tree/c72b9e31ecd5df22749b7ca76ba89cafed7239ad) informed naming, units and speed bands. The Python forecasts and tests are additional analyses. See [recording metadata](../data/recordings/LICENSE.md), [persistence](PERSISTENCE.md) and [turn direction](DIRECTION.md).

### Social behavior

The [group-video test](SOCIAL.md), [travel consistency test](CONSISTENCY.md) and [arena test](SCENE.md) use Kristin Branson's [FlyMABe2022 v3](https://doi.org/10.57967/hf/9656), collected by Alice Robie and Katie Schretter and processed by Robie, Adam Taylor and Branson. The [license and changes](../data/recordings/LICENSE.md#group-interaction-videos) cover extraction of landmarks in all four splits and our derived forecasts. Both FlyMABe and the separate BANC graph are CC BY 4.0.

### Walking voltage

The [voltage study](VOLTAGE.md) uses [Liessem et al. (2026)](https://doi.org/10.1016/j.cub.2026.06.045), [Figshare release 1](https://doi.org/10.6084/m9.figshare.29625239.v1), CC BY 4.0. See [license and transformations](../data/recordings/LICENSE.md#dopameander-and-mdn-voltage). We used the investigators' walking analysis scripts to identify units. The Python event counter, comparisons and forecasts are our own.

### Treadmill neural timing

The [native timing study](NATIVE.md) derives population signals, foot movements, angular velocities and forecast comparisons from [Aymanns, Chen and Ramdya (2022)](https://doi.org/10.7554/eLife.81527), [Harvard Dataverse v1.0](https://doi.org/10.7910/DVN/QQMNQK), CC0. See [recording details](../data/recordings/LICENSE.md#native-scans-and-treadmill-sessions). The source images do not identify the simulated DNa01 and DNa02 pathways.

### Walking and optical control

[Howard and colleagues](https://doi.org/10.1016/j.cub.2019.10.042) provided green activity, red fluorescence and ball velocities in [Zenodo 3497587](https://doi.org/10.5281/zenodo.3497587), CC BY 4.0. The [timing plan](SEROTONIN-PLAN.md) accounts for the published processing window. See [the authors and transformations](../data/recordings/LICENSE.md#serotonergic-activity-and-motion).

### Treadmill motion in the dark

The [speed transfer test](BALL-PLAN.md) uses four FicTrac fields from [Brezovec, Berger, Druckmann and Clandinin, DANDI 000727](https://doi.org/10.48324/dandi.000727/0.240106.0043) under CC BY 4.0. See [the source and changes](../data/recordings/LICENSE.md#ball-motion-in-darkness). The ball motion controls come from a separate tracking system from the arena landmarks.
