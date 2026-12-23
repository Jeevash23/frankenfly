import json

import numpy as np
import pytest

from digitalfly import serotonin_data as data, serotonin_response as model, serotonin_study as study


def toy():
    for j, (fly, count) in enumerate(data.COUNTS.items()):
        for i in range(count):
            name = fly+f"-{i:03d}"
            day = fly.split("-")[0]
            n = 20+i
            quiet = np.arange(n) % 2 == 0
            x = 20.*(~quiet)
            history = np.repeat(x[:, None], 20, axis=1)
            history[:, 1:] += 12.
            points = {k: x for k in model.POINTS}
            points[model.ZERO] = x*0.
            scales = {k: np.ones(n) for k in model.SCALES}
            scales[model.GREEN] = np.where(quiet, 1.1, 1.)
            signals = dict(history=history, **points, **scales)
            meta = dict(fly=fly, day=day, trial=f"{i:03d}", windows=n)
            y = np.full(n, 12.+2*j+i)
            yield name, meta, {model.PRIMARY: signals, model.GUARD: signals}, {model.PRIMARY: y, model.LATER: y+1.}, None


def test_equal_animal_weight_and_date_sensitivity_are_distinct():
    stream = list(toy())
    result = study.score(iter(stream))
    assert result["subjects"] == 5 and result["trials"] == 37 and result["dates"] == 4
    units = {}
    for _, meta, _, y, _ in stream:
        units.setdefault(meta["fly"], []).append(y[model.PRIMARY])
    means = [np.mean(np.concatenate(values)) for values in units.values()]
    assert result["averages"][model.ZERO]["mae"] == pytest.approx(np.mean(means))
    main = result["groups"][model.PRIMARY]
    assert main["date_average"]["point"][model.ZERO]["mae"] == pytest.approx(np.mean(means[:3]+[np.mean(means[3:])]))
    assert all(c[k]["sign_p_holm"] >= .1875 for c in result["pairs"].values() for k in study.LOSSES)
    assert len(json.dumps(result, allow_nan=False)) > 100
    assert "All distributions" in study.markdown(dict(result, source="toy", assumptions="input check"))
    with pytest.raises(ValueError, match="complete recording"):
        study.score(iter(stream[:-1]))
    with pytest.raises(ValueError, match="repeated"):
        study.score(iter(stream[:1]*2))


def test_no_quiet_windows_are_kept_and_missing_sessions_are_counted():
    records = list(toy())
    row = records[0]
    for issued in row[2].values():
        issued["history"][:, 0] = 11.
        issued[model.GREEN][:] = 1.
    records[1][1]["excluded"] = "incomplete"
    out = study.score(records)
    assert out["available"] == 37 and out["trials"] == 36
    assert out["records"][row[0]]["checks"][model.PRIMARY]["quiet"] == {}


def test_distributions_are_centered_on_guarded_motion_not_the_dynamic_control():
    _, _, pred, target, _ = next(toy())
    values = pred[model.PRIMARY]
    metrics = study.metrics(values, target[model.PRIMARY])
    values[model.DYNAMIC] = values[model.DYNAMIC]+72.
    changed = study.metrics(values, target[model.PRIMARY])
    assert metrics["ranges"] == changed["ranges"]
    assert metrics["point"][model.DYNAMIC] != changed["point"][model.DYNAMIC]
