"""Media pause/resume around dictation, with fake players (never the real session bus)."""
import threading
from types import SimpleNamespace
import pytest
from dictation import media
from dictation.core import Config
from dictation.session import Session


def fake_bus(state):
    def bus(*args):
        if args[0] == "list":
            return "\n".join(f"{name} 1 proc user :1.{i} - -" for i, name in enumerate(state)) + "\n:1.99 2 x\n"
        if args[0] == "get-property":
            return f's "{state[args[1]]}"'
        if args[0] == "call":
            state[args[1]] = {"Pause": "Paused", "Play": "Playing"}[args[4]]
        return ""
    return bus


def test_pauses_only_playing_players_and_resumes_only_those(monkeypatch):
    state = {"org.mpris.MediaPlayer2.spotify": "Playing", "org.mpris.MediaPlayer2.vlc": "Paused",
             "org.mpris.MediaPlayer2.firefox": "Stopped"}
    monkeypatch.setattr(media, "bus", fake_bus(state))
    paused = media.pause_playing()
    assert paused == ["org.mpris.MediaPlayer2.spotify"]
    assert set(state.values()) == {"Paused", "Stopped"}
    media.resume(paused)
    assert state == {"org.mpris.MediaPlayer2.spotify": "Playing", "org.mpris.MediaPlayer2.vlc": "Paused",
                     "org.mpris.MediaPlayer2.firefox": "Stopped"}


def test_resume_skips_a_player_the_user_stopped_meanwhile(monkeypatch):
    state = {"org.mpris.MediaPlayer2.spotify": "Playing"}
    monkeypatch.setattr(media, "bus", fake_bus(state))
    paused = media.pause_playing()
    state["org.mpris.MediaPlayer2.spotify"] = "Stopped"
    media.resume(paused)
    assert state["org.mpris.MediaPlayer2.spotify"] == "Stopped"


def pauser(monkeypatch, calls):
    monkeypatch.setattr(media.MediaPauser, "supported", True)
    done = threading.Event()
    def play(names):
        calls.append(("play", names)); done.set()
    p = media.MediaPauser(pause=lambda: calls.append("pause") or ["p1"], play=play)
    return p, done


def test_pauser_pauses_once_per_recording_and_resume_is_idempotent(monkeypatch):
    calls = []
    p, done = pauser(monkeypatch, calls)
    p.pause(); p.pause()
    p.resume(); assert done.wait(2)
    p.resume()
    assert calls == ["pause", ("play", ["p1"])]


@pytest.fixture
def session(monkeypatch):
    calls = []
    p, done = pauser(monkeypatch, calls)
    desktop = SimpleNamespace(events=lambda: [], focus=lambda: 1, close=lambda: None)
    s = Session(Config(), desktop, lambda *_: None)
    s.media, s.calls, s.done = p, calls, done
    s.cue = lambda _: None; s.refresh_history = lambda: None
    s.set_state = lambda value, message: setattr(s, "state", value)
    s.recorder.start = lambda: None
    s.recorder.stop = lambda: "unused-public-fixture.wav"
    s.recorder.cancel = lambda: None
    s.submit = lambda *a, **k: None
    yield s
    s.shutdown(); s.executor.shutdown(wait=True)


@pytest.mark.parametrize("end", ["stop", "cancel", "shutdown"])
def test_recording_pauses_media_and_every_ending_resumes_it(session, end):
    session.toggle()
    assert session.state == "recording" and session.calls == ["pause"]
    {"stop": session.toggle, "cancel": session.cancel, "shutdown": session.shutdown}[end]()
    assert session.done.wait(2) and session.calls == ["pause", ("play", ["p1"])]


def test_toggle_off_leaves_media_alone(session):
    session.config.pause_media = False
    session.toggle(); session.toggle()
    assert session.calls == []
