"""Optional issue recording: CLI contract, Back chooser and Back-then-Forward, without a display."""
import json
import os
import sys
import threading
from types import SimpleNamespace
import pytest
from dictation.core import Config
from dictation.issue import IssueRecorder, find_recorder
from dictation.session import HOLD_LIMIT, HOLD_SECONDS, ISSUE_TRAVEL_PX, SEEN_SECONDS, Session

FAKE_CLI = r'''#!/usr/bin/env bash
set -eu
root="$RECORD_ISSUE_ROOT"
case "$1" in
  start)
    [ ! -f "$root/.active" ] || { echo "record-issue: already recording: $(cat "$root/.active")" >&2; exit 1; }
    d="$root/20261122-120000"; mkdir -p "$d"
    echo '{"version": 1, "epoch": 1795400000.5, "max_s": 1800}' > "$d/session.json"
    echo "$d" > "$root/.active"
    [ ! -f "$root/warn" ] || echo "WARNING: voice recorder not running; see $d/voice.log" >&2
    echo "recording -> $d" ;;
  stop)
    if [ ! -f "$root/.active" ]; then
      [ -f "$root/unfinished" ] || { echo "record-issue: not recording" >&2; exit 1; }
      d=$(cat "$root/unfinished")
    else d=$(cat "$root/.active"); rm "$root/.active"; fi
    if [ -f "$root/fail-finalize" ]; then echo "$d" > "$root/unfinished"; echo "finalize: boom" >&2; exit 1; fi
    rm -f "$root/unfinished"; echo "bundle: $d"; echo "next: process $d" ;;
esac
'''


@pytest.fixture
def cli(tmp_path, monkeypatch):
    if sys.platform == "win32":
        pytest.skip("record-issue is a Linux shell CLI; the feature is absent on Windows")
    script = tmp_path / "record-issue"
    script.write_text(FAKE_CLI)
    script.chmod(0o700)
    root = tmp_path / "sessions"
    root.mkdir()
    monkeypatch.setenv("RECORD_ISSUE_ROOT", str(root))
    return script, root


def test_recorder_is_found_only_from_config_or_path_and_only_on_linux(cli, tmp_path, monkeypatch):
    script, _ = cli
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr("dictation.issue.sys.platform", "linux")
    assert find_recorder(Config()) == str(script)
    assert find_recorder(Config(issue_recorder=str(script))) == str(script)
    assert find_recorder(Config(issue_recorder=str(tmp_path / "missing"))) is None
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert find_recorder(Config()) is None
    monkeypatch.setattr("dictation.issue.sys.platform", "win32")
    assert find_recorder(Config(issue_recorder=str(script))) is None


def test_feature_is_absent_on_windows(tmp_path, monkeypatch):
    monkeypatch.setattr("dictation.issue.sys.platform", "win32")
    assert find_recorder(Config(issue_recorder=str(tmp_path))) is None and find_recorder(Config()) is None


def test_cli_contract_start_live_stop(cli):
    script, root = cli
    issue = IssueRecorder(str(script))
    assert issue.root == root and issue.live() is None
    bundle, epoch, max_s, mic = issue.start()
    assert bundle == str(root / "20261122-120000") and epoch == 1795400000.5 and max_s == 1800 and mic == "default"
    with pytest.raises(RuntimeError, match="already recording"):
        issue.start()
    assert issue.stop() == bundle and issue.last_bundle == bundle and issue.live() is None
    with pytest.raises(RuntimeError, match="not recording"):
        issue.stop()


def test_live_survives_a_missing_or_corrupt_session_file(cli):
    script, root = cli
    (root / ".active").write_text(str(root / "gone") + "\n")
    assert IssueRecorder(str(script)).live() == (str(root / "gone"), None, 0, "default")


def test_config_update_keeps_other_keys(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"model": "small", "button": 8}))
    Config.update_file(path, back_chooser=False)
    assert json.loads(path.read_text()) == {"model": "small", "button": 8, "back_chooser": False}
    assert Config.load(path).back_chooser is False
    assert [p.name for p in tmp_path.iterdir()] == ["config.json"]


