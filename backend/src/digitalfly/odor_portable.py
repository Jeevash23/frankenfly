"""Common response features for two imaging protocols, fitted only on early Chan recordings."""
from __future__ import annotations

from itertools import groupby
import warnings

import numpy as np

from . import _odor_arrays, odor_rank as rank

BLANK = "__blank__"
BIN_KEYS = ("t1", "t2", "t3", "t4")
SECTIONS = ("rank", "noise", "drift", "peak", *BIN_KEYS)
MIN_REGIONS = 20


def measure(x, time, *, raw):
    """Return usable regions and summaries for one presentation.

    Raw Chan values are divided by the guarded baseline. The Campbell files
    already contain signed changes. A second division by a near-zero mean
    would be unstable, so subtract their guarded pre-pulse mean instead.
    """
    x, time = np.asarray(x, dtype=float), np.asarray(time, dtype=float)
    if (x.ndim != 2 or not len(x) or time.shape != (x.shape[1],) or np.isinf(x).any()
            or not np.isfinite(time).all() or np.any(np.diff(time) <= 0)):
        raise ValueError("Unexpected trial matrix or time axis.")
    pre = (time >= -7.5) & (time < -1.5)
    post = (time >= .5) & (time < 4.5)
    if pre.sum() < 3 or post.sum() < 2:
        raise ValueError("The acquisition does not cover the required windows.")
    with warnings.catch_warnings(), np.errstate(invalid="ignore", divide="ignore"):
        warnings.simplefilter("ignore", RuntimeWarning)
        baseline = np.nanmean(x[:, pre], axis=1)
        valid = ((np.isfinite(x[:, pre]).sum(1) >= max(3, int(.6 * pre.sum())))
                 & (np.isfinite(x[:, post]).sum(1) >= max(2, int(.65 * post.sum()))))
        if raw:
            valid &= baseline > 0
            y = x / baseline[:, None] - 1.
        else:
            y = x - baseline[:, None]
        mean = np.nanmean(y[:, post], axis=1)
        noise = np.nanstd(y[:, pre], axis=1)
        drift = np.nanmean(y[:, pre][:, -2:], axis=1)
        result = dict(rank=mean, noise=noise, drift=np.where(np.isfinite(drift), drift, 0.),
                      peak=np.nanmax(y[:, post], axis=1))
        for i, name in enumerate(BIN_KEYS):
            window = (time >= .5 + i) & (time < 1.5 + i)
            if not window.any():
                window[np.argmin(np.abs(time - 1. - i))] = True
            frame = np.nanmean(y[:, window], axis=1)
            result[name] = np.where(np.isfinite(frame), frame, mean)
        # Campbell et al.'s within-trial response criterion, adapted to the released
        # optical traces. Uses the pre-pulse noise and a five-sample local mean.
        full = (time >= -8.) & (time < 0)
        sd = np.nanstd(y[:, full], axis=1, ddof=1)
        windows = np.lib.stride_tricks.sliding_window_view(np.pad(
            y, ((0, 0), (2, 2)), constant_values=np.nan), 5, axis=1)
        smoothed = np.nanmean(windows[:, post], axis=-1)
        height = np.nanmax(smoothed, axis=1)
        ratio = height / np.maximum(sd, 1.e-8)
        result["peak_noise"] = np.where(np.isfinite(ratio), ratio, 0.)
        result["detected"] = (height > 2.33 * sd).astype(float)
    if any(not np.isfinite(value[valid]).all() for value in result.values()):
        raise ValueError("Nonfinite response features.")
    return valid, result


