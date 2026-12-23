import hashlib
import io
import zlib

import numpy as np
import pytest

from digitalfly import voltage_data as v


def compressed(raw):
    z = zlib.compressobj(wbits=-15)
    stream = z.compress(raw)+z.flush()
    return stream, dict(csv_bytes=len(raw), csv_sha256=hashlib.sha256(raw).hexdigest())


def test_csv_chunks_validate_header_digest_extent_and_last_line():
    text = v.HEADER+b"\r\n1,-45,1,2,NaN\r\n3,-46,2,1,3"
    data, info = compressed(text)
    chunks = v.csv_chunks(io.BytesIO(data), info, chunk=3)
    np.testing.assert_array_equal(np.vstack(list(v.read_rows(chunks))), [[1, -45, 1, 2], [3, -46, 2, 1]])
    for bad, meta in ((data[:-2], info), (data+b"x", info), (data, dict(info, csv_bytes=1)),
                      (data, dict(info, csv_sha256="0"*64))):
        with pytest.raises(ValueError):
            list(v.csv_chunks(io.BytesIO(bad), meta))
    for bad in (text.replace(b"VM", b"wrong"), text.replace(b"3,-46", b"1.5,-46"), text+b",3"):
        with pytest.raises(ValueError):
            list(v.read_rows([bad]))


def test_id_change_and_nans_reset_voltage_bins_chunk_boundaries_do_not():
    n = v.BIN
    rows = np.tile([1., -48., .5, -.1], (6*n, 1))
    rows[n+10:4*n+10, 0] = 2
    rows[n+10:4*n+10, 1] = -34.
    rows[2*n+12, 2] = np.nan
    a, counts = v.reduce_rows([rows])
    b, other = v.reduce_rows(np.array_split(rows, [4, n, 2*n+12, 3*n+11, 4*n+10, 5*n]))
    assert counts == other and counts["missing"] == 1 and counts["omitted"] == 2*n-1
    np.testing.assert_array_equal(a, b)
    np.testing.assert_array_equal(a[:, v.FLY], [1, 2, 2, 1])
    np.testing.assert_array_equal(a[:, v.RUN], np.arange(4))
    np.testing.assert_array_equal(a[:, v.VM], [-48., -34., -34., -48.])
    np.testing.assert_allclose(a[:, v.FORWARD], .5*8.79)
    np.testing.assert_allclose(a[:, v.YAW], -15.89)
    assert np.all(a[:, v.LOW:] == 0)


def test_injected_events_and_refractory_window_are_local_to_one_bin():
    blocks = np.full((2, 100, 20), -50.)
    blocks[0, [10, 40, 42, 75]] += np.array([5., 8., 7., 10.])[:, None]
    blocks[1, 0] += 20.
    rates = v.rate_proxies(blocks.reshape(2, v.BIN))
    np.testing.assert_array_equal(rates, [[30., 20., 10.], [0., 0., 0.]])
    with pytest.raises(ValueError):
        v.rate_proxies(np.empty((2, 1)))


def test_voltage_cache_is_checked_even_when_raw_was_already_checked(tmp_path):
    table, meta = v.reduce_rows([np.tile([1., -45., .25, .5], (v.BIN, 1))])
    p = v.cache_file(tmp_path, "MDN")
    np.save(p, table)
    info = {"group": "MDN"}
    np.testing.assert_array_equal(v.verified_table(tmp_path, info, meta), table)
    np.save(p, table*2)
    with pytest.raises(ValueError, match="cache"):
        v.verified_table(tmp_path, info, meta)
