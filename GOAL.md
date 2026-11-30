# Sayward — selectable speech model (Whisper or Parakeet)

Status: complete / frozen, 2026-11-29. Approved by Andrew on 2026-11-28 ("Let's just make parakeet versus whisper and any other models an option to select"), relayed by the hypervisor session. Verdict PASS WITH ISSUES; see VERIFICATION.md.

Goal: Andrew can choose Sayward's speech-to-text model — Whisper medium (default, unchanged), Whisper large-v3-turbo, or NVIDIA Parakeet TDT 0.6B v3 — from the existing settings on Linux and Windows, and dictate with any of them.

Done when:
1. The Linux tray and the Windows Model setup both offer the choice; the choice persists in config and takes effect on the next recording without a restart (the running worker is unloaded and the next capture loads the new model).
2. Parakeet runs behind a small engine interface in the existing isolated worker, lazy-loads and idle-unloads like Whisper, and works on CPU on both OSs without PyTorch/NeMo. Its weights are an explicit, pinned, hash-verified download; offline inference only.
3. With no change to config, Whisper behaviour (model, device admission, CUDA→CPU fallback, punctuation pass) is unchanged.
4. VERIFICATION.md records a measured comparison on the same clips: WER on LibriSpeech test-clean, latency per clip, peak VRAM and RAM, GPU and CPU. Any further model is added only if those numbers justify it (2026-11-29: large-v3-turbo did — on the GPU it matched Parakeet's accuracy at medium's VRAM and was the fastest).
5. Full suite and Windows + Linux CI pass; a native Mint VM check shows dictation working with each engine.

Excluded: Qwen3-ASR, Canary and other models needing >3 GB VRAM or extra aligners; word timestamps in Sayward (no consumer); changes to the record-issue-session skill's transcription; a new release/installer build (Windows ships at the next release); streaming recognition; languages beyond the current setting.