class FakeIssue:
    def __init__(self):
        self.live_value, self.calls, self.last_bundle = None, [], None

    def live(self):
        return self.live_value


@pytest.fixture
def app(monkeypatch):
    clock = [100.0]; events = []; actions = []; pointer = [500, 400]; releases = {}
    monkeypatch.setattr("dictation.session.time.monotonic", lambda: clock[0])
    def consume():
        batch = events[:]; events.clear(); return batch
    desktop = SimpleNamespace(events=consume, focus=lambda: 42, pointer=lambda: tuple(pointer),
                              released=releases.get,
                              paste=lambda text, target: actions.append(("paste", text, target)),
                              enter=lambda target: actions.append(("enter", target)), close=lambda: None)
    instance = Session(Config(), desktop, lambda callback, *args: callback(*args))
    instance.clock, instance.events, instance.actions, instance.pointer = clock, events, actions, pointer
    instance.releases = releases
    instance.cue = lambda _: None; instance.refresh_history = lambda: None
    instance.set_state = lambda value, message: (setattr(instance, "state", value), setattr(instance, "message", message))
    instance.recorder.start = lambda: actions.append(("record",))
    instance.recorder.stop = lambda: "unused-public-fixture.wav"
    instance.recorder.cancel = lambda: actions.append(("cancel",))
    instance.submit = lambda work, callback, audio=None: None
    instance.show_chooser = lambda live, x, y: (actions.append(("chooser", live, x, y)), ISSUE_TRAVEL_PX)[1]
    instance.update_chooser = lambda travel: actions.append(("travel", travel))
    instance.hide_chooser = lambda: actions.append(("hide",))
    instance.issue_toggle = lambda: actions.append(("issue",))
    instance.issue = FakeIssue()
    yield instance
    instance.shutdown(); instance.executor.shutdown(wait=True)


def press(app, button, at):
    app.clock[0] = at; app.events[:] = [(button, at)]; app.poll(); app.events.clear()


def at(app, t):
    app.clock[0] = t; app.poll()


def release(app, t, button=8):
    app.releases[button] = (t, app.pointer[1]); at(app, t)


def test_a_tap_just_dictates_and_never_shows_the_chooser(app):
    press(app, 8, 100.0)
    release(app, 100.12)
    at(app, 100.0 + HOLD_SECONDS + 0.5)
    assert app.state == "recording" and app.actions == [("record",)] and app.chooser is None


def test_holding_shows_the_chooser_after_the_hold_delay(app):
    press(app, 8, 100.0)
    at(app, 100.0 + HOLD_SECONDS - 0.01)
    assert app.actions == [("record",)]
    at(app, 100.0 + HOLD_SECONDS + 0.001)
    assert app.actions == [("record",), ("chooser", False, 500, 400), ("travel", 0.0)]


def test_slide_down_and_release_switches_to_issue_recording(app):
    press(app, 8, 100.0); at(app, 100.4)
    app.pointer[1] += ISSUE_TRAVEL_PX // 2; at(app, 100.5)
    assert app.actions[-1] == ("travel", pytest.approx(0.5, abs=0.02))
    app.pointer[1] += ISSUE_TRAVEL_PX; at(app, 100.6)
    assert app.actions[-1] == ("travel", 1.0) and app.state == "recording"  # nothing happens until release
    release(app, 100.7)
    assert app.actions[-3:] == [("hide",), ("cancel",), ("issue",)] and app.state == "idle"


def test_pointer_movement_during_the_hold_delay_still_counts(app):
    press(app, 8, 100.0)
    app.pointer[1] += ISSUE_TRAVEL_PX + 5; at(app, 100.1)
    at(app, 100.0 + HOLD_SECONDS + 0.001)
    assert app.actions[-2:] == [("chooser", False, 500, 400), ("travel", 1.0)]


@pytest.mark.parametrize("move", [0, -200, ISSUE_TRAVEL_PX - 2])
def test_releasing_short_of_the_issue_stop_keeps_dictating(app, move):
    press(app, 8, 100.0); at(app, 100.4)
    app.pointer[1] += move; at(app, 100.5)
    release(app, 100.6)
    assert app.state == "recording" and app.actions[-1] == ("hide",)
    assert ("issue",) not in app.actions and ("cancel",) not in app.actions


