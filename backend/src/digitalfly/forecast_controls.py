"""Matched controls for offline forecasts. A scope belongs to one report, never to a live Cord.

Inputs are captured at their original trial boundaries. Scoring uses the outcome reader
of the study after its locks pass. Fail on missing data or a changed real prediction.
"""
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cached_property

import numpy as np

from digitalfly import nulls


SENSORY = ("phase-test", "phase-agreement", "muscle-test")
LEGS = ("contact-test", "contact-session", "overground-test", "travel-test", "native-test", "social-test",
        "serotonin-test", "consistency-test", "scene-test", "kinetics-test", "taper-test", "magnitude-test", "quiet-test")
DESCENDING = ("a1", "a2", "collie", "cord-transfer", "cord-paired", "single-transfer", "single-development",
              "phase-identified", "synchronized", "frame-development", "frame-test", "joint-test")
COHORTS = (*SENSORY, *LEGS, *DESCENDING)
FILTERS_ONLY = ("paired-steering", "validate-steering")
NO_WIRING = ("walks", "gait", "gait-contact", "stride-test", "correction-test", "persistence-test",
             "direction-test", "voltage-test", "ball-test")
_active = ContextVar("forecast_controls", default=None)


def current():
    """Only the scoring entry point enables collection. Raw extraction and freezes stay pure."""
    return _active.get()


@contextmanager
def study(cohort, *, draws=nulls.FORECAST_DRAWS, seed=nulls.FORECAST_SEED):
    """Use with the original scoring function, then attach panel.finish() to its report."""
    if cohort not in (*COHORTS, *FILTERS_ONLY):
        raise ValueError(f"Missing forecast adapter for {cohort}.")
    panel = Panel(cohort, draws, seed)
    token = _active.set(panel)
    try:
        yield panel
    finally:
        _active.reset(token)


def _errors(totals):
    n, ss, sa = totals
    return np.column_stack((np.sqrt(ss/n), sa/n))


def _pair(row):
    return dict(rmse=float(row[0]), mae=float(row[1]))