Proof: tests/test_engine.py plus the full suite; benchmark script and table in VERIFICATION.md; Mint VM observations (local evidence under the main checkout's ignored evidence/model-choice/).

---

# Completed milestone — hold-to-choose switch and audible cues

Status: complete / frozen, 2026-11-28 (requested by Andrew the same day after using the issue-recording milestone). Verdict PASS; see VERIFICATION.md. It refines that milestone's gesture and fixes a cue regression; it does not reopen anything else.

Goal: tapping Back only dictates; holding Back shows a clear, well-designed switch that chooses between dictation and issue recording on release; start/stop cues are audible again.

Done when:
1. A tap (released before 0.3 s) starts dictation with no popup. Holding shows the switch; its knob starts under the pointer and follows it down; releasing at the bottom stop discards the capture and toggles issue recording, releasing anywhere else keeps dictating. The switch never outlives the press (release, stop, cancel or a 20 s safety limit).
2. The switch is a larger, composited, click-through popup that takes no focus, shows live mic level, and says what release will do.
3. Cues play under their own mixer name ("Sayward"), so a muted stream-restore entry for generic `paplay` cannot silence them.
4. Regressions cover tap vs hold, release choice, travel, stale/lost releases and the cue command; a Mint VM check covers the real popup, hold/tap with real button events and the named cue stream.

Excluded: other gesture changes, new settings, Windows changes.

Proof: tests/test_issue.py, tests/test_app.py, tests/test_desktop.py; Mint VM observations summarized in VERIFICATION.md (local copy under the main checkout's ignored evidence/hold-chooser/).

---

# Completed milestone — optional issue recording (Linux X11)

Status: complete / frozen, 2026-11-22 (approved by Andrew the same day, relayed by the record-issue-session hypervisor). Verdict PASS WITH ISSUES; see VERIFICATION.md. Activation: relaunch Sayward after `record-issue` is on PATH. Sayward remains Whisper-based; any Parakeet evaluation is a later, separate measurement-only branch.

Goal: on Mint X11, Andrew can start and stop a narrated issue recording (screen + voice + input, via the separate `record-issue` CLI) from the same Back button and tray he dictates with, and see while it runs that the screen and mic are live. Sayward without the CLI, and Windows, behave exactly as 0.3.1.

Done when:
1. With `record-issue` configured or on PATH, Back still starts dictation at once; a click-through chooser beside the pointer offers Dictate (up / leave it) or Record issue (move down 90 px within 1.2 s, which discards that capture and starts the recording). Back then Forward while the mic is live does the same without looking. Either gesture, or the tray, stops it.
2. While live: a tray icon with a record badge glows with mic level, the tray item shows elapsed time and the existing no-input warning, and a thin click-through red frame marks every recorded monitor. Dictation during an issue recording works as before (the issue voice track also hears it). Recordings started or stopped from a terminal are reflected within a second; quitting Sayward does not stop a recording.
3. A persisted tray setting turns the chooser off (mic-only Back). Without the CLI there is no chooser, chord, menu item or frame; single/double Back stop, Forward recovery and tray Start/Stop are unchanged.
4. Deterministic regressions cover the CLI contract, chooser thresholds, chord, setting, external start/stop and unchanged gestures; a native Mint VM check covers tray, chooser, frame, concurrent capture (dictation + issue voice) and glow.

Excluded: recording screen/input inside Sayward, Windows/Wayland issue recording, automatic `process`, Sayward markers in the bundle, push-to-narrate, a per-window overlay, model changes. No host installed-app or service changes; activation is Andrew's relaunch.

Proof: tests/test_issue.py plus the full suite; Mint VM native observations summarized in VERIFICATION.md (the local evidence folder was lost).

---

# Completed milestone — optional mouse submission

Status: complete / frozen, 2026-11-05. Public visibility and Windows 10/Mint native gesture, recovery and lifecycle workflows are verified. Release: https://github.com/AndrewCrossley/Sayward/releases/tag/v0.3.1. The exact tested installer, checksums and qualification evidence are published and anonymously accessible; all owned test guests are retired. Windows 11 remains an explicit coverage gap. Andrew authorized public visibility and double-clicking the Back thumb recording-stop button within 0.75 seconds to paste and press Enter on Windows and Linux.

Goal: Andrew can publish/use Sayward independently and deliberately submit a dictation from the mouse, without changing ordinary paste/recovery behavior.

Done when:
1. Public repository retains existing Git history and releases after checking tracked history/release evidence for private data and credentials.
2. One stop click still pastes without Enter. A second Back thumb stop click within 0.75 seconds requests exactly one Enter for that recording; it never starts another capture. Recognition/punctuation continue immediately; exceptionally fast results wait only for the gesture window.
3. Enter follows validated punctuation and paste, with target/modifier checks repeated after clipboard delivery. Silence, failed processing/paste, changed focus, auto-stop, retries and Quit cannot leak an Enter request into another result. Forward stays paste-only.
4. Deterministic timing/error regressions and native Windows/Linux mouse/form workflows prove the behavior and visible feedback. Updated guide and installer explain the gesture; GUI/tray Start/Stop stays paste-only.

Excluded: cloud assistant, new mouse bindings, general rewriting, arbitrary editor-context capture and a configurable gesture system. No host installed app/service changes.

Proof: public GitHub metadata and local credential-signature/entropy scan; shared-session timing/failure tests; OS-boundary guards; disposable native form records text and Enter counts through real thumb events, plus recovery/Quit checks. Runtime-visible behavior needs isolated OS guests; ordinary source tests do not need to launch the app.

Qualification proof: real-model host and Mint suites: 130 passed / 15 Windows-only skipped; final CI Windows: 126 passed / 6 skipped; Linux: 114 passed / 18 skipped; independent source review clean. Native Mint and Windows 10 cases cover single/double/near/late stop, Forward, silence and changed native destination. A separate same-installer Windows 10 delta closes the original post-relaunch gap with real populated history, normal Quit, one relaunch to Ready/empty history, no stale Forward and final process count 0. Combined verdict PASS WITH ISSUES for documented Windows 11, browser/hardware/display/latency limits. VERIFICATION.md preserves exact source/artifact hashes and all sealed reports.

---

# Completed milestone — required punctuation

Status: complete / frozen, 2026-11-04. Release: https://github.com/AndrewCrossley/Sayward/releases/tag/v0.3.0. Andrew approved the fully local punctuation-only pass and narrow separator rule, with wording preserved on Windows and Linux. Design: PUNCTUATION-PLAN.md.

Goal: Andrew can dictate ordinary English prose and receive consistently punctuated text, including sentence boundaries and question marks, while speech and text processing remain local.

Done when:
1. A deliberately unpunctuated prose transcript gains appropriate sentence punctuation, including internal sentence boundaries; existing correct punctuation is retained without duplicate marks.
2. Processing preserves spoken wording, names, numbers, contractions and technical strings; it adds punctuation and permitted sentence casing rather than paraphrasing.
3. Automatic insertion, history, Copy and Forward recovery use the same completed result. Silent input stays empty; failed cleanup preserves recoverable text and clearly reports the failure instead of silently inserting an unprocessed result.
4. Short/long prose, statements/questions, consecutive recordings, existing punctuation, decimal values and protected strings have meaningful regressions. The agreed insertion-spacing rule is exercised separately from punctuation quality.
5. Offline operation and acceptable cleanup latency are demonstrated on CPU; real Windows and Mint workflows and the Windows installer are qualified before a new release is recommended.

Excluded: cloud processing, assistant/tool integration, general rewriting or spelling correction, arbitrary reading of surrounding editor contents, multilingual punctuation expansion and repository visibility changes. A standalone additional punctuation model must be disclosed during setup; no automatic upload of speech or text.

Proof: a before/after text corpus plus the existing generated-speech/virtual-microphone workflow, through native/browser text fields and Forward/history recovery. All five acceptance conditions are demonstrated on Windows 10 and Mint; the final runtime passed 83 tests with 11 Windows-only skips, real offline model corpus, independent source review and native installer/dictation/recovery/lifecycle checks. VERIFICATION.md records exact evidence and the nonblocking Windows 11 audio-qualification gap. Verified installer, checksums and qualification evidence are delivered in the 0.3.0 release. Host activation remains user-controlled.

Punctuation-free normal prose is a defect, not an accepted preference. Earlier punctuation deferrals apply only to the historical release below and do not override this requirement.

## Completed milestone — Windows installer and Linux parity

Status: complete / frozen, 2026-10-24. Published release: https://github.com/AndrewCrossley/Sayward/releases/tag/v0.2.0. Private repository: AndrewCrossley/Sayward. Original installations stay untouched.

Goal: Andrew can install Sayward on Windows and use the private local dictation workflow already available on Mint X11.

Done when:
1. The dedicated private repository retains standalone dictation history and documents the name check.
2. Windows x64 has a standalone per-user installer, Start-menu entry, optional login startup, model setup and uninstall. Python is bundled; model/config are retained on uninstall.
3. Both OSs support Back recording toggle, immediate capture, input feedback/silence warning, guarded automatic insertion, Forward recovery, five-result session history, practice/help, cancel, unload and Quit.
4. Shared offline workers retain GPU admission, CUDA failure-to-CPU retry and idle unloading. Windows uses CUDA when compatible CUDA/cuDNN libraries exist, otherwise CPU. Audio is temporary and history is memory-only.
5. Meaningful engine/controller tests pass; real Windows installer and Mint workflows are exercised in admin-verified VMs. Artifacts, recovery instructions and limits are published.

Excluded from release 0.2.0: cloud assistant, punctuation/spacing implementation, Tessera migration, macOS, Wayland, ARM Windows, signing-certificate purchases, arbitrary elevated/secure targets. This historical scope is superseded for punctuation by the active milestone above. Windows 10/11 x64 and Mint Cinnamon X11 were exercised; Windows NVIDIA hardware remains explicitly untested.

Proof: protocol/controller regressions; native input/clipboard tests; installer install/launch/startup/uninstall; browser/native/terminal transcription and recovery; level feedback; cancel/restart/model setup error recovery. No host GUI or installed-app changes.

Acceptance proof: standalone history retained; final per-user Windows installer and native CPU workflows qualified on Windows 10/11; Mint recording/recovery/install/reboot parity passed; common engine and real Linux CUDA/CPU fixture checks passed; release installer, checksums, qualification archive and recovery documentation published. All test leases released. Unsigned installer, actual Windows CUDA hardware and physical-device/sound audition are nonblocking documented limits.
