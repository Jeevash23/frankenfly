# Does the matched green contrast distinguish turning from overall movement?

20 December 2026. Secondary diagnostic after observing the [exchange comparisons](SEROTONIN-MATCH.md). Before forming either future travel endpoint we checked the source P2 script and the encoding of the first stimulus field. The prior absolute yaw comparisons and signs are already known. [Howard et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC6935052/) describe activity during walking. Even when recent movement histories look similar, an activity signal may anticipate an increase in general movement. This matters for any claim about steering.

Reuse the main 0.30 pairs matched on yaw, travel and red reference, without changing the match or estimating any weights. For both members of each pair compute the 100 ms mean of the forward and side ball rates from +100 to +200 ms. Use the planar magnitude of those means and absolute yaw, in degrees of ball rotation per second. Define the following disjoint outcomes with no scale conversion between axes.

- Yaw alone clears 30°/s while planar motion stays below 30°/s.
- Travel alone clears 30°/s while absolute yaw stays below 30°/s.
- Both clear 30°/s.
- Neither does.

Use ≥ at the threshold. Also compare yaw, travel, the log contrast log(1 + |yaw|/30) − log(1 + travel/30), and a variant of the three events with the travel threshold at 15 or 60°/s. A positive change in isolated turns and a positive change in the log contrast are both needed for descriptive evidence of selectivity under these definitions. They cannot prove a cell-specific function. The travel metric measures ball rotation and does not establish stepping, translation or bout identity.

Compare higher minus lower green change, giving every distinct eligible pair equal weight within fly, then giving each fly equal weight. Drop pairs with tied green change or missing travel. Repeat without either cutoff having a released CO₂ indicator ≥0.5 between −3.0 and +0.5 s if this field can be decoded as numeric data. This uses stimulus information only to describe a sensitivity subset. Report any field that is constant, uninformative or unavailable. As in the exchange analysis, show all five signs, exact resampling intervals and ranges after leaving one fly out. Treat all estimates as descriptive. These future measurements never enter the model, pair selection or score used in the original forecast comparison.
