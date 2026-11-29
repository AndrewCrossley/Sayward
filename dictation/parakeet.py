"""NVIDIA Parakeet TDT 0.6B v3 (CC-BY-4.0) as ONNX on CPU via onnx-asr: no PyTorch or NeMo.

Weights are an explicit, pinned, hash-verified setup download; inference is offline.
"""
from pathlib import Path
from . import punctuation

ENGINE = 'parakeet'
LABEL = 'Parakeet TDT 0.6B v3'
DOWNLOAD_SIZE = '~2.5 GB'
MODEL_REPO = 'istupakov/parakeet-tdt-0.6b-v3-onnx'
MODEL_REVISION = '8f23f0c03c8761650bdb5b40aaf3e40d2c15f1ce'
# Full-precision weights. The repository's int8 encoder drops every sentence after a
# ~0.5 s pause inside one recording (measured 2026-11-29; fp32 does not), so it is not used.
MODEL_FILES = {
    'encoder-model.onnx': ('encoder-model.onnx', 41770866, '98a74b21b4cc0017c1e7030319a4a96f4a9506e50f0708f3a516d02a77c96bb1'),
    'encoder-model.onnx.data': ('encoder-model.onnx.data', 2435420160, '9a22d372c51455c34f13405da2520baefb7125bd16981397561423ed32d24f36'),
    'decoder_joint-model.onnx': ('decoder_joint-model.onnx', 72520893, 'e978ddf6688527182c10fde2eb4b83068421648985ef23f7a86be732be8706c1'),
    'nemo128.onnx': ('nemo128.onnx', 139764, 'a9fde1486ebfcc08f328d75ad4610c67835fea58c73ba57e3209a6f6cf019e9f'),
    'vocab.txt': ('vocab.txt', 93939, 'd58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d'),
    'config.json': ('config.json', 97, '666903c76b9798caf2c210afd4f6cd60b08a8dbf9800ec8d7a3bc0d2148ac466'),
}
# Attention memory grows with the square of the input length, so recordings longer than
# this are split into Silero VAD speech spans (at pauses of 1 s or more) and recognised
# span by span. Shorter recordings go in whole: splitting cost accuracy on ordinary clips.
WHOLE_SECONDS = 120
VAD = dict(min_silence_duration_ms=1000, speech_pad_ms=400, max_speech_duration_s=60)


def model_ready(directory):
    directory = Path(directory)
    return all((directory/name).is_file() and (directory/name).stat().st_size == size for name, (_, size, _) in MODEL_FILES.items())


def download_model(directory):
    punctuation.download_model(directory, MODEL_REPO, MODEL_REVISION, MODEL_FILES, ENGINE)


class Transcriber:
    def __init__(self, directory, threads):
        if not model_ready(directory):
            raise RuntimeError(f'Download the {LABEL} model from Sayward setup first')
        import onnx_asr
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        self.model = onnx_asr.load_model('nemo-parakeet-tdt-0.6b-v3', path=str(directory),
                                         providers=['CPUExecutionProvider'], sess_options=options)

    def transcribe(self, audio):
        from faster_whisper.audio import decode_audio
        from faster_whisper.vad import VadOptions, get_speech_timestamps
        samples = decode_audio(str(audio), sampling_rate=16000)
        if len(samples) <= WHOLE_SECONDS * 16000:
            spans = [{'start': 0, 'end': len(samples)}] if samples.size else []
        else:
            spans = get_speech_timestamps(samples, VadOptions(**VAD))
        texts = [self.model.recognize(samples[span['start']:span['end']], sample_rate=16000) for span in spans]
        return ' '.join(text.strip() for text in texts if text.strip())


if __name__ == '__main__':
    from .core import Config
    from .paths import config_path
    download_model(Config.load(config_path()).parakeet_dir)
    print(f'{LABEL} ready ({DOWNLOAD_SIZE}). Speech stays on this computer.')
