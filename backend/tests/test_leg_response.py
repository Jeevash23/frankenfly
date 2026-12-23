"""All inputs are synthetic. Never exercise the one-time study on a real recording."""
from dataclasses import replace
import io
import pickle
import tarfile

import numpy as np
import pytest
from scipy import sparse

from digitalfly import _tracking_columns as tables, leg_motion, leg_projection as g, leg_study as study


def graph():
    signs = np.array([1, 1, -1, -1, 1, 1, -1, -1])
    matrix = np.zeros((14, 14))
    for i, sign in enumerate(signs):
        matrix[8 + i % 6, i] = .2 * sign
        matrix[(i + 1) % len(signs), i] = .1 * sign
    inp = np.zeros((14, 5))
    inp[np.arange(5), np.arange(5)] = 1
    inp[12, 1] = .6
    return g.Projection(sparse.csr_matrix(matrix), inp, signs, np.repeat(["A", "B"], 4),
                        np.arange(6), "fixture")


def test_all_controls_match_dense_and_unsigned_sign_ties():
    model = graph()
    w = model.matrix.toarray()
    b = model.inputs
    bank = g.bank(model, draws=4)
    values = np.array(bank["prediction"])
    assert values.shape == (22, 2, 5, 3)
    for j, (a, x) in enumerate(((w, b), (abs(w), abs(b)))):
        expected = abs(x + a @ x + a @ a @ x)[-3:].T
        for i, row in enumerate(expected):
            np.testing.assert_allclose(values[0, j, i], row / row.sum() if row.sum() else np.full(3, 1/3))
    np.testing.assert_allclose(values[1, 0, 0], np.full(3, 1/3))
    np.testing.assert_allclose(values[1, 0, 1], [0., 1., 0.])
    for x in values[10:14, 1]:
        np.testing.assert_allclose(x, values[0, 1])
    for draw in list(g.wiring(model, 4))[-4:]:
        assert draw.family == "segment"
        for i in (0, 2, 4, 6):
            np.testing.assert_array_equal(draw.inputs[i:i+2].sum(0), b[i:i+2].sum(0))
        np.testing.assert_array_equal(draw.inputs[8:], b[8:])
    with pytest.raises(ValueError, match="six"):
        g.bank(replace(model, motor_pool=np.zeros(6)), draws=1)


def table():
    t = np.arange(8900) * .01
    f = {k: np.zeros_like(t) for k in leg_motion.WANTED}
    f["t"] = t
    for i in (700, 2200, 3700, 5200, 6700):
        f["laser_stim"][i:i+500] = 1.
        f["laser_power_uW"][i:i+500] = 10.
        f["laser_start"][i] = 1.
        f["laser_stop"][i+500] = 1.
    # A moving camera adds a common constant speed to all four landmarks.
    for name in leg_motion.TRACKS:
        f[name + "_x"] = t.copy()
    f["frtita_x"] += np.cumsum(f["laser_stim"]) * .2
    return f


def test_two_guarded_windows_and_anchor():
    frame = table()
    s = leg_motion.session(frame)
    assert s["pulses"] == s["used"] == 5
    np.testing.assert_allclose(s["during"], [[20., 0., 0.]] * 5)
    np.testing.assert_allclose(s["before"], np.zeros((5, 3)), atol=1e-9)
    np.testing.assert_allclose(s["camera_before"], np.ones((5, 3)))
    for i in s["start_frames"]:
        frame["hrtita_y"][i - 24:i + 25] += 2.
    assert leg_motion.session(frame)["during"] == s["during"]
    assert leg_motion.session(frame)["before"] == s["before"]
    profiles = leg_motion.fly_profiles([s, s])
    np.testing.assert_allclose(profiles["change"], [1., 0., 0.])
    np.testing.assert_array_equal(leg_motion.contrast(np.zeros(3), np.zeros(3)), np.zeros(3))
    with pytest.raises(ValueError):
        leg_motion.fly_profiles([])


@pytest.mark.parametrize("key,where,bad", [("laser_start", 700, 0.), ("laser_stop", 1200, 0.),
                                         ("laser_power_uW", slice(700, 1200), 20.), ("t", 80, 0.),
                                         ("t", 200, np.nan), ("frtita_y", 752, np.nan),
                                         ("frcofe_x", 752, 2000.), ("laser_stim", 701, -1.)])
def test_broken_clock_or_insufficient_pulses(key, where, bad):
    frame = table()
    frame[key][where] = bad
    with pytest.raises(ValueError):
        leg_motion.session(frame)


def test_literal_table_is_inert_and_rejects_truncation(capsys):
    class Sentinel:
        def __reduce__(self):
            return print, ("must never run",)
    data = pickle.dumps(Sentinel(), protocol=4)
    assert tables.parse(data).kind == "builtins.print"
    with pytest.raises(ValueError, match="frame"):
        tables.read_columns(data, {"clk"})
    assert capsys.readouterr().out == ""
    for invalid in (data[:-1], data + b"x", b"malformed", b"\x80\x04N."):
        with pytest.raises(ValueError):
            tables.read_columns(invalid, {"clk"})


