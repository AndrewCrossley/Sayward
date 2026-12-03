"""Tray-only dictation app. Heavy work never runs in the GTK event loop."""
import concurrent.futures
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import time
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkX11", "3.0")
gi.require_version("AyatanaAppIndicator3", "0.1")
from gi.repository import Gtk, GLib, GdkX11, AyatanaAppIndicator3
from .core import Config, Engine, Recorder, TranscriptHistory
from .desktop import Desktop
from .issue import IssueRecorder, LevelMonitor, find_recorder
from .session import Session
from .punctuation import insertion_text, model_ready as punctuation_ready
from .parakeet import DOWNLOAD_SIZE as PARAKEET_SIZE, model_ready as parakeet_ready
TURBO = "large-v3-turbo"


class App(Session):
    def __init__(self, config, config_path=None):
        self.config_path = config_path
        runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/tmp/dictation-{os.getuid()}"))
        runtime.mkdir(mode=0o700, exist_ok=True)
        self.lock = open(runtime / "system-dictation.lock", "a")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Sayward is already running.")
        super().__init__(config, Desktop(config.button, config.paste_button), GLib.idle_add)
        self.desktop.keep_clipboard = config.copy_to_clipboard
        self.desktop.watch_clipboard()
        self.practice_window = None
        self.history_window = None
        self.history_refreshing = False
        self.punctuation_window = None
        self.meter_level, self.meter_frame = 0.0, None
        self.recording_message = ""
        self.meter_message = None
        recorder = find_recorder(config)
        self.issue = IssueRecorder(recorder) if recorder else None
        self.monitor = LevelMonitor()
        self.chooser_window, self.border_windows = None, []
        self.indicator = AyatanaAppIndicator3.Indicator.new(
            "system-dictation", self.icon("idle"), AyatanaAppIndicator3.IndicatorCategory.APPLICATION_STATUS,
        )
        self.indicator.set_status(AyatanaAppIndicator3.IndicatorStatus.ACTIVE)
        self.menu = Gtk.Menu()
        self.status_item = self.item("Ready — Back thumb button to record", sensitive=False)
        self.toggle_item = self.item("Start recording", lambda _: self.toggle())
        self.cancel_item = self.item("Cancel recording", lambda _: self.cancel())
        if self.issue:
            self.issue_item = self.item("Record issue (screen + voice)", lambda _: self.issue_toggle())
            self.bundle_item = self.item("Copy issue bundle path", lambda _: self.copy_bundle(), sensitive=False)
            chooser = Gtk.CheckMenuItem(label="Hold Back for the dictate / record-issue switch")
            chooser.set_active(config.back_chooser)
            chooser.connect("toggled", lambda item: self.set_back_chooser(item.get_active()))
            self.menu.append(chooser)
        self.paste_item = self.item("Paste selected transcript (Forward)", lambda _: GLib.timeout_add(300, self.paste_last))
        self.item("Recent transcripts (last 5)", lambda _: self.open_history())
        self.item("Copy selected transcript", lambda _: self.copy_last())
        self.item("How to use / Practice", lambda _: self.help())
        self.item("Punctuation setup", lambda _: self.setup_punctuation())
        self.retry_item = self.item("Retry punctuation for saved dictation", lambda _: self.retry_punctuation())
        self.discard_item = self.item("Discard saved unprocessed dictation", lambda _: self.discard_pending())
        sounds = Gtk.CheckMenuItem(label="Sound cues")
        sounds.set_active(config.sound)
        sounds.connect("toggled", lambda item: setattr(self.config, "sound", item.get_active()))
        self.menu.append(sounds)
        pause = Gtk.CheckMenuItem(label="Pause media while recording")
        pause.set_active(config.pause_media)
        pause.connect("toggled", lambda item: setattr(self.config, "pause_media", item.get_active()))
        self.menu.append(pause)
        keep = Gtk.CheckMenuItem(label="Leave dictation on the clipboard")
        keep.set_active(config.copy_to_clipboard)
        keep.connect("toggled", lambda item: self.keep_on_clipboard(item.get_active()))
        self.menu.append(keep)
        self.model_items = self.model_menu()
        self.item("Unload model now", lambda _: self.unload())
        self.item("Quit", lambda _: self.quit())
        self.menu.show_all()
        self.indicator.set_menu(self.menu)
        self.set_state("idle", "Ready — Back thumb button to record")
        self.model_changed()
        GLib.timeout_add(20, self.poll)
        GLib.timeout_add(100, self.meter)
        GLib.timeout_add_seconds(1, self.tick)
        for sig in (signal.SIGTERM, signal.SIGINT):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self.quit)
        if not punctuation_ready(config.punctuation_dir):
            GLib.idle_add(self.setup_punctuation)
        self.refresh_issue(force=True)

    def icon(self, state):
        return str(Path(__file__).parent.parent / "icons" / f"{state}.svg")

    def item(self, label, callback=None, sensitive=True):
        item = Gtk.MenuItem(label=label)
        item.set_sensitive(sensitive)
        if callback:
            item.connect("activate", callback)
        self.menu.append(item)
        return item

    def set_state(self, state, message):
        if self.closed:
            return False
        self.state = state
        if state == "recording":
            self.recording_message = message
            self.meter_frame = None
            self.meter_message = None
        self.status_item.set_label(message)
        if self.issue_glow():
            self.meter_frame = None  # meter() redraws the issue glow within 100 ms
        else:
            self.indicator.set_icon_full(self.icon(state), message)
        self.indicator.set_title("Sayward — " + message)
        self.toggle_item.set_label("Stop and transcribe" if state == "recording" else "Retry punctuation" if self.pending else "Start recording")
        self.toggle_item.set_sensitive(state != "working")
        self.cancel_item.set_sensitive(state == "recording")
        self.paste_item.set_sensitive(bool(self.history.text) and state not in ("recording", "working"))
        self.retry_item.set_sensitive(bool(self.pending) and state not in ('recording', 'working') and not self.punctuation_downloading)
        self.discard_item.set_sensitive(bool(self.pending) and state not in ('recording', 'working'))
        if self.practice_window:
            self.practice_status.set_text(message)
            self.practice_toggle.set_label(self.toggle_item.get_label())
            self.practice_toggle.set_sensitive(state != "working")
        self.punctuation_changed()
        return False

    def cue(self, event):
        if not self.config.sound:
            return
        sound = Path(__file__).parent.parent / "sounds" / f"{event}.wav"
        try:
            # A named client gets its own volume memory in the mixer: plain "paplay" shares one
            # restore entry with every other paplay user, and a muted entry silenced the cues.
            # The explicit full volume also overrides a 0% the server saved for this name
            # (a ~90 ms cue is too short to ever spot and fix in a mixer).
            subprocess.Popen(["paplay", "--client-name=Sayward", "--stream-name=Sayward cue",
                              "--volume=65536", str(sound)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass


    def issue_glow(self):
        return bool(self.issue_live) and self.state in ("idle", "error")

    def meter(self):
        if self.closed:
            return False
        if self.issue_live and self.state != "recording":
            return self.issue_meter()
        if self.monitor.running:
            self.monitor.stop()
        if self.state != "recording":
            self.meter_level, self.meter_frame = 0.0, None
            self.silence_cued = False
            return True
        now = time.monotonic()
        raw = self.recorder.level if now - self.recorder.level_updated_at < 0.4 else 0.0
        self.meter_level = max(raw, self.meter_level * 0.72)
        frame = min(11, round(self.meter_level * 11))
        quiet = now - self.recorder.last_signal >= 2
        self.silence_cue(quiet)
        message = "Recording — no mic input; check mute" if quiet else self.recording_message
        # Update GTK only here, never from PortAudio's real-time callback.
        if frame != self.meter_frame:
            path = Path(__file__).parent.parent / "icons" / f"recording-{frame}.svg"
            self.indicator.set_icon_full(str(path), message)
            self.meter_frame = frame
        if message != self.meter_message:
            self.status_item.set_label(message)
            self.indicator.set_title("Sayward — " + message)
            if self.practice_window:
                self.practice_status.set_text(message)
            self.meter_message = message
        return True

    def issue_meter(self):
        """Glow with the default mic while an issue recording is live and dictation is not."""
        _, epoch, max_s, mic = self.issue_live
        # Sayward can only measure the default input; for another source show a steady badge.
        metered = mic == "default"
        if metered and not self.monitor.running:
            try:
                self.monitor.start()
            except Exception:
                pass  # The recorder still captures; only the glow is lost.
        now = time.monotonic()
        quiet = metered and self.monitor.running and now - self.monitor.last_signal >= 2
        if metered:
            raw = self.monitor.level if now - self.monitor.level_updated_at < 0.4 else 0.0
            self.meter_level = max(raw, self.meter_level * 0.72)
        else:
            self.meter_level = 0.5
        if self.issue_glow():
            frame = min(11, round(self.meter_level * 11))
            if frame != self.meter_frame:
                path = Path(__file__).parent.parent / "icons" / f"issue-{frame}.svg"
                self.indicator.set_icon_full(str(path), "Issue recording")
                self.meter_frame = frame
        if not self.issue_busy:
            elapsed = int(time.time() - epoch) if epoch else None
            label = "Stop issue recording" + (f" ({elapsed // 60}:{elapsed % 60:02d})" if elapsed is not None else "")
            if elapsed is not None and max_s and elapsed >= max_s:
                label = "Finalize issue recording (time cap reached)"
            elif quiet:
                label += " — no mic input; check mute"
            if self.issue_item.get_label() != label:
                self.issue_item.set_label(label)
        return True

    def before_capture(self):
        if self.monitor.running:
            self.monitor.stop()

    def issue_changed(self):
        if self.closed or not self.issue:
            return False
        live, busy = bool(self.issue_live), self.issue_busy
        self.issue_item.set_sensitive(not busy)
        if busy:
            self.issue_item.set_label("Finalizing issue recording…" if live else "Starting issue recording…")
        elif not live:
            self.issue_item.set_label("Finish saving the unfinished issue recording" if self.issue_unfinished
                                      else "Record issue (screen + voice)")
        self.bundle_item.set_sensitive(bool(self.issue.last_bundle))
        if live and not self.border_windows:
            self.show_border()
        elif not live and self.border_windows:
            self.hide_border()
        if not live:
            if self.monitor.running:
                self.monitor.stop()
            if self.state in ("idle", "error"):
                self.indicator.set_icon_full(self.icon(self.state), self.status_item.get_label())
        self.meter_frame = None
        return False

    def model_choices(self):
        """(engine, model) per tray item: the configured Whisper model (medium by default), turbo, Parakeet."""
        base = self.config.model if self.config.model != TURBO else "medium"
        return [("whisper", base), ("whisper", TURBO), ("parakeet", self.config.model)]

    def model_menu(self):
        parent = Gtk.MenuItem(label="Speech model")
        submenu, group, items = Gtk.Menu(), None, []
        self.syncing_model = False
        for index in range(3):
            item = Gtk.RadioMenuItem.new_with_label_from_widget(group, "")
            group = group or item
            item.connect("toggled", lambda widget, i=index: widget.get_active() and not self.syncing_model and self.choose_model(*self.model_choices()[i]))
            submenu.append(item)
            items.append(item)
        parent.set_submenu(submenu)
        self.menu.append(parent)
        return items

    def model_changed(self):
        busy = self.model_downloading
        self.syncing_model = True
        try:
            for item, (engine, model) in zip(self.model_items, self.model_choices()):
                if engine == "parakeet":
                    note = "" if parakeet_ready(self.config.parakeet_dir) else f", downloads {PARAKEET_SIZE}"
                    label = f"{self.engine_label(engine)} (CPU only{note})"
                else:
                    label = self.engine_label(engine, model) + (" (default)" if model == "medium" else " (best on GPU)" if model == TURBO else "")
                matches = lambda pair: pair and pair[0] == engine and (engine == "parakeet" or pair[1] == model)
                if matches(busy):
                    label += " — downloading…"
                elif matches(self.speech_failed):
                    label += " — download failed; choose to retry"
                item.set_label(label)
                item.set_active(engine == self.config.engine and (engine == "parakeet" or model == self.config.model))
                item.set_sensitive(not busy)
        finally:
            self.syncing_model = False
        return False

    def persist(self, **changes):
        if self.config_path:
            Config.update_file(self.config_path, **changes)

    def set_back_chooser(self, enabled):
        self.config.back_chooser = enabled
        if self.config_path:
            try:
                Config.update_file(self.config_path, back_chooser=enabled)
            except OSError as exc:
                self.set_state(self.state, f"Setting not saved — {exc}")

    def copy_bundle(self):
        from gi.repository import Gdk
        if self.issue and self.issue.last_bundle:
            cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            cb.set_text(self.issue.last_bundle, -1)
            cb.store()
            self.set_state(self.state, "Issue bundle path copied — paste it to your agent")

    @staticmethod
    def overlay(x, y, width, height):
        """A popup that never takes focus and lets every click through."""
        import cairo
        window = Gtk.Window(type=Gtk.WindowType.POPUP)
        window.set_accept_focus(False)
        window.set_default_size(width, height)
        window.set_size_request(width, height)
        window.move(x, y)
        window.input_shape_combine_region(cairo.Region())
        return window

    @staticmethod
    def paint(widget, css):
        provider = Gtk.CssProvider()
        provider.load_from_data(css.encode())
        widget.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def show_chooser(self, live, x, y):
        """The hold chooser: a switch whose knob starts at the press point (see chooser.py)."""
        from gi.repository import Gdk
        from . import chooser
        self.hide_chooser()
        try:
            display = Gdk.Display.get_default()
            _, gx, gy = display.get_default_seat().get_pointer().get_position()
            monitor = display.get_monitor_at_point(gx, gy)
            # X11 events are physical pixels; GTK places windows in logical (scaled) pixels.
            scale = monitor.get_scale_factor() or 1
            g, work = monitor.get_geometry(), monitor.get_workarea()
            px, py = x / scale, y / scale
            # The knob follows the pointer 1:1 from the press point. Near a bottom edge the
            # popup is pushed up and the pointer cannot travel the whole track, so the slide
            # becomes "to the screen edge" and the knob shows progress along it. With almost
            # no room (the bottom few pixels) show nothing: holding just dictates.
            reachable = g.y + g.height - 2 - py
            if reachable < 12:
                return None
            span = min(chooser.TRACK_BOTTOM - chooser.TRACK_TOP, reachable) * scale
            width, height = chooser.WIDTH + 2 * chooser.SHADOW, chooser.HEIGHT + 2 * chooser.SHADOW
            # Keep the body inside the work area with a small gap; the shadow may overlap panels.
            s = chooser.SHADOW - 6
            left = min(max(px - chooser.SHADOW - chooser.KNOB_X, work.x - s), work.x + work.width - width + s)
            top = min(max(py - chooser.SHADOW - chooser.TRACK_TOP, work.y - s), work.y + work.height - height + s)
            window = self.overlay(int(left), int(top), width, height)
            visual = window.get_screen().get_rgba_visual()
            if visual and window.get_screen().is_composited():
                window.set_visual(visual)
            window.set_app_paintable(True)
        except Exception:
            return None  # No popup support: dictation simply continues.
        self.chooser_state = {"live": live, "travel": 0.0}

        def paint(_widget, cr):
            level = self.recorder.level if time.monotonic() - self.recorder.level_updated_at < 0.4 else 0.0
            chooser.draw(cr, travel=self.chooser_state["travel"], live=self.chooser_state["live"], level=level)
            return True
        window.connect("draw", paint)
        Gtk.Widget.set_opacity(window, 0.0)
        window.show_all()
        self.chooser_window = window

        def fade(step=[0]):
            if self.chooser_window is not window:
                return False
            step[0] += 1
            Gtk.Widget.set_opacity(window, min(1.0, step[0] / 6))
            return step[0] < 6
        GLib.timeout_add(16, fade)
        return span

    def update_chooser(self, travel):
        if self.chooser_window:
            self.chooser_state["travel"] = travel
            self.chooser_window.queue_draw()

    def hide_chooser(self):
        if self.chooser_window:
            self.chooser_window.destroy()
            self.chooser_window = None

    def show_border(self):
        """Thin red frame on every monitor: the whole X screen is being recorded."""
        from gi.repository import Gdk
        display, edge = Gdk.Display.get_default(), 3
        try:
            for index in range(display.get_n_monitors()):
                g = display.get_monitor(index).get_geometry()
                for x, y, w, h in ((g.x, g.y, g.width, edge), (g.x, g.y + g.height - edge, g.width, edge),
                                   (g.x, g.y, edge, g.height), (g.x + g.width - edge, g.y, edge, g.height)):
                    strip = self.overlay(x, y, w, h)
                    self.paint(strip, "window { background: #e5484d; }")
                    strip.show_all()
                    self.border_windows.append(strip)
        except Exception:
            self.hide_border()  # Never leave strips that could block clicks.

    def hide_border(self):
        for strip in self.border_windows:
            strip.destroy()
        self.border_windows = []

    def keep_on_clipboard(self, keep):
        self.config.copy_to_clipboard = self.desktop.keep_clipboard = keep

    def copy_last(self):
        from gi.repository import Gdk
        if self.history.text:
            self.desktop.settle_clipboard()
            cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            cb.set_text(insertion_text(self.history.text), -1)
            cb.store()
            self.set_state(self.state, "Selected transcript copied to clipboard")

    def setup_punctuation(self):
        if self.punctuation_window:
            stamp = GdkX11.x11_get_server_time(self.punctuation_window.get_window())
            self.punctuation_window.present_with_time(stamp)
            return False
        window = Gtk.Window(title='Sayward — Punctuation setup')
        window.set_default_size(610, 300)
        window.set_position(Gtk.WindowPosition.CENTER)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=18)
        window.add(box)
        label = Gtk.Label(label='Download the local punctuation model (~300 MB) once.\nIt adds punctuation without rewriting your words. Speech and text stay on this computer.\nIf processing failed, your dictation stays in memory until Retry, Discard or Quit.')
        label.set_line_wrap(True);label.set_max_width_chars(76);label.set_xalign(0)
        box.pack_start(label, False, False, 0)
        self.punctuation_status = Gtk.Label()
        self.punctuation_status.set_line_wrap(True);self.punctuation_status.set_max_width_chars(76);self.punctuation_status.set_xalign(0)
        box.pack_start(self.punctuation_status, True, True, 0)
        self.punctuation_button = Gtk.Button(label='Download / repair punctuation model (~300 MB)')
        self.punctuation_button.get_style_context().add_class('suggested-action')
        self.punctuation_button.connect('clicked', lambda _: self.download_punctuation())
        box.pack_start(self.punctuation_button, False, False, 0)
        close = Gtk.Button(label='Close setup');close.connect('clicked', lambda _: window.destroy())
        box.pack_start(close, False, False, 0)
        def destroyed(*_): self.punctuation_window = None
        window.connect('destroy', destroyed)
        self.punctuation_window = window
        self.punctuation_changed()
        window.show_all()
        stamp = GdkX11.x11_get_server_time(window.get_window())
        window.present_with_time(stamp)
        return False

    def punctuation_changed(self):
        if self.punctuation_window:
            ready = punctuation_ready(self.config.punctuation_dir)
            self.punctuation_status.set_text(self.punctuation_setup_message or ('Punctuation model ready — use Back to dictate.' if ready else 'Punctuation model not installed. Click Download to set it up.'))
            self.punctuation_button.set_sensitive(not self.punctuation_downloading and self.state not in ('recording', 'working'))

    def open_history(self):
        if self.history_window:
            stamp = GdkX11.x11_get_server_time(self.history_window.get_window())
            self.history_window.present_with_time(stamp)
            return
        window = Gtk.Window(title="Sayward — Recent transcripts")
        window.set_default_size(640, 480)
        # Measure wrapped labels at a usable width before GTK chooses the height.
        window.set_size_request(640, -1)
        window.set_position(Gtk.WindowPosition.CENTER)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=16)
        window.add(box)
        guide = Gtk.Label(label="Select a transcript, return to your text field, then press the front thumb / Forward button to paste.\nThe newest result is selected automatically. History lasts for this session only.")
        guide.set_line_wrap(True)
        guide.set_max_width_chars(76)
        guide.set_xalign(0)
        box.pack_start(guide, False, False, 0)
        self.history_empty = Gtk.Label(label="No transcripts yet. Record speech with the Back thumb button.")
        box.pack_start(self.history_empty, False, False, 0)
        self.history_list = Gtk.ListBox()
        self.history_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.history_list.connect("row-selected", self.select_history)
        box.pack_start(self.history_list, False, False, 0)
        self.history_preview = Gtk.TextView(editable=False, cursor_visible=False)
        self.history_preview.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.history_preview.get_accessible().set_name("Selected transcript preview")
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_height(96)
        scroll.set_max_content_height(220)
        scroll.set_propagate_natural_height(True)
        scroll.add(self.history_preview)
        box.pack_start(scroll, True, True, 0)
        close = Gtk.Button(label="Close history")
        close.connect("clicked", lambda _: window.destroy())
        box.pack_start(close, False, False, 0)
        window.connect("destroy", lambda _: setattr(self, "history_window", None))
        self.history_window = window
        self.refresh_history()
        window.show_all()
        self.history_empty.set_visible(not self.history.items)
        stamp = GdkX11.x11_get_server_time(window.get_window())
        window.present_with_time(stamp)

    def refresh_history(self):
        if not self.history_window:
            return
        self.history_refreshing = True
        try:
            for row in self.history_list.get_children():
                self.history_list.remove(row)
            for index, text in enumerate(self.history.items):
                summary = " ".join(text.split())
                if len(summary) > 86:
                    summary = summary[:83] + "…"
                label = Gtk.Label(label=f"{index + 1}. {summary}", xalign=0, margin=8)
                label.set_line_wrap(True)
                self.history_list.add(label)
            self.history_list.show_all()
            if self.history.items:
                self.history_list.select_row(self.history_list.get_row_at_index(self.history.selected))
            self.history_preview.get_buffer().set_text(self.history.text)
            self.history_empty.set_visible(not self.history.items)
        finally:
            self.history_refreshing = False

    def select_history(self, widget, row):
        if row is None or self.history_refreshing:
            return
        self.history.select(row.get_index())
        self.history_preview.get_buffer().set_text(self.history.text)
        self.copy_last()  # choosing an older result copies it; opening the list does not
        self.paste_item.set_sensitive(self.state not in ("recording", "working"))




    def help(self):
        if self.practice_window:
            stamp = GdkX11.x11_get_server_time(self.practice_window.get_window())
            self.practice_window.present_with_time(stamp)
            return
        window = Gtk.Window(title="Sayward — How to use / Practice")
        window.set_default_size(600, 380)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin=20)
        window.add(box)
        label = Gtk.Label(label=(
            "1. Put your cursor in any text field.\n"
            "2. Click the Back thumb button once, then speak. The red mic glows with your input level.\n"
            "3. Click it again. The amber icon means transcribing; keep the field focused.\n"
            "4. Your words are pasted at the cursor. GPU is preferred; CPU is automatic.\n\n"
            "Double-click Back thumb when stopping (within 0.75s) for paste + Enter.\n"
            "Try it below. Start/Stop records and pastes only; use Back thumb for paste + Enter.\n"
            "To paste again, focus the field and press the front thumb / Forward button.\n"
            "Choose older results through Recent transcripts in the tray (last five, this session).\n"
            "A dim icon and No mic input message mean check your microphone or mute switch.\n"
            "Punctuation runs locally and prose pastes include a separating space.\n"
            "Use tray Punctuation setup for the one-time model download.\n"
            "On failure, Retry punctuation (Back) recovers saved words; Forward pastes completed history.\n"
            "Discard saved unprocessed dictation clears a failed attempt. Quit clears all history.\n"
            "Pasting borrows the clipboard and restores your copied text afterwards. Audio is temporary and speech stays local."
        ) + ("\n\nIssue recording: hold Back, slide the pointer down to Record issue and release\n"
             "to record the screen, voice and input instead (or press Forward while the mic is live).\n"
             "Do the same, or use the tray, to stop. A red frame shows while the screen is recorded." if self.issue else ""))
        label.set_line_wrap(True)
        label.set_xalign(0)
        box.pack_start(label, False, False, 0)
        entry = Gtk.Entry()
        entry.set_placeholder_text("Practice here: focus this box, click Back, and speak")
        box.pack_start(entry, False, False, 0)
        self.practice_toggle = Gtk.Button(label=self.toggle_item.get_label())
        self.practice_toggle.set_can_focus(False)
        self.practice_toggle.get_style_context().add_class("suggested-action")
        self.practice_toggle.set_tooltip_text("Start/Stop records and pastes only. Double-click the Back thumb button when stopping for paste + Enter.")
        self.practice_toggle.connect("clicked", lambda _: self.toggle())
        box.pack_start(self.practice_toggle, False, False, 0)
        self.practice_status = Gtk.Label(label=self.status_item.get_label())
        self.practice_status.set_line_wrap(True)
        box.pack_start(self.practice_status, False, False, 0)
        close = Gtk.Button(label="Close guide")
        close.connect("clicked", lambda _: window.destroy())
        box.pack_start(close, False, False, 0)
        window.connect("destroy", lambda _: setattr(self, "practice_window", None))
        self.practice_window = window
        window.show_all()
        # Tray actions arrive over D-Bus without a GTK mouse-event timestamp.
        # Supply fresh X11 time so Cinnamon accepts this user-requested focus.
        stamp = GdkX11.x11_get_server_time(window.get_window())
        window.present_with_time(stamp)
        entry.grab_focus()

    def quit(self):
        if self.closed:
            return False
        self.shutdown()
        self.hide_chooser()
        self.hide_border()
        try:
            self.monitor.stop()
        except Exception:
            pass
        self.indicator.set_status(AyatanaAppIndicator3.IndicatorStatus.PASSIVE)
        Gtk.main_quit()
        return False


def main():
    config_path = Path(os.environ.get("DICTATION_CONFIG", Path.home() / ".config/system-dictation/config.json"))
    app = App(Config.load(config_path), config_path)
    Gtk.main()


if __name__ == "__main__":
    main()