def test_sliding_back_up_before_release_keeps_dictating(app):
    press(app, 8, 100.0); at(app, 100.4)
    app.pointer[1] += 200; at(app, 100.5)
    app.pointer[1] -= 200; at(app, 100.6)
    release(app, 100.7)
    assert app.state == "recording" and ("issue",) not in app.actions


def test_an_earlier_release_does_not_end_a_new_hold(app):
    app.releases[8] = (99.0, 400)
    press(app, 8, 100.0); at(app, 100.4)
    assert app.actions[-2] == ("chooser", False, 500, 400) and app.chooser


def test_a_lost_release_cannot_leave_the_chooser_up(app):
    press(app, 8, 100.0); at(app, 100.4)
    app.pointer[1] += 500; at(app, 100.0 + HOLD_LIMIT)
    assert app.chooser is None and app.actions[-1] == ("hide",) and ("issue",) not in app.actions


def test_stopping_dictation_closes_the_chooser(app):
    press(app, 8, 100.0); at(app, 100.4)
    app.cancel()
    at(app, 100.5)
    assert app.chooser is None and app.actions[-1] == ("hide",)


def test_live_recording_offers_stop(app):
    app.issue.live_value = app.issue_live = ("bundle", 1.0, 1800, "default")
    press(app, 8, 100.0); at(app, 100.4)
    assert app.actions[-2] == ("chooser", True, 500, 400)


def test_back_then_forward_during_capture_toggles_issue_recording(app):
    press(app, 8, 100.0); press(app, 9, 100.3)
    assert app.actions[-2:] == [("cancel",), ("issue",)] and app.state == "idle"


def test_chooser_can_be_switched_off_but_the_chord_remains(app):
    app.config.back_chooser = False
    press(app, 8, 100.0); at(app, 101.0)
    assert app.actions == [("record",)]
    press(app, 9, 100.3)
    assert app.actions[-1] == ("issue",)


def test_without_the_recorder_back_and_forward_are_unchanged(app):
    app.issue = None
    press(app, 8, 100.0); press(app, 9, 100.3); press(app, 9, 101.0)
    assert app.actions == [("record",)] and app.state == "recording"


def test_forward_while_idle_still_pastes_history(app):
    app.history.add("Hello world.")
    press(app, 9, 100.0)
    assert app.actions == [("paste", "Hello world. ", 42)]


def test_double_stop_submission_is_unaffected_by_issue_recording(app):
    app.issue.live_value = ("bundle", 1.0, 1800, "default"); app.issue_live = app.issue.live_value
    press(app, 8, 100.0); press(app, 8, 101.0); press(app, 8, 101.2)
    assert app.submit_requested and ("issue",) not in app.actions


def test_issue_toggle_runs_off_the_ui_thread_and_reports(app, cli):
    script, root = cli
    del app.issue_toggle  # use the real implementation
    app.issue = IssueRecorder(str(script))
    changed, done = [], threading.Event()
    app.issue_changed = lambda: changed.append((bool(app.issue_live), app.issue_busy))
    original = app.issue_done
    app.issue_done = lambda *args: (original(*args), done.set())
    app.state = "idle"
    app.issue_toggle()
    assert done.wait(10)
    assert app.issue_live and not app.issue_busy and changed[0] == (False, True) and changed[-1] == (True, False)
    assert app.state == "idle" and "Issue recording" in app.message
    done.clear(); app.issue_toggle()
    assert done.wait(10)
    assert app.issue_live is None and app.issue.last_bundle and "bundle saved" in app.message
    (root / ".active").write_text("x")  # an unfinished bundle the CLI refuses to replace
    app.issue_live = None
    done.clear(); app.issue_toggle()
    assert done.wait(10)
    assert app.state == "error" and "already recording" in app.message


def test_tick_follows_recordings_started_elsewhere(app):
    changed = []
    app.issue_changed = lambda: changed.append(bool(app.issue_live))
    app.state = "idle"
    app.issue.live_value = ("bundle", 1.0, 1800, "default"); app.tick()
    app.tick()
    app.issue.live_value = None; app.tick()
    assert changed == [True, False]


