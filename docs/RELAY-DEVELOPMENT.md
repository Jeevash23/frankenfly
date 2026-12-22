# Does one side of a fly predict the other?

**22 December 2026 UTC · development · one female BANC reconstruction.** The signed pattern predicted the other side better than zero for both errors in 49 of 71 descending neuron types. This is an anatomical comparison within one animal. These data selected the question and cannot confirm it.

## Why take a contrast?

The [kinetics audit](KINETICS.md) found that nearly all the variation in a steering forecast under sign shuffles came from a single coefficient. A useful challenge is to remove that broad component and ask whether where the signs are concentrated also repeats.

Consider a driver with half its contact strength going to each of two leg nerves. If both receive the same mixture of positive and negative relay contributions, the residual is zero at both. If one gets only positive and the other only negative, the residuals are +0.5 and −0.5. Multiplying every edge in one layer by the same constant has no effect. The [plan](RELAY-PLAN.md) gives the definition for six legs.

## Development choices

The two catalogs share 148 conventional bilateral names. Requiring agreement between each source and FlyWire type name and traced male sources gives 146. At five contacts per directed link, 121 source types reach at least one qualifying relay on each side in BANC. Requiring five, ten or twenty reached relays leaves 88, 71 or 45 types. We used ten for the primary screen and examined the two neighboring choices. All six leg pools come from the main leg nerves. No matching of relay cells or motor cells between reconstructions entered the calculation.

In this graph 4,612 eligible interneurons reach a motor cell in those nerves. The selected drivers have 5,764 retained contacts **between cell pairs** on the first layer, counting direct contacts as well. There are 25,715 relay-to-motor edges. These are counts of directed edges after thresholding. The transmitter predictions identify 2,352 acetylcholine, 1,312 GABA and 948 glutamate relay cells.

We first checked the total signed shares. Copying them across sides gave RMSE 0.104661 and MAE 0.064476 against 0.153266 and 0.096235 for zero. Overall inhibitory prevalence could drive that result. We selected the harder residual question. After removal of the sign balance, copying across sides without scaling gave the following errors.

| Minimum eligible relays per side | Paired types | RMSE | MAE | Zero RMSE | Zero MAE |
| --- | ---: | ---: | ---: | ---: | ---: |
| 5 | 88 | 0.077488 | 0.045903 | 0.086449 | 0.051344 |
| 10 | 71 | 0.064044 | 0.041505 | 0.076259 | 0.049419 |
| 20 | 45 | 0.049464 | 0.034034 | 0.074239 | 0.049810 |

A half-sized or three-quarter-sized copy gave smaller errors than a full copy. For the main analysis, leave the predicted type out and fit a common scale on the other 70 types, pooling both source directions. The scale is their inner product with the opposite profile divided by their squared norm, clipped to [−1, 1]. Give the same opportunity to the wiring controls that have a scale. The corresponding factor for a bilateral mean, estimated once from all the BANC mirror pairs, is 0.785931.

## Hard comparisons on the development graph

These numbers pool 852 coordinates. The 71 cell types and the 852 coordinates are not biological replicates.

| Prediction | RMSE | MAE |
| --- | ---: | ---: |
| Signed relay estimate | 0.058326 | 0.037690 |
| Zero relay contrast | 0.076259 | 0.049419 |
| Direct contacts | 0.074568 | 0.048844 |
| Unsigned relay shares | 0.075620 | 0.049877 |
| Fit using direct and unsigned shares | 0.074902 | 0.050744 |
| Other types’ mean | 0.076330 | 0.051257 |
| Unweighted edges with signs | 0.067747 | 0.044103 |
| Contact counts with signs | 0.063624 | 0.042054 |
| Average within side, segment and sign | 0.076306 | 0.049656 |
| Also match hemilineage | 0.072142 | 0.047950 |
| Also match motor degree bin | 0.062741 | 0.041377 |

All four standard wiring shuffles and the own-pathway control were included in the first screen. Later challenges preserved segments, local sign counts, type pairs and fine anatomical classes. None of 39 draws per family tied or beat either error. The command reports a family-wise adjusted value of 0.20 for this small screen. Expanding the **same development graph** to 499 draws in each family gave zero wins against the calibrated estimate and 0.016 after Holm correction in each family. We checked that all 39 initial draws and deterministic controls agreed with the longer calculation.

## Could a few paths explain it?

- Fifty-eight types had at least one target in common between left and right. Removing all shared relay targets for each pair and recomputing both sides gave 0.071323 and 0.043805, against 0.083324 and 0.051118 for zero.
- After dropping DNa01, DNa02, DNg13 and DNp09, the gains over zero remained 0.01819 and 0.01190. Dropping the ten largest contributors for each metric left gains of 0.00839 and 0.00599.
- Excluding glutamatergic cells from both sides gave 0.060118 and 0.038405, below the matching zero errors of 0.078496 and 0.050535.

Run `backend/.venv/bin/python scripts/toolkit.py relay-map --development` to rebuild the 71-type comparison with 39 draws per family. It reads the [BANC files](../data/banc/downloads.json) and the frozen [panel](../data/malecns/panel.json) only. The original pilot scripts and diagnostics are in the local handoff under `outputs/screen/relay/`. No claim about the second reconstruction follows from any of these development scores.
