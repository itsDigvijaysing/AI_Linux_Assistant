# ai_linux (v3 desktop app): contracts

One GTK4/libadwaita process on system Python 3.14 + python3-gi. No webview, no Shell extension.
The speech loop runs in `engine/` as a child process (`python -m ai_linux.engine`, venv `~/.local/share/ai-linux/venv`).
v2 (`src/glados`, the GNOME Shell extension, `configs/` and the `./ai-linux` launcher) is removed; the safety code
was ported from it and it stays in git history. `pyproject.toml` describes v3 (`ai-linux`, Python 3.14) with `app`
and `engine` groups; `requirements-engine.txt` stays the engine's source of truth (`tests/test_pyproject.py`).

## Run
- `bin/ai-linux-app` (window) · `--background` (tray only) · `--demo` (simulated turns) · `--toggle` / `--mute` / `--unmute` / `--quit` (forwarded to the running instance).
- Headless check, nothing on the real screen:
  `scripts/headless-run.sh bin/ai-linux-app --screenshot /path/out.png --page home --state listening`
  (throwaway XDG dirs and app id; tray, pill and hotkey are skipped in screenshot mode).

## Install (`scripts/install.sh`, `scripts/uninstall.sh`)
- One sudo step for the missing apt packages, listed first. Then, as the user: the app copied to
  `~/.local/share/ai-linux/app` (`--link`: the checkout), the engine venv from `requirements-engine.txt` (system
  Python 3.14, else uv), `~/.local/bin/ai-linux-app` plus `desktop_entry.install()`, Ollama through
  `ollama.install_release` and started by `OllamaManager._start_sync` (the transient user unit, no unit file), and
  the speech and small models through `downloads` (the ones the user's settings pick; voices by loading
  `engine/tts.py` once). An embedded Python helper calls these modules, so there is no second copy of them.