def test_failed_finalize_is_retried_by_the_next_toggle(app, cli):
    script, root = cli
    del app.issue_toggle
    app.issue = IssueRecorder(str(script))
    done = threading.Event()
    original = app.issue_done
    app.issue_done = lambda *args: (original(*args), done.set())
    app.issue_changed = lambda: None
    app.state = "idle"
    def toggle():
        done.clear(); app.issue_toggle(); assert done.wait(10)
    toggle()
    (root / "fail-finalize").write_text("")
    toggle()
    assert app.state == "error" and "boom" in app.message and app.issue_live is None and app.issue_unfinished
    (root / "fail-finalize").unlink()
    toggle()  # stop again, not start
    assert app.issue.last_bundle and not app.issue_unfinished and not (root / "unfinished").exists()
    assert "bundle saved" in app.message


def test_tray_meter_glows_and_shows_elapsed_time_while_issue_recording(monkeypatch):
    pytest.importorskip("gi")
    pytest.importorskip("Xlib")
    from dictation.app import App
    from dictation import app as app_module
    monkeypatch.setattr(app_module.time, "monotonic", lambda: 100)
    monkeypatch.setattr(app_module.time, "time", lambda: 1000 + 125)
    app = App.__new__(App)
    app.closed, app.state, app.issue_busy = False, "idle", False
    app.issue_live = ("bundle", 1000.0, 1800, "default")
    app.meter_level, app.meter_frame = 0, None
    started = []
    app.monitor = SimpleNamespace(running=False, level=0.9, level_updated_at=100, last_signal=99,
                                  start=lambda: (started.append(1), setattr(app.monitor, "running", True)))
    labels, icons = [], []
    app.issue_item = SimpleNamespace(get_label=lambda: labels[-1] if labels else "", set_label=labels.append)
    app.indicator = SimpleNamespace(set_icon_full=lambda path, _: icons.append(path))
    assert app.meter()
    assert started and labels[-1] == "Stop issue recording (2:05)"
    assert "issue-" in icons[-1] and not icons[-1].endswith("issue-0.svg")
    app.monitor.last_signal = 97; app.meter()
    assert labels[-1].endswith("no mic input; check mute")
    app.state = "working"; count = len(icons); app.meter()
    assert len(icons) == count  # the amber working icon stays


def test_recovery_clears_when_the_bundle_was_finalized_elsewhere(app, cli):
    script, root = cli
    del app.issue_toggle
    app.issue = IssueRecorder(str(script))
    done = threading.Event()
    original = app.issue_done
    app.issue_done = lambda *args: (original(*args), done.set())
    app.issue_changed = lambda: None
    app.state, app.issue_unfinished = "idle", True  # a finalize failed earlier
    done.clear(); app.issue_toggle(); assert done.wait(10)  # stop: "not recording"
    assert not app.issue_unfinished
    done.clear(); app.issue_toggle(); assert done.wait(10)
    assert app.issue_live and "Issue recording" in app.message


def test_nondefault_recording_source_gets_a_steady_badge_not_the_default_mic(monkeypatch):
    pytest.importorskip("gi")
    pytest.importorskip("Xlib")
    from dictation.app import App
    from dictation import app as app_module
    monkeypatch.setattr(app_module.time, "monotonic", lambda: 100)
    monkeypatch.setattr(app_module.time, "time", lambda: 1010)
    app = App.__new__(App)
    app.closed, app.state, app.issue_busy = False, "idle", False
    app.issue_live = ("bundle", 1000.0, 1800, "alsa_input.usb-other")
    app.meter_level, app.meter_frame = 0, None
    app.monitor = SimpleNamespace(running=False, start=lambda: pytest.fail("metered the wrong mic"))
    labels, icons = [], []
    app.issue_item = SimpleNamespace(get_label=lambda: labels[-1] if labels else "", set_label=labels.append)
    app.indicator = SimpleNamespace(set_icon_full=lambda path, _: icons.append(path))
    app.meter()
    assert labels[-1] == "Stop issue recording (0:10)" and icons[-1].endswith("issue-6.svg")


