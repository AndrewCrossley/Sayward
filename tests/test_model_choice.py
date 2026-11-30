"""Selectable speech model: Whisper (default) or Parakeet, switched without a restart."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
from types import SimpleNamespace
import pytest
from dictation import parakeet, worker
from dictation.core import Config, Engine
from dictation import session as session_module
from dictation.session import Session


@pytest.fixture(autouse=True)
def small_stand_in_weights(request, monkeypatch):
    # Size-only stand-ins: NTFS does not keep a truncated 2.4 GB file sparse, so CI wrote real zeros.
    if 'real_parakeet' not in request.node.name:
        monkeypatch.setattr(parakeet, 'MODEL_FILES', {name: (path, min(size, 1024), digest) for name, (path, size, digest) in parakeet.MODEL_FILES.items()})


def test_default_config_keeps_whisper_medium_and_rejects_unknown_engines(tmp_path):
    assert (Config().engine, Config().model) == ('whisper', 'medium')
    path = tmp_path / 'config.json'
    path.write_text(json.dumps({'model': 'small'}))  # configs written before this milestone
    assert (Config.load(path).engine, Config.load(path).model) == ('whisper', 'small')
    path.write_text(json.dumps({'engine': 'canary'}))
    with pytest.raises(ValueError, match='Unknown speech engine'):
        Config.load(path)


@pytest.mark.parametrize('engine,free,expected', [('whisper', 9000, 'cuda'), ('whisper', 100, 'cpu'), ('parakeet', 9000, 'cpu')])
def test_parakeet_never_takes_the_gpu_while_whisper_admission_is_unchanged(monkeypatch, engine, free, expected):
    started = []
    instance = Engine(Config(engine=engine), free_memory=lambda: free)
    def start(device):
        started.append(device); instance.device = device
        instance.process = SimpleNamespace(poll=lambda: None)
    monkeypatch.setattr(instance, '_start', start)
    assert instance.prepare() == expected and started == [expected]


def test_worker_dispatches_on_engine_with_the_same_job_protocol(monkeypatch):
    made = []
    class FakeParakeet:
        def __init__(self, directory, threads): made.append(('parakeet', directory, threads))
    monkeypatch.setattr(parakeet, 'Transcriber', FakeParakeet)
    monkeypatch.setattr(worker, 'Whisper', lambda cfg, device: made.append(('whisper', cfg['model'], device)))
    cfg = Config().__dict__
    worker.load_engine(cfg, 'cuda')
    worker.load_engine({**cfg, 'engine': 'parakeet'}, 'cpu')
    assert made == [('whisper', 'medium', 'cuda'), ('parakeet', cfg['parakeet_dir'], cfg['threads'])]


def test_parakeet_download_is_pinned_and_hash_verified(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(parakeet.punctuation, 'download_model', lambda *args: calls.append(args))
    parakeet.download_model(tmp_path)
    assert calls == [(tmp_path, parakeet.MODEL_REPO, parakeet.MODEL_REVISION, parakeet.MODEL_FILES, 'parakeet')]
    assert len(parakeet.MODEL_REVISION) == 40 and all(len(digest) == 64 for _, _, digest in parakeet.MODEL_FILES.values())
    assert not parakeet.model_ready(tmp_path)
    for name, (_, size, _) in parakeet.MODEL_FILES.items():
        with open(tmp_path / name, 'wb') as output:
            output.truncate(size)
    assert parakeet.model_ready(tmp_path)


def test_transcriber_sends_ordinary_clips_whole_and_splits_only_long_ones(monkeypatch):
    import numpy as np
    from faster_whisper import vad, audio
    length = [16000 * 30]
    monkeypatch.setattr(audio, 'decode_audio', lambda path, sampling_rate: np.zeros(length[0], np.float32))
    monkeypatch.setattr(vad, 'get_speech_timestamps', lambda data, options: [{'start': 0, 'end': 16000}, {'start': 24000, 'end': 48000}])
    seen = []
    transcriber = parakeet.Transcriber.__new__(parakeet.Transcriber)
    transcriber.model = SimpleNamespace(recognize=lambda span, sample_rate: seen.append(len(span)) or {16000: ' First. ', 24000: 'Second.'}.get(len(span), 'Whole.'))
    assert transcriber.transcribe('clip.wav') == 'Whole.' and seen == [16000 * 30]
    length[0], seen[:] = 16000 * (parakeet.WHOLE_SECONDS + 1), []
    assert transcriber.transcribe('long.wav') == 'First. Second.' and seen == [16000, 24000]
    length[0], seen[:] = 0, []
    assert transcriber.transcribe('empty.wav') == '' and not seen


@pytest.fixture
def session(tmp_path, monkeypatch):
    saved, states, closes, installed = [], [], [], {'medium'}
    monkeypatch.setattr(session_module, 'whisper_ready', lambda model, cache_dir: model in installed)
    instance = Session(Config(parakeet_dir=str(tmp_path / 'parakeet'), cache_dir=str(tmp_path / 'models')), SimpleNamespace(close=lambda: None), lambda callback, *args: callback(*args))
    instance.persist = lambda **changes: saved.append(changes)
    instance.set_state = lambda state, message: (setattr(instance, 'state', state), states.append(message))
    instance.engine.close = lambda: closes.append(True)
    instance.saved, instance.states, instance.closes, instance.installed = saved, states, closes, installed
    yield instance
    instance.shutdown(); instance.executor.shutdown(wait=True)


def fill(directory):
    directory.mkdir(parents=True, exist_ok=True)
    for name, (_, size, _) in parakeet.MODEL_FILES.items():
        with open(directory / name, 'wb') as output:
            output.truncate(size)


def finished(session):
    done = threading.Event()
    original = session.speech_downloaded
    session.speech_downloaded = lambda *args: (original(*args), done.set())
    return done


def test_switching_persists_and_unloads_through_the_serial_executor(session, tmp_path):
    fill(tmp_path / 'parakeet')
    session.choose_model('parakeet')
    session.executor.submit(lambda: None).result(2)
    assert session.config.engine == 'parakeet' and session.saved == [{'engine': 'parakeet', 'model': 'medium'}]
    assert session.closes == [True] and 'Parakeet' in session.states[-1] and 'next recording' in session.states[-1]
    session.choose_model('parakeet')  # already selected: no reload
    session.choose_model('whisper', 'medium')
    session.executor.submit(lambda: None).result(2)
    assert (session.config.engine, session.config.model) == ('whisper', 'medium') and len(session.saved) == len(session.closes) == 2


def test_choosing_while_recording_keeps_the_capture_and_status(session, tmp_path):
    fill(tmp_path / 'parakeet')
    session.state = 'recording'
    session.choose_model('parakeet')
    session.executor.submit(lambda: None).result(2)
    assert session.config.engine == 'parakeet' and session.state == 'recording' and session.closes == [True]
    assert not session.states


def test_missing_parakeet_downloads_first_then_switches(session, monkeypatch):
    gate = threading.Event()
    def download(directory):
        gate.wait(2); fill(Path(directory))
    monkeypatch.setattr(parakeet, 'download_model', download)
    done = finished(session)
    session.choose_model('parakeet')
    assert session.model_downloading == ('parakeet', 'medium') and session.config.engine == 'whisper' and 'Downloading' in session.states[-1]
    session.choose_model('whisper', 'medium')  # ignored while the download runs
    assert session.config.engine == 'whisper' and not session.saved
    gate.set(); assert done.wait(3)
    assert not session.model_downloading and session.config.engine == 'parakeet' and session.saved == [{'engine': 'parakeet', 'model': 'medium'}]


def test_missing_whisper_turbo_downloads_from_faster_whisper_then_switches(session, monkeypatch):
    import faster_whisper.utils
    fetched = []
    monkeypatch.setattr(faster_whisper.utils, 'download_model', lambda model, cache_dir, use_auth_token: (fetched.append((model, cache_dir)), session.installed.add(model)))
    done = finished(session)
    session.choose_model('whisper', 'large-v3-turbo')
    assert done.wait(3)
    assert fetched == [('large-v3-turbo', session.config.cache_dir)]
    assert (session.config.engine, session.config.model) == ('whisper', 'large-v3-turbo') and session.saved == [{'engine': 'whisper', 'model': 'large-v3-turbo'}]


def test_failed_or_incomplete_download_keeps_the_current_model_and_reports(session, monkeypatch):
    monkeypatch.setattr(parakeet, 'download_model', lambda directory: (_ for _ in ()).throw(RuntimeError('integrity check')))
    done = finished(session)
    session.choose_model('parakeet')
    assert done.wait(3)
    assert session.config.engine == 'whisper' and not session.saved and session.state == 'error' and 'integrity check' in session.states[-1]
    import faster_whisper.utils
    monkeypatch.setattr(faster_whisper.utils, 'download_model', lambda *args, **kwargs: None)  # leaves no files
    done = finished(session)
    session.choose_model('whisper', 'large-v3-turbo')
    assert done.wait(3)
    assert session.config.model == 'medium' and not session.saved and 'incomplete' in session.states[-1]


def test_linux_tray_offers_three_models_and_tracks_the_choice(tmp_path):
    pytest.importorskip('gi')
    pytest.importorskip('Xlib')
    from dictation.app import App, Gtk
    if not Gtk.init_check()[0]:
        pytest.skip('GTK needs a display')
    app = App.__new__(App)
    app.config, app.menu, app.model_downloading, app.speech_failed = Config(parakeet_dir=str(tmp_path)), Gtk.Menu(), None, None
    chosen = []
    app.choose_model = lambda *choice: chosen.append(choice)
    app.model_items = app.model_menu()
    app.model_changed()
    medium, turbo, parakeet_item = app.model_items
    assert medium.get_active() and medium.get_label() == 'Whisper medium (default)'
    assert 'large-v3-turbo' in turbo.get_label() and 'downloads ~2.5 GB' in parakeet_item.get_label()
    parakeet_item.set_active(True)
    turbo.set_active(True)
    assert chosen == [('parakeet', 'medium'), ('whisper', 'large-v3-turbo')]
    app.model_changed()  # neither choice took (e.g. downloads failed): the radio follows config
    assert medium.get_active() and len(chosen) == 2
    app.config.engine = 'parakeet'; app.model_changed()
    assert parakeet_item.get_active() and not medium.get_active()


@pytest.mark.skipif(not os.environ.get('SAYWARD_PARAKEET_MODEL') or not shutil.which('espeak-ng'),
                    reason='Pinned Parakeet weights integration; opt in with local weights and espeak-ng')
def test_real_parakeet_keeps_speech_after_a_pause(tmp_path):
    """Regression: one long input lost every sentence after a 0.5 s pause."""
    import numpy as np, wave
    def speak(text):
        path = tmp_path / 'part.wav'
        subprocess.run(['espeak-ng', '-v', 'en-us', '-s', '150', '-w', str(path), text], check=True)
        from faster_whisper.audio import decode_audio
        return decode_audio(str(path), sampling_rate=16000)
    pause = np.zeros(8000, np.float32)
    samples = np.concatenate([speak('The weather is cold today.'), pause, speak('Please open the window.'), pause, speak('Thank you very much.')])
    clip = tmp_path / 'clip.wav'
    with wave.open(str(clip), 'wb') as out:
        out.setnchannels(1); out.setsampwidth(2); out.setframerate(16000)
        out.writeframes((samples * 32767).astype(np.int16).tobytes())
    text = parakeet.Transcriber(os.environ['SAYWARD_PARAKEET_MODEL'], 4).transcribe(str(clip)).lower()
    assert 'weather' in text and 'window' in text and 'thank you' in text


def test_config_from_another_version_still_loads(tmp_path):
    path = tmp_path / 'config.json'
    path.write_text(json.dumps({'model': 'small', 'setting_from_a_later_release': 1}))
    assert Config.load(path).model == 'small'


def test_download_failure_during_a_recording_is_kept_for_the_views(session, monkeypatch):
    monkeypatch.setattr(parakeet, 'download_model', lambda directory: (_ for _ in ()).throw(RuntimeError('offline')))
    done = finished(session)
    session.state = 'recording'
    session.choose_model('parakeet')
    assert done.wait(3)
    assert session.state == 'recording' and not session.states
    assert session.speech_failed[:2] == ('parakeet', 'medium') and 'offline' in session.speech_failed[2]


def test_redownloading_the_current_model_reports_ready_and_continues_setup(session, monkeypatch):
    import faster_whisper.utils
    session.installed.clear()  # fresh install: config says medium, nothing cached yet
    monkeypatch.setattr(faster_whisper.utils, 'download_model', lambda model, cache_dir, use_auth_token: session.installed.add(model))
    continued = []
    session.speech_installed = lambda: continued.append(True)
    done = finished(session)
    session.choose_model('whisper', 'medium')
    assert done.wait(3)
    assert not session.saved and 'Whisper medium ready' in session.states[-1] and continued == [True]


def test_unsaved_choice_is_reported_not_overwritten(session, tmp_path):
    fill(tmp_path / 'parakeet')
    def fail(**_): raise OSError('read-only')
    session.persist = fail
    session.choose_model('parakeet')
    assert 'not saved' in session.states[-1] and 'read-only' in session.states[-1]


def test_launcher_leaves_downloads_online_and_the_worker_offline():
    # Mint VM 2026-11-29: HF_HUB_OFFLINE in the launcher made the tray's turbo download fail.
    from pathlib import Path
    launcher = (Path(__file__).parents[1]/'bin/dictation').read_text()
    assert 'HF_HUB_OFFLINE=' not in launcher.replace('# Not HF_HUB_OFFLINE', '')
    assert 'HF_HUB_OFFLINE="1"' in (Path(__file__).parents[1]/'dictation/core.py').read_text()


def test_download_status_is_one_short_line_and_survives_the_idle_unload(session, monkeypatch):
    gate = threading.Event()
    def download(directory):
        gate.wait(2); raise RuntimeError('x' * 500 + '\nTraceback detail')
    monkeypatch.setattr(parakeet, 'download_model', download)
    done = finished(session)
    session.choose_model('parakeet')
    session.unloaded()  # idle unload while downloading keeps the download status
    assert 'Downloading' in session.states[-1]
    gate.set(); assert done.wait(3)
    assert 'Traceback' not in session.states[-1] and len(session.states[-1]) < 220
