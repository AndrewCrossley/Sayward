# Third-party software

Sayward bundles Python and open-source runtime dependencies. Original license texts and package metadata are included alongside the frozen runtime. Major components include Python (PSF), faster-whisper and CTranslate2 (MIT), PyAV/FFmpeg (their bundled license terms), NumPy (BSD), ONNX Runtime (MIT), sounddevice (MIT), pystray (LGPL) and Pillow (HPND).

Whisper model weights are downloaded separately from the selected Hugging Face model repository, not embedded in the installer. NVIDIA CUDA/cuDNN runtimes are optional user-installed Windows dependencies and retain NVIDIA's terms; no NVIDIA driver is installed by Sayward.
# Local punctuation weights

Explicit setup downloads Horizon-Labs/punctuation-restoration-small, revision b76fda22746a0f7778594493f0ad50f82dc4ae8a, from its author on Hugging Face. The model card declares Apache-2.0; base model mmBERT-small is MIT. The ONNX model, tokenizer and config are pinned and SHA-256 verified. These weights are not bundled into the installer. Source/model card: https://huggingface.co/Horizon-Labs/punctuation-restoration-small. License: https://www.apache.org/licenses/LICENSE-2.0.

# Optional Parakeet speech model

Sayward bundles onnx-asr (MIT, https://github.com/istupakov/onnx-asr) to run it. Choosing Parakeet in Model setup (Windows) or the tray's Speech model menu (Linux) downloads NVIDIA Parakeet TDT 0.6B v3 (https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3), exported to ONNX by istupakov (https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx), revision 8f23f0c03c8761650bdb5b40aaf3e40d2c15f1ce. The six full-precision files are pinned and SHA-256 verified. They are not bundled into the installer. License: CC-BY-4.0 (https://creativecommons.org/licenses/by/4.0/). Attribution: NVIDIA. Changes from the original: ONNX export by the converter.