def test_degraded_start_is_reported_not_shown_as_healthy(app, cli):
    script, root = cli
    del app.issue_toggle
    app.issue = IssueRecorder(str(script))
    done = threading.Event()
    original = app.issue_done
    app.issue_done = lambda *args: (original(*args), done.set())
    app.issue_changed = lambda: None
    app.state = "idle"
    (root / "warn").write_text("")
    app.issue_toggle(); assert done.wait(10)
    assert app.issue_live and app.state == "error" and app.message.endswith("voice recorder not running")


def test_lost_active_marker_makes_the_next_toggle_stop(app):
    del app.issue_toggle
    calls = []
    def start():
        calls.append("start"); raise RuntimeError("record-issue: already recording: /x (run: record-issue stop)")
    app.issue = SimpleNamespace(live=lambda: None, start=start, stop=lambda: calls.append("stop") or "/x",
                                last_bundle=None, warnings=[])
    app.issue_changed = lambda: None
    done = threading.Event()
    original = app.issue_done
    app.issue_done = lambda *args: (original(*args), done.set())
    app.state = "idle"
    app.issue_toggle(); assert done.wait(10)
    done.clear(); app.issue_toggle(); assert done.wait(10)
    assert calls == ["start", "stop"] and not app.issue_unfinished


def test_release_position_decides_even_between_polls(app):
    press(app, 8, 100.0); at(app, 100.4)
    at(app, 100.6)
    app.pointer[1] += ISSUE_TRAVEL_PX  # crossed the stop and released before the next poll
    release(app, 100.61)
    assert app.actions[-2:] == [("cancel",), ("issue",)]


def test_sliding_back_up_between_polls_keeps_dictating(app):
    press(app, 8, 100.0); at(app, 100.4)
    app.pointer[1] += 300; at(app, 100.45)
    assert app.actions[-1] == ("travel", 1.0)
    app.pointer[1] -= 300
    release(app, 100.46)
    assert app.state == "recording" and ("issue",) not in app.actions


def test_view_track_length_sets_the_gesture_distance(app):
    app.show_chooser = lambda live, x, y: (app.actions.append(("chooser", live, x, y)), 30)[1]
    press(app, 8, 100.0); at(app, 100.4)
    app.pointer[1] += 30
    release(app, 100.6)
    assert app.actions[-1] == ("issue",)


def test_a_switch_that_could_not_be_shown_never_selects_issue_recording(app):
    app.show_chooser = lambda live, x, y: None
    press(app, 8, 100.0); at(app, 100.4)
    app.pointer[1] += 500
    release(app, 100.5)
    assert app.state == "recording" and ("issue",) not in app.actions and app.chooser is None


def test_a_release_during_a_ui_stall_reads_as_a_tap_and_shows_nothing(app):
    # The release reached the X server while toggle() blocked opening the mic, but the
    # client has not read it yet; sync() fetches it before the switch would be shown.
    pending = []
    app.desktop.sync = lambda: [app.releases.__setitem__(8, r) for r in pending]
    press(app, 8, 100.0)
    pending.append((100.2, app.pointer[1] + 200))
    at(app, 102.5)
    assert app.state == "recording" and app.chooser is None
    assert not [a for a in app.actions if a[0] in ("chooser", "issue")]


def test_a_release_from_before_the_switch_appeared_is_not_a_choice(app):
    press(app, 8, 100.0)
    app.pointer[1] += 300; at(app, 101.5)          # stalled poll: shown only now
    app.releases[8] = (100.9, app.pointer[1]); at(app, 101.52)
    assert app.state == "recording" and ("issue",) not in app.actions and app.chooser is None


def test_a_switch_seen_only_for_an_instant_cannot_switch_modes(app):
    press(app, 8, 100.0)
    app.pointer[1] += 300; at(app, 101.5)                        # stall ends mid-slide: shown at the stop
    release(app, 101.5 + SEEN_SECONDS - 0.05)
    assert app.state == "recording" and ("issue",) not in app.actions
