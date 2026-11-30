# Sayward selectable speech model — 2026-11-29

**Verdict: PASS WITH ISSUES.** All five done-when conditions are met; the Mint VM defects are fixed, and the remaining limits are listed below.

## Measurements

- **Clips:** 101 LibriSpeech test-clean utterances (every 26th by id; 40 speakers, 805 s, mean 8 s), plus the first 60 s and 180 s of those clips joined, plus 3 s of silence. Same clips and the same text normalisation for every row (lowercase, punctuation stripped). Harness: `qa/model-bakeoff.py`.
- **Host:** RTX 3080 10 GB, 24 cores, 12 inference threads (Sayward's setting). One run each. Other agents were using the machine, so treat latency differences under ~20% as noise.
- **Latency** is the time per clip with the model already loaded. **180 s** is one recording at Sayward's default length cap (reference ~485 words). **RAM/VRAM** are process peaks, including the 180 s input.

| Model, runtime | Device | WER | Latency mean / p95 | 180 s recording | Peak RAM | Peak VRAM |
|---|---|---|---|---|---|---|
| Whisper medium, int8_float16 (**default**) | GPU | 3.15% | 0.28 / 0.62 s | 4.7 s, 484 words | 1.8 GB | 1.4 GB |
| Whisper medium, int8 (CPU fallback) | CPU | 2.97% | 3.03 / 5.77 s | 29.8 s, 483 words | 2.3 GB | — |
| Whisper large-v3-turbo, int8_float16 (**added**) | GPU | **2.45%** | **0.18 / 0.25 s** | 2.3 s, 487 words | 1.9 GB | 1.4 GB |
| Whisper large-v3-turbo, int8 | CPU | 2.50% | 3.36 / 3.63 s | 27.8 s, 486 words | 2.1 GB | — |
| Parakeet TDT 0.6B v3, fp32, Sayward's path (**added**) | CPU | **2.45%** | 0.52 / 0.90 s | 6.0 s, 485 words | 3.2 GB | — |
| Parakeet fp32, onnx-asr directly (no long-input split) | CPU | 2.50% | 0.60 / 1.27 s | 11.6 s, 471 words | 3.8 GB | — |
| Parakeet fp32 on ORT-GPU 1.22 (not shipped) | GPU | 2.50% | 0.056 / 0.075 s | 0.65 s | 1.4 GB | 5.0 GB |
| Parakeet int8 (rejected) | CPU | 2.68% | 0.40 / 0.68 s | 10.1 s, **182 words** | 3.6 GB | — |

Every engine returned empty text for silence. Parakeet also returned empty text for 3 s of −60 dB and −40 dB noise.

**What decided the design:**
- **The int8 Parakeet weights lose speech.** In one input, a pause of about 0.5 s (silence or low noise) made the int8 model drop every following sentence. 2 s pauses lost one sentence; 3 s pauses lost none. fp32 lost nothing in any case. Swapping halves showed the int8 **encoder** is at fault. The 180 s row shows the damage on real joins. Sayward therefore ships fp32: a ~2.5 GB download, not ~670 MB.
- **Parakeet stays on CPU.** On the GPU it is ten times faster but peaked at 5 GB of VRAM. It would also need `onnxruntime-gpu` in place of Sayward's CPU `onnxruntime`. On CPU it is already about 0.5 s per sentence, uses no VRAM, and runs the same way on Windows.
- **Split only long Parakeet recordings.** With int8, splitting every recording at 0.3 s or 1 s pauses (Silero VAD) fixed the losses but raised WER to 3.7% or 3.2%. With fp32, recordings up to 120 s go in whole: 120 s peaked at 3.2 GB of RAM. Longer ones are split at pauses of 1 s or more to bound attention memory.
- **large-v3-turbo earns a slot.** On the GPU it matched Parakeet's accuracy, was the fastest, and needed the same VRAM as medium. It is a faster-whisper drop-in. On CPU it is as slow as medium, so it is labelled best on GPU.
- **Not added:** Qwen3-ASR and Canary (excluded: 5–8 GB VRAM and extra aligners); Whisper large-v3 (turbo matches it here at a fraction of the decoder cost).
- **Punctuation:** Parakeet writes its own punctuation and capitals, about as many marks as Whisper (312 vs 301 over the 101 clips). Sayward's punctuation pass changed 27 Parakeet outputs and 28 Whisper outputs, and doubled no marks. It stays unchanged for every engine.
- **Medium stays the default,** as Andrew asked. On this clean read speech, turbo (GPU) and Parakeet (CPU) each make about a fifth fewer errors. LibriSpeech test-clean is easier than dictation in a room. The published Open ASR leaderboard averages (Parakeet ~6.3%, Whisper ~7.4–9%) cover harder sets.

## Source

- `Config.engine` (`whisper` | `parakeet`) plus the existing `model`. Old configs load as Whisper. Unknown keys are now ignored, so later or earlier config files still start.
- The worker has two engines behind `transcribe(path) -> text`. Device admission and CUDA→CPU fallback are unchanged for Whisper; Parakeet always gets `cpu`.
- `Session.choose_model` persists the choice and unloads the worker through the serial executor, so it applies from the next recording with no restart. Missing weights download first: Parakeet through the pinned, SHA-256-checked downloader shared with punctuation; Whisper through faster-whisper. A failed or incomplete download keeps the current model and says why.
- **Linux:** tray → Speech model has three radio items. **Windows:** the Model setup list gains turbo and Parakeet, and every choice now goes through the same switch, so an installed model switches offline.
- Word timestamps are not exposed: nothing in Sayward uses them.
- **Independent review** (Opus) found one critical, two high and three medium issues; all are fixed with regressions:
  - the Windows folder picker shadowed the new switch, so picking Parakeet crashed;
  - `install.sh` built a Systran repo id that does not exist for turbo;
  - Windows could not switch back to a cached Whisper model offline;
  - download failures were hidden or overwritten;
  - first-run Parakeet on Windows skipped the punctuation prompt;
  - a downgrade failed on the new config keys.
- **Remaining limit (low):** a hand-edited custom Whisper folder is replaced by medium in the Linux tray after one switch to turbo.

## Mint VM native check

- **Setup:** `lab-mint-worker-06` (Linux Mint 22.3, 8 GiB RAM, 4 vCPU, CPU only), launched with `bin/dictation`.
  - Only medium and the punctuation weights were seeded; Parakeet and turbo downloaded from Hugging Face inside the guest.
  - Lease released. Evidence: `evidence/model-choice/OBSERVATIONS.md` (git-ignored), with screenshots and logs a–g.
- **Scenarios:**
  - **A, Whisper medium:** PASS.
  - **B, switch to Parakeet:** PASS. Downloaded in ~1.5 min, no restart, CPU worker, text pasted.
  - **C, Parakeet with a 1 s pause:** PASS. Both sentences kept.
  - **D, switch to turbo:** FAILED, then fixed. `bin/dictation` exported `HF_HUB_OFFLINE=1` for the tray, so Hugging Face refused the download.
    - The fix is that the launcher no longer sets the flag; the worker still forces offline inference.
    - With the fix, turbo downloads, switches and dictates.
  - **E, back to medium:** PASS. No download.
  - **F, relaunch:** PASS. Parakeet stays selected.
  - **G, Parakeet download blocked:** PASS. The failure is shown, medium stays selected, and the retry succeeded once the block was lifted.
- **Guest suite (display :0, real Parakeet pause test enabled):** 187 passed, 1 failed. The failure was a tray-test fixture gap, now fixed.
- **Worker peak RSS:** Parakeet 2.7–2.9 GB, medium 2.0 GB, turbo 2.1 GB.
- **Also fixed:**
  - download errors are now one short status line;
  - an idle unload no longer hides "Downloading…".
- **Limits (low):**
  - choosing a Whisper item blocks the tray for a moment while faster-whisper is imported;
  - a cold Parakeet load on a saturated HDD can exceed the 180 s worker-load timeout, and that timeout's message still says "shorter recording";
  - a failed Parakeet retry re-hashes the 2.4 GB file before reporting.

---

# Sayward hold-to-choose switch and named cues — 2026-11-28

**Verdict: PASS** for the Mint X11 scope in GOAL.md. Linux-only behaviour; Windows CI runs the full suite.

- **What changed:**
  - A tap on Back only dictates.
  - Holding Back for 0.3 s shows a composited, click-through switch. Its knob starts at the press point and follows the pointer 1:1.
  - Releasing on the red stop, after the switch has been visible for at least 150 ms, switches the capture to issue recording.
  - Cues play as PulseAudio client "Sayward". On Andrew's host a muted WirePlumber restore entry for generic `paplay` had silenced them.
- **Source:** host suite with real punctuation weights and GTK tests: **168 passed, 15 skipped**. Two gpt-6.1-sol reviews found five issues, all fixed with regressions:
  - choosing from the release position;
  - 1:1 track geometry;
  - bottom-edge reachability;
  - a switch that failed to draw;
  - clamping against the work area.
- **Native check:** Mint 22.3 Cinnamon X11 VM `lab-mint-worker-06`, 4096 MiB, guest admin verified, 1280×800, composited.
  - **First run (411e0ef):** 8 scenarios plus 2 edge cases passed. It found D1 (Medium): opening the mic on the GTK thread stalled 1.3–5 s in the VM, so a release during the stall flashed the switch or chose from it invisibly. D2–D4 were cosmetic: panel overlap, the live hint, and a disarmed switch still showing.
  - **Delta (f353317):** all 10 checks passed. 9 of 10 short holds showed the switch; the tenth stalled 1.54 s, longer than the hold, and correctly read as a tap. Releases during stalls of 1.8–4.4 s never selected issue recording. 12 long holds always painted, including after stalls. The switch sat above the panel. The live hint was correct. Nothing showed in the bottom 12 px. Tap, double-stop (Enter 1) and the chord were unchanged. The cue stream "Sayward" got its own restore entry, independent of `paplay`.
  - **Delta evidence:** the 150 ms visibility rule, the 6 px panel gap and full opacity followed the delta. They are covered by unit tests only.
- **Limits:**
  - Opening the mic still runs on the GTK thread. When it takes longer than the hold, that hold shows no switch.
  - The pointer is not under the knob when the switch is pushed up near the bottom edge.
  - The evidence is local only: the main checkout's ignored `evidence/hold-chooser/`.

---

# Sayward optional issue recording (Linux X11) — 2026-11-22

**Verdict: PASS WITH ISSUES** for the Mint X11 scope in GOAL.md. No Windows release: the feature is absent on Windows, and CI's Windows job runs the full suite.

- **Source:** branch `feature/issue-recording`. Host suite with the real pinned punctuation weights and GTK tests enabled: **153 passed, 15 skipped** (Windows-only). Suite before this milestone, same conditions: 130 passed, 15 skipped. `tests/test_issue.py` covers:
  - the `record-issue` CLI contract;
  - chooser thresholds and expiry order;
  - the Back→Forward chord and the persisted setting;
  - recordings started or stopped externally, finalize-failure recovery, a lost `.active` marker and degraded starts;
  - the non-default-mic badge;
  - unchanged single/double stop and Forward behaviour when no recorder exists.
- **Independent review:** four gpt-6.1-sol passes. Every finding (eight in total) was fixed with a regression test: finalize recovery, chooser expiry order, a GTK meter fixture, a stale recovery flag, metering the wrong mic, degraded starts, a lost marker and HiDPI chooser placement.
- **Native check:** Mint 22.3 Cinnamon X11 VM `lab-mint-worker-06`, 4096 MiB, guest `sudo -n true` verified, 1280×800, PipeWire 1.0.5, virtual microphone with synthetic speech. Scenarios A–L passed on 4d4b187. Reruns of C, D, F and G plus a degraded-start check passed on dae21eb. The evidence folder (`evidence/` is git-ignored) was lost when its worktree was removed on 2026-11-22; this summary is the surviving record.
  - The chooser took no focus.
  - The frame passed clicks through and appeared in `screen.mkv`.
  - Dictation worked during an issue recording, with both captures receiving speech.
  - The glow followed speech, and the no-input label appeared after silence.
  - Back→Forward, tray and terminal start/stop all worked.
  - The setting persisted across relaunch.
  - Quit kept the recording running, and relaunch picked it up again.
  - Double-stop Enter stayed at exactly one.
  - The lease was released and the controller stopped.
- **Limits (none blocking):**
  - Single 100%-scale monitor only, so HiDPI and multi-monitor frames are untested natively.
  - Under PipeWire, a mistyped `RECORD_ISSUE_MIC` silently records the default mic. That is a record-issue matter.
  - Finalize warnings on stop are not surfaced in the tray.
  - The cold-start first capture after install was slow or empty in the VM (resource-bound).
  - Clicking the Cinnamon panel menu with xdotool was inconclusive even without the frame, so click-through was shown at the top edge and by checking which window is under the pointer.

---

# Sayward 0.3.1 optional Back-thumb submission — 2026-11-05

**Combined verdict: PASS WITH ISSUES.** Native Windows 10 and Mint gesture/recovery/lifecycle workflows passed; Windows 11 remains unqualified because its test environment was unusable. The verified package is published as [0.3.1](https://github.com/AndrewCrossley/Sayward/releases/tag/v0.3.1). Runtime source `352604a6e42283514d83ab20d018084260319dab`. Later changes are documentation only. Reviewed installer:91,814,362 bytes, SHA256 `b8805e73a00d9841de82e81b77b10ddca7f8b428f4d4f8040cd2cd6d373533da`, built by [CI run 41950819847](https://github.com/AndrewCrossley/Sayward/actions/runs/41950819847).

A second Back-thumb stop within 0.75 seconds requests one Enter after completed punctuation and paste. One stop, Forward and GUI/tray Start/Stop remain paste-only. Both adapters preserve original native event times; input queues are drained before delivery and fast failures still consume the second stop. Double-submit requires a known matching native window/control from recording start through delivery; a changed origin retains completed history for deliberate Forward recovery. Enter repeats focus/modifier checks after a 150 ms clipboard-settling interval. That delay is not acknowledgement from every possible recipient app; native destination outcomes must be tested. Existing native-handle alias limits for DOM fields/focus cycles remain documented.

The repository is now public after explicit authorization. Credential-signature and local detect-secrets scans over 190 reachable historical blobs found no findings; anonymous repository access returned HTTP 200. Standalone history and releases are retained.

## Source, CI and installation checks

- Host suite using real pinned offline punctuation weights: **130 passed, 15 Windows-only skipped**. The same suite passed in the fresh Mint guest after standard installation.
- Final CI Windows: **126 passed, 6 skipped**; Linux: **114 passed, 18 skipped**. Missing optional model/native/GTK surfaces are not inferred as covered.
- [Independent source review](evidence/submit-independent-review.md) is clean. Its eight reviewed file hashes match committed runtime 352604a; its separate129-pass/16-skip host run did not opt into real weights. Findings repaired before release include queued-click intent, fast-failure accidental recording, native modifier guards and queued/slow-stop focus changes. Graphify inventories and regression tests are retained under ignored evidence paths.
- Mint source archive was checked against the reviewed Session/Desktop bytes. Normal install.sh completed using declared public cached speech/punctuation models; no host installed app or service was restarted/reconfigured.

## Native environments and current coverage

Windows 11 `lab-windows-11-03`,8192 MiB: administrator capability verified; signed public virtual-audio fixture installed and ordinary disposable sign-in prepared. The [sealed source-blind report](evidence/submit-win11-source-blind/REPORT-352604a-environment-blocked.md) is **FAIL qualification because the OS environment was unusable**, with no product finding. Sound/TaskManager/Scheduler became unresponsive before recording-default/meters, installer readiness or any product gesture test could be established. Playback-default evidence is not microphone/inference evidence. The attempted second normal restart never completed. The controller's120-second graceful stop timed out; a supported forced stop completed late, status confirmed shutoff, and final release removed the owned overlay. Guest-only temporary credentials were disposed with it; no credentials/configuration hives were exported. This report remains unchanged and cannot be converted to PASS by another OS result.

Mint 22.3 Cinnamon X11 `lab-mint-worker-06`,4096 MiB: console and SSH `sudo -n true` verified. Its network/SSH/display-manager services were started normally in the guest; Xorg:0 on vt7, 1280×800. The source-aware installation and 130-test suite passed. A declared public virtual microphone routing preflight measured RMS 0.08614 from 96,000 samples; no personal audio was captured. The independent [narrow native report](evidence/submit-mint-primary/retry/OBSERVATIONS.md) and [adjacent/lifecycle report](evidence/submit-mint-primary/retry/EDGE_CASES.md) are PASS for their declared scopes: single stop Enter0, 200ms and 700ms double stop Enter1 with completed text and trailing space, Forward without another Enter, 950ms no Enter plus normal Cancel, silence without history/capture changes, changed native window blocking automatic paste/Enter with Forward recovery, and normal Quit/relaunch with empty history. Parent inspected the actual result, changed-destination and final-Quit screenshots, then independently verified zero Python listeners/workers. An initial readiness-only failure was traced to the parent SSH launcher inheriting XDG_SESSION_TYPE=tty; setting the confirmed desktop context x11 fixed setup without product changes. Both earlier sealed readiness observations and later passing reports remain unchanged. One tiny-ASR wording variation is recorded; it is not a gesture failure.

Windows 10 Pro22H2 build19045.2965 `lab-windows-10-07`,6144 MiB: guest administrator authority was verified for fixture preparation; the exact reviewed installer, app and native receivers ran as lab / Interactive / Limited. The [sealed native receiver report](evidence/submit-win10-primary/NATIVE_RECEIVER_OBSERVATIONS.md) is **PASS WITH ISSUES**, with no observed product defect. Single stop gave Enter0; actual measured double-stop intervals210.922ms and711.391ms delivered completed text plus one trailing space and exactly Enter1. Forward added no Enter;960.695ms late stop and203.556ms silent double stop gave Enter0. Changed distinct native windows blocked automatic paste/Enter, retained the fresh result in history, and allowed deliberate Forward recovery without Enter. Normal Quit reached task result0 with no late Enter. The parent-owned lease then expired before post-relaunch visible Ready, empty history and final normal Quit could be observed. That original run left the lifecycle gap closed by the follow-up below; task Running/result267009 alone is not readiness proof. Earlier Edge preparation failures remain sealed and no browser gesture coverage is inferred from the native receiver.

A separate [sealed targeted follow-up](evidence/windows-restart-delta/OBSERVATIONS.md) on fresh Windows 10 guest `lab-windows-10-01`,6144 MiB, is **PASS** and closes that lifecycle gap on the identical installer. Guest administrator access was verified; product and fixtures ran lab / Interactive / Limited. Both audio defaults and live meters were observed. One actual public-speech recording completed punctuation/paste with Enter0 and visibly populated Recent. Normal Quit reached task Ready/result0/process0; exactly one Limited relaunch visibly returned Ready with explicitly empty Recent. Forward into the cleared receiver left it empty/Enter0. Final normal Quit left task Ready/result0, no Sayward process and no former app children in two samples 31 seconds apart, followed by a quiet screenshot. Parent independently inspected completed text, populated/empty history, relaunched Ready, Forward and final-Quit images. The Copy selected menu item looked enabled; Windows has no separate tray Paste action, and no disabled-Copy claim is made. The required proof is empty history and no stale Forward output. Original sealed reports remain unchanged.

Fresh specialization, driver restart and first interactive initialization were slow. The public Back-start/stop input interval was 8.94 seconds; this is not an instrumented capture duration, and Recording was not captured before playback. Real completed text/history supplies the lifecycle precursor. The field remained empty at 23:06:58 and contained text by 23:09:00 after a 23:04:20 stop. This cold-VM observation supports no general latency claim or diagnosed cause. No recording retry or broader gesture suite was added in this follow-up.

## Delivery and limits

The release delivers the exact verified installer, qualification archive and checksums. GitHub asset digests match local SHA-256 values; anonymous repository and installer requests returned HTTP 200. Tag v0.3.1 points to merge cfba0fa04c028dea970e079c752f5ef2e44ac5df, preserving the reviewed runtime and original history. The archive snapshots completed qualification before publication; current GOAL.md records final delivery and milestone freeze. All owned test guests are retired: the original Mint and Windows 11 guests were released and removed; the original Windows 10 guest was reaped after lease expiry; the follow-up app quit normally, its private viewer stopped, and lease release confirmed the guest stopped and its disposable overlay was removed ([release log](evidence/windows-restart-delta-release.log)). Other agents' workers and Andrew's installed copy remain untouched. Physical microphones/mouse, Windows NVIDIA hardware, additional DPI scales and arbitrary recipient-app paste acknowledgement remain coverage limits. Secure/elevated targets, Wayland and unsupported app input remain outside scope. The installer is unsigned. The more conspicuous nonactivating no-input warning is queued in FUTURE.md and is not implemented in 0.3.1.

---

# Sayward 0.3.0 local punctuation qualification — 2026-11-04

**Combined verdict: PASS WITH ISSUES.** Windows 10 and Linux Mint final workflows passed; Windows 11 final model setup passed but its end-to-end audio qualification remains incomplete. Runtime source `d5d31c519e1b1ec618311b273e3c5791df852919`; changes after this source are documentation only. Windows candidate SHA-256 `f8ef70d35062b5d1007be10c98101f4c6e16ca332280238bf8ff656efc3fa3fe`, 91,821,343 bytes, built by [CI run 41782678474](https://github.com/AndrewCrossley/Sayward/actions/runs/41782678474). Published assets preserve this exact tested runtime; subsequent changes are documentation only.

The shared Session now holds recognition output in memory until the local punctuation stage completes and validates unchanged words. Only that completed result reaches history, Copy, automatic paste and Forward recovery. Prose insertion/Copy gets one trailing ASCII space; history stays trimmed. Recognizable literal code, calls, flag-bearing commands, JSON, identifiers, paths and bare URIs remain as recognized. Prose containing protected spans is processed around them; a final bare URI may be quoted so its sentence mark is outside the address. Empty speech stays empty. Failed punctuation retains the original in a pending memory slot; tray Retry processes into history without pasting into setup, Back retries into an explicitly focused field, and Forward retains its selected-completed-history meaning. Discard/Quit clear pending memory. No surrounding editor content is read.

CPU punctuation uses the pinned Horizon-Labs small ONNX model (268,414,381 bytes) and tokenizer (34,363,286 bytes), revision `b76fda22746a0f7778594493f0ad50f82dc4ae8a`. Setup/install explicitly downloads and SHA-256 checks all three files; runtime uses only verified local files and generates no word replacements. No cloud assistant, GPU punctuation allocation or additional PyTorch dependency is introduced. The parent UI stays responsive while its serial executor handles processing. Shared idle unload/shutdown releases both speech and punctuation models.

## Tests and review

Final host project suite with real pinned offline model: **83 passed, 11 Windows-only skipped**. The same final suite passed in Mint after installation. Corpus checks include internal sentence boundaries, model-predicted questions even when recognition supplied a period, source statement/header/exclamation preservation, decimals and IDs, contractions, code/calls, protected multiword spans, relative/UNC paths, quoted/final links, multiline prose and long overlapping model windows. Word validation rejects changed words, merged/split tokens, numeric changes and damaged protected content. Download tests cover TLS verification/hostname checks, verified atomic replacement, concurrent lock ownership and actual subprocess exit during a daemon download followed by safe partial cleanup.

Controller regressions cover raw retention, previous history/selection, retry without repeating ASR, preserved stop-time focus, no paste on tray Retry, selected Forward recovery, download completion during active capture/processing, and discard/shutdown. The Windows view regression prevents clipboard-copy failure from unlocking an active processing job. Existing recorder/GPU-admission/fallback/reaping/feedback/history tests remain in the suite. CI Linux and Windows jobs passed. Independent source review found no remaining blockers at the final candidate; source review does not replace native client evidence.

## Native evidence completed

Mint `lab-mint-worker-05`, 4096 MiB, Linux Mint 22.3 Cinnamon X11, guest `sudo -n true` verified. Public generated WAVs used a Pulse null sink plus remapped microphone. The independent source-blind [baseline report](evidence/source-blind/REPORT-PUNCT-MINT-816088c.md) sealed PASS for its declared workflow: missing punctuation model caused no raw paste, explicit real download and saved Retry worked, Retry did not paste into setup, consecutive results had single separators, six completions retained exactly five, older Copy/Forward ignored unrelated clipboard contents, silence preserved selection, and help/unload/Quit/restart behaved correctly. Exact ASR mistakes and invalid unbounded timing attempts are preserved in the report rather than presented as word-preservation proof.

Parent final installation and full reboot produced one listener and no speech worker before first capture. Boot ID changed `42561dcc-c99f-4452-b1f5-4aeb21fdc2be` to `0a6f42ce-2eaa-4334-a8a8-8fcb8fde51fa`. Independent source-aware [final delta](evidence/final-review-mint-report.json) verified exact `Can you open the report? ` (25 characters) through automatic insertion and Forward on source d5. Normal tray Quit stopped all listeners/workers. Uninstall removed both owned aliases/startup while keeping config and all three punctuation file hashes unchanged. Cached reinstall with UV_OFFLINE=1 and HF_HUB_OFFLINE=1 restored ownership in 15 seconds and kept those hashes unchanged. The private GUI stopped and lease `2ac4e50182224a289f9932124d9e4bb6` was released; its disposable overlay was removed.

Windows 10 `lab-windows-10-07`, 6144 MiB, build 19045.2965: administrator capability verified; installer and frozen app both ran as the normal Limited interactive user, without development Python. The independent source-aware [final report](evidence/final-review-win10-report.json) is **PASS**. Two public WAVs through a signed virtual microphone produced real CPU recognition plus punctuation and automatic insertion. Exact output was `I checked the logit finish successfully, can you open the report? ` followed by `Hello, how are you today? I hope everything is fine. `, totaling 119 characters with a single boundary separator. The known tiny-ASR wording error was preserved, not rewritten. Forward and product Copy recovered the identical 53-character latest result even after unrelated clipboard contents. Normal tray Quit, relaunch with empty practice/history, and final Quit left zero listeners/workers and task result 0. Both playback/recording defaults and active green meters were verified before the app test. This is source-aware Windows 10 evidence, not a relabelled Windows 11 or source-blind result.

Windows 11 `lab-windows-11-02`, 8192 MiB: administrator authority verified; app/installer used a Limited interactive token without development Python. Native setup reproduced a clean-store certificate failure; final d5 extends system/enterprise roots with bundled certifi roots while keeping certificate and hostname verification enabled. **Final real-network model download reached Ready.** The sealed source-blind [report](evidence/source-blind/REPORT-PUNCT-W11-d5d31c5.md) remains **FAIL qualification**: an audio attempt ended with empty field/history, and the lease expired before routing diagnosis or a successful inference retest. This is an unresolved coverage gap, not an established application cause. Windows 10 later demonstrated that a Sound control-panel default-device click can be ignored while a row loads; that does not establish the cause on the expired Windows 11 guest. Earlier installer harness timeout classified Scheduler 267009 (still running) incorrectly; actual installation/upgrade logs showed exit 0.

## Cleanup and limits

All three owned test guests are retired: Mint lease `2ac4e50182224a289f9932124d9e4bb6` released; Windows 11 lease `fde80addb4b24e9c8dfc7809321ea4e0` expired and was reaped; Windows 10 private GUI stopped and lease `ccb24677525847df950826835199b159` released after its final normal Quit. Controller inventory confirmed Windows 10-07 absent afterward. Other agents' active workers were untouched. No host installed app/service was restarted, reloaded or reconfigured.

The milestone's Windows/Linux workflow is demonstrated on Windows 10 and Mint. Windows 11 setup is repaired and verified, but full new-version audio coverage remains unproven there; the prior 0.2 Windows 11 evidence below does not qualify new punctuation behavior. Signed virtual-audio drivers and input helpers are disposable fixtures, not distributed dependencies. Physical microphone/mouse, human sound audition, actual Windows NVIDIA hardware and additional display-scale runs are untested for this update. The installer is unsigned. Explicit public model setup needs network access once; transcript processing is offline. Ambiguous punctuation can need manual edits; recognition wording errors remain unchanged by design. No surrounding editor text is inspected, so the separator prevents new dictations joining each other but does not repair arbitrary existing cursor boundaries.

The [0.3.0 release](https://github.com/AndrewCrossley/Sayward/releases/tag/v0.3.0) includes the verified installer, checksums and qualification archive. The archive retains both sealed source-blind reports unchanged, final Mint/Windows 10 source-aware proof, test results and final coverage/cleanup statements. Extract beside the checkout to inspect referenced evidence paths.

---

# Sayward 0.2.0 qualification — 2026-10-24

Final runtime: `4dd87e79d97aa3c6e2bd88e24f79159132ea0e6b`. Installer: `Sayward-Setup-0.2.0-x64.exe`, SHA-256 `1671fdc5e80cb6a3717b4b163e0d5557234defe289f54427c0585f8bfe14c20f`. Built by [Windows/Linux CI run 40157831570](https://github.com/AndrewCrossley/Sayward/actions/runs/40157831570). **Combined verdict: PASS WITH ISSUES** — required native workflows pass; actual Windows NVIDIA hardware and physical-device/sound audition remain explicit coverage limits. No known user-facing defect remains in the qualified workflows.

The Windows port retains one shared Session/Engine/Recorder/history controller. Linux keeps its GTK/X11 presentation and existing config/cache/lock locations. Windows adds Win32 mouse/focus/Unicode-clipboard handling, Tk/pystray presentation, a per-user Inno Setup installer and a bundled hidden console worker. No cloud assistant or punctuation/spacing rewrite is included. The original standalone history is an ancestor; Tessera backup and Andrew's installed app are untouched.

## Checks and independent review

- Host project environment: **34 passed, 10 Windows-only skipped**. The latest pre-Windows-only fixes also passed in the Mint guest (34 passed, 8 skipped); the two added cache tests are Windows-only.
- CI clean Linux: **31 passed, 12 skipped** (no GTK/native Windows desktop). CI Windows: **38 passed, 5 skipped** (interactive input tests opt in).
- Final interactive Windows 11 source suite: **41 passed, 2 skipped**, including real clipboard Unicode/Japanese/emoji, XBUTTON consumption, focus/modifier guards and singleton behavior. The source-only test interpreter uses explicit DLL directories from the installed app's bundled MSVC runtime; an initial source test failed without those directories. This fixture correction changes no installer prerequisites.
- Independent source review of `4dd87e7` found no blockers. Untruncated graph inventories and the vestige review found a sole Session authority, classified Linux compatibility, coherent worker ownership and no lost helper callers. No unrelated branch work is omitted. See MIGRATION.md.
- Regressions cover GPU admission/retry/reaping, queue-backed worker transport/timeouts, immediate/private bounded capture, unplug cleanup, shutdown during worker creation, broken pipes, interrupted capture idle-unload, callback error recovery, atomic config writes, five-result selection/retention and model-cache validation.

## Native workflow evidence

Three disposable, administrator-verified guests were used: Windows 11 `lab-windows-11-02` (8192 MiB), Windows 10 `lab-windows-10-06` (6144 MiB), and Mint Cinnamon X11 `lab-mint-worker-05` (4096 MiB). Applications ran with ordinary interactive user authority; installer/fixture administration used the guest admin account. All windows and input stayed on private lab displays. Only public JFK audio and synthetic six-phrase clips were used. A signed virtual audio cable in disposable Windows guests and a remapped Pulse source in Mint supplied controlled microphone input; no such driver is shipped or needed for a real microphone.

The independent Windows 11 source-blind report at `ad1872f` passed Back/Stop transcription, silence/live status, six recordings with newest-five eviction, changed-focus retention, selected older Forward recovery into Terminal without Enter, and cancellation. Its PASS WITH ISSUES verdict recorded coverage gaps, not a confirmed product defect. Parent checks extend that evidence with Edge insertion/recovery, model setup, installer lifecycle and focused final repair checks; the independent report is not relabeled as a broader PASS.

The independent Windows 10 report at `4f78d0a` passed exact JFK practice insertion, Forward into Notepad without Enter, silence/live status, Cancel, silent-result history retention, Quit process absence and restart with empty history. It reproduced only the Low 150% guide/history Close-control clipping issue, which is the subject of the final focused parent retest.

Mint actual workflows passed practice transcription, live input feedback, browser dictation, six distinct recordings, five-row eviction, older selection and Forward recovery. Installer/uninstaller preserved config/model hashes, removed both owned aliases, reinstalled, and a full reboot started exactly one listener with no model worker before first capture. Latest shared source tests passed in the guest. Mint cleanup confirmed no listener/worker before releasing its lease and removing the disposable overlay.

Windows checks reproduced and repaired these defects: a failed callback could stop input dispatch; frozen GUI standard streams could be None during download; strict Hub cache validation incorrectly required repository README/.gitattributes; and scaled windows needed to reserve native decorations and taskbar space. Final cache validation/download uses faster-whisper's own file selection. Actual final frozen CPU transcription with the downloaded tiny weights inserted the JFK phrase into Edge through Back/Stop. Existing medium-folder capture also works. Windows tray recovery uses Forward after focusing the editor; the unreliable tray Paste action was removed after it kept focus on the tray owner. Linux's existing delayed tray action is intentional compatibility.

Windows 11 final Quit reaped both app and worker and restored browser Back/Forward navigation. After reinstall and full reboot, login startup produced exactly one listener and zero model workers before first capture (boot changed from 20:41:20 to 22:28:43 local). Uninstall removed program files, Start-menu entry and login startup while retaining model/config SHA-256 hashes. Reinstall restored startup and the shortcut without changing config.

## GPU and privacy scope

A headless public-fixture check on Andrew's RTX 3080 selected CUDA with the normal 3072 MiB admission threshold and transcribed in 2.52 seconds; forcing admission above available VRAM selected CPU and transcribed in 5.34 seconds. Each child was closed. No host microphone, window, installed app or host service was started/reloaded. These are single-fixture observations, not speed guarantees. Windows guests have no NVIDIA passthrough: actual Windows CUDA hardware remains untested; Windows CPU operation and automatic fallback are verified. Compatible Windows CUDA 12/cuDNN 9 libraries must already be available; they and a GPU driver are not installed by Sayward.

History is memory-only and clears on Quit; audio files are removed after processing. Ordinary transcription is offline; explicit model setup downloads public weights with no auth token. Tests never use Andrew's speech. Clipboard replacement and inability to distinguish every field in one browser window are documented. Secure/elevated targets, Wayland, ARM Windows, macOS, remote desktops and paste-blocking apps are excluded. Fine amplitude steps at tray-icon size and audible sound quality are not separately certified; live-versus-silent input is the tested cue. Installer signing is deferred; the installer is unsigned and may trigger SmartScreen.

Final Windows 11 setup, guide and empty history fit at 125%, with all Close controls accessible above the taskbar. A normal download retry reports Model ready; the corresponding cached-model recording inserted text into Edge. A forced exit with one live worker left zero workers, confirming native Job Object cleanup. On final Windows 10, repaired setup, guide and history now fit at 150% with the full Close controls above the taskbar; each closed through its visible button. Windows 10 final Quit, uninstall and reinstall passed the same executable/Start-menu/startup removal and config/model hash-retention checks as Windows 11. Windows 10 also passed fresh-login startup after a full reboot: one listener and zero workers before capture (boot changed from 21:54:09 to 22:40:54 local). All three leases were released after evidence export and process/fixture cleanup; their private displays stopped and disposable overlays were removed. The Windows 10 cleanup initially hit a PowerShell-over-SSH progress-console error; suppressing that fixture progress output allowed the idempotent cleanup to finish. Andrew’s installed app and host services were never restarted, reloaded or reconfigured. The [qualification archive](https://github.com/AndrewCrossley/Sayward/releases/download/v0.2.0/Sayward-0.2.0-qualification.tar.gz) contains the source-blind reports, final screenshots, native test logs, installer/startup/cleanup logs and hardware fixture result. Extract it beside the checkout to inspect the referenced evidence paths. The earlier Linux reports below are historical and their old platform exclusions do not describe Sayward 0.2.0.

---

# Historical standalone Linux verification — 2026-10-12

## Voice feedback and recovery update — 2026-10-13

Runtime candidate `e9f36b4` is developed in the isolated `feature/live-level-and-history` checkout `/home/andrew/projects/system-dictation-feedback`. Andrew confirmed the original app works on his real desktop; its running PID 6932 and original checkout were left unchanged. This candidate has its own Python environment and has not been activated on the host.

Twenty-four targeted tests passed both in the candidate project environment and in fresh, admin-verified Mint worker `lab-mint-worker-04` (4096 MiB, lease `c6ac71d6592c47fbaad8dc53adab577e`). New coverage checks signed PCM RMS/silence/overflow behavior, silence-to-live status and icon transitions, meter shutdown on stop, five-item eviction and duplicates, selected older-text recovery after failed automatic paste, clipboard-independent selection, empty/error retention, independent mouse dispatch, releasing both button grabs and old configuration migration. The unchanged STT engine retains the original GPU/CPU and lifecycle coverage below.

Public synthetic PCM voice fixtures (six distinguishable phrases, plus a softer version) were played through a proper PipeWire remapped virtual microphone. The independent [full source-blind report](evidence/source-blind/REPORT-5588295.md) passed live/silent input feedback, cancel/reuse, native/browser transcription, Forward without navigation, selection independent of external clipboard contents, changed-focus prevention and Forward terminal recovery without Enter. Six actual recordings verified newest-first eviction to five rows, including the result blocked from automatic paste; a silent recording preserved the selected history. Fine soft/normal differences are subtle at the small tray size; the silence/live distinction was visibly clear.

That run found one Low layout issue: the five-row chooser's Close control was below the desktop panel. A preview-height limit alone did not fix GTK's initial wrapped-label measurement. The final fix provides a usable minimum width before choosing the initial height. An actual guest GTK sizing probe reproduced 640×810 before and 640×480 after with five rows; all 24 tests passed again on host and guest. The failed intermediate report is preserved as `REPORT-589ab23.md`. The independent [final chooser report](evidence/source-blind/REPORT-e9f36b4.md) is PASS for its repaired scope: all five rows and Close fit, long preview scrolls to paragraphs 20–29 without resizing beyond the panel, and Close/reopen preserves selection.

After the tester sealed findings and returned GUI ownership, coordinator checks used normal UI and the regular `bin/dictation` launcher. Tray Quit ended fixture PID 265855. Mouse button 8 navigated Firefox from field-two.html back to field.html; button 9 navigated forward again, proving both grabs released. Normal relaunch PID 266081 showed an empty chooser, disabled selected-paste action and no stale text insertion on Forward. The practice guide opened above the maximized browser, displayed all new gestures, closed through its visible button and reopened successfully. Evidence: `restart-01` through `restart-12` screenshots in `evidence/` (the early `restart-08` is a missed menu click, not a successful guide-opening claim; successful openings are `restart-10` and `restart-12`). Normal tray Quit then ended the relaunched process; its runtime log was empty.

Combined verdict: PASS for the supported Mint Cinnamon X11 workflow scope, with no reproducible defect remaining. This combines the full preceding independent workflows, final independent layout retest, targeted tests and coordinator lifecycle checks; it does not imply new physical-device, GPU-GUI or sound-audition coverage. The original unchanged engine's real GPU/CPU evidence remains below. Update milestone is complete/frozen; host activation remains a user-controlled action in README.md.

Cleanup completed after inspection: [proof](evidence/feedback-cleanup-proof.log) verifies guest administrator authority and no app, fixture or model worker remaining. Reports, screenshots and empty runtime logs were exported before release. Private GUI harness stopped; lease `c6ac71d6592c47fbaad8dc53adab577e` was released and `lab-mint-worker-04` stopped with its disposable overlay removed. Duplicate public model/dependency transfer archives were removed; the candidate checkout and its own ready environment remain for Andrew's activation. Original live PID 6932 and checkout remained unchanged throughout.

History is session-only memory and is not serialized into model-worker configuration, written to disk or logged. Level feedback measures audio amplitude; it does not assert hardware mute state or recognized speech. Existing automatic paste remains; Forward pastes the selected completed transcript while idle/error. Full-transcript preview and revisitable practice instructions explain the new controls.

Implementation is local to this project. Old Tessera remains unchanged. Its donor path is `scripts/local-whisper-stt.py` and the `/api/stt` local-Whisper branch: faster-whisper, cached medium model, beam size 5, VAD, CPU int8 and CUDA error fallback.

Fresh read-only hardware inspection confirmed Intel i7-13700K / 24 threads, 62 GiB RAM, RTX 3080 / 10240 MiB VRAM / compute capability 8.6, NVIDIA driver 595.99.02 and Linux kernel 7.0.0-38-generic. Transient utilization was not promoted to a durable hardware specification.

## Model and lifecycle evidence

The public OpenAI Whisper `tests/jfk.flac` fixture is 11.0 seconds. With this project's locked environment and existing Tessera model cache, the actual RTX 3080 CUDA worker correctly transcribed the expected phrase in 2.75 seconds including worker startup. Free VRAM was 8993 MiB before, 7759 MiB with the model loaded, and 8993 MiB after worker exit. A configured admission threshold above available VRAM selected CPU and correctly transcribed the same file in 4.07 seconds. These are single-fixture observations, not general speed guarantees. Both were headless project-native checks; no host window/app/listener was started.

Fifteen targeted tests pass. They exercise GPU admission, initialization/inference failure, GPU process crash, retry/reuse/reaping, shutdown refusal, private WAV permissions, immediate capture, cancellation, overflow rejection, bounded recording memory, idle-unload callbacks during active work, and changed focus during clipboard preparation. Reproduce with `uv run --no-sync python -m pytest tests -q`.

The locked PyAV version is 16.0.1 because faster-whisper 1.2.1 still passes an argument removed in PyAV 19. The failure was reproduced during real transcription and then repaired. Upstream evidence: [faster-whisper issue 1589](https://github.com/SYSTRAN/faster-whisper/issues/1589).

## OS evidence

Disposable `mint-worker`, instance `lab-mint-worker-04`, 4096 MiB, Linux Mint 22.3 Cinnamon X11. `sudo -n true` verified guest administrator authority. All visuals stayed in the private VM GUI harness. Public fixture audio only; no user credentials or private recordings copied.

Actual installer passed with locked dependencies and a local model directory. Generated desktop-login autostart entry was exercised by a full VM reboot: boot ID changed from `64379c5a-6e29-447f-8bc6-609d73e1f62f` to `88a5c7d1-c888-4694-a262-f4c6f2830679`; the listener started automatically, used 49220 KiB RSS and had no Whisper worker before the first recording. The installed launcher symlink resolved correctly; a second launch was rejected without disturbing the first listener.

The VM fixture uses a Pulse/PipeWire null sink plus a proper remapped virtual microphone, selected as the OS default. Direct FLAC playback through this VM's paplay produced incorrectly timed audio (1.878 seconds for an 11-second file), so initial source-blind no-speech failures were invalid harness evidence. Decoding it to mono 16 kHz PCM WAV repaired the fixture: playback 11.058 seconds, captured 209208 frames, actual Recorder+Whisper output matched the expected speech. The app's recording format was already PCM WAV.

Independent source-blind reports and screenshots are retained under `evidence/source-blind/`. The original failed run remains for audit. Final runtime candidate is `b019593d05dfbabbfb6a02884a980c004a46b1d8`; [final source-blind report](/home/andrew/projects/system-dictation/evidence/source-blind/REPORT-b019593.md) is PASS for the tested Mint Cinnamon X11 workflow scope, with no reproducible defect remaining. Coverage combines the full preceding run and final focused checks: native practice and Firefox dictation, consuming Back instead of navigating, ignoring extra presses during processing, cancellation and reuse, changed-focus prevention, last-result recovery into xed and terminal, Copy recovery, and terminal insertion without Enter/submission. Fresh/existing/hidden/minimized practice-guide foreground behavior was repeated successfully. Fifteen tests passed in the actual final VM environment too.

## Removal and cleanup

The original combined cleanup command returned a failure without its full output, and the first disposable overlay was released before that result was inspected. Removal was therefore verified again in a fresh admin-verified 4096 MiB Mint worker (reused instance name `lab-mint-worker-04`, new lease `140f311df44644198ecddb80498de1b2`), using only copied public dependencies/model files. Actual install created the launcher and startup entry; actual uninstall removed both. Full SHA-256 comparisons confirmed configuration and model contents were preserved, source remained and no dictation process was running. [Removal proof](/home/andrew/projects/system-dictation/evidence/qualification/uninstall-proof.log). The retained `qa/verify-uninstall.sh` refuses physical-host execution.

First lease `f649235a8a56406da7d9663df8a06a90` was released, its private GUI harness stopped and disposable overlay removed. Second lease `140f311df44644198ecddb80498de1b2` was also released and its disposable overlay removed after the successful removal proof was exported. Screenshots, source-blind reports, runtime log and removal proof are exported to this project's `evidence/`; original model files and live desktop settings remain untouched. Duplicate public dependency/model transfer archives were cleaned up; the ready project environment and small public audio fixture remain.

## Supported scope and limits

Mint Cinnamon X11 ordinary editable fields are the supported surface. GPU computation was checked on the real RTX 3080; OS input/tray/audio/paste were checked in the VM. Physical mouse mapping, Andrew's microphone/acoustics, speaker sound cues and applications outside the tested fields still require first use on his desktop. Wayland, Windows/macOS, applications that block paste, secure/password fields and remote desktop/game input are excluded.

Insertion replaces the clipboard and primary selection. Changed X11 focus protects against pasting into a different window; a different field in the same browser window may share the same X11 focus identity, so keep the desired field focused while processing. Audio is removed after processing; the result stays in memory and clipboard for recovery. The host listener/autostart entry is not activated by the agent under Andrew's host-protection instructions. Activation instructions are in README.md.
