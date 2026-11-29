"""Speech-model subprocess: no microphone, desktop access, or network use."""
import json
import ctypes
import os
import signal
import sys


def main(args=None):
    # Stop if the listener dies; leave no GPU worker orphan after a tray crash.
    if sys.platform == 'linux':
        ctypes.CDLL(None).prctl(1, signal.SIGTERM, 0, 0, 0)
        if os.getppid() == 1:
            return
    device, raw_config = args if args is not None else sys.argv[1:]
    cfg = json.loads(raw_config)
    engine = load_engine(cfg, device)
    print(json.dumps({"ready": device}), flush=True)
    for line in sys.stdin:
        try:
            job = json.loads(line)
            print(json.dumps({"text": engine.transcribe(job["audio"])}), flush=True)
        except Exception as exc:
            print(json.dumps({"error": str(exc)}), flush=True)


class Whisper:
    def __init__(self, cfg, device):
        from faster_whisper import WhisperModel
        self.language = cfg["language"] or None
        self.model = WhisperModel(
            cfg["model"], device=device,
            compute_type="int8_float16" if device == "cuda" else "int8",
            download_root=cfg["cache_dir"], local_files_only=True,
            cpu_threads=cfg["threads"], num_workers=1,
        )

    def transcribe(self, audio):
        segments, _ = self.model.transcribe(
            audio, beam_size=5, vad_filter=True,
            language=self.language, condition_on_previous_text=False,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()


def load_engine(cfg, device):
    """Each engine: transcribe(path to 16 kHz mono WAV) -> text."""
    if cfg.get("engine") == "parakeet":
        from .parakeet import Transcriber
        return Transcriber(cfg["parakeet_dir"], cfg["threads"])
    return Whisper(cfg, device)

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(json.dumps({"error": str(exc)}), flush=True)
        sys.exit(1)
