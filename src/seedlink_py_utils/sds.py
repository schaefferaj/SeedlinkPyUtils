"""SDS (SeisComP Data Structure) archive path utilities.

Layout:
    <ARCHIVE>/<YEAR>/<NET>/<STA>/<CHA>.D/<NET>.<STA>.<LOC>.<CHA>.D.<YEAR>.<JDAY>

One file per NSLC per day. Files grow as miniSEED records are appended.
"""

import fnmatch
import logging
import os
import re
from typing import Iterable, List, Optional

from obspy import UTCDateTime


log = logging.getLogger("seedlink_py_utils.sds")

_SDS_FILE = re.compile(
    r"^(?P<net>[^.]+)\.(?P<sta>[^.]+)\.(?P<loc>[^.]*)\.(?P<cha>[^.]+)\.D\.(?P<year>\d{4})\.(?P<jday>\d{3})$"
)


def sds_path(archive_root: str, net: str, sta: str, loc: str, cha: str,
             t: UTCDateTime) -> str:
    """Return the SDS file path for (N,S,L,C) on the day containing `t`."""
    year = t.year
    jday = t.julday
    return os.path.join(
        archive_root,
        f"{year:04d}",
        net,
        sta,
        f"{cha}.D",
        f"{net}.{sta}.{loc}.{cha}.D.{year:04d}.{jday:03d}",
    )


def ensure_sds_dir(path: str):
    """Create the parent directory of `path` if it doesn't exist."""
    os.makedirs(os.path.dirname(path), exist_ok=True)


def _matches(nslc: tuple, specs: List[tuple]) -> bool:
    return any(all(fnmatch.fnmatchcase(v, p) for v, p in zip(nslc, spec)) for spec in specs)


def prune_sds(archive_root: str, keep_days: int, streams: Optional[Iterable[str]] = None,
              now: Optional[UTCDateTime] = None, dry_run: bool = False) -> List[str]:
    """Delete SDS day files older than ``keep_days`` days; return their paths.

    A day file is deleted when its whole day ended more than ``keep_days`` days
    before the start of today (UTC): ``keep_days=30`` keeps today and the 30 days
    before it. ``keep_days`` must be at least 1, so the file being written and
    the previous day's (which can still receive late packets) are never touched.

    Only files with an SDS day-file name in their proper SDS directory
    (``<YEAR>/<NET>/<STA>/<CHA>.D/<NET>.<STA>.<LOC>.<CHA>.D.<YEAR>.<JDAY>``) are
    considered. With ``streams`` (``NET.STA.LOC.CHA`` specs, ``?``/``*`` allowed
    in every field) only matching files are deleted, so an archive shared with
    other writers keeps their files. Directories left empty are removed, up to
    but never including ``archive_root``.
    """
    if keep_days < 1:
        raise ValueError(f"keep_days must be at least 1, got {keep_days}")
    specs = None
    if streams is not None:
        specs = []
        for s in streams:
            bits = s.split(".")
            if len(bits) != 4:
                raise ValueError(f"stream must be NET.STA.LOC.CHA, got {s!r}")
            specs.append(tuple(bits))
    now = now or UTCDateTime()
    cutoff = UTCDateTime(now.year, now.month, now.day) - keep_days * 86400
    removed = []
    if not os.path.isdir(archive_root):
        return removed

    def subdirs(d):
        try:
            return sorted(e.name for e in os.scandir(d) if e.is_dir(follow_symlinks=False))
        except OSError as e:
            log.warning(f"prune: cannot list {d}: {e}")
            return []

    for year in subdirs(archive_root):
        if not re.fullmatch(r"\d{4}", year) or int(year) > cutoff.year:
            continue
        ydir = os.path.join(archive_root, year)
        for net in subdirs(ydir):
            for sta in subdirs(os.path.join(ydir, net)):
                for chad in subdirs(os.path.join(ydir, net, sta)):
                    if not chad.endswith(".D"):
                        continue
                    cdir = os.path.join(ydir, net, sta, chad)
                    try:
                        names = sorted(os.listdir(cdir))
                    except OSError as e:
                        log.warning(f"prune: cannot list {cdir}: {e}")
                        continue
                    for name in names:
                        m = _SDS_FILE.match(name)
                        if not m or (m["year"], m["net"], m["sta"], m["cha"] + ".D") != (year, net, sta, chad):
                            continue
                        if specs is not None and not _matches((m["net"], m["sta"], m["loc"], m["cha"]), specs):
                            continue
                        try:
                            day = UTCDateTime(year=int(m["year"]), julday=int(m["jday"]))
                        except Exception:
                            continue
                        if day + 86400 > cutoff:
                            continue
                        path = os.path.join(cdir, name)
                        if not os.path.isfile(path) or os.path.islink(path):
                            continue
                        if not dry_run:
                            try:
                                os.remove(path)
                            except OSError as e:
                                log.warning(f"prune: cannot remove {path}: {e}")
                                continue
                        removed.append(path)
                    if not dry_run:
                        for d in (cdir, os.path.dirname(cdir), os.path.dirname(os.path.dirname(cdir)), ydir):
                            try:
                                os.rmdir(d)        # only succeeds when empty
                            except OSError:
                                break
    return removed
