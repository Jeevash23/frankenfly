"""Recording-level phase coupling in the published spontaneous walking conditions."""
import zipfile

import numpy as np

from digitalfly import stride

GROUPS = {"LegTNTCtl": 6, "LegTNT": 8, "ANGAL4Ctl": 12, "ANUASCtl": 14, "ANKir": 11}
CONTRASTS = (("LegTNT", "LegTNTCtl"), ("ANKir", "ANGAL4Ctl"), ("ANKir", "ANUASCtl"))
BINS = 12
BANDS = ("5–10", "10–15", "15+")
CENTERS = (np.arange(BINS)+.5)*2*np.pi/BINS


def estimate(values):
    """Descriptive equal-unit mean and 95% interval, resampling complete units."""
    x = np.asarray([v for v in values if v is not None], dtype=float)
    if not len(x):
        return dict(n=0, mean=None, interval=None)
    if x.ndim != 1 or not np.isfinite(x).all():
        raise ValueError("Expected finite recording estimates.")
    draws = np.random.default_rng(42).choice(x, size=(5000, len(x))).mean(1)
    return dict(n=len(x), mean=float(x.mean()), interval=np.quantile(draws, [.025, .975]).tolist())


def harmonic(vm, angle, use):
    """Measure peak first-harmonic amplitude. Equal bin weights handle uneven phase density."""
    bins = np.minimum((angle[use]*(BINS/(2*np.pi))).astype(int), BINS-1)
    counts = np.bincount(bins, minlength=BINS)
    partial = dict(n=int(counts.sum()), counts=counts.tolist(), amplitude_mv=None, phase_rad=None,
                   means_mv=None, normalized=None)
    if counts.min() < 10:
        return partial
    voltage = vm[use]
    means = np.bincount(bins, weights=voltage, minlength=BINS)/counts
    coefficient = 2*np.mean((means-means.mean())*np.exp(1j*CENTERS))
    sd = voltage.std()
    strength = abs(coefficient)
    return dict(partial, amplitude_mv=float(strength), means_mv=means.tolist(),
                normalized=float(strength/sd) if sd else None,
                phase_rad=float(np.angle(coefficient) % (2*np.pi)) if strength > 1e-12 else None)


def recording(vm, angle, speed):
    if vm.ndim != 1 or not vm.shape == angle.shape == speed.shape or not len(vm):
        raise ValueError("Expected aligned phase, forward velocity and membrane potential.")
    valid = (np.isfinite(vm) & np.isfinite(angle) & np.isfinite(speed)
             & (speed > 5) & (angle > 0) & (angle < 2*np.pi))
    result = harmonic(vm, angle, valid)
    first = np.arange(len(vm)) < len(vm)//2
    halves = [harmonic(vm, angle, valid & subset) for subset in (first, ~first)]
    p, q = [entry["phase_rad"] for entry in halves]
    bands = {key: harmonic(vm, angle, valid & mask)
             for key, mask in zip(BANDS, (speed < 10, (speed >= 10) & (speed < 15), speed >= 15))}
    amplitudes = [v["amplitude_mv"] for v in bands.values()]
    result.update(frames=len(vm), halves=halves, bands=bands,
                  split_agreement=float(np.cos(p-q)) if None not in (p, q) else None,
                  equal_bands_mv=float(np.mean(amplitudes)) if None not in amplitudes else None)
    return result


def compare(a, b, unit="mv"):
    """The alternative is smaller amplitude in a. Shuffle labels on whole recordings."""
    a, b = np.array(a), np.array(b)
    if not len(a) or not len(b):
        raise ValueError("Missing a condition for a planned contrast.")
    delta = float(a.mean()-b.mean())
    rng = np.random.default_rng(42)
    boots = rng.choice(a, size=(5000, len(a))).mean(1) - rng.choice(b, size=(5000, len(b))).mean(1)
    pool = np.concatenate([a, b])
    null = rng.permuted(np.broadcast_to(pool, (9999, len(pool))), axis=1)
    differences = null[:, :len(a)].mean(1) - null[:, len(a):].mean(1)
    count = np.count_nonzero(differences <= delta + 1e-12)
    return {"change_"+unit: delta, "interval": np.quantile(boots, [.025, .975]).tolist(),
            "permutation_p": float((1+count)/10000), "sizes": [len(a), len(b)]}


def summarize(records):
    groups = {}
    samples = {}
    for group in GROUPS:
        selected = [v for v in records.values() if v["group"] == group]
        samples[group] = [r["amplitude_mv"] for r in selected if r["amplitude_mv"] is not None]
        groups[group] = {field: estimate(r[field] for r in selected)
                         for field in ("amplitude_mv", "normalized", "split_agreement", "equal_bands_mv")}
        groups[group]["speeds"] = {b: estimate(r["bands"][b]["amplitude_mv"] for r in selected) for b in BANDS}
    contrasts = {a+" minus "+b: compare(samples[a], samples[b]) for a, b in CONTRASTS}
    adjusted = 0.
    for rank, entry in enumerate(sorted(contrasts.values(), key=lambda v: v["permutation_p"])):
        adjusted = max(adjusted, min(1., (len(contrasts)-rank)*entry["permutation_p"]))
        entry["permutation_p_holm"] = adjusted
    return dict(groups=groups, contrasts=contrasts, recordings=records,
                excluded=[k for k, v in records.items() if v["amplitude_mv"] is None])


def replay(path):
    records = {}
    with zipfile.ZipFile(path) as z:
        for group, n in GROUPS.items():
            for i, member in enumerate(stride.members(z, group+"LeftLegsRightHS", n), 1):
                with stride.cell(z, member) as data:
                    summary = recording(stride.channel(data, "VmFilt"), stride.channel(data, "Phase", True),
                                        stride.channel(data, "Vf"))
                records[f"{group}-{i:02}"] = dict(summary, group=group, member=member)
    return summarize(records)
