"""Shared media hold, with fake players (never the real session bus or hold state)."""
import json
import os
import subprocess
import sys
from types import SimpleNamespace
import pytest
from dictation import media
from dictation.core import Config
from dictation.session import Session

linux_hold = pytest.mark.skipif(not sys.platform.startswith('linux'), reason='MPRIS hold is Linux-only (fcntl, /proc); MediaPauser is a no-op elsewhere')


@pytest.fixture
def players(monkeypatch):
    state = {"org.mpris.MediaPlayer2.chromium": "Playing", "org.mpris.MediaPlayer2.vlc": "Paused"}

    def bus(*args):
        if args[0] == "list":
            return "\n".join(f"{name} 1 proc user :1.{i} - -" for i, name in enumerate(state)) + "\n:1.99 2 x\n"
        if args[0] == "get-property":
            return f's "{state[args[1]]}"'
        if args[0] == "call":
            state[args[1]] = {"Pause": "Paused", "Play": "Playing"}[args[4]]
        return ""
    monkeypatch.setattr(media, "bus", bus)
    return state


@linux_hold
def test_single_holder_pauses_only_playing_and_resumes_only_those(players):
    media.acquire("sayward-1")
    assert players == {"org.mpris.MediaPlayer2.chromium": "Paused", "org.mpris.MediaPlayer2.vlc": "Paused"}
    media.release("sayward-1")
    assert players == {"org.mpris.MediaPlayer2.chromium": "Playing", "org.mpris.MediaPlayer2.vlc": "Paused"}


@linux_hold
@pytest.mark.parametrize("first_out", ["sayward", "tellword"])
def test_media_stays_paused_until_the_last_holder_releases(players, first_out):
    media.acquire("tellword-1")
    media.acquire("sayward-1")  # sees chromium already paused, still shares the hold
    second_out = {"sayward": "tellword", "tellword": "sayward"}[first_out]
    media.release(f"{first_out}-1")
    assert players["org.mpris.MediaPlayer2.chromium"] == "Paused"
    media.release(f"{second_out}-1")
    assert players["org.mpris.MediaPlayer2.chromium"] == "Playing"


@linux_hold
def test_resume_skips_a_player_the_user_stopped_meanwhile(players):
    media.acquire("sayward-1")
    players["org.mpris.MediaPlayer2.chromium"] = "Stopped"
    media.release("sayward-1")
    assert players["org.mpris.MediaPlayer2.chromium"] == "Stopped"


@linux_hold
def test_a_crashed_holder_cannot_keep_media_paused(players):
    dead = subprocess.Popen([sys.executable, "-c", "pass"]); dead.wait()
    media.acquire("tellword-dead", pid=dead.pid)
    assert players["org.mpris.MediaPlayer2.chromium"] == "Paused"
    media.acquire("sayward-1")  # adopts the dead holder's player
    media.release("sayward-1")
    assert players["org.mpris.MediaPlayer2.chromium"] == "Playing"
    state = json.loads((media.hold_dir() / "state.json").read_text())
    assert state == {"holds": {}, "paused": []}


@linux_hold
def test_hold_records_a_live_process_identity():
    media.acquire("sayward-1")
    holds = json.loads((media.hold_dir() / "state.json").read_text())["holds"]
    assert holds["sayward-1"] == {"pid": os.getpid(), "start": media.start_time(os.getpid())}


def test_pauser_holds_once_per_recording_and_release_is_idempotent(monkeypatch):
    monkeypatch.setattr(media.MediaPauser, "supported", True)
    calls = []
    monkeypatch.setattr(media, "acquire", lambda hold: calls.append(("acquire", hold)))
    monkeypatch.setattr(media, "release", lambda hold: calls.append(("release", hold)))
    p = media.MediaPauser("sayward-test")
    p._run = lambda work: work(p.hold_id)
    p.pause(); p.pause(); p.resume(); p.resume()
    assert calls == [("acquire", "sayward-test"), ("release", "sayward-test")]


@pytest.fixture
def session(monkeypatch):
    desktop = SimpleNamespace(events=lambda: [], focus=lambda: 1, close=lambda: None)
    s = Session(Config(), desktop, lambda *_: None)
    s.calls = []
    s.media = SimpleNamespace(pause=lambda: s.calls.append("pause"), resume=lambda: s.calls.append("resume"))
    s.cue = lambda _: None; s.refresh_history = lambda: None
    s.set_state = lambda value, message: setattr(s, "state", value)
    s.recorder.start = lambda: None
    s.recorder.stop = lambda: "unused-public-fixture.wav"
    s.recorder.cancel = lambda: None
    s.submit = lambda *a, **k: None
    yield s
    s.shutdown(); s.executor.shutdown(wait=True)


@pytest.mark.parametrize("end", ["stop", "cancel", "shutdown"])
def test_recording_holds_media_and_every_ending_releases_it(session, end):
    session.toggle()
    assert session.state == "recording" and session.calls == ["pause"]
    {"stop": session.toggle, "cancel": session.cancel, "shutdown": session.shutdown}[end]()
    assert session.calls[:2] == ["pause", "resume"]


def test_toggle_off_leaves_media_alone(session):
    session.config.pause_media = False
    session.toggle(); session.toggle()
    assert "pause" not in session.calls
