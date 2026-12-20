"""Frozen HS discrimination and an independent sensory perturbation replay."""
import numpy as np
from scipy.stats import rankdata

from digitalfly import steering, stride, stride_phase, synchronized
from digitalfly.stride import HS, PAST

HORIZONS = (-50, 50, 150, 250)
SOURCE = ("Fujiwara, Brotas and Chiappe (2022). Walking stride modulations in Drosophila HS cells. "
          "doi:10.5281/zenodo.6365304, CC BY 4.0. Derived phase averages and clipped voltage and leg contrasts.")


def direction(score, yaw):
    """Within-recording left-vs-right AUROC. At least ten turns of each sign, exact midranks."""
    if (score.shape != yaw.shape or not score.size or not np.isfinite([score, yaw]).all()):
        raise ValueError("Expected finite and aligned scores and motion.")
    use = abs(yaw) >= 30.
    return binary_auc(score[use], yaw[use] > 0)


def binary_auc(score, positive):
    if positive.dtype.kind != "b" or score.shape != positive.shape or not np.isfinite(score).all():
        raise ValueError("Expected aligned finite scores and binary labels.")
    n, m = int(positive.sum()), int((~positive).sum())
    if min(n, m) < 10:
        return None
    return float((rankdata(score, axis=None).reshape(score.shape)[positive].sum()-n*(n+1)/2)/(n*m))


def corr(x, y):
    if not x.std() or not y.std():
        return None
    return float(np.corrcoef(x.ravel(), y.ravel())[0, 1])


def partial(score, y, past, older, *extra):
    """Diagnostic association after projection, never a prediction input."""
    design = np.column_stack((np.ones(y.size), past.ravel(), older.ravel(), *extra))
    observations = np.column_stack((score.ravel(), y.ravel()))
    residuals = observations - design @ np.linalg.lstsq(design, observations, rcond=None)[0]
    if np.any(residuals.std(0) <= 1e-10*np.maximum(1., observations.std(0))):
        return None
    return corr(*residuals.T)


def rotation_scores(hs, y):
    """Evaluate all nonidentity whole-clip offsets once, retaining within-clip time."""
    return np.asarray([direction(np.roll(hs, j, axis=0), y) for j in range(1, len(y))])


def turning(yaw, predictions, records):
    if yaw.keys() != records.keys() or predictions.keys() != records.keys():
        raise ValueError("Mismatched HS recordings.")
    rows, nulls = [], []
    rng = np.random.default_rng(42)
    for key, item in records.items():
        for h in HORIZONS:
            keep, y, past, older = stride.outcomes(yaw[key], h)
            scores = {k: a[:, keep] for k, a in predictions[key].items() if h == 150 or k != stride.SLOW}
            scores[PAST] = past
            for label, score in scores.items():
                auc = direction(score, y)
                rows.append(dict(source=key, side=item["side"], clips=len(y), horizon_ms=h, predictor=label,
                                 samples=y.size, left=int((y >= 30).sum()), right=int((y <= -30).sum()),
                                 auc=auc, correlation=corr(score, y),
                                 partial=partial(score, y, past, older) if label == HS else None))
                if label == HS and h == 150 and auc is not None:
                    distribution = rotation_scores(score, y)
                    nulls.append(rng.choice(distribution, 999))
    if not nulls:
        raise ValueError("No HS recording has enough turns of both signs.")
    summary = {}
    for h in HORIZONS:
        horizon = {}
        for label in dict.fromkeys(r["predictor"] for r in rows if r["horizon_ms"] == h):
            selected = [r for r in rows if r["horizon_ms"] == h and r["predictor"] == label]
            estimate = stride_phase.estimate
            horizon[label] = dict(auc=estimate(r["auc"] for r in selected),
                                  correlation=estimate(r["correlation"] for r in selected),
                                  partial=estimate(r["partial"] for r in selected),
                                  sides={side: estimate(r["auc"] for r in selected if r["side"] == side)
                                         for side in stride.SIDES},
                                  windows=sum(r["samples"] for r in selected),
                                  large=sum(r["left"]+r["right"] for r in selected),
                                  excluded=[r["source"] for r in selected if r["auc"] is None])
        summary[str(h)] = horizon
    observed = summary["150"][HS]["auc"]["mean"]
    null = np.mean(nulls, axis=0)
    rotation = dict(mean=float(null.mean()), draws=len(null), interval=np.quantile(null, [.025, .975]).tolist(),
                    p=float((1+np.count_nonzero(null >= observed-1e-12))/(len(null)+1)))
    return rows, summary, rotation


