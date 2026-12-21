"""Comparing turning with right − left readout activity, on labeled synthetic recordings and real runs."""
import csv
import json
import subprocess
import sys
from pathlib import Path
import numpy as np
import pytest
from digitalfly import compare
from digitalfly.simulation.experiment import Experiment
from digitalfly import toolkit

ROOT = Path(__file__).resolve().parents[2]


def synthetic_fly(gain=2.5, lag_s=.12, offset=3., seconds=60, rate_hz=100, seed=0):
    """A labeled fixture: rotation follows 2.5 deg/s per spike/s of (R − L), 120 ms later, plus noise."""
    rng = np.random.default_rng(seed)
    t = np.arange(0, seconds, 1 / rate_hz)
    left = 30 + 12 * np.sin(2 * np.pi * .23 * t) + rng.normal(0, 1, len(t))
    right = 30 + 12 * np.sin(2 * np.pi * .31 * t + 1) + rng.normal(0, 1, len(t))
    lagged = np.interp(t - lag_s, t, right - left, left=(right - left)[0])
    rotation = gain * lagged + offset + rng.normal(0, 4, len(t))
    return t, left, right, rotation


def test_fit_recovers_a_known_gain_lag_and_offset():
    fit = compare.fit_turning(compare.Recording(*synthetic_fly()))
    assert fit["gain"] == pytest.approx(2.5, rel=.03) and fit["lag_s"] == pytest.approx(.12, abs=.011)
    assert fit["offset_deg_s"] == pytest.approx(3, abs=.5) and fit["r2"] > .9 and fit["correlation_sign"] == 1
    flipped = compare.fit_turning(compare.Recording(*synthetic_fly(gain=-1.5)))
    assert flipped["correlation_sign"] == -1 and flipped["gain"] == pytest.approx(-1.5, rel=.05)


def test_recordings_load_from_the_documented_csv_and_reject_bad_files(tmp_path):
    t, left, right, rotation = synthetic_fly(seconds=20)
    path = tmp_path / "fly.csv"
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(compare.COLUMNS)
        writer.writerows(zip(t, left, right, rotation))
    loaded = compare.load_recording(path)
    assert loaded.source == "fly.csv" and loaded.units == "spikes/s"
    assert compare.fit_turning(loaded)["lag_s"] == pytest.approx(.12, abs=.011)
    np.savez(tmp_path / "fly.npz", t_s=t, rate_left_hz=left, rate_right_hz=right, rotational_velocity_deg_s=rotation)
    assert compare.fit_turning(compare.load_recording(tmp_path / "fly.npz"))["gain"] == pytest.approx(2.5, rel=.05)
    (tmp_path / "bad.csv").write_text("t_s,rate_left_hz\n0,1\n")
    with pytest.raises(ValueError, match="rate_right_hz"):
        compare.load_recording(tmp_path / "bad.csv")
    with pytest.raises(ValueError, match="increase"):
        compare.Recording([0, 2, 1], [1, 2, 3], [1, 2, 3], [0, 0, 0])
    with pytest.raises(ValueError, match="never changes"):
        compare.fit_turning(compare.Recording([0, 1, 2, 3], [1] * 4, [1] * 4, [0, 1, 0, 1]))


def test_a_model_run_turns_with_its_readout_by_construction(tmp_path):
    config = toolkit.configure({"engine": "toy", "neural_model": "connectome", "seed": 4}, stimulus=toolkit.target(60, 10))
    exp = Experiment(config, render=False)
    try:
        for _ in range(300):
            exp.advance()
        result = exp.export(tmp_path)
    finally:
        exp.close()
    run = Path(result["path"])
    model = compare.model_recording(run)
    assert model.readout == "DNa02" and model.units == "dimensionless rate"
    fit = compare.fit_turning(model)
    # The toy body turns at 4 × 1.4 × 2 × turn rad/s, so the fit is exact up to motor clipping.
    assert fit["correlation_sign"] == 1 and fit["lag_s"] <= .02 and fit["r2"] > .9
    side_by_side = compare.compare(compare.Recording(*synthetic_fly()), model)
    assert side_by_side["same_sign"] and side_by_side["gain_ratio_model_to_fly"] is None
    with pytest.raises(ValueError, match="not a readout"):
        compare.model_recording(run, "DNa01")
    out = tmp_path / "cli"
    printed = subprocess.run([sys.executable, str(ROOT / "scripts/toolkit.py"), "compare", "--run", str(run),
                              "--out", str(out)], capture_output=True, text=True, timeout=120)
    assert printed.returncode == 0, printed.stderr
    saved = json.loads(out.with_suffix(".json").read_text())
    assert "| model:" in printed.stdout and saved["fits"]["model"]["r2"] > .9 and saved["filters"]["model"] is None  # 3 s: too short


