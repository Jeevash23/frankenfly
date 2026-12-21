# Presentation order is a strong shortcut when matching hidden odor names

**Exploration only · 21 December 2026.** This is a limitation of our proposed decoding task. The published study asks a different question. We stopped the two name-matching screens without testing them on any reserved fly.

## Data and prior work

[Chan, Kalle Kossio and Tavosanis](https://doi.org/10.1016/j.celrep.2026.117911) studied functional responses of Kenyon cells in the fly mushroom body, along with biased projection neuron inputs. Their classifiers hold out odors and mix responses across repetitions. Their work specifically addresses grouping food odors. [Murthy et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC2654402/) examined stereotypy in individual neurons. [Earlier population work](https://pmc.ncbi.nlm.nih.gov/articles/PMC9949042/) already reports that relationships between odors can be similar across flies, using comparisons of correlation distances, ranks and shuffled labels. We do not claim the discovery of that effect.

Before acquiring the [trace archive](https://doi.org/10.5281/zenodo.21821328) we separated the 11 animals from 2022–23 and the nine animals from 2024–25 by filename. See the [partition](../data/recordings/odor-dates.json) and [checksums](../data/recordings/odor-downloads.json). The archive directory, trial order, labels, shape, dtype, dimensions, headers and integrity checks were available for both sets. Only earlier years contributed responses to these screens. There are three restricted driver groups and one broader driver. No correspondence of individual cells across flies is assumed.

## Processing and timing

We read the authors’ registration, trace and figure code. Their image transformations operate spatially within frames, with shared reference images and aligned ROIs. The archived fluorescence is a spatial mean. The shared extraction code shows no centered temporal convolution of the output traces. This cannot establish that raw photon counts are independent or that registration is causal. Before measuring odor responses, we checked short-lag correlations in the first 17 pre-stimulus frames. Each trace was centered and divided by the standard deviation of its first differences, omitting unusable traces. Values below are averages over development flies.

| ROI | Lag 1 | Lag 1 of differences | After a three-frame centered mean | Lag 1 of differences after that mean |
| --- | ---: | ---: | ---: | ---: |
| Cell body | 0.131 | −0.405 | 0.691 | 0.158 |
| Local neuropil | 0.171 | −0.250 | 0.718 | 0.203 |

The traces lack the strong continuity of the deliberately smoothed comparison. In a separate alignment check the mean fractional signal was already 0.037 at the last nominal pre-onset frame, versus 0.302 at onset. Use these data only for retrospective comparisons. Actual NPZ headers and extraction code give **20 frames before and 9 from onset**. The similarly named fields in the general metadata file do not describe the extracted windows. The authors’ normalization routine uses an inclusive slice through frame 20. We compared an implementation based on that convention against guarded windows ending the baseline four frames before onset and measuring frames +1 through +5. There is no contemporaneous body-motion trace in the shared arrays. Neuropil is the local signal around each ROI and can include other neural activity. Neither it nor baseline fluctuations are measured body motion.

## 13 · Identify two same-category stimuli

We hid which response belonged to which of two named odors within one published group. For each name, the other odors supply labeled reference responses. Compare the difference of the two rows of similarities to the corresponding difference in the mean matrix from **other recording dates**. Leave both test columns out. The sign of the inner product selects one of the two assignments. Chance is 50%. A fly gets one vote after averaging its usable pairs. These are repeated measurements of a small fixed odor panel.

The development screen tried five signals (cell, local neuropil, their signed difference, a pre-stimulus control and a rectified paper-like correction) and 12 readouts, including duplicated scalar controls. It also checked six pairwise measures without centering the reference columns. Pairwise methods included Pearson and rank correlations, cosine similarity, Euclidean distance and profiles with shared responses removed. Trial coverage varied. The strongest centered score among the inspected combinations used paper-like correction and Pearson similarity at 83.6%. A spatial mean of the same corrected responses reached 65.6%. The guarded signed correction reached 78.3% and a nearby-tissue profile reached 80.0%.

**Stimulus timing beat the apparent leader.** Using no calcium, take the mean normalized onset position of each odor in the sessions. Match ranks to the other dates. On the same 189 within-fly pair decisions the result was **91.8%** versus **83.6%**. These are means of 11 fly-level fractions. This ended the decoding screen.

## 14 · Match an entire group using only other groups as references

We assigned all available odor names within each group by maximizing the summed match to the other dates. Responses from outside that group provided the labeled references. We tested 55 readouts, including schedule, simple magnitude, motion-related optical controls, onset guards and response pattern alternatives. Tied assignments share weight. Groups within flies and then flies get equal weight. Expected agreement for a random assignment was 26.0% with the observed missing entries.

| Development comparison | Held-out date | Also exclude the same driver group |
| --- | ---: | ---: |
| Ordinal position alone | **77.8%** | **77.8%** |
| Corrected response rank profile | 62.4% | 55.3% |
| Corrected Pearson profile | 57.1% | 48.7% |
| Guarded Pearson profile | 54.0% | 48.2% |
| Local neuropil time profile | 50.3% | 44.9% |

The paper describes pseudo-random sequences. Reusing a pseudo-random sequence across preparations is compatible with that description. An independent count from `code/metadata.json` found 38 session entries with 18 distinct sequences. Three sequences account for 19 of the 38. Onset time within a session, fractional item index and index after removing repeated keys gave 91–92% on pair choices and 77–78% on group assignment. Thus strong performance on our task is possible using a design variable alone. **This does not show that the authors’ grouping result is caused by order**, or that the calcium signal itself is an artifact. It prevents interpreting our matching scores as evidence that the neural readout adds value.

These are screens with multiple readouts. All alternatives remain documented in the local `outputs/screen/odor` folder. They have no confirmatory p-values.
