# How much of the dynamic signal needs this wiring?

Retrospective diagnostic, 20 December 2026. The [two contact results](FOOTHOLD.md) are known. The small effect of removing recurrence and the different first-frame responses prompted this check. We have inspected the graph’s path sums. This is a specification before computing the new prediction errors and shuffled ranks. It is not an independent forecast test.

## Linear system

The contact replay has one signed input (the command) and one output (the forecast). It uses the linear part of the pinned [BANC model](STEERING.md#dynamic-cord-and-frozen-transfer). Each relay and motor has the same assumed time constant of 20 ms. For a channel with drive vector b, signed recurrent and motor matrix W, and right-minus-left motor sum c, length j+1 contributes c W^j b to steady gain. For each channel divide the coefficients by their sum, then combine one part DNa01 and two parts DNa02. The signs can oppose each other. The coefficients do not describe proportions of anatomical edges.

Use 20 terms. Bound the omitted absolute gain for each channel by the motor count times the maximum component of |W|^20 |b| divided by 1 minus the maximum absolute row sum of W. Refuse an unstable system, singular normalization or a material tail. Use a cascade of 20 equal filters with a 12 ms activation state per level. The original synchronous numerical integration updates each neural state from its previous inputs and then updates activation with the resulting neural state. Check that the expansion recreates both original response kernels and the individual predictions before comparing outcomes. The same stimulus is held over each camera step. The static command already includes the 150 ms decay.

## Comparisons

- Use exactly the earlier windows and per-fly weights, separately for the 26 Chen flies and five repeat Aymanns sessions. Report RMSE, MAE and RMS distance to the locked dynamic forecast.
- Compare zero, static, the locked dynamic forecast, one direct path with unit gain, a two-term cascade with signed gains +1.6 and −0.6 (rounded after seeing the graph), the full continuous-time solution and one-frame delay controls for both static and dynamic. The latter are sensitivities to sampling time. A compressed representation using graph-derived coefficients is an equivalence check. It cannot independently validate those coefficients.
- Compute the continuous-time response by exponentiating the small cascade generator over a held frame. Check convergence from the original 180/200 Hz scheme via 900 and 9,000 Hz. This changes only numerical integration. No rescaling to recorded targets.
- Randomize signs across the 305 relay sources with a single seeded NumPy generator (42), 199 permutations. Keep one sign for all outputs of a relay. Preserve the number of positive and negative relays, all synapse magnitudes, graph topology, descending drive and readout. Recompute unit steady gain for each channel in each permutation. Do not omit unusually high responses. Report normalization diagnostics, mean errors per permutation and how many were below the original on each error and jointly. These are descriptive sensitivity ranks in one chosen ensemble. Signs may not be exchangeable and near-cancelling gains can amplify a normalized response. The permutations are neither animals nor a null distribution for a causal effect.

The goal is to distinguish temporal integration, cancellation and transmitter assignment in this engineered linear replay. It does not test the nonlinear closed-loop simulator or measured DNa activity.