def test_steering_curve_bins_turning_by_target_bearing():
    t = np.linspace(0, 2, 201)
    x, y, yaw = t * 5, np.zeros_like(t), np.zeros_like(t)  # straight at a target dead ahead
    rows = compare.steering_curve(t, x, y, yaw, (20, 0))
    ahead = next(r for r in rows if r["bearing_from_deg"] == 0)
    assert ahead["samples"] == len(t) and ahead["mean_rightward_deg_s"] == 0
    assert sum(r["samples"] for r in rows) == len(t)


def synthetic_dual_mat(path, seconds=60, fs=10000, lag_s=.15, gain=2.0, positive_yaw="right", seed=1, stimulated=()):
    """A labeled fixture in the layout of the Rayshubskiy et al. dual recordings: two voltage traces with
    2.5 mV spikes at known Poisson times, and yaw following gain × (R − L true rate) after lag_s. During the
    `stimulated` (start_s, end_s) epochs the stim channel is on and the fly turns hard left, whatever DNa02 does."""
    import scipy.io
    rng = np.random.default_rng(seed)
    t_ephys = np.arange(seconds * fs) / fs
    t_ball = np.arange(seconds * 100) / 100 + .005
    rate = {"left": 40 + 30 * np.sin(2 * np.pi * .21 * t_ephys), "right": 40 + 30 * np.sin(2 * np.pi * .33 * t_ephys + 1)}
    shape = 2.5 * np.exp(-.5 * (np.arange(-30, 31) / 6) ** 2)
    traces, truth = {}, {}
    for side, key in (("left", "ephys_A"), ("right", "ephys_B")):
        spikes = np.flatnonzero(rng.random(len(t_ephys)) < rate[side] / fs)
        spikes = spikes[np.concatenate([[True], np.diff(spikes) > 40])]  # no overlapping spikes
        v = rng.normal(0, .05, len(t_ephys)) - 45  # spikes about 30 noise SDs tall, like the real recordings
        for s in spikes[(spikes > 30) & (spikes < len(v) - 31)]:
            v[s - 30:s + 31] += shape
        traces[key], truth[side] = v, spikes
    true_difference = np.interp(t_ball - lag_s, t_ephys, rate["right"] - rate["left"])
    rightward = gain * true_difference + rng.normal(0, 5, len(t_ball))
    stim = np.zeros(len(t_ephys), dtype=np.uint8)
    for start, end in stimulated:
        stim[(t_ephys >= start) & (t_ephys < end)] = 1
        rightward[(t_ball >= start) & (t_ball < end + .3)] = -300  # the response outlasts the light by 0.3 s
    yaw = (rightward if positive_yaw == "right" else -rightward) / compare.RAYSHUBSKIY_YAW_TO_DEG_S
    scipy.io.savemat(path, {"ephys_A": traces["ephys_A"][:, None], "ephys_B": traces["ephys_B"][:, None],
                            "ephys_SR": float(fs), "ball_SR": 100.0, "t_ephys": t_ephys[:, None], "t_ball": t_ball[:, None],
                            "yaw": yaw[:, None], "fwd": np.zeros((len(t_ball), 1)), "lat": np.zeros((len(t_ball), 1)),
                            "stim": stim[None, :]})
    return truth


