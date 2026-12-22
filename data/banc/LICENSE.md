# Brain and nerve cord data

Bates, Phelps, Kim, Yang et al. (2026), [Distributed control circuits across a brain-and-cord connectome](https://doi.org/10.1038/s41586-026-10735-w). [Harvard Dataverse, version 3.0](https://doi.org/10.7910/DVN/7WTH1N), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

We selected six descending cells and leg motor paths from BANC v888 metadata and v3 synapse counts. The leg pooling, edge thresholds and conversion to three relative weights in the steering-vnc preset are Connectarium adaptations. The original downloads remain outside Git. The separate FlyWire-based brain underlying simulations keeps its own non-commercial license.

The optional steering-dynamic preset uses an additional local derivative. It retains relay-to-relay connections and applies assumed signs, time constants, adaptation and a normalized motor readout. The compiled graph remains in the ignored cache.

The optional `afferents-v1.json` is an additional local BANC v888 v3 derivative under the same CC BY 4.0 terms. It selects leg claw and hook chordotonal cells with at least five contacts onto a cell of the existing cord. Excitatory signs, response normalization and gating are Connectarium assumptions.

The five-line stimulation study also uses the [reviewed BANC–FAFB matches](https://dataverse.harvard.edu/api/access/datafile/13994485) from this release. `descending-downloads.json` records its checksum. Its date is when we retrieved and verified the cached copy for this study. The local cache already contained the file on 19 December. We used the correspondences for aDN1, chose the two-hemisphere source types and derived signed and unsigned projections onto three right-leg motor pools. The assumption that relative drive predicts the change in landmark speed is ours.

The [relay analysis](../../docs/RELAY-PLAN.md) also derives a bilateral source panel, signed relay patterns and shuffled-graph comparisons using v888 metadata and the v3 contact table. See the [second release and derived labels](../malecns/LICENSE.md).
