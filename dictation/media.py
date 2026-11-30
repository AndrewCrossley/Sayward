"""Pause desktop media while dictating, then resume only what Sayward paused.

Linux talks MPRIS over the session bus (browsers, Spotify, VLC, mpv and most players).
Calls run on a background thread so capture starts without waiting on the bus.
"""
import subprocess
import sys
import threading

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


class MediaPauser:
    supported = sys.platform.startswith("linux")

    def __init__(self, pause=pause_playing, play=resume):
        self._pause, self._play = pause, play
        self._job = None
        self._lock = threading.Lock()

    def pause(self):
        if not self.supported:
            return
        with self._lock:
            if self._job:
                return  # already paused for this recording
            job = {"names": [], "thread": None}
            job["thread"] = threading.Thread(target=lambda: job["names"].extend(self._pause()), daemon=True)
            self._job = job
            job["thread"].start()

    def resume(self):
        with self._lock:
            job, self._job = self._job, None
        if not job:
            return

        def run():
            job["thread"].join()
            self._play(job["names"])
        threading.Thread(target=run, daemon=True).start()
