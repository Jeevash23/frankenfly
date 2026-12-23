import numpy as np
import pytest

from digitalfly import taper_study as study, travel


def test_taper_and_size_matched_reference():
    v = np.array([-8., -3., 0., .5, 1., 2., 5.5, 9.])
    x = np.arange(len(v), dtype=float)+1.
    p = study.predictions(x, -x, v)
    np.testing.assert_allclose(p[study.TAPER], x*np.array([0., 1., 0., .25, 1., 1., .5, 0.]))
    np.testing.assert_allclose(p[study.FIXED], -p[study.TAPER])
    assert p[travel.GATED][0] == 1.
    assert abs(p[study.TAPER]).mean() == pytest.approx(abs(p[study.CONSTANT]).mean())
    changed = study.predictions(x, -x, np.maximum(v, 0.))
    assert changed[study.CONSTANT][-1] != p[study.CONSTANT][-1]
    assert changed[study.TAPER][-1] == p[study.TAPER][-1]
    with pytest.raises(ValueError):
        travel.taper(v)
    with pytest.raises(ValueError):
        study.predictions(x[:-1], -x, v)


def test_zero_outputs_and_animal_weighting():
    def sample(n, y):
        x = np.zeros(n)
        return x, x, x, x+y
    rows, group = study.summarize("Pairs", {"a": sample(12, 2.), "b": sample(60, 4.)})
    assert len(rows) == 16 and group["subjects"] == 2 and group["samples"] == 72
    assert group["unit"] == "pair" and not group["lower_all"] and not group["scale"]["passed"]
    assert group["averages"][study.TAPER]["mae"] == 3.
    assert group["averages"][study.CONSTANT]["rmse"] == 3.