def test_dual_recordings_convert_to_rates_and_rightward_turning(tmp_path):
    path = tmp_path / "dual.mat"
    truth = synthetic_dual_mat(path)
    recording, summary = compare.rayshubskiy_recording(path)
    for side in ("left", "right"):
        assert summary["spikes"][side] == pytest.approx(len(truth[side]), rel=.05)
    assert summary["conversion"]["left"] == "ephys_A" and summary["conversion"]["positive_yaw"] == "right"
    for side, rates in (("left", recording.left), ("right", recording.right)):  # injected spikes per second
        assert rates.mean() == pytest.approx(len(truth[side]) / 60, rel=.05)
    fit = compare.fit_turning(recording)
    # Rates estimated from ~40 spikes/s with 25 ms smoothing are noisy: that attenuates the fitted gain and
    # flattens the lag optimum of these slow signals, but not the sign.
    assert fit["correlation_sign"] == 1 and .03 <= fit["lag_s"] <= .25 and .4 * 2 < fit["gain"] <= 2.1
    assert compare.fit_filter(recording)["heldout_r2"] > .5
    flipped, _ = compare.rayshubskiy_recording(path, positive_yaw="left")
    assert compare.fit_turning(flipped)["correlation_sign"] == -1
    out = tmp_path / "dual.csv"
    compare.save_recording(recording, out)
    assert compare.fit_turning(compare.load_recording(out))["lag_s"] == fit["lag_s"]
    with pytest.raises(ValueError):
        compare.rayshubskiy_recording(path, positive_yaw="up")


def test_samples_marked_invalid_are_left_out_of_both_fits(tmp_path):
    t, left, right, rotation = synthetic_fly()
    clean = compare.Recording(t, left, right, rotation)
    corrupted = rotation.copy()
    epochs = (t % 15 >= 10) & (t % 15 < 12)  # 2 s of every 15 s driven by something else
    corrupted[epochs] = -200
    assert compare.fit_turning(compare.Recording(t, left, right, corrupted))["r2"] < .5
    masked = compare.Recording(t, left, right, corrupted, valid=~epochs)
    fit, filt = compare.fit_turning(masked), compare.fit_filter(masked, max_lag_s=.3)
    assert fit["gain"] == pytest.approx(2.5, rel=.03) and fit["lag_s"] == pytest.approx(.12, abs=.011) and fit["r2"] > .9
    assert fit["samples"] < compare.fit_turning(clean)["samples"] * .9 and filt["heldout_r2"] > .9
    # All valid: exactly the unmasked fits.
    assert compare.fit_turning(compare.Recording(t, left, right, rotation, valid=np.ones(len(t)))) == compare.fit_turning(clean)
    out = tmp_path / "masked.csv"
    compare.save_recording(masked, out)
    assert out.read_text().splitlines()[0].endswith(",valid")
    assert compare.fit_turning(compare.load_recording(out))["gain"] == pytest.approx(fit["gain"], rel=1e-3)
    compare.save_recording(clean, out)
    assert out.read_text().splitlines()[0] == ",".join(compare.COLUMNS)
    with pytest.raises(ValueError, match="valid"):
        compare.Recording(t, left, right, rotation, valid=[True])


def test_stimulus_mask_covers_the_epoch_and_the_margin_after_it():
    t_stim = np.arange(0, 10, .001)
    stim = (t_stim >= 2) & (t_stim < 3)
    t = np.arange(0, 10, .01) + .005
    mask = compare.stimulus_mask(stim, t_stim, t, margin_s=.5)
    assert not mask[t < 2].any() and mask[(t > 2) & (t < 3.5)].all() and not mask[t > 3.501].any()
    assert not compare.stimulus_mask(np.zeros(len(t_stim)), t_stim, t).any()


def test_stimulation_epochs_are_excluded_from_recorded_fly_fits_by_default(tmp_path):
    path = tmp_path / "stimulated.mat"
    synthetic_dual_mat(path, stimulated=[(10, 12), (30, 32), (50, 52)])
    masked, summary = compare.rayshubskiy_recording(path)
    kept, included = compare.rayshubskiy_recording(path, exclude_stimulus=False)
    assert summary["stimulus_fraction"] == pytest.approx(.1, abs=.001)
    assert summary["stimulus"]["excluded"] and summary["stimulus"]["margin_s"] == compare.STIMULUS_MARGIN_S
    assert summary["stimulus"]["excluded_fraction"] == pytest.approx(3 * 2.5 / 60, abs=.01)
    assert not included["stimulus"]["excluded"] and included["stimulus"]["excluded_fraction"] == 0
    fit, unmasked = compare.fit_turning(masked), compare.fit_turning(kept)
    assert fit["correlation_sign"] == 1 and .8 < fit["gain"] <= 2.1 and fit["r2"] > 2 * unmasked["r2"]
    assert compare.fit_filter(masked)["heldout_r2"] > .5 > compare.fit_filter(kept)["heldout_r2"]
    printed = subprocess.run([sys.executable, str(ROOT / "scripts/toolkit.py"), "compare", "--recording", str(path),
                              "--out", str(tmp_path / "fit")], capture_output=True, text=True, timeout=120)
    assert printed.returncode == 0, printed.stderr
    assert "left out of the fits" in printed.stdout and "| fly | spikes/s |" in printed.stdout
    saved = json.loads((tmp_path / "fit.json").read_text())
    assert saved["fits"]["fly"]["r2"] == pytest.approx(fit["r2"]) and saved["rates"]["fly"]["left"]["p99"] > 0