class Panel:
    """Accumulate matched errors by window within trial block, then average blocks within unit."""
    def __init__(self, cohort, draws, seed):
        if type(draws) is not int or draws <= 0 or type(seed) is not int or seed < 0:
            raise ValueError("Use positive --wiring-draws and nonnegative --wiring-seed.")
        self.cohort, self.draws, self.seed = cohort, draws, seed
        self.blocks = {}
        self.inputs = {}
        self.segments = defaultdict(list)
        self.residual = 0.
        self.baselines = {}

    @cached_property
    def bank(self):
        from digitalfly.forecast_bank import Bank
        return Bank(sensory=self.cohort in SENSORY, positive_a1=self.cohort.startswith("frame-"),
                    draws=self.draws, seed=self.seed)

    @cached_property
    def filters(self):
        from digitalfly.forecast_filters import Filters
        return Filters(collie=self.cohort in ("collie", "cord-transfer", "single-development"),
                       channel="DNa01" if self.cohort == "a1" else "DNa02")

    def record(self, group, unit, observed, original, predictions, *, block=None):
        """A column per supported draw, measured first. Pool overlapping windows only within a unit."""
        y, x, p = map(np.asarray, (observed, original, predictions))
        if y.ndim == 1 and len(y) > 4096 and x.shape == y.shape and p.ndim == 2 and len(p) == len(y):
            for start in range(0, len(y), 4096):
                ix = slice(start, start+4096)
                self.record(group, unit, y[ix], x[ix], p[ix], block=block)
            return
        if (not y.size or y.ndim != 1 or x.shape != y.shape or p.shape != (y.size, len(self.bank.paths))
                or not all(np.isfinite(a).all() for a in (x, y, p))):
            raise ValueError("Missing or misaligned predictions in the matched wiring comparison.")
        delta = float(abs(x-p[:, 0]).max())
        if delta > 1.e-8:
            raise ValueError(f"Measured wiring failed forecast reconstruction in {group}/{unit} by {delta:g}.")
        self.residual = max(self.residual, delta)
        err = p-y[:, None]
        err[:, 0] = x-y  # Always score the exact forecast from the original pipeline.
        ss = np.r_[np.einsum("ij,ij->j", err, err), y @ y]
        sa = np.r_[abs(err).sum(0), abs(y).sum()]
        key = str(group), str(unit), block
        n, squares, absolute = self.blocks.get(key, (0, 0., 0.))
        self.blocks[key] = n+len(y), squares+ss, absolute+sa

    def segment(self, command, index, hz, gain=1., *, key=None):
        """Capture the full history, including warmup. Never join histories across bouts."""
        self.segments[key].append((command, index, hz, gain))

    def consume(self, group, unit, y, original, *, key=None, gain=1., offset=0., block=None):
        """Replay the original causal leg convolution. Gains and additive cues stay fixed."""
        position = 0
        gain = np.broadcast_to(gain, y.shape)
        offset = np.broadcast_to(offset, y.shape)
        for x, index, hz, mult in self.segments.pop(key, []):
            kernels = self.bank.mixed(hz, continuous=hz == 50)
            if not len(index) or index.min() < 0 or index.max() >= len(x):
                raise ValueError("Forecast window outside this trial.")
            size = kernels.shape[1]
            history = np.lib.stride_tricks.sliding_window_view(np.pad(x, (size-1, 0)), size)
            scale = np.broadcast_to(mult, index.shape)
            for start in range(0, len(index), 4096):
                ix = slice(start, min(len(index), start+4096))
                sample = slice(position+ix.start, position+ix.stop)
                p = history[index[ix], ::-1] @ kernels.T
                p *= (scale[ix]*gain[sample])[:, None]
                p += offset[sample, None]
                self.record(group, unit, y[sample], original[sample], p, block=block)
            position += len(index)
        if position != len(y):
            raise ValueError(f"Missing or extra history in {group}/{unit}.")

    def linear_comparisons(self):
        if self.inputs or "filters" not in self.__dict__:
            raise ValueError("Unmatched neural traces in the linear comparison.")
        self.baselines["linear"] = self.filters.score()
        return self.baselines

    def finish(self):
        if self.segments or self.inputs or not self.blocks:
            raise ValueError(f"Incomplete wiring comparison for {self.cohort}.")
        by_group = defaultdict(lambda: defaultdict(list))
        counts = defaultdict(int)
        for (group, unit, _), totals in self.blocks.items():
            by_group[group][unit].append(_errors(totals))
            counts[group] += totals[0]
        groups = {}
        for group, units in by_group.items():
            rows = [np.mean(values, axis=0) for values in units.values()]
            means = np.mean(rows, axis=0)
            data = nulls.forecast_comparison(means[:-1], self.draws, excluded=self.bank.metadata["excluded"])
            groups[group] = dict(**data, zero=_pair(means[-1]), units=len(units), windows=counts[group],
                                 per_unit={k: dict(measured=_pair(v[0]), own=_pair(v[1]), zero=_pair(v[-1]))
                                           for k, v in zip(units, rows)})
        if self.cohort in ("a1", "a2", "collie", "cord-transfer", "cord-paired", "single-transfer",
                           "single-development", "phase-identified"):
            self.linear_comparisons()
            baseline = self.baselines["linear"]["methods"]["Yaw history"]["per_unit"]
            expected = sum(row["samples"] for row in baseline.values())
            if any(g["windows"] != expected or g["per_unit"].keys() != baseline.keys() for g in groups.values()):
                raise ValueError("Wiring and DN filters require identical samples and units.")
        return dict(**self.bank.metadata, cohort=self.cohort, groups=groups, max_reconstruction_error=self.residual,
                    baselines=self.baselines, exploratory=True, version=1)


