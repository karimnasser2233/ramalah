"""Single-instance guard (v4) — shared lock-file helper.

Extracted from the app window (app/zaky_app.py #133, proven on the
laptop). A second launch of the same component finds the lock, reports
the existing instance, and exits instead of running twice.

Why it exists: on 27 Nov 2026 the laptop diagnosis found the voice loop
running TWICE (venv python + system Python312, same file, same start
time) and the receptionist twice too — the loop talked over itself and
the dashboard could not tell which instance was which. Every long-lived
component (voice loop, receptionist, call agent) now acquires its own
lock on startup; the supervisor checks the same locks before starting
a component it did not start itself.

Windows: msvcrt.locking (non-blocking, 1 byte). POSIX: fcntl.flock.
If locking itself fails, acquisition returns True (fail open — never
block startup for a lock problem). The lock file lives in the OS temp
dir and holds the holder's PID for diagnosis.
"""

import os
import tempfile


class SingleInstance:
    """Non-blocking single-instance lock on a named file in the temp dir."""

    def __init__(self, lock_name):
        self.lock_name = lock_name
        self.path = os.path.join(tempfile.gettempdir(), lock_name)
        self._fh = None

    def acquire(self):
        """Return True if this is the first instance, False if one runs."""
        try:
            if os.name == "nt":
                import msvcrt

                # "a+": create if missing, never truncate — a failed
                # contender must not erase the holder's PID.
                self._fh = open(self.path, "a+")
                try:
                    msvcrt.locking(self._fh.fileno(), msvcrt.LK_NBLCK, 1)
                    self._fh.seek(0)
                    self._fh.truncate()
                    self._fh.write(str(os.getpid()))
                    self._fh.flush()
                    return True
                except OSError:
                    self._fh.close()
                    self._fh = None
                    return False
            else:
                import fcntl

                self._fh = open(self.path, "a+")
                try:
                    fcntl.flock(self._fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    self._fh.seek(0)
                    self._fh.truncate()
                    self._fh.write(str(os.getpid()))
                    self._fh.flush()
                    return True
                except OSError:
                    self._fh.close()
                    self._fh = None
                    return False
        except OSError:
            # If locking itself fails, do not block startup.
            return True

    def release(self):
        try:
            if self._fh:
                self._fh.close()
                self._fh = None
            if os.path.exists(self.path):
                os.remove(self.path)
        except OSError:
            pass

    def holder_pid(self):
        """PID recorded in the lock file, or None."""
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                return int(fh.read().strip())
        except (OSError, ValueError):
            return None