def test_the_linear_filter_predicts_held_out_turning():
    recording = compare.Recording(*synthetic_fly())
    filt = compare.fit_filter(recording, max_lag_s=.3)
    assert filt["heldout_r2"] > .9 and filt["peak_lag_s"] == pytest.approx(.12, abs=.011)
    assert filt["summed_gain"] == pytest.approx(2.5, rel=.05) and len(filt["kernel"]) == 31
    noise = compare.Recording(*synthetic_fly(gain=0))
    assert compare.fit_filter(noise, max_lag_s=.3)["heldout_r2"] < .05


def test_jumping_target_runs_export_for_comparison(tmp_path):
    config = toolkit.configure({"engine": "toy", "neural_model": "connectome", "seed": 2})
    result = toolkit.jumping_target_run(config, duration_s=3, every_s=1, seed=5, export_dir=tmp_path)
    run = Path(result["path"])
    events = json.loads((run / "metadata.json").read_text())["events"]
    assert sum(e["kind"] == "stimulus" for e in events) == 3 and result["samples"] == 301
    assert compare.model_recording(run).readout == "DNa02"


def test_recorded_downloads_are_complete_and_verified(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("fetch_recording", ROOT / "scripts/fetch_recording.py")
    fetch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fetch)
    for record in json.loads((ROOT / "data/recordings/downloads.json").read_text()):
        assert record["url"].startswith("https://") and record["bytes"] > 0 and "CC0" in record["license"]
        assert len(record["sha256"]) == 64 and len(record["md5"]) == 32 and record["retrieved_utc"]
    sample = tmp_path / "sample.bin"
    sample.write_bytes(b"fly")
    import hashlib
    good = {"bytes": 3, "md5": hashlib.md5(b"fly").hexdigest(), "sha256": hashlib.sha256(b"fly").hexdigest()}
    assert fetch.verify(sample, good) == []
    assert len(fetch.verify(sample, {**good, "bytes": 4, "sha256": "0" * 64})) == 2


@pytest.mark.skipif(not (ROOT / ".cache/recordings/rayshubskiy2025-a2_d_13.mat").is_file(),
                    reason="needs the downloaded recording (scripts/fetch_recording.py)")
def test_the_downloaded_recording_converts_as_documented():
    # The documented v0.5 numbers include the stimulus epochs (--include-stimulus).
    recording, summary = compare.rayshubskiy_recording(ROOT / ".cache/recordings/rayshubskiy2025-a2_d_13.mat",
                                                       exclude_stimulus=False)
    assert summary["duration_s"] == 575 and summary["spikes"] == {"left": 571, "right": 1888}
    fit = compare.fit_turning(recording)
    assert fit["lag_s"] == pytest.approx(.18) and fit["gain"] == pytest.approx(3.359, abs=.001)
    assert compare.fit_filter(recording)["heldout_r2"] == pytest.approx(.097, abs=.001)


def delayed_trace(name, seed, delay, length=600):
    rng = np.random.default_rng(seed)
    t = np.arange(length) / 100
    left, right = rng.uniform(1, 20, size=(2, length))
    yaw = np.roll(right - left, delay) * 2 + 5
    return compare.Recording(t, left, right, yaw, source=name)


