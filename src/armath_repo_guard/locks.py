"""Non-destructive dpkg/APT lock inspector and waiter (never kills dpkg!)."""

import os
import subprocess
import sys
import time
from typing import List, Tuple

APT_LOCK_RELPATHS = (
    os.path.join("var", "lib", "dpkg", "lock-frontend"),
    os.path.join("var", "lib", "dpkg", "lock"),
    os.path.join("var", "lib", "apt", "lists", "lock"),
    os.path.join("var", "cache", "apt", "archives", "lock"),
)


def _describe_lock_holder(lock_path):
    # type: (str) -> str
    try:
        proc = subprocess.run(
            ["fuser", lock_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            timeout=5,
        )
        pids = proc.stdout.strip().split()
        if pids:
            pid = pids[0]
            cmd_proc = subprocess.run(
                ["ps", "-p", pid, "-o", "comm="],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                timeout=5,
            )
            comm = cmd_proc.stdout.strip() or "unknown"
            return "PID {} ({})".format(pid, comm)
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "another apt/dpkg process"


def _is_lock_held(lock_path):
    # type: (str) -> bool
    if os.name != "posix" or not os.path.exists(lock_path):
        return False
    try:
        import errno
        import fcntl
    except ImportError:
        return False
    fd = None
    try:
        try:
            fd = os.open(lock_path, os.O_RDWR)
        except OSError as open_exc:
            if open_exc.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
                # Non-root read-only diagnose cannot open root-owned dpkg lock files for write.
                return False
            return False
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fd, fcntl.LOCK_UN)
            return False
        except OSError as lock_exc:
            if lock_exc.errno in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
                return True
            return False
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass


def inspect_apt_locks(root_dir="/"):
    # type: (str) -> List[Tuple[str, str]]
    """Return list of (lock_path, holder_description) currently held by dpkg/apt."""
    held = []  # type: List[Tuple[str, str]]
    for rel in APT_LOCK_RELPATHS:
        full_path = os.path.join(root_dir, rel)
        if _is_lock_held(full_path):
            held.append((full_path, _describe_lock_holder(full_path)))
    return held


def wait_for_apt_locks(timeout_sec=180, poll_interval=3, root_dir="/", quiet=False):
    # type: (int, int, str, bool) -> Tuple[bool, List[Tuple[str, str]]]
    """Wait politely for background apt/unattended-upgrades locks to clear without killing them."""
    deadline = time.time() + max(0, timeout_sec)
    first = True
    while True:
        held = inspect_apt_locks(root_dir=root_dir)
        if not held:
            return True, []
        if time.time() >= deadline:
            return False, held
        if not quiet:
            lock_path, holder = held[0]
            if first:
                sys.stdout.write(
                    "[WAIT] APT/dpkg lock held on {} by {} — waiting politely (never killing dpkg)...\n".format(
                        lock_path, holder
                    )
                )
                sys.stdout.flush()
                first = False
        time.sleep(max(1, poll_interval))
