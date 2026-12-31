"""Portable exclusive cross-process file locks.

Uses ``fcntl.flock`` on POSIX and ``msvcrt.locking`` on Windows (including the
Windows Python that runs under Wine). Both are real OS locks released when the
file handle closes, so a crashed holder does not leave a stale lock.
"""

from __future__ import annotations

import importlib
import os
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO

__all__ = ["exclusive_file_lock", "lock_handle", "unlock_handle"]

_WINDOWS = sys.platform == "win32"


def lock_handle(fh: IO[bytes] | IO[str], *, blocking: bool = True) -> None:
    """Acquire an exclusive lock on an open file handle."""
    if _WINDOWS:
        msvcrt = importlib.import_module("msvcrt")

        fd = fh.fileno()
        pos = os.lseek(fd, 0, os.SEEK_CUR)
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            mode = msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK
            # LK_LOCK retries for ~10 s then raises OSError; loop for parity
            # with blocking flock semantics.
            while True:
                try:
                    msvcrt.locking(fd, mode, 1)
                    break
                except OSError:
                    if not blocking:
                        raise
                    time.sleep(0.05)
        finally:
            os.lseek(fd, pos, os.SEEK_SET)
    else:
        import fcntl

        flags = fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB)
        fcntl.flock(fh.fileno(), flags)


def unlock_handle(fh: IO[bytes] | IO[str]) -> None:
    """Release a lock acquired with :func:`lock_handle`."""
    if _WINDOWS:
        msvcrt = importlib.import_module("msvcrt")

        fd = fh.fileno()
        pos = os.lseek(fd, 0, os.SEEK_CUR)
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        finally:
            os.lseek(fd, pos, os.SEEK_SET)
    else:
        import fcntl

        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


@contextmanager
def exclusive_file_lock(path: Path | str) -> Iterator[None]:
    """Hold an exclusive lock on ``path`` for the duration of the block."""
    lock_path = Path(path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+b") as fh:
        lock_handle(fh)
        try:
            yield
        finally:
            unlock_handle(fh)
