"""prune_sds: retention for the archiver's SDS day files (--keep-days)."""
import os

import pytest
from obspy import UTCDateTime

from seedlink_py_utils.archiver_cli import build_parser
from seedlink_py_utils.sds import prune_sds, sds_path

NOW = UTCDateTime("2026-03-05T10:00:00")          # day 064


def touch(root, nslc, t):
    path = sds_path(str(root), *nslc.split("."), UTCDateTime(t))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").close()
    return path


def test_keeps_today_and_keep_days_before(tmp_path):
    days = {d: touch(tmp_path, "PQ.VMPC..HHZ", NOW - d * 86400) for d in range(5)}
    removed = prune_sds(str(tmp_path), 2, now=NOW)
    assert sorted(removed) == sorted([days[3], days[4]])
    assert all(os.path.exists(days[d]) for d in (0, 1, 2))


def test_minimum_one_day_keeps_yesterday(tmp_path):
    y = touch(tmp_path, "PQ.VMPC..HHZ", NOW - 86400)
    assert prune_sds(str(tmp_path), 1, now=NOW) == [] and os.path.exists(y)
    with pytest.raises(ValueError):
        prune_sds(str(tmp_path), 0, now=NOW)


def test_only_matching_streams(tmp_path):
    mine = touch(tmp_path, "PQ.VMLP.11.HDF", NOW - 40 * 86400)
    blank = touch(tmp_path, "PQ.VMPC..HHZ", NOW - 40 * 86400)
    other = touch(tmp_path, "CN.WSLR..HHZ", NOW - 40 * 86400)
    removed = prune_sds(str(tmp_path), 30, ["PQ.VMLP.1?.HDF", "PQ.VMPC..HH?"], now=NOW)
    assert sorted(removed) == sorted([mine, blank]) and os.path.exists(other)


def test_year_boundary_and_empty_dirs(tmp_path):
    old = touch(tmp_path, "AM.RDC11.00.EHZ", "2025-12-20T00:00:00")
    keep = touch(tmp_path, "AM.RDC11.00.EHZ", "2026-03-01T00:00:00")
    assert prune_sds(str(tmp_path), 30, now=NOW) == [old]
    assert not os.path.exists(tmp_path / "2025") and os.path.exists(keep) and os.path.isdir(tmp_path)


def test_ignores_non_sds_files(tmp_path):
    p = touch(tmp_path, "PQ.VMPC..HHZ", NOW - 40 * 86400)
    stray = os.path.join(os.path.dirname(p), "notes.txt")
    misplaced = os.path.join(os.path.dirname(p), "PQ.VMLP.00.HHZ.D.2026.010")   # wrong station directory
    for f in (stray, misplaced):
        open(f, "w").close()
    assert prune_sds(str(tmp_path), 30, now=NOW) == [p]
    assert os.path.exists(stray) and os.path.exists(misplaced)


def test_dry_run_and_missing_root(tmp_path):
    p = touch(tmp_path, "PQ.VMPC..HHZ", NOW - 40 * 86400)
    assert prune_sds(str(tmp_path), 30, now=NOW, dry_run=True) == [p] and os.path.exists(p)
    assert prune_sds(str(tmp_path / "nope"), 30, now=NOW) == []


def test_cli_option():
    a = build_parser().parse_args(["PQ.VMPC..HHZ", "--archive", "/x", "--keep-days", "30"])
    assert a.keep_days == 30
    assert build_parser().parse_args(["PQ.VMPC..HHZ", "--archive", "/x"]).keep_days is None
