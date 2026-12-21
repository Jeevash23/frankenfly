# How much of the VNC result depends on wiring?

> **Correction · 21 December 2026.** The favorable sign test reproduces. A single coefficient balancing direct and one-relay paths explains nearly all of that ordering. Target shuffles and the full multiple-cohort comparison remove the evidence for an advantage specific to the measured wiring. [Audit and controls](FORECAST-AUDIT.md)

A two-term description reproduced the full dynamic output to within a mean RMS difference of **0.014°/s** in Chen and **0.023°/s** in Aymanns. The original relay signs scored well compared with randomized signs. Almost all of that ranking can be reproduced from how the model balances the direct signal against a second, slower contribution. The [original error comparison](FOOTHOLD.md) alone has little ability to distinguish between different circuits that produce the same balance.

The [analysis specification](KINETICS-PLAN.md) at `2d9e1b3` followed the original scores and inspection of path sums. This is retrospective. We used the exact 1,208,282 Chen and 268,900 Aymanns cutoffs with their original fly weights. The analysis applies to the linear offline steering replay. The closed-loop simulator also has state-dependent inputs and nonlinearities.

## What is measured and what is assumed?

The [BANC release](https://doi.org/10.7910/DVN/7WTH1N) provides wiring. The offline model uses 305 relays, 363 motor cells and 1,701 edges among relays. The sign assignments, linearity, time constants, pooled output and 1:2 combination of DNa01 and DNa02 responses are modeling choices. Only leg movement drives this simulation. It does not measure the activity of either descending neuron.

Let b denote one channel's drive, W the signed recurrent and motor weights, and c the row vector that subtracts left motor output from right. Every neural state has the same 20 ms time constant. A direct drive therefore contributes c b times one low-pass response. Drive via one relay contributes c W b times a cascade of two such responses. More generally the coefficient for j+1 stages is c W^j b. The 12 ms activation filter follows each path. We normalize each descending channel to unit steady gain before mixing.

| Signed steady contribution | DNa01 | DNa02 | Combined |
| --- | ---: | ---: | ---: |
| Direct | +2.56877 | +1.11355 | +1.59862 |
| One relay | −1.59724 | −.10210 | −.60048 |
| All longer paths together | +.02847 | −.01145 | +.00186 |

A coefficient above one is possible when another path cancels part of it. The combined longer paths have a small net effect even though the separate channels differ. These values describe the scalar readout and do not indicate the fraction of anatomical connections.

With 20 terms, the remaining unnormalized absolute gain is bounded by 4.83 × 10⁻²¹ in either channel. The bound uses the maximum absolute row sum (0.315) and successive multiplication by the absolute weight matrix. The largest absolute discrepancy between the reconstructed and original forecasts was below 1.2 × 10⁻¹³°/s. Replacing all 20 coefficients with +1.6, −0.6 and zeros is an approximation obtained from the actual graph. Many arrangements of neurons can lead to similar path sums.

## Numerical time matters

All entries are mean RMSE / MAE in °/s. Each cohort is scored separately. The continuous-time calculation holds the same command for the same frame duration and integrates the linear cascade with the matrix exponential.

| Method | Chen, 30 Hz | Aymanns, 100 Hz |
| --- | ---: | ---: |
| Zero | 59.70011 / 30.66735 | 79.29434 / 40.68085 |
| Static | 57.22112 / 29.60018 | 75.77841 / 39.43443 |
| Locked dynamic | 57.18827 / 29.55764 | 75.98641 / 39.38566 |
| Direct filter alone | 57.32553 / 29.58728 | 76.38993 / 39.52093 |
| Two signed terms | 57.18752 / 29.55760 | 75.98520 / 39.38560 |
| Continuous integration | 57.21016 / 29.55545 | 76.15737 / 39.45686 |
| Delay static by one frame | 58.46790 / 30.35473 | 76.55121 / 39.82744 |
| Delay dynamic by one frame | 58.42078 / 30.30621 | 76.71816 / 39.74916 |

The first coefficient fell from .8741 to .8073 at 30 Hz and .2838 to .2034 at 100 Hz with continuous integration. The summed absolute coefficient difference from the continuous solution in Chen was .1336 with 180 internal updates/s, .0278 at 900 and .0028 at 9,000. For Aymanns these differences were .1686 at 200, .0392 at 900 and .0040 at 9,000. Both series converge as the integration step shrinks.

The continuous version retained both lower mean errors versus static in Chen. Its paired RMSE difference was −.0110 [−.0771, +.0434]°/s. In Aymanns it had both higher mean errors than static. The MAE advantage of the original discrete implementation in these five repeat sessions is sensitive to the integration scheme. The underlying data were already processed offline. The camera delay checks describe a sensitivity and do not recover the true biological delays.

## Randomizing relay signs

We shuffled the 152 positive and 153 negative signs between relay sources 199 times with seed 42, preserving each source's sign across its outputs. Synapse magnitudes, topology, inputs and pooling were fixed. Each channel was normalized again. No permutation reversed a channel’s steady gain or produced a denominator below .0104. These perturbations describe a modeling sensitivity. They are not independent flies.

| Study | Shuffled median RMSE / MAE | Lower RMSE | Lower MAE | Lower both |
| --- | ---: | ---: | ---: | ---: |
| Chen | 57.32347 / 29.58658 | 4/199 | 6/199 | 0/199 |
| Aymanns | 76.38401 / 39.51829 | 4/199 | 5/199 | 4/199 |

We then made two **post hoc** checks. For each shuffled response, let a be its direct coefficient. Replacing the circuit with only a and 1 − a reproduced variation in RMSE across the 199 draws with r = .9978 and .9994, respectively. For MAE the correlations were .9974 and .9997. These are correlations between modeled error scores. They do not measure agreement with animal steering.

Next we set the direct contribution in every shuffle back to its original value and compensated at the one-relay stage, preserving the longer paths and unit steady gain. The standard deviation across RMSE scores fell from .04472 to .00192°/s in Chen and from .12154 to .00246°/s in Aymanns. The differences are small in absolute terms. A favorable position among these sign assignments mainly tests temporal cancellation in this scalar readout. It cannot establish that the animal uses this set of signs or recurrent loops.

## Reproduce

Use the [contact and repeat-session inputs](FOOTHOLD.md#reproduce-locally) with the pinned BANC cache. The study reads both sets but reports them separately.

```bash
backend/.venv/bin/python scripts/toolkit.py motor-study --cohort kinetics-test --out runs/toolkit/kinetics-test
```

The JSON preserves the coefficients and normalizations for each draw, kernels, integration checks, original lock hashes, paired differences, all shuffled scores and both post hoc controls. The CSV records errors and RMS distance from the original for each fly and method.
