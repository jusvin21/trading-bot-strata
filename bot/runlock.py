"""
bot/runlock.py - only one run may change the saved prices, accounts and reports at a time.

The app's buttons and the 7 PM scheduled run are separate programs, so a lock inside one program
cannot stop the other. This lock is held by the operating system on data/run.lock. It is let go
automatically when the program ends, even after a crash, so it can never get stuck.

CODING IDEAS: operating-system file locks (msvcrt on Windows, fcntl elsewhere), context managers.
"""
from __future__ import annotations

import time
from contextlib import contextmanager

import config

LOCK_FILE = config.DATA_DIR / "run.lock"
SCHEDULED_WAIT = 30 * 60          # the evening run waits this long for the app to finish


class Busy(RuntimeError):
    pass


def _try(f) -> bool:
    try:
        import msvcrt
    except ImportError:
        import fcntl
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            return False
    try:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        return True
    except OSError:
        return False


def acquire(wait: float = 0, poll: float = 2.0, log=print):
    """Take the lock and return its open file: closing it, or ending the program, lets go.
    wait = seconds to wait for another run before giving up with Busy."""
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    f = open(LOCK_FILE, "a+")
    end, told = time.monotonic() + wait, False
    while not _try(f):
        left = end - time.monotonic()
        if left <= 0:
            f.close()
            raise Busy("Another run is updating the bot right now. Try again in a few minutes.")
        if not told:
            log("Another run is in progress; waiting for it to finish...")
            told = True
        time.sleep(min(poll, left))
    return f


@contextmanager
def run_lock(wait: float = 0, poll: float = 2.0, log=print):
    """Hold the lock for a `with` block."""
    f = acquire(wait, poll, log)
    try:
        yield
    finally:
        f.close()
