"""No real recordings or behavioral values are required to check the design."""
from pathlib import Path
import runpy

import pytest

check = runpy.run_path(str(Path(__file__).resolve().parents[2]/"scripts/check_pugliese_design.py"))


def inventory(tmp_path, mutation=None):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    rows = []
    for trial in range(4):
        for i in range(4):
            r = {k: "constant" for k in check["DESIGN"]}
            r.update(fullfile=str(trial), fly="A", flyid=f"A_{trial//2}", stimlen=5.*(trial % 2),
                     mW=str(1+trial//2), fnum=i)
            rows.append(r)
    if mutation:
        mutation(rows)
    path = tmp_path/"sample.parquet"
    pq.write_table(pa.Table.from_pylist(rows), path, row_group_size=5)
    return check["count_design"](pq.ParquetFile(path), batch_size=3, frames=4)


def test_count_fly_once_across_blocks_and_batches(tmp_path):
    d = inventory(tmp_path)
    assert (d["flies"], d["blocks"], d["trials"], d["stimulated"], d["control"]) == (1, 2, 4, 2, 2)
    assert d["by_power"]["2"] == dict(flies=1, blocks=1, stimulated=1, control=1)
    assert not set(d["columns"]).intersection({"yaw", "stim", "walking_prob", "L1A_flex"})


@pytest.mark.parametrize("edit", [lambda rows: rows[1].update(fnum=0), lambda rows: rows.pop(),
                                    lambda rows: rows[-1].update(fly="other")])
def test_refuse_inconsistent_metadata(tmp_path, edit):
    with pytest.raises(ValueError):
        inventory(tmp_path, edit)
