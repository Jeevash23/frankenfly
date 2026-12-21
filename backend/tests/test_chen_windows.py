"""The zero-target warning distinguishes cancellation from zero channels."""
from pathlib import Path
import runpy

import numpy as np
import pytest

count = runpy.run_path(str(Path(__file__).resolve().parents[2]/"scripts/check_chen_windows.py"))["count"]


@pytest.mark.parametrize("hz", [20, 30])
def test_zero_motion_channels_are_counted_separately(hz):
    n = 120
    width = hz//10
    start = 2*hz + width
    windows = n-2*hz-2*width+1
    flow = np.zeros((n, 3))
    assert count(flow, hz).tolist() == [windows]*4
    flow[start, 0] = 1.
    assert count(flow, hz).tolist() == [windows]*3+[windows-1]
    flow[start:start+2, 2] = [1., -1.]
    assert count(flow, hz).tolist() == [windows, windows-1, windows-2, windows-2]
    flow[start, 2] = np.nan
    with pytest.raises(ValueError, match="finite"):
        count(flow, hz)