def contacts(yaw, series, info, label):
    """The contact reanalyses use the same trial histories and windows."""
    panel = current()
    if panel is None:
        return
    from digitalfly import foothold, foothold_study
    for key, values in yaw.items():
        fly, hz = info[key]["fly"], info[key]["hz"]
        i, target, _, _ = foothold_study.windows(values, hz)
        panel.segment(series[key][foothold.STATIC], i, hz)
        panel.consume(label, fly, target, series[key][foothold.DYNAMIC][i])


def compact(wiring):
    """Keep ranks, means and counts in small agent replies. The saved JSON retains all draws."""
    groups = {k: {name: value for name, value in g.items() if name not in ("draws", "per_unit")}
              for k, g in wiring["groups"].items()}
    return dict(wiring, groups=groups, wiring_sha256=None, baselines=compact_filters(wiring["baselines"]))


def compact_filters(filters):
    baselines = {}
    for key, data in filters.items():
        methods = {name: {k: v for k, v in row.items() if k != "per_unit"} for name, row in data["methods"].items()}
        baselines[key] = dict(data, methods=methods, timing=None)
    return baselines


def markdown(wiring):
    lines = ["", "## Measured and shuffled wiring", "",
             f"Exploration only. Same windows and unit weights within each group. Seed {wiring['seed']}, "
             f"{wiring['draws_per_family']} draws per family. Own pathway uses {wiring['own']}.",
             "", "| Group | Wiring | n | RMSE | MAE | p RMSE | p MAE | Joint p | Worst p |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for name, g in wiring["groups"].items():
        for kind in ("measured", "own", "zero"):
            data = g[kind]
            lines.append(f"| {name} | {kind} | 1 | {data['rmse']:.6f} | {data['mae']:.6f} | — | — | — | — |")
        for kind, family in g["families"].items():
            r, a = family["rmse"], family["mae"]
            lines.append(f"| {name} | {kind} | {r['n']} | {r['mean']:.6f} | {a['mean']:.6f} | "
                         f"{r['p_lower']:.4g} | {a['p_lower']:.4g} | {family['p_joint']:.4g} | "
                         f"{family['p_worst']:.4g} |")
        own = "yes" if g["beats_own"] else "no"
        lines.append(f"| {name} | both errors, all shuffles | — | — | — | — | — | {g['p_joint']:.4g} | "
                     f"{g['p_worst']:.4g} |")
        lines.append(f"| {name} | beats own on both | {own} | — | — | — | — | — | — |")
    lines.extend(["", "Errors in °/s. Shuffled rows show means. One-sided ranks include ties and add one. "
                  "Joint p takes the largest rank probability across required comparisons. Worst p counts "
                  "unsupported draws against measured wiring. No correction across studies.",
                  f"{wiring['support']} Excluded {len(wiring['excluded'])} unsupported draws. "
                  f"Maximum measured reconstruction error {wiring['max_reconstruction_error']:.3g}°/s.", ""])
    return "\n".join(lines)+filter_markdown(wiring["baselines"])


def filter_markdown(filters):
    lines = []
    for group, baseline in filters.items():
        label = "Collie" if group == "external" or baseline["yaw_guard_ms"] == 230 else "Rayshubskiy"
        lines.extend(["", f"### {label} {baseline['channel']} · Rayshubskiy-style linear filter", "",
                      baseline["note"], "",
                      f"Nominal 150 ms lead, yaw guard {baseline['yaw_guard_ms']} ms. "
                      "Historical rows retain their original delays and smoothed inputs. "
                      "Timing checks and limitations are in docs/DATA-WARNINGS.md.", "",
                      "| Method | RMSE | MAE | Lower RMSE than yaw history |",
                      "| --- | ---: | ---: | ---: |"])
        for name, data in baseline["methods"].items():
            lines.append(f"| {name} | {data['rmse']:.4f} | {data['mae']:.4f} | "
                         f"{data['wins_rmse_vs_yaw']}/{baseline['units']} |")
        lines.append("")
    return "\n".join(lines)
