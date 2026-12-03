import types
import pytest
pytest.importorskip('gi')
pytest.importorskip('Xlib')
import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk
from dictation.desktop import Desktop, xtest, X


def test_focus_change_during_clipboard_preparation_sends_no_keys(monkeypatch):
    desktop = Desktop.__new__(Desktop)
    focus = [10]
    desktop.focus = lambda: focus[0]
    desktop.root = types.SimpleNamespace(query_pointer=lambda: types.SimpleNamespace(mask=0))
    desktop.display = types.SimpleNamespace(keysym_to_keycode=lambda _: 12)
    class Clipboard:
        def set_text(self, *_):
            focus[0] = 20
        def store(self):
            pass
    monkeypatch.setattr(Gtk.Clipboard, 'get', lambda _: Clipboard())
    events = []
    monkeypatch.setattr(xtest, 'fake_input', lambda *args: events.append(args))
    with pytest.raises(RuntimeError, match='Focus changed'):
        desktop.paste('words', 10)
    assert not events


def test_both_thumb_buttons_are_consumed_and_unbound_on_close(monkeypatch):
    monkeypatch.setattr('dictation.desktop.time.monotonic',lambda:12.0)
    desktop = Desktop.__new__(Desktop)
    desktop.buttons, desktop.releases = (8, 9), {}
    desktop.clock_ms,desktop.clock_at=10000,10.0
    events = [types.SimpleNamespace(type=X.ButtonPress, detail=8,time=10100),
              types.SimpleNamespace(type=X.ButtonRelease, detail=8,time=10450,root_y=321),
              types.SimpleNamespace(type=X.ButtonPress, detail=9,time=11200),
              types.SimpleNamespace(type=X.ButtonPress, detail=1)]
    removed = []
    desktop.display = types.SimpleNamespace(pending_events=lambda: len(events), next_event=lambda: events.pop(0), sync=lambda: None, close=lambda: None)
    desktop.root = types.SimpleNamespace(ungrab_button=lambda button, _: removed.append(button))
    assert desktop.events() == [(8,10.1),(9,11.2)]
    assert desktop.released(8) == (pytest.approx(10.45), 321) and desktop.released(9) is None
    desktop.close()
    assert removed == [8, 9]


@pytest.mark.parametrize('focus,mask',[(None,0),(11,0),(10,X.ControlMask),(10,X.ShiftMask),(10,X.Mod1Mask),(10,X.Mod3Mask),(10,X.Mod4Mask),(10,X.Mod5Mask)])
def test_enter_never_injects_into_changed_focus_or_with_modifiers(monkeypatch,focus,mask):
    desktop=Desktop.__new__(Desktop);desktop.focus=lambda:focus
    desktop.root=types.SimpleNamespace(query_pointer=lambda:types.SimpleNamespace(mask=mask))
    calls=[];monkeypatch.setattr(xtest,'fake_input',lambda *args:calls.append(args))
    with pytest.raises(RuntimeError):desktop.enter(10)
    assert calls==[]


def test_enter_is_one_return_pair_without_clipboard_or_paste_modifiers(monkeypatch):
    desktop=Desktop.__new__(Desktop);desktop.focus=lambda:10
    desktop.root=types.SimpleNamespace(query_pointer=lambda:types.SimpleNamespace(mask=X.LockMask | X.Mod2Mask))
    desktop.display=types.SimpleNamespace(keysym_to_keycode=lambda _:36,sync=lambda:None)
    calls=[];monkeypatch.setattr(xtest,'fake_input',lambda _,event,key:calls.append((event,key)))
    desktop.enter(10)
    assert calls==[(X.KeyPress,36),(X.KeyRelease,36)]


def test_x11_timestamp_wrap_preserves_queued_click_ages(monkeypatch):
    desktop=Desktop.__new__(Desktop);desktop.buttons=(8,9)
    desktop.clock_ms,desktop.clock_at=0xfffffff0,100.0
    monkeypatch.setattr('dictation.desktop.time.monotonic',lambda:102.0)
    pending=[types.SimpleNamespace(type=X.ButtonPress,detail=8,time=0xfffffff0),
             types.SimpleNamespace(type=X.ButtonPress,detail=8,time=0x0000043c)]
    desktop.display=types.SimpleNamespace(pending_events=lambda:len(pending),next_event=lambda:pending.pop(0))
    assert desktop.events()==[(8,100.0),(8,101.1)]


@pytest.mark.parametrize('mask',[X.Mod3Mask,X.Mod5Mask])
def test_paste_with_altgr_or_other_nonlock_modifier_never_changes_clipboard(monkeypatch,mask):
    desktop=Desktop.__new__(Desktop);desktop.focus=lambda:10
    desktop.root=types.SimpleNamespace(query_pointer=lambda:types.SimpleNamespace(mask=mask))
    monkeypatch.setattr(Gtk.Clipboard,'get',lambda *_:pytest.fail('Modifier guard must run before copying'))
    calls=[];monkeypatch.setattr(xtest,'fake_input',lambda *args:calls.append(args))
    with pytest.raises(RuntimeError,match='modifiers'):desktop.paste('Public words.',10)
    assert calls==[]


class FakeClipboard:
    def __init__(self, text):
        self.text, self.handlers = text, []
    def set_text(self, text, _length):
        self.text = text
    def store(self):
        pass
    def clear(self):
        self.text = None


@pytest.fixture
def clip(monkeypatch):
    """A Desktop whose clipboards, timers and key injection are all fake."""
    from gi.repository import GLib
    desktop = Desktop.__new__(Desktop)
    desktop.focus = lambda: 10
    desktop.root = types.SimpleNamespace(query_pointer=lambda: types.SimpleNamespace(mask=0))
    desktop.display = types.SimpleNamespace(keysym_to_keycode=lambda _: 12, sync=lambda: None)
    boards = {"clipboard": FakeClipboard("user copy"), "primary": FakeClipboard(None)}
    desktop.selections = lambda: list(boards.items())
    desktop.saved_clipboard = {name: board.text for name, board in boards.items()}
    timers = []
    monkeypatch.setattr(GLib, "timeout_add", lambda ms, fn: timers.append(fn) or len(timers))
    monkeypatch.setattr(GLib, "source_remove", lambda _id: None)
    monkeypatch.setattr(xtest, "fake_input", lambda *args: None)
    return desktop, boards, timers


def test_paste_borrows_the_clipboard_then_restores_the_users_text(clip):
    desktop, boards, timers = clip
    desktop.paste("dictated words ", 10)
    assert boards["clipboard"].text == "dictated words " and len(timers) == 1
    timers[0]()
    assert boards["clipboard"].text == "user copy" and boards["primary"].text is None
    assert desktop.restore_timer is None


def test_keep_clipboard_leaves_the_dictation_there(clip):
    desktop, boards, timers = clip
    desktop.keep_clipboard = True
    desktop.paste("dictated words ", 10)
    assert boards["clipboard"].text == "dictated words " and not timers


def test_back_to_back_pastes_still_restore_the_original(clip):
    desktop, boards, timers = clip
    desktop.paste("first ", 10); desktop.paste("second ", 10)
    timers[-1]()
    assert boards["clipboard"].text == "user copy"


def test_a_deliberate_copy_right_after_a_paste_is_not_undone(clip):
    desktop, boards, timers = clip
    desktop.paste("dictated words ", 10)
    desktop.settle_clipboard()
    boards["clipboard"].set_text("chosen history item ", -1)  # what copy_last does next
    assert boards["clipboard"].text == "chosen history item " and desktop.restore_timer is None