- Re-runs skip done steps (venv stamped with the requirements' hash); `--dry-run` writes nothing; settings are read
  from a copy, never migrated. `uninstall.sh` keeps settings, history, knowledge, logs, models, the voices
  (`~/.cache/supertonic3`) and the cache (compiled OpenVINO models, slow to make again) unless `--purge`, and never
  touches `~/.ollama`, a system `ollama.service` or apt packages.
- Health finds a stopped managed Ollama in `ollama/<version>/bin` (it used to say "Not installed" until it started).

## Foundation (shared, owned by the lead; builders read, do not edit)
| Module | What |
|---|---|
| `config.py` | `APP_ID`, `ICON_NAME`, XDG paths, `Settings` (GObject; `get/set/is_set/reset`, signal `changed::<key>`), `DEFAULTS`, `CHOICES`, `get_settings()` |
| `state.py` | `AssistantState` enum, `ACTIVE_STATES`, `STATE_LABELS`, `Turn`, `ToolCall`, `Bus` (signals `state-changed(state, detail)`, `turn-added(turn)`, `turn-updated(turn)`, `notice(level, text)`, `live-text(text, stable, final)`, `saying(text)`, `session-cleared()`, `wake-missed()`; attributes `state`, `level` 0..1, `level_source` mic/tts, `followup_until`, `live` (last live-text until the turn arrives), `session_start`) |
| `context.py` | `AppContext(app, settings, bus, controller, history, ollama, tray, pill, hotkey, screenshot_mode)` |
| `controller.py` | `Controller`: `start/stop/enable_demo/set_listen_mode/mute/toggle_listening/push_to_talk/cancel/submit_text`, `new_session/delete_session/restore_session`, `engine_available`; `DemoDriver` |
| `wake.py` | `strip_wake`, `heard`, `phrases`, `NameTest`, `rate`, `warnings` (gi- and numpy-free) |
| `models_catalog.py` | `ModelSpec`, `CATALOG` (small: jiwo-0.8b, laya (optional) · big: qwen3.5:4b, gemma4:e4b), `get`, `for_slot` |
| `ui/bar_model.py` | Pure bar animation: `BarAnimator.set_state/step/fps/is_settled`, `Frame`, `GEOMETRY`, `COLORS`, `fire_colors(dark)` (thinking and speaking, one colour per bar, sampled from the app icon; the rest stays blue), `level_from_rms`, `hex_to_rgb` |
| `ui/theme.py` | `install(display)` loads every `ui/css/*.css` + icon path; `apply_color_scheme(settings, display)`; `color_scheme(theme)`: light / dark force, system follows the desktop |
| `ui/caption_model.py` | The pill caption without GTK: `CaptionModel` (hidden / live / reply), `live_markup`, `scroll_target`, `edge_fades`, `reply_width`, `balanced_width`, `approach`, sizes and the `GLASS` colours |
| `app.py` | `App(Adw.Application)`; builds optional parts by exact name (below); a missing part is logged, never fatal |
| `devtools.py` | `render_to_png(widget, path)`, `screenshot(...)` |

## Component contracts (exact names `app.py` imports)
| Module | Class / function | Notes |
|---|---|---|
| `history_store.py` | `HistoryStore(path)` | sqlite3: `add(turn)`, `update(turn)`, `recent(limit)`, `search(text, limit)`, `days()`, `delete(id)`, `clear()`, `prune(days)` |
| `ollama.py` | `OllamaManager(ctx)` | GObject, signal `status-changed`; never blocks the main thread |
| `tray.py` | `Tray(ctx)` | `.available`, `.close()` |
| `ui/pill.py` | `Pill(ctx)` | `.available`, `.backend` (`x11` / `layer-shell` / None), `.close()`; follows bus + settings itself; frosted capsule plus a caption (`_Caption`) on the side away from the screen edge; light/dark from its display's `Adw.StyleManager` (class `ail-dark`, never a media query) |
| `hotkey.py` | `Hotkey(ctx)` | `.available`, `.close()` |
| `ui/window.py` | `MainWindow(ctx)` | `show_page(name)`, `current_page`, `add_toast(toast)`; pages `home history models voice tools safety health`; each page gets a banner, so keep its child an `Adw.ToolbarView` |
| `ui/pages/<name>.py` | `Page(ctx)` | an `Adw.NavigationPage`; loaded lazily, failure shows an error page |
| `ui/preferences.py` | `show_preferences(parent, ctx)` | General, Appearance, Privacy; no About tab (About is the sidebar's `Adw.AboutDialog`, `app._about`, with every credit) |
| `ui/onboarding.py` | `maybe_show(parent, ctx)`, `show(parent, ctx)` | shown once (`onboarding_done`); the dialog has `go_to(index, animate=True)` and `.closed` |
| `autostart.py` | `is_enabled()`, `set_enabled(bool)` | XDG autostart entry with `--background` |
| `desktop_entry.py` | `install()`, `uninstall()`; `python3 -m ai_linux.desktop_entry install` | app-grid launcher and icons under `~/.local/share`, no sudo |
| `credits.py` | `CREDITS`, `KINDS`, `by_kind()`, `ref_dir()`, `gtk_licence()` | every open-source credit (code, models, libraries, references); read by the About window (one section per kind, featured first) and `scripts/sync_refs.py` |
| `secret_store.py` | `lookup(name)`, `store(name, value, label)`, `clear(name)` | the login keyring over the freedesktop Secret Service (Gio only; libsecret's typelib isn't on a default Ubuntu); blocking, so worker threads only |
| `todoist_link.py` | `TodoistLink(settings, send_secret)`: `load`, `save(token, done)`, `disconnect(done)`, `.busy` | the Todoist token: checked with Todoist, kept in the keyring, handed to the engine; `ctx.todoist` |
| `mcp_presets.py` | `PRESETS`, `Preset.server()`, `get(key)` | Files, Git: fill the Add Server form; only read-only tools start on |
| `paste_portal.py` | `paste`, `authorize`, `detect`, `probe` (CLI); `PortalPaste`, `is_terminal()` | paste keys through the RemoteDesktop portal; system Python only |

## Rules
- Each builder owns its files and its own `ui/css/<area>.css`; shared files change only via the lead.
- Engine and network work off the main thread; results back via `GLib.idle_add` or `Bus`.
- Store only user-changed settings. No sudo at runtime. Licence: MIT; never copy GPL code (Alpaca, Newelle).
- Comments: one short line, the why. No em dash characters anywhere.

## Engine behaviour (2026-10-29)
- **Profiles:** `schema.py` PROFILE_KEYS have a battery and a charger value; `profile` = auto (follows `on_ac_power()`,
  polled every 5 s) | battery | charger. Since 2026-10-29 the models are one choice for both (`SHARED_NOW`: speech,
  small and big model and their devices, reasoning, escalation); a profile keeps only `speed`, `small_on` and the voice
  and pill keys. Charger default: Automatic, small model off (the big model routes). `Settings._migrate` moves old
  per-profile model values to one (battery's wins; "none" becomes `small_on` off; `big_model_policy` instant becomes
  speed full). The Voice page edits one profile through `ProfileView`; `ui/profile_group.py` switches it.
- **Mute** is the global `muted` setting, not a profile value, so a charger switch never unmutes. The client sends the
  effective `listen_mode` ("off" when muted).
- **Ollama:** Phoenix runs its own server on 127.0.0.1:11435 (`ollama_url` default) with the user's `~/.ollama`
  models, and `OllamaManager` starts it whenever it is down (at most once a minute; never after a manual Stop, in
  tests or screenshots). 11434 is often the official installer's system service (user `ollama`, empty store), which
  won the port after a reboot on 2026-10-30. A missing model is spoken as "isn't downloaded yet".
- **Models:** jiwo (OpenVINO int8, Intel iGPU) picks the tool; arguments come from the tool's code parser, then jiwo for
  a fixed choice, then the big model (qwen3.5:4b on NVIDIA). A device, model or context change unloads the old model;
  so does quitting (`Engine.stop()`, first, before MCP servers close), else Ollama keeps it for `keep_alive`.
  Small models load through `engine/small_models.py` (`jiwo.py`, `laya.py`: both torch-free, `ask(state, question,
  options)`); downloadable OpenVINO models are listed in `downloads.OPENVINO_MODELS`.
- **Cues** (`engine/sounds.py`, pure Python, pw-play; each is also given to the echo canceller): listen, ok, fail, unclear, big
  (a swell and a soft flame), sleep, timer. A finished action chimes instead of speaking (`action_feedback`; a tool's
  `Result.cue` can pick another sound); failures and answers are spoken. Called and then nothing said: the sleep
  sound when the follow-up window closes (`Engine.called`, `_check_followup`); spoken but no words heard: unclear.
  The Voice page's Sounds group previews each one (rendered to the runtime dir).
- **Quick rules** (`engine/quick.py`, at most 9 words, before routing; `route` = "rule", chip "Quick reply", no model):
  sleep words (stop, that's all, go to sleep, never mind, bye, good night), greetings, thanks, "what can you do",
  "play X on YouTube" (also after "can you" or "could you"; play and put on set `play`, search and find don't),
  small talk ("what are you doing", "how are you feeling", "are you there", "who are you": varied
  replies, `_CHAT`), "don't sleep", "that's wrong". Anything with content ("thoughts on electric cars") still routes.
  Kept facts' rules run there too.
- **Sleep:** `go_to_sleep` sets `Engine.sleep_after`, so the end of the turn goes idle instead of reopening the
  follow-up window. `wake.strip_wake`: words before the name are the request ("Stop Phoenix" = "Stop") unless they
  are call words (`CALL_WORDS`: hey, hello, wake up, ...).
- **Cold big model:** when it isn't in memory, it says "Waking up the big model." before loading (~8 s) and plays the big sound
  (`Brain._cue_big`). The line goes out as a "wait" item, so the state returns to thinking (ember glow) after it.
- **Chat or command** (`Brain.route`, 2026-10-29): offering the action tools to the big model on plain chat made it
  call them ("hi" ran `get_time`). Now the router's letters decide first: "none" at least `CHAT_SURE` (0.5, big model
  routing) or the escalation threshold (small model routing) answers with no action tools; memory tools only when
  `about_self(text)` ("My sister lives in Pune"). Unsure about an action (`ASK_P` 0.5 up to the
  threshold): "Did you mean volume, 30?" through the confirm dialog or by voice, acting only on a yes (`_ask_first`;
  shell and MCP tools confirm their command anyway). Handing the model the likely tools made it guess ("don't sleep"
  slept, "play any sound" set the volume; 2026-10-30 log: wrong tools sat at 0.4-0.65). Below that: an answer with no
  action tools. Each turn keeps the router's top 3 guesses (`alts`); "that's wrong" marks the previous request
  (`status` wrong, `turn_update` event); `bench/router/export_history.py` writes marked and unsure requests to
  `bench/data/review.jsonl` (git-ignored) for relabelling into `eval.jsonl`. A memory call is saved quietly (`_note`) and a second stream without tools answers; with "I'll remember
  that" in its history the model kept saving instead of answering. Measured with fake actions: 17 of 18 multi-turn
  replies good, about 0.7 s; letters 26 of 28 chat and 24 of 24 tasks right, native tool calling 13 of 28 chat.
- **Hearing** (`engine/service.py`): the wake-free window (hotkey, follow-up) is judged at the utterance's start
  (pre-roll adjusted), not its end, so a long sentence begun in the window counts. During a confirmation a reply that
  isn't yes or no and isn't junk becomes a new request (`("heard", text, t)` work item), not lost. The mic opens after
  start-up even if the state changed meanwhile (`_get_ready` always calls `apply_listen_mode`; a failed warm-up is
  logged, not fatal). `_drain` keeps timer rings when a turn is cancelled. A finished recording that decodes to
  nothing is dropped quietly: decoding is deterministic, so the cloud's retry (OpenWhispr's, 2026-11-03) decoded the
  same nothing and was removed (3.1.3).
- **Echo cancel** (`engine/echo.py`, 2026-10-31; numbers in `bench/README.md`): nothing is loaded into PipeWire and no
  quantum is forced. The mic is the plain default source. While we make a sound the reader thread runs each frame
  through WebRTC's AEC3 (pywebrtc-audio) with that exact sound as the reference, in lock-step 10 ms blocks, plus 0.5 s
  after it ends; otherwise the frame passes untouched, so this can't deafen the mic. The reference is fed just before
  `pw-play` starts, so it leads the echo (measured lag 118-180 ms) and AEC3 finds the delay. Cues and the Voice page's
  samples are references too. Each sound is its own reference, mixed with any other playing (a cue over a sentence),
  and ends on its own: `hear_own` returns a key, `stop_own(key)` drops only that sound, `stop_own()` all of them.
  Library missing or broken: `_aec_ok` is False and Phoenix doesn't listen while speaking.
  PipeWire's `module-echo-cancel` was dropped: in power saver it lost most near speech even with nothing playing.
- **Barge-in (pause, then verdict; LiveKit's false-interruption idea):** while speaking, 5 frames of the last 12 at
  VAD 0.3 pause the reply. The reply is held, not dropped: every recording made during a hold is transcribed, however
  long, and stops the reply only if its words aren't our last two sentences (`echo_of`, `_recent_speech`), else the
  sentence is said again. The old "8 voiced frames means the user" shortcut skipped that check, and our own words
  became requests. After 2 echo pauses in one turn barge-in sits out the rest of that reply. A recording that starts
  within `ECHO_TAIL_S` of our last word is dropped if it is our own words (`own_words`). Each reply logs
  `while speaking: voice up to X, N of 12 frames`.
- **Logs** (`~/.local/state/ai-linux/logs`): `app.log` and `engine.log` rotate at 1 MB with 3 backups. The engine
  writes only to stderr, a pipe the app reads; `EngineClient._log` copies each line into `engine.log` through a
  `RotatingFileHandler` (`engine_log()`), so a crash before the engine's logging starts is still kept and only one
  process rotates the file. `log_heard` (Safety page, "Keep what I say in the log", on by default): off, the lines for
  what was heard, barge-ins, dropped speech and spoken confirm replies give the length, not the words
  (`Engine._words_for_log`: "heard 42 characters"); the decision is on that line or the next one.
- **Confirmations** show a dialog and, with audio, can be answered by voice (`spoken_confirm`); `confirm_done` closes it.
  The pill shows the whole command ("Run this? <cmd>") while the voice says "this command"
  (`Engine._say(text, shown)`). The question never says "yes or no" (see Spoken answers, 2026-11-13).
- **Name:** the app is **Phoenix** wherever people see it (`paths.APP_NAME`: window, desktop entry, autostart, About,
  onboarding, tray, shortcut dialog). App id, folders, the `ai_linux` package and `bin/ai-linux-app` keep ai-linux.
- **Knowledge** (`knowledge.py`, gi-free, `~/.local/share/ai-linux/knowledge.json`, 0600, flock + re-read on mtime so
  app and engine share it): up to 20 kept facts (stay until deleted) and 30 learned ones (fade 14 days after their last
  update unless kept; the oldest goes when a 31st comes). The big model alone gets `remember` / `forget`
  (`tools.MEMORY_TOOLS`, family "assistant", not gated, never on the small model's routing menu) and the facts in its
  instructions, capped at 2400 characters, kept first. A fact the model saves while chatting must be grounded in what
  was said (`knowledge.grounded`: all the words of a one- or two-word fact, two thirds of a longer one; a shared
  4-letter start counts; "user", the user's name and name/named/called don't count; and the part of the sentence
  that says them must agree on "not", so "I don't have a cat" never saves "They have a cat"). A misheard fragment
  can't become a fact ("I can breath" became "trouble breathing", 2026-10-31); a paraphrase ("kids" for "children")
  isn't saved quietly either. One fact said two ways is kept once (`_same`: 80 % of the content words of the longer
  one shared, not counting "user", the name or "not"), so "My sister is vegan" stays apart from "I am vegan"; a
  newer fact that turns an old one round ("They eat meat" after "They don't eat meat") replaces it. `forget`
  deletes the best match (`_fit`: the most of the request's words, then the fact the request names whole);
  equally good matches go only when they are one fact stored twice, otherwise nothing goes. `user_name` stays a
  setting. The old `about_me` text is split
  into kept facts once at start (`migrate_about_me`). UI: `ui/knowledge.py`, a sidebar entry under Preferences; the
  engine's `{"ev": "knowledge"}` refreshes it.
- **Home** (`ui/pages/home.py`): one status row (bars in the `row` geometry, state, hint) with the controls on the
  right: a listen-mode dropdown (Wake word / Hotkey / Always on) and one Start/Stop button (Stop = the `muted`
  setting via `controller.mute`; also stopped when a profile's `listen_mode` is off). The header holds one row of
  three toggles (Save Battery, Automatic, Max Performance) that sets the speed of the profile in use; a progress bar shows while starting or waking the big model. It wraps on a narrow window. The empty state
  offers three example requests (sent as text); the stats line hides until there is a request. User-facing text says
  "request", not "turn". With no engine, a notice says it isn't installed and opens Health.
- **Speed** (`speed`, per profile, `schema.SPEEDS`): Save Battery = efficient (big model on demand, freed 2 min after),
  Automatic = auto (on demand, kept 30 min), Max Performance = full (kept loaded). Battery default efficient, charger
  auto. The engine never sees `speed`: `EngineClient.model_values()` sends `schema.loading(speed)`
  (`big_model_policy`, `ollama_keep_alive`) and `small_model` = "none" when the profile's `small_on` is off. Leaving
  instant unloads the big model.
- **Models page** (`ui/pages/models.py`, `models_overview.py`), top to bottom: Running Now (settings in use, speech,
  small and big model state from Ollama); Battery and Charger (a two-column table with only Speed and "Small model
  picks commands", each column edits its profile through `settings.set_for`, the one in use is marked, a line explains
  the speed in use); Ollama; Speech Recognition, Small Model, Big Model (pick, download, Runs On; one choice for both
  profiles); Advanced (Reasoning, Escalation Threshold, Context Length); Storage (Ollama models on disk, delete).
- **Starting:** the engine stays `loading` until speech recognition is warm and `Brain.warm()` (small model, plus the
  big one when kept loaded) is done; the detail names the step ("Starting speech recognition", "Loading the small
  model", "Loading the big model"). The mic opens only then; the hotkey and push-to-talk send a "still starting"
  notice. The pill shows while starting.
- **Big model at work:** once per turn, when the big model routes, fills arguments or answers, the state becomes
  `thinking` with detail `schema.BIG_WAKING` (not in memory yet) and then `BIG_WORKING` at its first output; only while
  still thinking. The bars play their "big" animation (all bars breathe together, ember colours); the pill capsule gets
  the `ail-big` class (an ember glow) until the turn's speaking ends; the "big" chime plays if it was asleep or the
  small model routed (`big_cue`).
- **Colours** (`ui/bar_model.palette`): you talking and the assistant listening in GNOME blues (idle, follow-up,
  listening), its reply in the phoenix fire, thinking a fire sweep over the blue, starting steel to blue; every state
  change blends the colours over 0.45 s (`COLOR_BLEND_S`).
- **New Session** (Home's header): the engine's `new_session` command clears the model's conversation; Home shows only
  turns after `bus.session_start`; History keeps everything. Its menu has **Delete This Session**
  (`controller.delete_session`): the turns on Home leave History too, then New Session; the toast's Undo
  (`restore_session`) puts them back and resets `session_start`, but the model stays fresh. Learned facts stay.
- A bare wake word in a wake-free window (after the hotkey, or in follow-up) opens follow-up instead of reaching the
  model (it once changed the voice). Speech without the wake word outside such a window is dropped by design; unless it's junk
  ("um", "okay"), the engine sends `{"ev": "no_wake"}` and Home's hint says "Heard you. Say “phoenix” first" for 4 s.
  Default name/wake word: Phoenix.
- **Wake word** (`wake.py`, shared by app and engine): the name must start within the first 4 words; similarity
  0.75; a name split in two by speech recognition ("Dora Emon") also matches. **Name test** (Voice page, Test beside
  the wake word; `ui/name_test.py`): the user reads 5 sentences with the name and 1 without; the engine's `name_test`
  command transcribes one utterance and sends `{"ev": "heard"}` back without acting on it (expires after 20 s).
- **Dead mic** (`engine/mic_watch.py`): 5 s of digital silence (peak at most 4 of 32768) or no frames while capturing
  first reopens the capture once, quietly (OpenWhispr's re-acquire), then sends an error notice naming the desktop's
  input (`wpctl inspect @DEFAULT_AUDIO_SOURCE@`); a working mic after echo cancelling never measured below 51. Seen
  2026-10-28: the USB card's profile flipped to its S/PDIF input.
- **Changed default mic**: nothing to do in the engine. `pw-record` without `--target` sets no `target.object`
  (pw-cat.c, PipeWire 1.x), so WirePlumber links it to the default source, and WirePlumber 0.5 rescans on any change
  of `default.audio.source` in the "default" metadata (`linking/rescan-trigger` in `scripts/linking/rescan.lua`) and
  moves a stream that isn't linked to the target it now finds, unless the stream sets `node.dont-reconnect`
  (`linking/prepare-link.lua`). So choosing another input in Settings moves the running capture, unlike OpenWhispr's
  browser capture, which needs `activeMicRecovery.js`. Checked against WirePlumber 0.5.19's scripts, 2026-11-03.
- **Paste** (`engine/tools.py` `paste_text`, OpenWhispr's GNOME order): clipboard, then the RemoteDesktop portal if a
  restore token is saved (`~/.local/state/ai-linux/portal-paste-token`), else ydotool when its daemon runs, else the
  portal with its one-time permission dialog, else "press Control V". Terminals (found through AT-SPI) get
  Ctrl+Shift+V. The portal part is `paste_portal.py`, ported from OpenWhispr's `linux-fast-paste.c`; it runs on the
  system Python because the engine venv has no gi.
- **MCP** (`engine/mcp_client.py`, stdlib stdio JSON-RPC): each server's tools join as `<server>_<tool>`, gated as
  `mcp.<server>.<tool>` and confirmed unless the server sets `confirm: false`; reloaded live on a settings change.
  After starting them the engine sends `{"ev": "mcp_tools", "servers": {name: [{name, description}]}}` (`bus.mcp_tools`,
  signal `mcp-tools-changed`); the Tools page lists each server's tools with a switch (`disabled_tools` in the server
  entry). Only switched-on tools reach the menus, and a change to only `disabled_tools` re-filters them without
  restarting the servers (`Engine._filter_mcp`). Presets: `mcp_presets.py`. A server's description reaches the menu
  as its first sentence, at most 120 characters (`mcp_client.menu_line`; the filesystem server's run to 450).
- **Speech device** (`stt_device`, one value for both profiles; Voice page's first group and the Models page): Parakeet TDT's encoder runs on the Intel GPU through OpenVINO
  (`engine/asr/ov_encoder.py`), the decoder and joiner stay on the CPU. Input is padded to whole seconds (each new
  length costs ~0.6 s of compiling, cached in `~/.cache/ai-linux/openvino`, ~1.3 GB) and every length up to 15 s is
  warmed in the background at start (first ever ~10 s + ~11 s, later ~1.3 s + ~4 s). Any failure falls back to the CPU
  and the `{"ev": "model", "name": "speech"}` event says why. CTC always runs on the CPU. The mel step keeps numpy on
  one thread (`max_threads: 1` in the model yaml) with one `threadpoolctl` controller made at load: a new scan of the
  loaded libraries on every decode deadlocked start-up 1 time in 3 when jiwo loaded OpenVINO meanwhile (2026-11-07).
- **Live words** (`engine/live_text.py`, `live_text` setting): while recording, the utterance so far is decoded again
  about every 0.6 s (slower if a decode takes longer), one decode at a time, under the same lock as the final decode.
  `{"ev": "partial", "text", "stable", "final"}`: `stable` counts the leading words two updates agree on. Without the
  wake word nothing is shown; once the name is heard the state turns to listening at once. Always-on with "Ignore
  other talk" shows nothing until the sentence is judged. The heard sentence goes out with `final: true` before
  thinking; a rejected one is cleared with an empty final. `{"ev": "saying", "text", "seconds"}` comes before each
  spoken sentence. The pill and Home (a lighter user bubble at the end of the list) show them. A reply that doesn't
  fit the pill turns pages in step with the voice (`ui/caption_model.pages` balances them, `page_starts` spreads
  them over `seconds`); the card grows at once so no line is clipped.
- **Timers** (`engine/timers.py`, tool `set_timer`): kept in `STATE_DIR/timers.json`, one `threading.Timer` each, re-armed at least every 30 s
  (`CHECK_S`) so a reminder due during suspend rings on resume; a
  ring plays the timer sound, sends `notify-send` and speaks the message even when muted (`("ring", text)` on the
  speech queue). One missed by under an hour while the app was closed rings at start; longer than 7 days is capped.
  Spans parse number words and halves ("an hour and a half" = 90 min); a bare hour already past ("at 5", 17:00) means
  the evening; "cancel the timer" with several running asks which (`which`: its length or message, or all).
  No time said ("set a timer", "remind me to stretch"): it asks how long, and the next request is the answer
  (`Result.followup`, kept as `Brain.waiting` for `ANSWER_S`, 20 s, the follow-up window; quick replies like "go to
  sleep" come first; a no ("nah, forget it", `answers.gives_up`) closes it with "Okay, no timer."; anything else
  that isn't a length or a clock time drops the question and is handled as usual). The turn carries `asks`, so in
  hotkey mode the mic stays open for the follow-up window instead of closing (`Engine.asking`); wake and always modes
  have that window anyway. A typed
  request's question doesn't open the mic: its answer is typed too.
- **Voice and music** (`engine/tools.py`): "change your voice" (switch, another, a different, next) picks the next
  voice in `VOICES`, wrapping round; "default voice" picks SuperTonic F1. "Play some music" or "play a song" (`music`)
  searches YouTube for music when `playerctl play` finds no player; plain "play" or "resume" still says nothing is
  playing.
- **Web Access** (`web_access`, off by default; `weather_city`): `engine/web.py` (stdlib, 6 s timeout, fixed https
  hosts): weather from Open-Meteo, look-up from DuckDuckGo Instant Answer then Wikipedia. While off, `WEB_TOOLS` are
  left off every routing menu, so questions still reach the big model; called anyway they say how to turn it on.
  With it on, "play X on YouTube" (`search_web` with `play`) reads YouTube's results page (`web.first_video`, the
  first `videoRenderer`, so ads are skipped) and opens that video; off, offline or nothing found: the results page.
- **Todoist** (`engine/todoist.py`, API v1, stdlib, 8 s timeout; tool `todoist`; reading is free, adding and
  completing go through the gate as `desktop.todoist` (`Tool.writes`), so they need actions on): add with Quick Add
  (Todoist reads the date from the sentence, so the model only picks the tool). The request's own words never become
  the task (`_td_add`: the verb, "a new task", "in Todoist", "for me", "please", "that I need to"); "in tourists" and
  other misheard "in Todoist" are cut at either end; "don't", "how do I" and "can I" add nothing, but "why don't
  you add" is a polite ask and adds; filler (um, uh) goes but "UM" stays. No words yet ("create a task for me"):
  it asks "What should the task say?" and the answer within `ANSWER_S` is the task, except a no ("Okay, no
  task."), a yes, thanks, a stall ("let me think") or a question; "Yes, call mom" is the task "call mom", and a real
  task that starts like a no ("Cancel my Netflix") is still the task. List today / tomorrow / overdue / this week,
  complete after "Mark ... as done?" (`Tool.asks`, so an unsure router doesn't ask twice). On the menus only
  while the engine holds a token. The token lives in the login keyring (`secret_store.py`); only the
  `todoist_connected` flag is a setting, so the keyring is opened only for people who connected. The app sends it as
  `{"cmd": "secrets"}` (engine memory only, re-sent to every new engine by `Controller.secrets`). Independent of
  Web Access: saving a token is the opt-in.
- **App tools** (`engine/apps.py`): `installed_apps` (all apps by group, or what one is for, from the .desktop
  Comment), `list_folder` (newest items of a known folder), `switch_to_app` (D-Bus Activate, else `gtk-launch`),
  `close_app` (D-Bus `quit` action, else `flatpak kill`, else `pkill -TERM -x` for this user; web apps refused).
- **Top-bar icon** (`tray.py`, StatusNotifierItem): `IconName` + `IconThemePath` = `data/icons`, files
  `phoenix-tray-*-symbolic.svg` (`scripts/gen_tray_icons.py`) so the shell paints them in the panel's text colour:
  solid while working (a wave cycling at 5 fps while listening, thinking, speaking), faint while waiting, flat dots
  when stopped. The pixmap is only a fallback, drawn once per state.
- **Dictation** (`engine/dictation.py`, 2026-10-31): "Phoenix, dictate" (optionally followed by text), "start
  dictating", "let's dictate", "can you dictate", "I want to dictate" and the like, with fillers before them, turn it on
  with a chime and no model reply. A sentence that only talks about it ("dictate is not working", "can you dictate this
  letter") does not. A short one gets a fixed how-to from `engine/quick.py`, never the model, which once answered "I am
  ready to listen" with dictation off. What is said is collected (a pause ends a recording only after
  `DICTATE_END_SILENCE`, ~1.5 s, not 0.7 s) until "stop dictating" ("stop the dictation", "end dictation", "done
  dictating", the mishearing "stop dictated"; also at the end of a sentence). `DICTATE_IDLE_S` (5 min of silence) only
  ends a forgotten one, with a notice; the mic closing ends it at once. Past ~10 s a recording ends at the next ~0.25 s
  pause (`DICTATE_CUT_FRAMES`), so the 15 s stop rarely cuts a word. Words said over a timer's ring stay dictation. Typing
  "stop dictating" ends it too. Then the whole text is cleaned once (fillers out; spoken "comma", "full stop", "new line", "new paragraph", "question
  mark"), rewritten in one call to the big model (`Brain.polish`, temperature 0, no tools; grammar, fillers, false starts,
  self-corrections and rambling, with a prompt adapted from OpenWhispr's and the words sent as a transcript) and typed once
  through `paste_text`, never acted on. While it is on, speech skips wake-word stripping, so "Phoenix" in a sentence
  stays text; only "stop dictating" (with the name, "please" or "thanks" around it) and the name alone are not typed.
  The limit's end is queued to the Work thread (the model must not hold up the mic) and survives short noises and a
  timer ringing. `dictation.pick` keeps the words as said when the rewrite is empty, much longer or shorter, lost a
  question or changed the line breaks (a "?" on the same words is a fix, and dashes become commas); without the big model
  it types them as said.
  "Type what I say" / "type exactly" skips the model. Only Cancel drops what was collected, stops the model and types
  nothing; the hotkey during the wording fix lets it finish. Speech begun while dictating is never a request, even
  when dictation ended before it was transcribed (`_dictation_over`). Needs actions allowed (it types into other apps).
- **Short recordings** (`engine/service.py`, 2026-10-31): while waiting for the name, 2 voiced frames (`MIN_NAME`) are
  enough to transcribe, since only the name can act on the words. On the plain mic a quick "Phoenix" scored 3, 6 and 7
  frames: live words recognised it, the state lit up, then the old limit of 8 threw it away (0 such drops in 18 bare
  names on the old chain, 3 in 5 on the new; why it scores lower isn't traced). Since 2026-11-13
  (`Engine._min_voiced`): our own question, a follow-up window or the hotkey 3 (`MIN_WORD`: "stop", "play", "next"
  were dropped at 8), dictation and always-on with nobody asked stay at 8.
- **Names that sound alike** (`wake.py`, 2026-10-31): a name also matches when it is spelled differently but said the
  same (`_sound`: ph, oe, ee), since a bare "Phoenix" came back from Parakeet as "Fenix." and was ignored. Spelling
  distance stays as it was, so "Felix" doesn't wake it.
- **Mic and state after a turn** (`engine/service.py`, 2026-10-31): `_rest` gives the mic and state the listen mode
  asks for (hotkey and off close the mic; off says muted). `_settle` goes back to what is still going on (the hotkey
  or hold-to-talk, a window, else `_rest`): after a timer's ring, a noise or filler, the mic closing mid-sentence, or
  the end of dictation. A follow-up window closing, Cancel, a failed turn and refused dictation use `_rest`; Cancel
  also closes the no-name window. `listen_now` running out now works with frames flowing (it used to be checked only
  on an empty queue, which a live mic never has), and releasing hold-to-talk keeps what was recorded wake-free
  (`PTT_END_S`; it was dropped unless the name was said).
- **State tests** (`tests/test_states.py`, 2026-11-03): the real Engine with `create_autospec` fakes of the audio,
  speech recognition, voice and Brain classes, driven by seeded random sequences of events (speech, hotkey,
  hold-to-talk, listen modes, Mute, profile changes, dictation, timers, questions, typed text, quitting), with the
  states, the mic and the requests checked after each. `PHOENIX_STATE_SEEDS=500` runs more. What they changed:
  hotkey or off mode ends a follow-up window (nothing could close it with the mic shut); switching to hotkey mode
  leaves the mic to a hotkey still listening; while hold-to-talk is held, `_rest` shows listening and neither it nor
  a request in hotkey mode closes the mic, the release does; a question asked out loud doesn't close the
  mic when the hotkey dropped it to listen; a barge-in that stops the reply keeps the mic open (`listening=True`), so
  the name said over a reply while muted ends its window; `_settle` shows thinking while a request is answered (after
  a ring or a noise); the end of a reply shows thinking when the next request is already answered, and keeps
  dictation's window when the request was typed while dictating.
- **Prompts** (`engine/brain.py`, 2026-11-05): chat (`SYSTEM`) says what Phoenix can do on request (`CAN`, Todoist
  only while connected) and that the chat model itself can't act (actions are routed before it): for one of those
  actions it says it didn't catch it; another computer action ("send an email") isn't something it can do; stories
  and questions it answers ("can't do that yet" made Qwen refuse a story). Speech recognition mishears (ask
  when cut off or senseless, take the likely meaning when only vague); never invent tasks, files or results; facts
  are "to use only when it matters" and the name "only now and then". Steady rules first, then facts, then the date
  with the part of day, so the prompt changes five times a day and a model that reuses its cache, like Gemma, keeps
  it. A question about time ("is it past 9 yet?", `_ABOUT_TIME`) gets the clock time in place of the part of day:
  in the user's message Qwen copied it into its replies and into facts ("They are awake at 1:33 AM"). Chat runs only
  the tools it offered (memory ones for statements about the user); any other call it makes is dropped and it
  answers instead. Screen questions get no personal facts; writing a reply gets
  only the name. `SUMMARY` uses only the tool's output and gives a count and the first few of a long list.
  `bench/router/real_eval.py` runs the Brain on your own requests (local cases, git-ignored) with actions faked.
- Measurements and model choices: `bench/README.md`.

## Fixes from the live test of 8 Nov (2026-11-13, lab-tested only: the user's own run is the proof)
Each cause was read from `engine.log` / `history.db` of 8 Nov first; tests in `tests/test_answers_live.py`,
`test_intents.py`, `test_clipboard_hang.py`, `test_stt_language.py`, `test_recordings.py`.
- **Spoken answers** (`service._confirm_by_voice`, `answers.py`): after a question was spoken the engine stayed on
  "speaking", so the answer had to pass the barge-in test (5 voiced frames of 12) and then `MIN_SPEECH`; a quick
  "yes" has 3 to 7, was dropped, and the question waited out `CONFIRM_S` (log 03:14:17 to 03:15:08). Now: the end
  of the question clears `speaking` and shows listening; an answer needs 3 voiced frames (`MIN_WORD`: 2-frame noises were written as "Yeah."); the wait is
  `ANSWER_WAIT_S` (8 s) after the last word, one "Sorry, I didn't hear you" re-ask, then a no. The question no
  longer ends in "Say yes or no" (its own echo was heard as "Yes."), words of the question heard back are dropped
  and the question is said again with barge-in off. "Okay, no" is a no (`answers.says_no`). Standard practice kept:
  fixed yes/no words first, the small model only for other wordings (`Brain.yes_no`).
- **Rules before the router** (`engine/intents.py`, as Home Assistant and OpenWhispr do): a sentence that starts
  with a command verb and whose details the tool's own parser reads runs with no model (`route` = "rule"): open /
  switch / close apps and folders, volume, brightness, lock, screenshot, time, status, timers, Todoist, media,
  search, voice, settings, terminal, Night Light, Do Not Disturb, "run the command X", "which app can X", screen
  and write-a-reply. Negations and everything else still go to the router. "Close it" is the app last opened
  (`Brain.last_app`). The gate, denylist and confirmation are unchanged.
- **The big model stays asleep when it can't help:** an unsure action is asked about only if code or the small
  model fills its details (`fill(big=False)`); a short order nothing could place gets `UNPLACED` unless the big
  model is already loaded. There is no "may I wake the big model" question.
- **Claims** (`engine/claims.py`, after OpenWhispr's `actionClaims.ts`): chat has no action tools, so a first
  sentence that reports an action ("Opening text editor.") is not spoken; `claims.SORRY` is, and the fact saved
  with it is dropped.
- **English only** (`asr/tdt_asr.english_only`, setting `stt_language` "en" | "any"): tokens with a non-English
  letter are blocked in the TDT decoder, so "Phoenix" can't come out as "Феникс" (28 of 47 bare names on 8 Nov).
  SuperTonic voices show no change (`bench/asr/english_check.py`: 0 of 240 clips worse); they never produced
  Cyrillic, so only the user's voice proves it. `wake._bones`: the name also matches with a misheard vowel
  ("Finix").
- **Paste** (`tools._copy`, `Executor.run_argv(capture=False)`): `wl-copy` leaves a child that holds the output
  pipes, so every copy waited out the 20 s timeout and counted as failed: the keys were never pressed (the
  "21 s" dictation). Measured with the real `wl-copy` on 2026-11-13. The text now stays on the clipboard after the
  paste. Whether the keys land in the user's window is still unchecked (it would type into the desktop).
- **Small ones:** British and American spellings are one fact (`knowledge._spell`); "call me Dee" / "what's my
  name" (`Brain._name_rule`, `user_name` event); a story never uses the user's name (prompt); `installed_apps`
  takes `for` ("which app can edit video": installed apps only, `apps.for_task`); short command output is read
  out, long output goes to the big model; YouTube "play" without Web Access says why it only opened the results;
  `switch_to_app` passes the activation token; `keep_recordings` (Safety page, off by default) keeps the newest
  300 utterances as sound files in `~/.local/state/ai-linux/recordings` for replay.

## After the user's run of 13 Nov: quiet voices (lab-tested only)
The run (engine.log 09:09 to 09:17): every bare "Phoenix" that reached speech to text was written "Phoenix" (8 of
8, none in Russian letters), and "go to sleep" ran by rule 6 times. What failed was before that, in the detector:
1 of 9 names had 1 voiced frame and was dropped, 1 "go to sleep" had 2, and twice nothing was recorded at all in
the 7 to 10 s after the name. The ones that passed had 2 to 14 frames for about 20 frames of speech.
- **Cause, measured** (`bench/asr/quiet_check.py`): the mic's own noise is rms 0.023, 97 % of it under 100 Hz, so
  the "peak" in the log is mostly rumble and the speech in it was quiet. Silero's score falls with loudness: at a
  speech peak of 0.02 over that noise it finds 5.6 of 13 frames, at 0.015 2.7. PipeWire's echo module (dropped on
  31 Oct) had a high-pass and gain control in front; the plain mic has neither. This is the untraced "scores lower
  on the new chain" of 31 Oct.
- **Fix** (`engine/vad.py` `Louder`, `audio._read_loop`): the detector hears a copy with a 110 Hz high-pass
  (511-tap FIR, 0.02 ms a frame) and 4 times the level; 13.2 and 12.3 frames at those two peaks, room noise alone
  still scores 0.02. Speech to text and recordings get the mic as it is. While we make a sound a second
  detector on the plain signal decides (see the evening run below): the barge-in numbers were measured on it.
- **Unproven**: the user's voice. Risk to watch: more recordings started by far voices or a TV (in wake mode they
  cost a transcription, nothing acts without the name).

## After the user's second run of 13 Nov (09:29, recordings kept; lab-tested only)
With the louder detector copy: 12 of 12 "Phoenix" + "go to sleep" pairs and 6 of 6 in one breath (10 to 20 voiced
frames, were 2 to 14). Spoken yes and no both worked; dictation pasted with ydotool in under a second.
- **No wake after minutes of quiet** (`audio.QUIET_RESET`): Silero keeps a memory and room noise dulls it. The
  "Phoenix" after a 2.5 min gap scored 3 frames live, 20 replayed into a fresh detector; on 14 of the user's clips
  at a fifth of their level, 20.6 frames fresh, 9.8 after 2 min of room noise, 19.6 when the detector is reset
  after 2 s without a voice. That reset is now done in `_read_loop`.
- **"Opening WhatsApp Web", nothing opened** (`apps._program_gone`): the launcher was a web app of Brave, which is
  no longer installed; `setsid -f gtk-launch` always exits 0. Launchers whose program is missing are no longer
  apps, so Chrome's WhatsApp Web is found. A launch that fails after forking is still not seen.
- **"Opening a terminal", no new window** (`tools.run_terminal`): Ptyxis was already running and a launch only
  activates it. Now `ptyxis --new-window` (`gnome-terminal --window`).
- **Rules** (`intents.py`): "closed"/"opened" at the start are heard for "close"/"open"; "run Chrome" and "run the
  terminal" open them; "run the command in terminal" asks which command (it ran "in terminal"). `claims.py` also
  catches "Closed the text editor."; dictation ends on "dictation complete".

## After the user's evening run of 13 Nov (22:41; lab-tested only)
Worked live: no wake failure after the restart, WhatsApp Web opened through Chrome, "open text editor" then "close
it", Todoist's list for today, "go to sleep" as an interruption.
- **"It hears itself"** (`audio._read_loop`, `_vad_plain`): our own voice counted as an interruption in 5 of 14
  replies (1 of 14 that morning, 0 of 64 on 8 Nov): "Google Chrome isn't open" restarted twice, "You have 50
  tasks" was heard as the request "You have this.". The one change in between was the detector starting fresh
  after quiet (`QUIET_RESET`): a fresh Silero is more sensitive, also to what echo cancelling leaves of our voice.
  Now two detectors hear every frame: the listening one (louder copy, reset after quiet) and one on the plain
  signal that is never reset, as before 13 Nov, which decides while we make a sound (`Canceller.idle()` false).
  Not replayed: recordings were off that evening, so the cause rests on the rates and the mechanism.
- **"Google Chrome isn't open"** (`apps.pids`, `tools.run_close`): Chrome starts through a script and runs as
  "chrome", so the program-name check failed. The processes to ask are now found by the scope GNOME started the
  app in (`app-gnome-<desktop id>-<pid>.scope` under the user's `app.slice`), then the program name, then programs
  living beside a start script; they get `kill -TERM`. A browser's web app (WhatsApp Web) has no process of its
  own: closing one window of another app is not possible on GNOME Wayland without an extension, and it says so.
- "my to do list" (two words) now reaches Todoist by rule.
- Seen, not fixed: 5 short recordings about a second after a reply ended (1 to 4 voiced frames, dropped or heard
  as nothing): likely the end of our own sound through the louder copy.

## After the demo rehearsal of 18 Nov (2026-11-19; lab-tested, real models where noted)
- **Help in other words** (`quick._HELP`): "What can you do for me?" woke the big model (~28 s); "so / okay" before
  it, "for me / for us / here / today" after it, "what all / else can you do", "what can you help me with" now get
  the help text. "What can you do about my slow wifi" still goes to the models.
- **A story named after the user** (`Brain._converse`, `_CREATIVE`): the prompt's "never name a character after the
  user" didn't hold (qwen3.5:4b named the phoenix after them 3 in 48 times even with the name kept out of the
  prompt, from an earlier reply in the history). A story, poem, joke, song, riddle or script, and the next request
  after one, now get no name in the prompt and the name taken out of the last turns. 0 in 48 after.
- **"Stop. Make it funny instead."** (`brain._INTERRUPT`, SYSTEM): jiwo read it as go to sleep (0.56), so it
  asked "Did you mean...?" and the story was dropped. A leading "stop / wait / hold on" is skipped for the
  rules and routers only; the big model gets every word (qwen3.5:4b made it funny 6 in 6 with "Stop," kept).
  The real weak spot was the prompt: a short follow-up ("make it about a dragon") was taken as misheard or
  refused 4 in 18; one SYSTEM line (a follow-up asking for a change is about the last answer) made it 18 in 18,
  with Paris, a new joke and "Set it to" unchanged.
- **Dictation self-correction** (`dictation.pick`, POLISH prompt): "on Friday, actually on Tuesday" kept both.
  The prompt now names a plain "actually" before a different day, number or name as a correction (emphasis
  "actually" is not), with two more examples; `pick` let the right rewrite through only when it was over half the
  length, so a short rewrite of the said words in the said order may now be down to 0.3. Real model, 16 recorded
  cases: 15 right (was 13). Left: a sentence restarted twice ("after the meeting... actually inside the meeting...
  actually in the meeting") keeps the first start; three prompt variants didn't move it.
- **A bare "Stop." or "Exit." while dictating** (`dictation.bare_stop`, `service._dictate`): typed as text, and
  dictation ran 5 minutes to its timeout (13 Nov). An utterance of only stop or exit (with the name, "okay", "it",
  "please") ends it; "Stop, dictating." and "exit dictation" do too. "Stop the car at the gate." is still text.
- **Web search in other words** (`tools._OPEN_TO_SEARCH`, `_p_search`, `intents.match`): "Open the web and search
  for..." reached the big model ("Did you mean Google?"); "search on the browser for X" searched for "on the browser
  for X"; "Search the web." searched for "the web". Open/go to/use the browser (web, internet, Chrome, Firefox) and
  search, on/in the browser, online, and "the internet" are now one search; with nothing to search it asks "What
  should I search for?" and the next sentence is the search.
- **Todoist "regarding"** (`tools._td_words`): "Add a task to today regarding uploading..." became "regarding
  uploading..." (Todoist takes the day out itself). "regarding, concerning, related to, with regard to" go like
  "about"; a day before them moves to the end ("uploading the GitHub projects today").
- **Your no** (`tools._result`): declining "Run this?" said "I'm not allowed to do that right now", as if blocked.
  It now says "Okay, I won't."; a gate that is off still says "not allowed".
- **Screen answers** (`Brain.vision`, `SCREEN`): commands came back in backticks (2 in 3), and "are you root"
  was the only error that worked. The prompt now says to read the whole error first, explain why, and use the
  real names on screen instead of placeholders. 10 runs each on real errors: `pip install requests` (PEP 668)
  right 10 (was 7), `apt install htop` with the exact command 9 (was 3), `npm start` with no package.json 4
  either way (qwen mixes up the file and the folder). Backticks are still removed before speaking.
- **Pill above the dock** (`ui/pill.dock_room`): Ubuntu Dock set to hide reserves no work area, so the pill sat 24
  px from the screen edge, on the dock. A bottom dock that isn't fixed (`dash-to-dock` settings) now gets its
  height (icon size + 40 px, from its stylesheet) plus 8 px; a fixed dock already leaves its work area. Not seen
  live yet.
- **The cut "f"** (`css/pill-safety.css`): Ubuntu Sans and Ubuntu draw f's curved top as a stub at 14 px (a
  plain GTK label too, hinted or not); the caption now uses Noto Sans (full f), falling back to sans-serif.
- Not a bug: "GNOME" heard as "Genome" is the speech model (Parakeet greedy decoding has no word list to bias).

## Open work (2026-11-03)
- Routing: the Brain was run end to end on 55 of the user's real requests on 2026-11-03 (`bench/README.md`, last
  section); the 528-request set hasn't been re-run on today's tool menu. A changed default mic needs nothing: check
  it live.
- Windows opened by a request (2026-11-05): GNOME raises a window only with an xdg-activation token. The hotkey's
  token (the GlobalShortcuts portal's `activation_token`) and, for typed requests, GTK's own
  (`controller.launch_token`) go to the engine (`{"cmd": "activation"}`), and the first `setsid` launch of the turn
  gets it as `XDG_ACTIVATION_TOKEN` / `DESKTOP_STARTUP_ID` (checked: `xdg-open` passes it on to the handler). A wake
  word gives no input to tie a token to, so GTK's token there can't raise a window; GNOME should show its "is ready"
  notice instead. Not checked live yet. Apps that start over D-Bus (Files, Text Editor) never see the env token
  through `xdg-open` or `gtk-launch` (gtk-launch sends its own, which can't raise one); only `gapplication launch`
  passes it on (tested with a fake app). Switch to that if they open behind.
- A bare "tell me the story" still gets "what kind of story?" from both big models.
- Laya: uploaded to `itsDigvijaysing/laya-typed-decisions-openvino` (commit `c1014fc`, pinned); one full download
  check through the Models page is still to do (it was cut off by a weak connection).
- User-only: a live voice run on the real desktop (including the name test), and a look at the new pieces live:
  the pill while starting and with the big model's glow, the colour blends, Home's row, Mute, New Session and
  Delete This Session (with Undo), the Speed row on Home and the Models page, the About window's credits, the
  Knowledge dialog (remember/forget by voice), and everything in the Open list of `MD/HANDOFF.md` (local only). The pill capsule is anchored to the window's edge (`_column` valign
  END/START), so a growing caption should not move it; check that live too.
- GLaDOS upstream (`ea018f5`) compared on 2026-10-28: ASR and VAD changed only in ONNX backend choice (see
  `REFERENCES.md`). Upstream's routing tree (area, server, tool) isn't ported; v3 routes over one flat menu.
