"""Pause desktop media while dictating, cooperating with any other tool that does the same.

Shared "media hold" protocol (v1). Sayward and Tellword each carry their own copy, so
neither needs the other installed; when both are present they share one pause:

- State lives in $XDG_RUNTIME_DIR/media-hold/state.json, guarded by flock on state.lock:
  {"holds": {id: {"pid": int, "start": str}}, "paused": [mpris bus names]}.
- acquire(id): drop holds whose process is gone, add this hold, pause every MPRIS player
  that is Playing and add it to "paused".
- release(id): remove this hold (and dead ones); when no hold remains, resume each
  "paused" player that is still Paused, then clear the list.
Media therefore resumes only when the last holder lets go, and a crashed holder can never
leave it paused for good: the next acquire adopts its players, the next release resumes them.

Linux talks MPRIS over the session bus; calls run on one background thread, in order, so
capture starts without waiting on the bus.
"""
import concurrent.futures
import contextlib
import json
import os
import subprocess
import sys
from pathlib import Path

PLAYER = ("/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player")


def bus(*args):
    try:
        return subprocess.run(["busctl", "--user", "--timeout=2", *args],
                              capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def status(name):
    return bus("get-property", name, *PLAYER, "PlaybackStatus")


def players():
    for line in bus("list", "--no-legend", "--acquired").splitlines():
        name = line.split()[0] if line.split() else ""
        if name.startswith("org.mpris.MediaPlayer2."):
            yield name


def pause_playing():
    """Pause every player that is playing; return the ones paused."""
    paused = []
    for name in players():
        if '"Playing"' in status(name):
            bus("call", name, *PLAYER, "Pause")
            paused.append(name)
    return paused


def resume(names):
    for name in names:
        if '"Paused"' in status(name):  # not one the user stopped or restarted meanwhile
            bus("call", name, *PLAYER, "Play")


def hold_dir():
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/media-hold-{os.getuid()}"
    return Path(runtime) / "media-hold"


def start_time(pid):
    """Process start tick, so a reused pid is not mistaken for a live holder."""
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return None


@contextlib.contextmanager
def locked_state():
    import fcntl
    folder = hold_dir()
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "state.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            state = json.loads((folder / "state.json").read_text())
        except (OSError, ValueError):
            state = {}
        state = {"holds": dict(state.get("holds") or {}), "paused": list(state.get("paused") or [])}
        state["holds"] = {k: v for k, v in state["holds"].items()
                          if isinstance(v, dict) and v.get("start") is not None
                          and start_time(v.get("pid")) == v["start"]}
        yield state
        tmp = folder / "state.json.tmp"
        tmp.write_text(json.dumps(state))
        tmp.replace(folder / "state.json")


def acquire(hold_id, pid=None):
    pid = pid or os.getpid()
    with locked_state() as state:
        state["holds"][hold_id] = {"pid": pid, "start": start_time(pid)}
        for name in pause_playing():
            if name not in state["paused"]:
                state["paused"].append(name)


def release(hold_id):
    with locked_state() as state:
        state["holds"].pop(hold_id, None)
        if not state["holds"]:
            resume(state["paused"])
            state["paused"] = []


class MediaPauser:
    supported = sys.platform.startswith("linux")

    def __init__(self, hold_id=None):
        self.hold_id = hold_id or f"sayward-{os.getpid()}"
        self.held = False
        self._worker = concurrent.futures.ThreadPoolExecutor(max_workers=1)

    def _run(self, work):
        def safe():
            try:
                work(self.hold_id)
            except Exception:
                pass  # Media control is a courtesy; it must never disturb dictation.
        self._worker.submit(safe)

    def pause(self):
        if not self.supported or self.held:
            return
        self.held = True
        self._run(acquire)

    def resume(self):
        if not self.held:
            return
        self.held = False
        self._run(release)

    def wait(self):
        """Finish queued bus work (tests, Quit)."""
        self._worker.submit(lambda: None).result(timeout=10)