def score(yaw, predictions, meta, phase):
    rows, horizons, rotation = turning(yaw, predictions, meta["records"])
    averages = {k: {"auc": data["auc"]["mean"]} for k, data in horizons["150"].items()}
    averages.update({k: {"amplitude_mv": v["amplitude_mv"]["mean"]} for k, v in phase["groups"].items()})
    return dict(cohort="stride-test", primary=HS, protocol_sha256=meta["plan"],
                archive_sha256=meta["archive"], lock_sha256=steering.digest(stride.LOCK),
                target_sha256={k: synchronized.fingerprint(y) for k, y in yaw.items()},
                rows=rows, averages=averages, horizons=horizons, rotation=rotation, phase=phase,
                source=SOURCE, assumptions="Two separate protocols. Spontaneous walking is used for phase coupling. "
                "Evoked high-speed walking is used for discrimination. Equal recording weights. "
                "Cell files lack independent animal identifiers. The source data were processed offline. "
                "A 60 ms input guard is applied to the primary score. Prior yaw is a behavioral reference.")


def replay(folder):
    path = stride.archive(folder)
    series, meta = stride.freeze(path)
    return score(stride.targets(path, series, meta), series, meta, stride_phase.replay(path))


def fmt(number):
    return f"{number:.4f}" if number is not None else "—"


def describe(stat):
    if not stat["n"]:
        return "insufficient observations"
    lo, hi = stat["interval"]
    return f'{stat["mean"]:.4f} [{lo:.4f}, {hi:.4f}]'


def markdown(result):
    table = result["horizons"]["150"]
    main = table[HS]
    rotation = result["rotation"]
    parts = ["# Stride coupling and turn direction", "", result["source"], "", result["assumptions"], "",
             "## Evoked walking, 150 ms ahead", "",
             f'Among {main["large"]:,} large turns in {main["windows"]:,} overlapping windows, '
             f'the mean within-recording AUROC of the signed voltage rise was {describe(main["auc"])}. '
             f'The one-sided clip rotation p was {rotation["p"]:.4g} over {rotation["draws"]} draws. '
             "Chance is 0.5. Intervals resample recordings. Timing and sign controls are descriptive.", "",
             "| Method | Eligible | AUROC [95% interval] | Left HS | Right HS | Correlation, all windows |",
             "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for k, data in table.items():
        sides = data["sides"]
        parts.append(f'| {k} | {data["auc"]["n"]} | {describe(data["auc"])} | {fmt(sides["Left"]["mean"])} '
                     f'| {fmt(sides["Right"]["mean"])} | {fmt(data["correlation"]["mean"])} |')
    parts += ["", f'After conditioning on two recent yaw intervals the descriptive HS partial correlation was '
              f'{describe(main["partial"])}. This diagnostic uses retrospective associations.', "",
              "| Center (ms) | HS AUROC | Windows |", "| ---: | ---: | ---: |"]
    for h, data in result["horizons"].items():
        parts.append(f'| {h} | {describe(data[HS]["auc"])} | {data[HS]["windows"]:,} |')
    parts += ["", "## Spontaneous walking", "", "First harmonic of membrane potential by left foreleg phase, "
              "above 5 mm/s. Each bin must contain at least ten samples.", "",
              "| Group | Eligible | Amplitude (mV) [95% interval] | Split-half cosine | All speed bands |",
              "| --- | ---: | ---: | ---: | ---: |"]
    for k, entry in result["phase"]["groups"].items():
        amp = entry["amplitude_mv"]
        parts.append(f'| {k} | {amp["n"]} | {describe(amp)} | {fmt(entry["split_agreement"]["mean"])} '
                     f'| {entry["equal_bands_mv"]["n"]} |')
    parts += ["", "Whole-recording label permutations, with Holm correction over three directional tests.", ""]
    for label, data in result["phase"]["contrasts"].items():
        lo, hi = data["interval"]
        parts.append(f'- {label} {data["change_mv"]:+.4f} mV [{lo:+.4f}, {hi:+.4f}], '
                     f'adjusted p = {data["permutation_p_holm"]:.4g}.')
    return "\n".join(parts)+"\n"