@pytest.mark.parametrize("old", [True, False])
def test_legacy_and_recent_numeric_columns(monkeypatch, old):
    node = tables.Node
    array = np.array([[0., 1., 2.], [2., 4., 6.]])
    dtype = node("numpy.dtype", ("f8", False, True), (3, "<"))
    values = node("array", (), (1, (2, 3), dtype, False, array.astype("<f8").tobytes()))
    loc = node("builtins.slice", (0, 2, 1))
    index = node("index", (None, {"data": node("array", (), (["a", "b"],))}))
    mgr = node("pandas.core.internals.managers.BlockManager", ((node("block", (values, loc)),), (index,)))
    if old:
        mgr.args = ()
        mgr.state = (None, None, None, {"0.14.1": {"axes": (index,), "blocks": [{"values": values, "mgr_locs": loc}]}})
    monkeypatch.setattr(tables, "parse", lambda _: node("pandas.core.frame.DataFrame", (), {"_mgr": mgr}))
    np.testing.assert_array_equal(tables.read_columns(b"", {"b"})["b"], array[1])
    with pytest.raises(ValueError, match="Missing"):
        tables.read_columns(b"", {"c"})
    dtype.args = ("O8",)
    with pytest.raises(ValueError, match="numeric"):
        tables.read_columns(b"", {"a"})


def test_wrong_session_or_unverified_archive_is_rejected(tmp_path):
    p = tmp_path / "fly_novideo.tar.gz"
    key = "003_nohead_t1_p10"
    with tarfile.open(p, "w:gz") as f:
        member = tarfile.TarInfo(f"fly/{key}/processed/beh_df.pkl")
        member.size = 3
        f.addfile(member, io.BytesIO(b"bad"))
    with pytest.raises(ValueError, match="checksum"):
        leg_motion.archive(p, [key], "different")
    with pytest.raises(ValueError, match="unique"):
        leg_motion.archive(p, ["../" + key], "different")
    import hashlib
    report = leg_motion.archive(p, [key], hashlib.sha256(p.read_bytes()).hexdigest())
    assert not report["sessions"] and "protocol" in report["exclusions"][key]

def fake_response(bank):
    out = []
    profiles = np.asarray(bank["prediction"])[0, 0]
    for i, (line, values) in enumerate(zip(g.LINES, profiles)):
        for j in range(3):
            q = {"trace_sha256": str(i * 3 + j), "used": 5,
                 "previous": [[1., 2., 3.]], "before": [[1., 1., 1.]], "during": [2 + values],
                 "camera_before": [[1., 1., 1.]], "camera_during": [2 + values]}
            out.append({"line": line, "file_id": i * 3 + j, "sessions": {"session": q}, "exclusions": {}})
    return out


def test_joint_test_counts_line_assignments_and_conservative_ties(monkeypatch):
    monkeypatch.setattr(study, "BOOTSTRAPS", 120)
    draws = 23
    bank = g.bank(graph(), draws=draws)
    # A synthetic perfect predictor, contrasted to a strictly worse fixed profile.
    rng = np.random.default_rng(254)
    values = rng.dirichlet([2, 1, 1], size=(2 + len(g.FAMILIES) * draws, 2, len(g.LINES)))
    bank["prediction"] = values.tolist()
    fake = fake_response(bank)
    report = study.summarize(fake, bank)
    assert report["status"] == "pass" and report["scores"]["signed"]["matches"] == 5
    assert report["scores"]["signed"]["assignment_p"] == pytest.approx(1 / 120)
    assert report["interval"] == pytest.approx([1, 1])
    assert all(row["flies"] == 3 and row["pulses"] == 15 for row in report["rows"])
    assert report["baselines"]["bilateral_linear"] == 0
    assert study.summarize(fake[:-1], bank)["status"] == "inconclusive"
    assert study.summarize(fake[:-3], bank, development=True)["phase"] == "development"
    # Only one family is tied. The other controls cannot compensate.
    for k in range(2, draws + 2):
        bank["prediction"][k][0] = bank["prediction"][0][0]
    tied = study.summarize(fake, bank)
    assert tied["status"] == "fail" and not tied["rules"]["wiring"]
    assert tied["scores"]["signed"]["controls"]["weights"]["ties"] == draws
    assert tied["scores"]["signed"]["max_rank_p"] == 1.
    assert study._top(np.array([.3, .35, .35])) == "tie"
    assert study._top(np.ones(3)) == "tie"


def test_line_and_leg_intercepts_and_duplicate_guards():
    rng = np.random.default_rng(121)
    x = rng.normal(size=(5, 3))
    y = x + rng.normal(size=(5, 1)) + rng.normal(size=(1, 3))
    assert study.similarity(x, y) == pytest.approx(1.)
    assert study.similarity(x, np.ones((5, 3))) == 0.
    assert study.similarity(x, -x) == pytest.approx(-1.)
    with pytest.raises(ValueError):
        study.unit(np.array([[0, 1, np.nan]]))
    bank = g.bank(graph(), draws=3)
    rows = fake_response(bank)
    with pytest.raises(ValueError, match="Duplicate"):
        study.summarize(rows + rows[:1], bank)
    with pytest.raises(ValueError, match="appears more"):
        study.summarize(rows + [dict(rows[0], file_id=300)], bank)
    bank["prediction"].pop()
    with pytest.raises(ValueError, match="inconsistent wiring"):
        study.summarize(rows, bank)


def test_per_pulse_then_per_fly_means():
    a = {"previous": [[0., 0., 0.]], "before": [[0., 0., 0.]], "during": [[2., 0., 0.]] * 9,
         "camera_before": [[0., 0., 0.]], "camera_during": [[1., 0., 0.]]}
    b = dict(a, during=[[0., 2., 0.]] * 2)
    # Two sessions contribute equally even at unequal pulse counts.
    np.testing.assert_allclose(leg_motion.fly_profiles([a, b])["change"], [.5, .5, 0.])
