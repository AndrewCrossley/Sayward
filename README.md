# Sayward

Local mouse-toggle dictation for **Windows x64** and **Linux Mint Cinnamon X11**. Speech recognition runs locally with faster-whisper. Press Back to start recording, press it again to stop and transcribe, and use Forward to recover a completed transcript.

Punctuation is required for ordinary prose. Fully local punctuation restoration runs before history or insertion, with word-preservation validation and one trailing separating space for prose. Version 0.3.1 adds optional Back-thumb double-stop submission. Windows 10 and Mint gesture/recovery/lifecycle workflows passed native qualification; Windows 11 remains unqualified for this update. See `GOAL.md` for current delivery status.

## Windows installer

Download [Sayward 0.3.1 for Windows x64](https://github.com/AndrewCrossley/Sayward/releases/tag/v0.3.1) from the Releases page. Quit the previous tray listener, then run it for your user account; Python is included. The optional installer checkbox starts Sayward when you sign in. Open Sayward from the Start menu. The microphone tray icon may appear inside Windows' hidden-icons arrow; drag it into view if desired. Use the tray's practice guide for a first recording. If input stays silent, check the OS default microphone, mute and microphone permissions.

First launch opens **Model setup**. Choose a model and click **Download selected model**, or choose an existing faster-whisper model folder. Medium (~1.5 GB) is the original quality setting; smaller models are faster on CPU. Setup downloads public model files from Hugging Face. No Hugging Face account is required. Punctuation setup then downloads its separate local model (~300 MB). Both setup dialogs can be reopened from the tray. Once installed, recognition and punctuation need no internet; audio/text are never sent to a service.

The installer is unsigned, so Windows may show an unknown-publisher/SmartScreen warning. Published installers have SHA-256 checksums. No driver, system CUDA installation, browser extension or cloud account is installed.

Configuration and downloaded models live in `%LOCALAPPDATA%\Sayward`. Uninstall through Windows Settings or the Start-menu uninstall entry; login startup and installed program files are removed, while configuration/model downloads are retained.

Version 0.3.1 ordinary-user dictation, guarded double-stop submission, Forward recovery and Quit/relaunch passed on Windows 10 x64 in admin-verified VMs. Windows 11's lab attempt was unusable before product testing; its 0.3.1 audio/gesture workflow remains unqualified. See VERIFICATION.md for exact coverage and retained historical results. ARM Windows, secure desktops and elevated/password fields are unsupported. Run Sayward as an ordinary user; it does not elevate to type into protected apps.

## Linux

Install `uv` and the desktop prerequisites: Python 3 GI/GTK3, Ayatana AppIndicator3, libportaudio2 and Pulse/PipeWire `paplay`. In this checkout run:

```bash
./install.sh
./bin/dictation
```

If the original System Dictation is running, deliberately Quit it from its tray before switching. Agents do not restart Andrew's installed copy. The installer explicitly sets up the punctuation weights (~300 MB on first install), then retains the original `system-dictation` configuration/cache/lock and startup filename for compatibility, avoiding duplicate listeners. It also installs the `sayward` launcher. Keep this source directory while login startup points to it.

On an NVIDIA system the Linux installer adds private CUDA/cuDNN Python packages; CPU-only installs avoid those downloads. Windows uses compatible [NVIDIA CUDA 12/cuDNN 9 libraries](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/README.md#gpu) when already installed and available in the DLL search path, otherwise CPU automatically. No system driver is changed. GPU admission requires 3 GiB free VRAM; low memory or CUDA initialization/inference failure retries the same recording on CPU. Models unload after 120 seconds idle.

## Everyday use

1. Focus an ordinary text field. Click rear thumb / Back (logical button 8), then speak. Capture starts immediately while the model loads in parallel. On Linux, media that is playing (browser video, Spotify, VLC and other MPRIS players) pauses while you record and resumes when you stop or cancel; only players that were paused for you resume. Pausing uses a small shared "media hold" (`$XDG_RUNTIME_DIR/media-hold/`) that other tools such as Tellword can join without either needing the other: media resumes only when the last of them finishes. Turn this off with tray → **Pause media while recording**, or `"pause_media": false` in the config file to keep it off across restarts.
2. The red mic glows with incoming audio intensity. After 2 seconds of silence it shows **No mic input; check mute** and, only within the first 5 seconds of a recording, plays three low blips so a muted mic is caught before you talk into it. Later silence (a pause to think) only shows the warning. Change the window with `"silence_cue_seconds"` in the config file; `0` turns the blips off. This measures audio, not the physical mute switch or intelligible speech.
3. Click Back again. Amber means transcribing; keep the target focused until insertion completes. To paste and press Enter, double-click Back when stopping: the second click must arrive within 0.75 seconds. This requests one Enter for that recording; it does not start recording again. Other presses while working are ignored.
4. Front thumb / Forward (button 9) pastes the selected completed transcript again. Both buttons are consumed while Sayward runs; Quit restores browser navigation.
5. Tray → **Recent transcripts (last 5)** shows newest-first history and a full preview. Select an older item, close history, focus a destination and press Forward. Selection alone never pastes. New results select the newest item. Failed automatic insertion still retains its result; empty/error recordings leave prior history intact.

For paste + Enter, focus the destination before recording and keep the same native window/control through completion. If the destination differs, Sayward saves the completed result without pasting or submitting; focus your field and press Forward to recover it. GUI/tray Start/Stop remains paste-only.

Completed prose gets punctuation and conservative sentence casing while its words, numbers and identifiers are preserved. History shows clean text; automatic insertion, Copy and Forward add one trailing ASCII space so two new dictations do not join together. Recognizable literal JSON, code/calls, commands with flags, paths and bare links remain as recognized without an extra separator. Inline code stays intact; a final bare link in prose may be quoted to keep the sentence mark outside its address. This does not inspect text around your cursor or repair old text already in the field.

If punctuation fails, unprocessed dictation stays in memory and is not automatically pasted. Open **Punctuation setup** to download/repair files, then choose **Retry punctuation for saved dictation**. Tray Retry completes it into history; focus the destination and press Forward. Back/the practice button can instead retry into the current field. Forward continues to paste selected completed history. **Discard saved unprocessed dictation** clears the failed attempt; Quit clears all session memory. Silence adds no punctuation or history entry.

Tray → **How to use / Practice** offers a highlighted Start/Stop button and a real practice field. Close and revisit it at any time. On Windows, Alt+R in the practice guide also toggles capture. Windows additionally offers **Model setup** for revisiting downloads or choosing a model folder. Cancel, Copy, Unload model and Quit are available through the tray.

History lives only in memory and clears on Quit/restart. Audio is a temporary recording deleted after processing. No transcript is logged. On Linux, pasting borrows the clipboard (and primary selection) and restores your previous text about a second later, so dictation does not overwrite what you copied. Tray → **Leave dictation on the clipboard** (config `"copy_to_clipboard": true`) keeps each result there instead. Choosing an item in **Recent transcripts** or **Copy selected transcript** always copies. Non-text clipboard contents such as images cannot be restored. Windows still leaves the result on the clipboard. One stop click and Forward do not send Enter. Only the deliberate double-stop gesture requests Enter after paste; keep the same destination focused through completion. Enter may submit a message or execute a terminal command. Avoid multi-line commands in terminals: terminals may interpret pasted newlines. Windows uses Ctrl+V; Linux uses Shift+Insert.

On Windows, focus the destination and press Forward for recovery; the tray offers a shortcut hint and Copy selected transcript. Windows tray menus take focus, so they do not offer a separate Paste action. Linux retains its delayed tray Paste action.

A changed native window/control focus prevents automatic insertion; recover with Forward. Different fields within one browser/native window cannot always be distinguished, so keep the intended field focused. Applications that block clipboard insertion, games, remote desktops, Wayland and arbitrary secure fields are outside scope.

## Speech model

Whisper medium stays the default. Linux tray → **Speech model**, or Windows tray → **Model setup**, also offers **Parakeet TDT 0.6B v3** (NVIDIA, CC-BY-4.0). Parakeet runs on the CPU only and never takes GPU memory. Measured on clean read English it makes fewer errors than Whisper medium, takes about 0.6 s per sentence-length clip (Whisper medium on an NVIDIA GPU: about 0.3 s; on CPU: about 3 s), and needs up to ~4 GB of RAM for a 3-minute recording. It writes its own punctuation and capitals; Sayward's punctuation pass still runs and keeps existing marks. The first choice downloads its pinned, hash-checked files (~2.5 GB). After that the switch takes effect on the next recording, with no restart. Whisper's language setting does not apply: Parakeet detects the language itself. See VERIFICATION.md for the measurements.

## Optional issue recording (Linux X11)

Sayward can drive a separate `record-issue` command (screen video + microphone + mouse/keyboard events on one clock, for showing a bug to someone fixing it). Sayward never records the screen itself, and nothing changes unless that command exists: set `"issue_recorder"` in the config to its path, or put `record-issue` on PATH, then restart Sayward. It provides `record-issue start` and `record-issue stop` and marks a live recording with `$RECORD_ISSUE_ROOT/.active` (default `~/.local/share/issue-sessions`).

- Tap Back as usual: dictation starts at once and nothing else appears. Hold Back instead and, after a moment, a switch appears with its knob under the pointer. Release where it is to keep dictating; slide the pointer down to **Record issue** and release to record an issue instead (that capture is discarded and the recording starts). Back then Forward while the mic is live does the same without looking. Use the same gesture, or the tray, to stop.
- While recording, the tray mic carries a record badge and glows with your voice, the tray item shows elapsed time, and a thin red frame marks each recorded monitor (the frame appears in the video). Dictation keeps working during a recording. Quitting Sayward does not stop a recording; the tray picks it up again on restart.
- After stopping, tray → **Copy issue bundle path** puts the bundle folder on the clipboard.
- Tray → **Hold Back for the dictate / record-issue switch** turns the switch off, so holding Back is plain dictation; the Back-then-Forward chord still works.

## Development

Linux: `uv sync` (add `--extra gpu` for private NVIDIA libraries), then `uv run --no-sync python -m pytest tests -q`. GUI/OS qualification uses isolated VMs.

Windows: install Python 3.12 including Tcl/Tk, uv and Inno Setup 6; run `packaging/build-windows.ps1`. PyInstaller builds a windowed GUI plus a console worker, sharing one runtime directory. The worker runs hidden with redirected pipes, isolated by a kill-on-close Windows Job Object. Output is `dist/installer/Sayward-Setup-0.3.1-x64.exe`. The frozen package bundles its MSVC runtime DLLs; a source-only Python environment needs the corresponding runtime dependencies in its DLL search path. In a disposable interactive Windows VM, set `SAYWARD_NATIVE_TESTS=1` to include real Win32 clipboard/hook/singleton tests.

CI builds installer candidates as draft Releases; qualification is required before publishing a release. See `GOAL.md`, `MIGRATION.md`, `NAME-CHECK.md`, `VERIFICATION.md` and `qa/regressions.json`. Original standalone Git history is retained; the old Tessera preservation checkpoint remains separate. AI-assistant/cloud integration remains outside scope. Release 0.2.0 predates the current required-punctuation milestone.

Punctuation uses pinned, integrity-checked Horizon-Labs ONNX files on CPU through the existing runtime. Inferred punctuation can still need manual editing for ambiguous language. Changed wording is rejected. Set `SAYWARD_PUNCTUATION_MODEL` to verified local weights for the offline model corpus test.