def panel(index, items, *, need_blank, minimum):
    """Screen columns using one panel alone. A later mask cannot change earlier inputs."""
    keep = {o: (ok, q) for o, (ok, q) in items.items() if ok.mean() >= .9}
    if not need_blank:
        keep.pop(BLANK, None)
    odors = tuple(o for o in keep if o != BLANK)
    if len(odors) < minimum or (need_blank and BLANK not in keep):
        return None
    if len({len(mask) for mask, _ in keep.values()}) != 1:
        raise ValueError("Inconsistent registered region axis.")
    if need_blank:
        odors += (BLANK,)
    cells = np.flatnonzero(np.logical_and.reduce([use for use, _ in keep.values()]))
    if len(cells) < MIN_REGIONS:
        return None
    measures = {k: rank.fractional_ranks([keep[o][1][k][cells] for o in odors])
                for k in keep[odors[0]][1]}
    return rank.Block(index, odors, cells, measures)


def source_panels(source):
    """Only the caller's training recording. The second panel contributes no predictor."""
    soma, _ = _odor_arrays.decode(source.blob, source.panels)
    time = (np.arange(29) - 20.) / source.rate
    blocks = []
    for index, keys in groupby(soma, key=lambda k: k[0]):
        labels = {k[1] for k in keys if k not in source.repeated}
        items = {BLANK if odor == "oil" else odor: measure(soma[index, odor], time, raw=True)
                 for odor in (*rank.PANEL, "oil") if odor in labels}
        block = panel(index, items, need_blank=not blocks, minimum=7)
        if block is not None:
            blocks.append(block)
        if len(blocks) == 2:
            return blocks
    raise ValueError("Insufficient development panels.")


def design(block, odor):
    """All sources are earlier. The two single histories share blank and pre-pulse terms."""
    if block.odors[-1] != BLANK or odor == BLANK or len(block.odors) < rank.MIN_PAIRS + 1:
        raise ValueError("A named odor and a separate blank are required.")
    i = block.odors.index(odor)
    r = block.ranks
    other = np.arange(len(block.odors) - 1) != i

    def average(key):
        return r[key][:-1][other].mean(0)

    s, g = r["rank"][i], average("rank")
    pre = np.column_stack((r["noise"][i], average("noise"), r["drift"][i], average("drift")))
    blank = np.column_stack([r[k][-1] for k in SECTIONS])
    background = np.column_stack((blank, pre))
    specific = np.column_stack((s, s**3, np.abs(s), r["peak"][i], *[r[k][i] for k in BIN_KEYS],
                                s * average("noise")))
    general = np.column_stack((g, g**3, np.abs(g), average("peak"), *[average(k) for k in BIN_KEYS],
                               g * average("noise"), r["rank"][:-1][other].std(0)))
    peak = np.column_stack((r["peak_noise"][i], r["detected"][i]))
    return {"same_rank": s[:, None], "other_mean": g[:, None], "two_ranks": np.column_stack((s, g)),
            "pre": pre, "optical": background, "detected": r["detected"][i, :, None],
            "peak_adjusted": np.column_stack((background, specific, peak)),
            "specific_plain": specific, "general_plain": general,
            "specific_no_blank": np.column_stack((pre, specific)),
            "general_no_blank": np.column_stack((pre, general)),
            "combined_no_blank": np.column_stack((pre, specific, general)),
            "specific": np.column_stack((background, specific)),
            "general": np.column_stack((background, general)),
            "blend": np.column_stack((background, specific, g)),
            "combined": np.column_stack((background, specific, general))}


def matched(first, second):
    """The common region set selects errors. It does not determine ranks or predictions."""
    if first.index >= second.index or BLANK in second.odors:
        raise ValueError("Expected two ordered sessions and a later set of active stimuli.")
    _, a, b = np.intersect1d(first.cells, second.cells, return_indices=True)
    if len(a) < MIN_REGIONS:
        raise ValueError("Too few matched regions.")
    examples = [rank.Example(o, design(first, o), second.ranks["rank"][second.odors.index(o)][b], a)
                for o in first.odors if o in second.odors]
    if len(examples) < rank.MIN_PAIRS:
        raise ValueError("Too few matched stimuli.")
    return examples