def test_lag_calibration_freezes_the_simulation_gain_and_respects_entire_history(tmp_path):
    from digitalfly import studies
    model = delayed_trace("model", 1, 2)
    dev = delayed_trace("development", 2, 18)
    test = delayed_trace("test", 3, 18)
    altered = delayed_trace("other run", 4, 17)
    test.valid[100] = False
    result = compare.turning_benchmark(model, dev, [test], altered)
    assert result["model"]["lag_s"] == .02 and result["calibrated_lag_s"] == .18
    assert result["model"]["gain"] == pytest.approx(2)
    assert result["model"]["offset_deg_s"] == pytest.approx(5)
    row = result["tests"][0]
    assert row["samples"] == 600 - 50 - 51
    assert row["scores"]["lag_only"]["rmse_deg_s"] < 1e-10
    assert row["scores"]["lag_no_offset"]["rmse_deg_s"] == pytest.approx(5)
    assert row["scores"]["alternate_run"]["rmse_deg_s"] > 1
    directory = tmp_path / "runs/toolkit"
    directory.mkdir(parents=True)
    (directory / "test.json").write_text(json.dumps(dict(command="compare", turning_test=result), allow_nan=False))
    (directory / "old.json").write_text(json.dumps(dict(command="compare")))
    table = studies.evidence(tmp_path, studies.Evidence(reports=["test", "old"]))
    assert table["outcomes"]["lag_only mean RMSE (°/s)"][0] < 1e-10


def test_lag_selection_and_filter_are_blind_to_test_rotation_and_duration():
    model = delayed_trace("model", 1, 2)
    dev = delayed_trace("development", 2, 18)
    a = delayed_trace("A", 3, 18)
    b = delayed_trace("B", 4, 7, length=1600)
    one = compare.turning_benchmark(model, dev, [a])
    a.rotation[:] = 0
    two = compare.turning_benchmark(model, dev, [a, b])
    for field in ("model", "calibrated_lag_s", "filter_weights", "development"):
        assert one[field] == two[field]
    assert two["tests"][0]["scores"]["original"]["r2"] is None
    assert two["tests"][0]["scores"]["offset_only"]["rmse_deg_s"] == pytest.approx(5)
    assert two["tests"][0]["scores"]["lag_only"]["rmse_deg_s"] > 1
    for name, stats in two["across_test_recordings"].items():
        values = [r["scores"][name]["rmse_deg_s"] for r in two["tests"]]
        assert stats["mean_rmse_deg_s"] == pytest.approx(np.mean(values))


def test_lag_benchmark_rejects_leakage_mismatches_and_empty_windows():
    model = delayed_trace("model", 1, 2)
    dev = delayed_trace("development", 2, 18)
    test = delayed_trace("test", 3, 18)
    with pytest.raises(ValueError, match="distinct"):
        compare.turning_benchmark(model, dev, [dev])
    with pytest.raises(ValueError, match="Repeated"):
        compare.turning_benchmark(model, dev, [delayed_trace("copy", 2, 18)])
    for key, value in (("units", "rate"), ("readout", "DNa01"), ("bin_s", .1)):
        old = getattr(test, key)
        setattr(test, key, value)
        with pytest.raises(ValueError, match="Match"):
            compare.turning_benchmark(model, dev, [test])
        setattr(test, key, old)
    for bad in (-1, float("nan"), float("inf"), 40):
        with pytest.raises(ValueError, match="maximum lag"):
            compare.turning_benchmark(model, dev, [test], max_lag_s=bad)
    test.valid[::10] = False
    with pytest.raises(ValueError, match="uninterrupted"):
        compare.turning_benchmark(model, dev, [test])


def test_linear_transfer_uses_training_only_and_a_minimum_rate_lag():
    model = delayed_trace("simulated", 7, 18)
    dev = delayed_trace("development", 6, 20)
    a = delayed_trace("unseen", 3, 21)
    paired = compare.transfer_turning(model, a)["matched_filter"]
    assert paired["filter"]["first_step"] == 15
    first = compare.turning_benchmark(model, dev, [a])
    assert "rayshubskiy_filter" in first["tests"][0]["scores"]
    a.rotation[:] = 0.
    second = compare.turning_benchmark(model, dev, [a])
    assert first["rate_baseline"] == second["rate_baseline"]
    assert compare.transfer_turning(model, a)["matched_filter"]["filter"] == paired["filter"]
