# Data license for `data/recordings/`

`bristle-downloads.json` identifies the bristle line from [DeAngelis and colleagues, 2020](https://doi.org/10.5061/dryad.nzs7h44nk), [CC0](https://creativecommons.org/publicdomain/zero/1.0/). `maze-downloads.json` records individual members of [Lebovich and colleagues, 2024](https://doi.org/10.5281/zenodo.13352340), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We derived motion, arm histories and prediction errors. Sizes and digests are for decoded members where specified. The original archives and raw arrays are not redistributed.

`pugliese-downloads.json` identifies the DNg100 member from [Pugliese et al. 2026 data](https://doi.org/10.5281/zenodo.22260924), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The metadata inventory groups recordings by animal, power and stimulation length. The raw member stays local.

This folder holds metadata and visual event labels. `downloads.json` records each recorded-fly dataset that Connectarium can compare with (URL, release, size, MD5 and SHA-256 hashes, license and citation). The data files themselves are not redistributed. `scripts/fetch_recording.py` downloads them into the ignored `.cache/recordings/` folder and checks their hashes. Keep raw recordings there: this folder is not ignored by git.

| File | Source | License |
| --- | --- | --- |
| `rayshubskiy2025-a2_d_{08,12,13,14}.mat` (raw data excluded from Git) | Rayshubskiy et al. 2025, Harvard Dataverse [doi:10.7910/DVN/0NCLP1](https://doi.org/10.7910/DVN/0NCLP1), version 1.2 | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| `rayshubskiy2025-a1_a2_d_{01,02,03,04}.mat` (raw data excluded from Git) | Rayshubskiy et al. 2025, Harvard Dataverse [doi:10.7910/DVN/0NCLP1](https://doi.org/10.7910/DVN/0NCLP1), version 1.2 | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| `downloads.json`, `LICENSE.md` | Project metadata | Apache-2.0, with the rest of the project |

CC0 asks for nothing, but please cite the work that produced the data:

- Rayshubskiy A., Holtz S.L., Bates A.S., Vanderbeck Q.X., Serratosa Capdevila L., Rockwell V., Wilson R.I. (2025) Neural circuit mechanisms for steering control in walking *Drosophila*. *eLife* 13:RP102230. [doi:10.7554/eLife.102230](https://doi.org/10.7554/eLife.102230)

## Analysis code

The conversion to firing rates (`detect_spikes`, `firing_rate` and `rayshubskiy_recording` in `backend/src/digitalfly/compare.py`) is adapted from the authors' secondary analysis code, [wilson-lab/rayshubskiy_elife_102230_secondary_analysis_code](https://github.com/wilson-lab/rayshubskiy_elife_102230_secondary_analysis_code), Copyright (c) 2025 Wilson Lab, MIT License. That notice and the MIT permission text are reproduced in [NOTICE](../../NOTICE); see also [docs/ATTRIBUTION.md](../../docs/ATTRIBUTION.md) and the [research guide](../../docs/RESEARCH.md#comparing-with-real-flies).

## Additional checks

`visual-events.json` contains AI visual annotations on excerpts of the CC0 mixed-pair files. Numbers are milliseconds from each indicated integer second of the first acquisition. These are review aids under the project license. No expert labels are implied.

The Collie et al. [DNa02 motion-pulse archive](https://doi.org/10.5281/zenodo.15474938) is [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Cite [Specialized parallel pathways for adaptive control of visual object pursuit](https://doi.org/10.1016/j.neuron.2026.01.001). See `external-downloads.json` for the exact release. The analysis resamples rates and velocity and counts peaks on decimated voltage. Raw data stay outside Git.

The seven `rayshubskiy2025-a2_s_{01,03,04,05,06,07,08}.mat` files are single left DNa02 recordings from the same [Rayshubskiy et al. dataset, version 1.2](https://doi.org/10.7910/DVN/0NCLP1), CC0 1.0. The manifest records both checksums. Analysis excludes stimulation, detects voltage peaks, smooths rates and compares with ball yaw. Raw files remain outside Git.

The eight additional `rayshubskiy2025-a1_s_*` and `rayshubskiy2025-a1_d_*` files are single and bilateral DNa01 recordings from [Harvard Dataverse version 1.2](https://doi.org/10.7910/DVN/0NCLP1), CC0 1.0. See `downloads.json` for file provenance.

The independent walking check uses six angle and ground-contact assets from [NeLy-EPFL NeuroMechFly](https://github.com/NeLy-EPFL/NeuroMechFly/tree/6fdc6212bcf5b71fcd47bca119876c92092c2cd6/data/joint_tracking/walking). See the [repository license](https://github.com/NeLy-EPFL/NeuroMechFly/blob/6fdc6212bcf5b71fcd47bca119876c92092c2cd6/LICENSE) and `gait-downloads.json`. This project extracts tibia pitch, resamples angle traces and replays assumed gains using annotated contacts. The original files are not redistributed.

The four DNa01 archives dated 170516 and 170523 are from Pavan Ramdya, [DNa01 neurons](https://doi.org/10.7910/DVN/ITSOAQ), Harvard Dataverse v1.0, [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). See [Chen, Hermans et al.](https://doi.org/10.1038/s41467-018-06857-z). The comparison extracts registered fluorescence, leg-region video changes and yaw. See `downloads.json` for the selected archives and hashes. Raw archives stay in the ignored cache.

The frame update study adds the second session of each of the same four DNa01 flies (file IDs 3220785, 3220801, 3220811, 3220825) from [Ramdya, DNa01 neurons v1.0](https://doi.org/10.7910/DVN/ITSOAQ), CC0 1.0. The reader extracts registered intensity ratios and silhouette changes before reading the horizontal optical-flow channels. See `downloads.json` for checksums.

### Five-fly joint replay

The `aymanns2022-` and `aymanns002-` files are unmodified trial 001 and trial 002 assets, respectively, from [Brain_only_GAL4_population_data v1.0](https://doi.org/10.7910/DVN/QQMNQK) by Aymanns and colleagues, Harvard Dataverse, CC0 1.0. See [the publication](https://doi.org/10.7554/eLife.81527) and the per-file sizes, original names, locations and hashes in downloads.json. The simulation also uses the separate BANC graph under its own terms.

### Ascending neuron phase replay

`chen2023-*.csv` files come from [Neural and behavior data, v1.0](https://doi.org/10.7910/DVN/MR7CH8) under CC0 1.0. Attribution to [Chen et al., Nature Neuroscience 2023](https://doi.org/10.1038/s41593-023-01281-z). No raw files are committed. See downloads.json for all 51 original names and checksums. The final 26 are the contact study.

### HS voltage, phase and perturbation replays

Fujiwara T., Brotas M. and Chiappe M.E. (2022), [Walking stride modulations in Drosophila HS cells, data and MATLAB analysis codes](https://doi.org/10.5281/zenodo.6365304), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The release is versioned by that specific DOI. See [hs-downloads.json](hs-downloads.json) for Data2.zip and [hs-silencing-downloads.json](hs-silencing-downloads.json) for Data1.zip. Keep the checked archives in the local cache. The replays select subsets of the recordings, align clocks, transform signals, and produce new statistical summaries. Preserve this attribution and indicate changes when sharing derived data. We use original Python routines. No MATLAB code is included.

### External overground recordings

The optional [running, paired and stair comparisons](../../docs/OVERGROUND.md) use three HDF5 files accompanying [Ispizua et al. (2026)](https://doi.org/10.64898/2026.05.03.722293). We did not find a dataset redistribution license on the authors’ public folder. These are local inputs only. No original or transformed tracks are included in the project or its download manifests. The [running protocol](../../docs/OVERGROUND-PLAN.md) and [travel protocol](../../docs/TRAVEL-PLAN.md) record release details, names, sizes and SHA-256 checksums. The loader checks the exact files before reading data.

### Wind-tunnel behavior

`arena-downloads.json` describes two raw MATLAB files inside the public [Nagel, Gattuso, van Hassel and Freed release](https://doi.org/10.5281/zenodo.15047774), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See [Gattuso et al., PNAS 2025](https://doi.org/10.1073/pnas.2407626122). The downloader reads only the specified compressed byte ranges. The upstream ZIP MD5 value is metadata. Checks apply to each member before and after decompression. We derive speed, angular-velocity histories, forecast errors and session contrasts from the two no-light conditions. Neither raw file is in git.

The same [release](https://doi.org/10.5281/zenodo.15047774) and CC BY 4.0 license apply to the two empty-driver GtACR control files in `direction-downloads.json`. We use the no-light conditions for a separate comparison of turn direction, conditional spread and speed bands. Both manifests retain the original names, byte coordinates, source archive identity, sizes and hashes.

### Group interaction videos

[Augmented MABe 2022 fly behavior data, version 3.0](https://doi.org/10.57967/hf/9656) by Kristin Branson, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Alice Robie and Katie Schretter collected the data. Robie, Adam Taylor and Branson processed the video tracks. See the [dataset card](https://huggingface.co/datasets/kristinbranson/FlyMABe2022/tree/c705992fbdd74988f0bf7f40fe82fdd8a9731237) and [byte manifest](social-downloads.json). The two public test splits supply coordinates from ten keypoints, frame numbers, trajectory IDs and video names. The [follow-up manifest](consistency-downloads.json) selects the same columns of the testtrain archive for a further evaluation. The [arena manifest](scene-downloads.json) selects those columns in the ten-slot usertrain archive to evaluate the effect of location and heading. No release labels for behavior are used. The provider split names do not indicate that we trained a model on those recordings. We derive body-relative geometry, estimates of support, speed and rotation, simulated forecasts and video-level contrasts. The archive SHA-256 values identify the upstream objects. We download selected uncompressed ranges and verify their individual hashes. No raw poses are committed.

### DopaMeander and MDN voltage

Liessem, Dahlhoff, Mukthar Iqbal et al. (2026), [Control of walking direction by descending and dopaminergic neurons in Drosophila](https://doi.org/10.1016/j.cub.2026.06.045). [Figshare release 1](https://doi.org/10.6084/m9.figshare.29625239.v1), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) per the [version DOI registration](https://api.datacite.org/dois/10.6084/m9.figshare.29625239.v1). See the [manifest](voltage-downloads.json). We select the two walking CSVs, retain only their DEFLATE streams locally, bin the voltage and motion data and derive event estimates, matched comparisons and predictions. Whole-archive MD5 values identify the upstream release. We verify both the compressed payload and the expanded CSV. No MATLAB code or raw data is committed.

### Native scans and treadmill sessions

[Brain_only_GAL4_population_data, version 1.0](https://doi.org/10.7910/DVN/QQMNQK), Aymanns, Chen and Ramdya (2022), Harvard Dataverse, [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). Trials 003, 004 and 005 of Fly1 through Fly5. The [input list](native-inputs.json) identifies the original scan, pose, region and orientation files and two byte ranges per camera-rate ROI file. The ranges contain camera timestamps and the first warped fluorescence series for alignment checks. The [outcome list](native-targets.json) identifies the original FicTrac files. The local analysis extracts numeric arrays, aligns the two clocks, summarizes population and leg activity and computes signed forecasts and distributions. [Publication](https://doi.org/10.7554/eLife.81527). The simulated motor response also uses the [BANC graph](../banc/LICENSE.md).

### Serotonergic activity and motion

Clare Howard, Chin-Lin Chen, Tanya Tabachnik, Rick Hormigo, Pavan Ramdya and Richard Mann (2019), [Serotonergic modulation of walking in Drosophila](https://doi.org/10.5281/zenodo.3497587), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See [the article](https://doi.org/10.1016/j.cub.2019.10.042). The [manifest](serotonin-downloads.json) locates 37 functional imaging dictionaries by their compressed byte ranges in Code_Data.zip. Keep the checked members compressed and outside version control. The analysis reads numeric velocity, synchronized time, green and red fluorescence. It converts rotations/s to degrees/s and produces guarded histories, optical changes, predictions and paired statistics. The investigators' processing code informed units and smoothing checks. We do not distribute it. Preserve attribution, the license and a description of changes with any derived exports.

### Ball motion in darkness

[Brezovec, Luke, Andrew Berger, Shaul Druckmann and Thomas Clandinin (2024), Mapping the Neural Dynamics of Locomotion across the Drosophila Brain](https://doi.org/10.48324/dandi.000727/0.240106.0043). DANDI 000727, version 0.240106.0043, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [file manifest](ball-downloads.json) identifies a public byte interval per NWB asset, its original size, range hash, HDF5 block offsets relative to the interval and SHA-256 of each unscaled decoded channel (row-major little-endian double precision). We extract four FicTrac columns or column groups, convert position to millimeters, compute heading changes, estimate uncertainty and compare forecasts. No imaging data are used. The advertised sampling rate comes from the [NWB conversion](https://catalystneuro.com/nwb-conversions/thomas-clandinin/).

`leg-downloads.json` records the two original CSV indexes and 33 local video-free archives from [Braun et al.](https://doi.org/10.7910/DVN/6IL0X3), version 1.0, [CC0](https://creativecommons.org/publicdomain/zero/1.0/). `leg-selection.json` identifies the 29 reserved flies and candidate sessions. We use only supported headless trials in the analysis and derive speed changes relative to a thoracic landmark. No archived tables are redistributed.

`odor-downloads.json` records the [Chan et al. release](https://doi.org/10.5281/zenodo.21821328). The imaging traces are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The source archive containing the stimulus table is GPL v3 or later. `odor-dates.json` separates dates chosen from the public metadata before opening the traces. Our summaries derive similarities and assignment errors. No shared arrays or upstream software are committed.

`agrawal-steps.json` records the single extended-start ramp-and-hold file in [Agrawal et al., 2020](https://doi.org/10.5281/zenodo.4307018), released under [CC0](https://creativecommons.org/publicdomain/zero/1.0/). See the [paper](https://elifesciences.org/articles/60299) and [authors’ analysis](https://github.com/sagrawal/InterneuronAnalysis). This inventory contains identifiers, shapes, checksums and the recording split. Raw voltage, camera timing and joint traces remain in the local cache.

## Paired leg vibration and voltage

`agrawal-vibration.json` lists the 0.1 µm 10Bα vibration member of [Agrawal et al., 2020](https://doi.org/10.5281/zenodo.4307018), released under [CC0](https://creativecommons.org/publicdomain/zero/1.0/). The [paper](https://elifesciences.org/articles/60299) and [source code](https://github.com/sagrawal/InterneuronAnalysis) describe the apparatus and original analyses. Only metadata, offsets, the split and checksums are included. Voltage and internal monitor samples stay local.

## PFL3 electrophysiology and bilateral imaging

[The data deposit](https://zenodo.org/records/10145317) for [Mussells Pires et al.](https://doi.org/10.1038/s41586-023-07006-3) is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The original processing is documented in the [Maimon Lab repository](https://github.com/MaimonLab/Converting_allo_goal_to_ego_steering). `pfl3-timing.json` lists two early original recordings and their downsampled tables. `pfl3-imaging.json` lists the 18 paired imaging sessions, their date split, and file identities. These inventories record byte ranges, sizes and hashes. The numeric traces remain in the local cache. Sequence checks, finite-delay detection, history features and forecasts are analyses by this project.

`haustein-downloads.json` identifies the 12 development clips from [Haustein et al.](https://doi.org/10.3389/fbioe.2024.1357598), [Harvard Dataverse v1](https://doi.org/10.7910/DVN/BBNPYX), [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). The local screen derives displacement targets and segment directions from their body coordinates.
