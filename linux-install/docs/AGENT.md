# MicSource — Agent / Maintainer Technical Reference

This document describes how the Linux host-side installation suite works, for
agents and maintainers who need to modify, extend, or audit it.

## Naming convention

Everything host-side is named **micsource** / **MicSource**:

- Application ID: `micsource`
- Dirs: `~/.config/micsource`, `~/.local/share/micsource`
- Scripts: `micsource-app.py`, `micsource-tray.py`, `micsource-monitor.py`, `micsource_adb.py`, `micsource_pairing.py`, `micsource-gui` (installed from `linux-install/assets/`)
- Desktop file: `micsource.desktop`, desktop name "MicSource"
- systemd unit: `micsource.service`
- CLI: `~/.local/share/micsource/micsource`, symlinked to `~/.local/bin/micsource`
- Icons: hicolor `micsource.svg`, tray icon id `micsource`
- GNOME extension UUID: `micsource-tile@micsource.local`
- Control socket: `~/.local/share/micsource/micsource.sock`

Two Android-identifiers intentionally keep the upstream name because they are
baked into the APK; changing them here would break device install/start:

- Android package `fr.dzx.audiosource` (from `app/build.gradle`)
- Device-side abstract socket `audiosource` (created by `RecordThread.java`)

The host forward therefore maps `localabstract:micsource` (host) →
`localabstract:audiosource` (device).

## Repository layout

```
linux-install/
├── install.sh          # installer orchestration (bash); copies the payloads
├── uninstall.sh        # safe uninstaller (bash) with ownership guards
├── common.sh           # shared helpers, colors, and paths (sourced by both)
├── assets/             # payload programs — the in-repo source of truth
│   ├── micsource       # CLI dispatcher (bash)
│   ├── micsource-gui   # launcher wrapper (bash)
│   ├── micsource-build # build helper (bash)
│   ├── micsource-apk-verify # APK signature verifier (bash)
│   ├── micsource-app.py
│   ├── micsource-tray.py
│   ├── micsource-monitor.py
│   └── gnome/          # extension.js, prefs.js, metadata.json
├── tests/
│   ├── test_install_sandbox.sh  # sandboxed install/uninstall tests (24 cases)
│   ├── test_adb_routing.py      # isolated ADB server-port routing (unittest)
│   ├── test_wireless_cli.py     # wireless pair/connect/discover (stubbed adb)
│   ├── test_pairing.py          # QR payload contract + state machine
│   ├── test_pairing_cli.py      # wireless-pair-qr workflow (stubbed adb)
│   └── test_tray_model.py       # tray menu/status model (unittest)
├── README.md           # installation / usage / uninstallation guide
└── docs/
    ├── USER.md         # end-user guide
    └── AGENT.md        # this file
```

The Android app lives at the repository root (`app/`); its JVM unit tests
live in `app/src/test/java/fr/dzx/audiosource/` and run with
`./gradlew testDebugUnitTest` (see "How the Android side works").

Install-time artifacts (created by `install.sh`, owned by the user):

```
~/.local/share/micsource/
├── micsource                   # CLI dispatcher (copied from assets/micsource)
├── micsource-apk-verify        # apksigner check before device install
├── micsource-release.apk       # staged APK copy
├── apk.path                    # path to the source APK
├── adb.path                    # adb binary path used
├── project.path                # path back to the checkout (micsource-build)
├── micsource-icon.svg          # app icon copy
├── micsource-app.py            # control window (copied from assets/)
├── micsource-gui               # launcher wrapper (copied from assets/)
├── micsource-tray.py           # tray script (copied from assets/)
├── micsource-monitor.py        # monitor script (copied from assets/)
└── adb-bundle/                 # platform-tools (only if adb missing on host)
    └── platform-tools/adb
~/.local/bin/micsource                              # symlink -> data-dir CLI
~/.local/share/applications/micsource.desktop       # app drawer launcher
~/.config/micsource/config.ini                      # editable config (mode 600)
~/.config/systemd/user/micsource.service            # systemd user unit
~/.config/pipewire/pipewire-pulse.conf.d/10-micsource-stream-lock.conf
~/.local/share/icons/hicolor/scalable/apps/micsource.svg
~/.config/autostart/micsource-tray.desktop           # tray at login (XDG autostart)
~/.local/share/gnome-shell/extensions/micsource-tile@micsource.local/
```

**Source-of-truth convention:** the payload programs live in
`linux-install/assets/` — those are the only copies to edit. `install.sh`
copies them into `~/.local/share/micsource/` (and `assets/gnome/` straight
into the GNOME extension dir); the deployed copies are **outputs**, rewritten
on every install. The desktop entry and systemd unit reference absolute
user-space paths, so they stay independent of where the checkout lives.

## How the Android side works

The app (`fr.dzx.audiosource`) is an Android service that:
- Requests `RECORD_AUDIO` and (on Android 13+) `POST_NOTIFICATIONS`.
- Starts a foreground service `RecordService` with a microphone notification.
- `RecordThread` binds a `LocalServerSocket` named `audiosource` (abstract
  namespace) on the device.
- When a client connects, it starts `AudioRecord` (44.1 kHz, mono, PCM 16-bit)
  and writes PCM frames to the socket.
- The host connects to the *host side* of the adb forward (`localabstract:
  micsource`) and plays the PCM stream.

### Phone GUI and service/UI state architecture

`MainActivity` is a normal (non-translucent) MicSource screen built in code:
title, status line, permission summary, **Start microphone** / **Stop**
controls, and a Wireless debugging panel (Android-version-aware help plus an
**Open Developer options** shortcut). It binds to `RecordService` through a
`LocalBinder` and receives state through a `StateListener` callback — the UI
never infers streaming from "service is running".

- `RecordService.State` = `STOPPED, PERMISSION_NEEDED, WAITING, STREAMING,
  ERROR`. `RecordThread` publishes `WAITING` before `accept()`, `STREAMING`
  when a host client connects, `ERROR` via `stopAfterFailure()` on
  AudioRecord/socket failures; the service publishes `PERMISSION_NEEDED`
  (start without mic permission — it stops itself) and `STOPPED` in
  `onDestroy()`.
- `StateStore` (plain Java) owns the current state and listener fan-out:
  `publish()` updates state and notifies, `setListener()` replays the current
  state to a newly attached listener, `setListener(null)` unsubscribes. It is
  unit-tested on the JVM (`StateStoreTest`).
- `MainActivity.stateLabel(state, micGranted)` maps state → label resource,
  with "microphone permission needed" always winning when the permission is
  missing; `MainActivity.permissionsToRequest(...)` computes the permission
  set (notifications only on Android 13+). Both are pure helpers covered by
  `UiStateTest`.
- Permissions are requested in context: **Start microphone** requests what
  is missing and only starts the recorder once the microphone is granted;
  a denied permission shows the `PERMISSION_NEEDED` state with retry.
- The foreground service and its notification keep the Stop action; screen
  recreation rebinds without duplicating the recorder thread
  (`onStartCommand` ignores a second start while the thread is alive).
- Not covered by JVM tests (need a device/emulator): Start/Stop idempotency
  under real service lifecycle, Activity re-binding across recreation, and
  the on-device permission dialog flow.

## Installer flow (`install.sh`)

`install.sh` (~720 lines) is orchestration only: the payload programs come
from `linux-install/assets/`, and shared helpers/paths come from
`linux-install/common.sh` (sourced by both install.sh and uninstall.sh). Only
the genuinely templated, variable-expanding files (config.ini, desktop entry,
XDG autostart entry, systemd unit, pipewire lock) remain as inline heredocs —
they are too small to gain from extraction.

**Arguments are strict.** `--with-tray`, `--no-device`, and `-h/--help` are
accepted; any other flag prints usage on stderr and exits 2. `--no-device`
skips both adb setup and device install/forwarding, without invoking adb.

**Sanity preflight (`step_sanity`):** refuses root, requires Linux
(`uname -s`), requires `$HOME` and `python3` (the failure message only says
it is required and to install it — no per-distro hint), then creates the
target dirs. It runs bare, not through `run_step`: a failure
aborts before anything is installed.

**Step bookkeeping.** Every other step runs through `run_step`, which records
`ok` / `skipped` (exit 2) / `failed` and never aborts the run. `print_summary`
prints one line per step, and the installer exits 1 iff a **required** step
failed. Required: `assets`, `config`, `desktop`, `cli`, `systemd`. Optional:
`adb`, `build_env`, `apk`, `device`, `tray`, `gnome_ext`, `pipewire` — their
failure or skip is recorded, but the exit stays 0.

**Downloads.** One `fetch` helper (curl preferred, wget fallback) backs every
download. Scratch dirs are `mktemp -d` under the data dir, tracked in
`TMP_DIRS`, and removed by an `EXIT` trap on success, failure, or interrupt.

1. `step_assets` — copies the payload files (`micsource`,
   `micsource-gui`, `micsource-build`, `micsource-apk-verify`, `micsource-app.py`,
   `micsource-tray.py`, `micsource-monitor.py`, `micsource_adb.py`,
   `micsource_pairing.py`) plus the vendored `segno/` QR package from `assets/`
   into `~/.local/share/micsource/`, then `chmod 755`s the entry points. A
   missing or unreadable asset fails the step loudly. Also writes
   `${DATA_DIR}/project.path` (the checkout root) for `micsource-build`.
   `assets/gnome/` is deliberately not copied here (step 11).
2. `step_adb` — removes a legacy MicSource-owned `~/.local/bin/adb` link,
   detects `adb` (PATH or bundled), then records the selected absolute path in
   `adb.path`. If missing, prompts to download
   pinned Google platform-tools 37.0.1 into `~/.local/share/micsource/adb-bundle/`.
   MicSource never creates a new bare `adb` command or changes global PATH.
   It uses the isolated ADB server port in `[adb] server_port` (default 5038;
   5037 is reserved for the system ADB server). A foreign
   `~/.local/bin/adb` link/file is left untouched. Uninstall still removes an
   old MicSource link only when it resolves to the bundled binary.
   Requires `curl`/`wget`, `unzip`, `sha256sum`, and `sha1sum`; verifies the
   pinned SHA-256 and Google SDK metadata SHA-1 before extraction, and cleans
   up partial downloads on failure.
3. `step_build_env` — checks for a JDK 17 + Android SDK (system: java +
   ANDROID_HOME/`local.properties`; or the installer-managed portable env in
   `~/.local/share/micsource/build-env/`). If none is complete, offers to
   download and install a portable Temurin JDK 17 + Android cmdline-tools and
   runs `sdkmanager` to fetch platform-tools, `platforms;android-34`,
   `build-tools;34.0.0` (licenses auto-accepted). On success writes
   `build-env.path` (JAVA_HOME/ANDROID_HOME lines, sourced by `micsource-build`
   and `step_apk`). Skipping is non-fatal; a prebuilt APK can be used instead.
4. `step_apk` — locates a prebuilt APK (gradle outputs `app-release.apk`,
   `micsource-release.apk`, `app-debug.apk`, or the staged copy). If none is
   found it calls `env_set_if_portable` (managed JDK/SDK first), then runs
   `./gradlew assembleRelease` when `keystore.properties` exists, or
   `./gradlew assembleDebug` otherwise (signing is optional in
   `app/build.gradle`: without the keystore the automatic debug key signs the
   APK). After the build it rescans the candidate list; stages the copy as
   `~/.local/share/micsource/micsource-release.apk`; writes `apk.path`.
5. `step_device` — reads `[device] serial` and runs every device command as
   `adb -P <port> -s <serial> …`, so USB and wireless transports can be
   online together without `more than one device/emulator`. It checks
   `adb get-state`; if a device is online, verifies the
   APK quietly with SDK `apksigner verify` (no `--verbose` flood; output is
   printed only on failure — real AGP APKs emit benign META-INF warnings,
   so the exit status is what counts) before
   `adb install -r -t`, then launches `fr.dzx.audiosource/.MainActivity`
   with `--ez start true` (the activity starts recording; the service itself
   is not exported, so adb cannot start it directly) and
   sets up `adb forward localabstract:micsource localabstract:audiosource`
   for the selected serial. Reports the **real** forward result: a failed
   forward fails the step (previously it printed "adb forward set"
   unconditionally). No device online is a recorded skip, not a failure — but
   more than one transport online *without* a configured serial is an
   explicit error with guidance.

**Debug-signing gotcha.** The debug keystore follows `$HOME`
(`~/.android/debug.keystore`). Builds run under a different `HOME` (flatpak
or sandbox config dirs both exist on this machine) produce a different key,
so `adb install -r` fails with `INSTALL_FAILED_UPDATE_INCOMPATIBLE` even
though the code is identical. Before claiming an in-place update, compare
`apksigner verify --print-certs` of the built APK with the installed
`base.apk`; if the SHA-256 differs, uninstall + install, then re-grant
`RECORD_AUDIO` and `POST_NOTIFICATIONS` with `adb shell pm grant` (and restart
the forward/monitor).
6. `step_config` — writes `~/.config/micsource/config.ini` (mode 600), with
   `host_socket_name = micsource` and `device_socket_name = audiosource`.
7. `step_desktop` — installs `micsource.desktop` (app drawer); its `Exec` is
   the `micsource-gui` wrapper, which opens the control window (or sends a
   desktop notification if PyGObject is missing). Also installs the project
   SVG (`assets/icon.svg` at the repo root) into
   `~/.local/share/icons/hicolor/scalable/apps/micsource.svg`; falls back to
   the generic `audio-input-microphone` themed icon when no SVG exists (a PNG
   is never copied under an `.svg` name); refreshes the desktop database if
   `update-desktop-database` exists.
8. `step_cli` — symlinks the already-installed `micsource` bash dispatcher
   (the asset copy happens in `step_assets`) to `~/.local/bin/micsource`
   (guarded: an existing non-MicSource file/symlink at that path is never
   replaced). Warns when `~/.local/bin` is missing from PATH. The CLI defines
   its own `info`/`warn`/`err`/`ask`/`confirm` helpers (the asset ships them;
   see the fixed bugs below). CLI commands: `start`
   (enable+start the systemd unit, or background-launch the monitor without
   systemd), `stop` (systemd stop + best-effort `pkill -f` on the exact
   monitor path), `status` (queries the control socket `micsource.sock` →
   `device=X forward=Y`, systemd unit state, `adb get-state`,
   `adb forward --list`), `run` (foreground forwarding via the monitor's
   `--run` mode until Ctrl+C), `tray`, `window` (exec `micsource-gui` — opens
   the control window), `build-apk` (exec `micsource-build` — build + stage
   the APK), `install-apk` (reinstall the staged APK + `am start` + forward),
   `config` (`xdg-open`), `help`.
9. `step_tray` — payload is already installed by `step_assets`. The tray is
   **opt-in**: without flags there is no autostart entry; `--with-tray`
   installs the XDG autostart entry at
   `~/.config/autostart/micsource-tray.desktop` (the control window's
   Preferences toggle can do the same later). It probes only PyGObject Gio/GLib
   imports and warns if those bindings are missing. At runtime, the tray also
   requires a session-bus `org.kde.StatusNotifierWatcher` owner.
10. `step_systemd` — writes the systemd user unit `micsource.service`
    (WantedBy=graphical-session.target, Restart=on-failure); the monitor
    payload was copied in step 1. Tries `systemctl --user daemon-reload`.
11. `step_gnome_extension` — optional, and only on GNOME
    (`gnome_desktop()`: `XDG_CURRENT_DESKTOP` or `GNOME_DESKTOP_SESSION_ID`
    contains `GNOME`, case-insensitive — colon-separated values such as
    `ubuntu:GNOME` work). On other desktops it info-skips (exit 2, recorded
    `gnome_ext (skipped)`) and prints the manual install path:
    copy `assets/gnome/` into
    `~/.local/share/gnome-shell/extensions/micsource-tile@micsource.local/`
    and enable the UUID. On GNOME it copies
    `extension.js`, `prefs.js`, and `metadata.json` straight from
    `assets/gnome/` into that dir (no copy in the data dir, so the installed
    layout and uninstaller markers are unchanged).
    Targets GNOME Shell 47+ (ES-module API, installer version 6) — a
    **quick settings pill** (GSConnect-style `QuickMenuToggle`) instead of
    the older `PanelMenu.Button` icon:
    - `MicSourceToggle` extends `QuickSettings.QuickMenuToggle`
      (`GObject.registerClass`, default-export `Extension` subclass —
      above notes on export form and registerClass still apply). The pill
      shows a live subtitle ("Service — off", the phone's model name while
      streaming, "Disconnected", "starting…") and the mic icon
      (`audio-input-microphone-symbolic`; state is conveyed by the
      subtitle + the checked accent colour).
    - Pill click toggles the background service through the CLI
      (`micsource start/stop` — same code path as every other surface,
      async `Gio.Subprocess`), followed by a fast 1.2 s re-poll
      (`_refreshNext`) so `checked` reflects reality quickly. The pill
      uses `toggleMode: false`: `checked` is set only from the polled
      service state and gives the `.quick-toggle:checked` accent colour,
      so a failed click never briefly lies. Icon is the same aligned
      `audio-input-microphone-symbolic` in both states (the -muted
      variant's x-badge visually misaligns the pill); state is conveyed
      by the subtitle + accent colour. Breadcrumb
      `log('MicSource: pill click -> service …')` aids journal debugging.
    - The chevron expands the menu (HIG quick-settings pattern): header
      (`menu.setHeader`) + two non-reactive status rows mirroring the
      control window (**Device**: phone model name when known, else
      connected/disconnected, **Monitoring**: on — streaming / on — waiting /
      starting… / off) + actions (Start/Stop Service, Open Control Window).
    - Status source: the micsource CLI `status` output is parsed
      (`monitor: device=… name=…`, `systemd unit: …`,
      `adb device state: …`) via an async subprocess every 4 s — no shell
      main-loop blocking. The `name=` value feeds the pill subtitle and the
      menu Device row.
    - Status polling calls `communicate_utf8_async(null, cancellable, cb)`
      — GJS wants stdin data FIRST; a `(cancellable, cb)` call crashes
      every poll and freezes the pill on its fallback state ("off")
      even though clicks work (verified via the journal on Shell 51).
    - The pill subtitle label gets an inline `text-align: left;
      padding-left: 0` pin so title and subtitle share the left edge
      across shell point releases/themes (user-observed indent). The
      label belongs to the *inner* `QuickToggle` — since GNOME 45
      `QuickMenuToggle` wraps one instead of subclassing it, and there
      is no `this._subtitle` on the toggle itself (a direct access
      crashed `_init` on Shell 51 with "can't access property
      'set_style', this._subtitle is undefined"). Resolve it via
      `this._box?.get_first_child()?._subtitle` and only ever touch it
      with optional chaining (`?.set_style`), so a future shell
      re-layout degrades to skipping the pin instead of killing `_init`.
    - Registered with
      `Main.panel.statusArea.quickSettings.addExternalIndicator(indicator)`
      — the older `Main.panel.addToStatusArea()` throws "Status indicator
      must be an instance of PanelMenu.Button" for
      `QuickSettings.SystemIndicator` on modern shells (observed on 51;
      API exists since 47, metadata shell-version starts at 47). Pill
      icons use the `iconName` string property and `menu.setHeader`
      also takes an icon name string (NOT `Gio.ThemedIcon` objects).
    - Removed `PanelMenu.Button`-based indicator entirely (no separate
      top-bar icon; the pill lives in the quick settings grid). Shell
      re-imports the module when the extension is disabled/re-enabled
      (app Preferences → GNOME tile toggle, or log out/in).
12. `step_pipewire` — writes the PipeWire stream-routing lock
    (`~/.config/pipewire/pipewire-pulse.conf.d/10-micsource-stream-lock.conf`)
    and best-effort restarts `pipewire-pulse` (see "Suggested improvements").

Re-running install.sh is safe and idempotent: payload files are re-copied
from `assets/` (deployed copies are outputs, not edit targets) and the
templated files are rewritten, but an existing
`~/.config/micsource/config.ini` is **preserved** (delete that file to
regenerate from scratch).

## Control window (`micsource-app.py`) and launcher wrapper (`micsource-gui`)

Launched by the app drawer (via `micsource-gui`), by `micsource window`, or
from the tray menu's "Open Control Window".

- `micsource-app.py`: Python 3, PyGObject (**Gtk 4 + libadwaita**):
  `Adw.Application` (`application_id=local.micsource`, **NON_UNIQUE
  flags**: every launch is its own primary instance — the default unique
  behavior hands activation to whatever stale or crashed instance still
  holds the bus name, and the new process exits silently without a
  window) hosting an `Adw.ApplicationWindow` (`Adw.ToolbarView` +
  `Adw.HeaderBar`). Main content:
  - **Status** group (`Adw.PreferencesGroup` of HIG property rows): only
    **Device** (connected/disconnected) and **Monitoring**; a hidden
    error row appears only when a poll fails. The service row was
    removed — the systemd unit is an implementation detail.
  - **Input level bar**: a `Gtk.ProgressBar` suffix inside the
    **Monitoring** row (`set_size_request(240, -1)`), fed by the
    monitor's `level` control-socket command, polled by a
    0.3 s thread started at activate (`_meter_loop` → `set_fraction`
    via `GLib.idle_add`); the app polls only while the window is open
    (`close-request` clears the flag). An earlier version used a
    `Gtk.DrawingArea` + Snapshot/Graphene custom segment renderer; it
    was replaced because boxed-type positional args crash PyGObject
    and a hand-drawn bar duplicates native widget functionality.
  - Adaptive window: content wrapped in `Adw.Clamp(maximum_size=600)`
    inside a vertical `Gtk.ScrolledWindow` (`ToolbarView` content) —
    the single column stays centered and readable and the window
    works at any height (HIG adaptive); default 420×540.
  - Service controls: one homogeneous horizontal box (equal-width
    Start/Stop buttons, `suggested-action`/`destructive-action`).
  - **Device** group: HIG boxed-list rows with flat suffix buttons
    (`_action_row_button`: `Adw.ActionRow` + flat `Gtk.Button`
    suffix + `set_activatable_widget`; the row click shares the
    button's busy-guard): Install APK on the Phone, Build APK from
    Source, Open Config Folder.
  - Activity log `Gtk.Frame` + read-only `Gtk.TextView`.
  Errors shown via `Adw.MessageDialog` (GTK4 removed
  `GtkDialog.run()`). The header bar carries a primary menu
  (`open-menu-symbolic` MenuButton → Gio.Menu `app.preferences` /
  `app.about`).
- Preferences dialog (`_open_preferences()`): `Adw.PreferencesDialog`
  when libadwaita >= 1.5 (`Adw.PreferencesWindow` fallback, transient for
  the main window), search enabled; pages **Startup & Panel** and
  **Audio** built from `Adw.PreferencesGroup` + HIG switch rows
  (`_make_switch_row()` prefers `Adw.SwitchRow`, falls back to
  `Adw.ActionRow` + `Gtk.Switch`). Each `Adw.PreferencesPage` sets
  `title=` and `icon_name=` ("applications-system-symbolic" /
  "audio-input-microphone-symbolic") *on the page*: the dialog renders
  one header switcher tab per page from the page's own properties, and
  a page added without them shows blank/broken-image tabs
  (user-reported glitch). Instant apply, no Save button:
  each toggle runs its command off the main thread
  (`_run_toggle()` → `GLib.idle_add` back), toasts via
  `Adw.Toast` + `add_toast()` (logged as fallback). Toggle state
  machine (all switches), built after a user report of inverted
  applies, a lying switch and a dead switch:
  - Clicks are read through a **one-tick-deferred fresh
    `get_active()`** (`_begin_toggle()` → `GLib.idle_add` →
    `_deferred_toggle()`), not synchronously inside the triggering
    signal: some libadwaita versions emit the row's `activated`
    *before* the internal switch commits, so a synchronous read there
    returned the pre-click state and every tap applied the inverse of
    the click (toast said "Setting turned **on**" while switching off,
    and enabled the tile instead).
  - **Two click sources** — `notify::active` on the watch actor (row
    for `Adw.SwitchRow`, embedded `Gtk.Switch` for the fallback) plus
    row `activated` as a belt-and-braces fallback — both funnel into
    `_begin_toggle()`; an in-flight lock (`_toggle_inflight`) makes the
    duplicate harmless and swallows extra activations while an apply
    is running.
  - Programmatic writes (getter init, post-apply sync) **block the
    notify handler** during `set_active()` (`handler_block_by_func`) —
    a one-shot "consume next notify" flag latched forever when the
    value already matched the switch (no notify fires then), silently
    eating the user's next real click (second user report).
  - The worker runs the getter *after* the command and
    `_toggle_done()` sets the switch to the **verified** state — a
    click the shell accepted without honouring can never leave a
    lying switch. Toast text and the Activity-log line
    (`setting applied/FAILED: … (state now: on|off)`) describe the
    verified state.
  - The tile toggle additionally polls `gnome-extensions info` for up
    to ~3 s after the command (one nudge retry) before claiming
    success, because rc=0 only means the user-state change was
    accepted.
  Rows: Auto-start Service (systemctl
  user enable/disable, sensitive only when the unit exists),
  GNOME Top-bar Tile (`gnome-extensions enable/disable
  micsource-tile@micsource.local`; getter maps **only
  `State: ACTIVE*` to on** — `INACTIVE` (what GNOME 45+ prints after a
  disable), `DISABLED`, `ERROR`, `OUT OF DATE`, `UNINSTALLED`,
  `INITIALIZED` are all off; the old point-blacklist missed `INACTIVE`
  and reported a *hidden* tile as on, which desynced the switch and
  failed every verified re-sync — root cause of the "toggle does
  nothing / hides nothing" reports),
  Tray Icon (opt-in: writes/removes the autostart desktop entry and
  spawns/kills `micsource tray`), Virtual Microphone + Play-to-Speakers
  (config `[audio]` section helpers `_cfg_bool`/`_cfg_set_bool`,
  applied at next service start). Unavailable rows become **insensitive**
  with the reason appended to the subtitle (HIG).
- About: `Adw.AboutDialog` (libadwaita >= 1.2) with a MessageDialog
  fallback. Status rows use the `property` style class (HIG property
  rows). The tray uses Gio directly and does not import Gtk 3.
- `Gtk.Application` (`application_id=local.micsource`), one `ApplicationWindow`.
- Status block refreshed every 3 s in a background thread: device online +
  forward state (adb), systemd unit state, and the monitor's control-socket
  status (`_query_monitor()` → `status` → `device=X forward=Y
  audio_seconds=N [name=<model>]`; recv buffer 256 bytes so `name=` is not
  truncated), applied with `GLib.idle_add` (adb/socket never ran on the Gtk
  main thread). The **Device** row prefers the monitor's already-resolved
  `name=` (regex `name=([^\n\r]+)` — the model string may contain spaces);
  that chain probes `ro.product.marketname` first, so it shows user-facing
  names like "Redmi A5" instead of the raw `ro.product.model` code
  ("25028RN03A"), and the monitor's per-serial cache keeps probing to
  one-per-connect. Only while the monitor is not running (no `name=` in the
  answer) does the app do its own `adb shell getprop` — again marketname
  first, then model. It shows the model name when connected and known, else
  connected/disconnected; the error row
  is visible only while a poll error is present.
- The window **cannot stream audio itself**; it is a status + control surface
  only. The background service is the single audio pump (the phone serves one
  client at a time, so two pumps would fight over the client slot).
- Buttons: the Start/Stop pair (`systemctl --user`), and the Device group
  rows (Install APK runs the CLI's `install-apk` asynchronously; Build APK
  runs `micsource-build` (Gradle via the managed JDK/SDK), then, on success,
  automatically runs `install-apk`; each phase notifies). Start/Stop are
  enabled/disabled from the polled service state.
- Monitoring row text: `on — phone audio is streaming` (monitor answers and
  the device is connected), `on — waiting for the phone` (monitor answers,
  device away), `starting…` (service active, monitor not yet up), `off`.
  The `audio_seconds` counter still exists in the CLI `status` output for
  debugging but is intentionally not shown in the window.
- Crash logging: `_log_crash()` appends tracebacks to
  `~/.local/share/micsource/gui.log`; `main()` wraps `run()` and
  `_install_excepthook()` captures exceptions raised inside GLib callbacks
  (which PyGObject would otherwise print only to stderr, invisible from the
  app drawer).
- Desktop notifications: `Gio.Notification` via `send_notification` with a
  `notify-send` fallback. Connection/disconnect transitions are announced
  (the first status check is silent).
- Activity log: `Gtk.TextView` (read-only) appended on the main thread.
- `micsource-gui` (bash, the `.desktop` `Exec`): verifies `micsource-app.py`
  exists and that Python can require **Gtk 4.0 + Adw 1** (introspection
  check); otherwise it sends a `notify-send` error naming the missing stack
  (e.g. `python3-gi gir1.2-gtk-4.0 gir1.2-adw-1`) and exits 1 — so a
  broken install never fails silently. When the app itself fails to start
  (no terminal attached — app drawer launch), the wrapper runs it
  supervised: output is appended to `~/.local/share/micsource/gui.log`,
  a notification points to that file, and the same text goes to stderr.
  From an interactive terminal the wrapper `exec`s the app directly
  (full passthrough).

## Build environment (`build-env/`) and build helper (`micsource-build`)

- `step_build_env` installs, on request, a portable JDK 17 (Temurin tarball)
  and Android cmdline-tools into `~/.local/share/micsource/build-env/`
  (`jdk/`, `android-sdk/`), runs `sdkmanager` for platform-tools,
  `platforms;android-34`, `build-tools;34.0.0`, and writes
  `build-env.path` (sourced shell fragment with `JAVA_HOME`/`ANDROID_HOME`).
  It also writes `sdk.dir` into the project's `local.properties` (only when
  absent). A system JDK/SDK takes precedence when already configured.
- `micsource-build` (copied from `assets/micsource-build`) resolves
  `PROJECT_ROOT` from `~/.local/share/micsource/project.path` (written by
  `step_assets`) instead of hardcoding a path; a missing/empty file fails with
  "project.path missing — re-run linux-install/install.sh from the project
  checkout". It sources `build-env.path`, picks `assembleRelease` with
  `keystore.properties` / `assembleDebug` otherwise, runs `./gradlew`
  `--no-daemon`, then stages the first found output APK to
  `micsource-release.apk` and writes `apk.path`.
- Uninstaller data-dir markers include `build-env.path`; uninstalling removes
  the whole `build-env/` tree (JDK + SDK, ~1.5 GB) with the data dir.

## Tray script (`micsource-tray.py`)

**Dormant issue (not current work):** the user reported that the tray icon
appears but clicking it opens no menu. Do not investigate, test, or plan work
for this issue unless the user explicitly brings it back. See
`docs/superpowers/plans/2026-11-03-pure-dbus-tray.md`.

- Installed from `linux-install/assets/micsource-tray.py`: the repo asset is
  the source of truth, the data-dir copy is an output.
- Uses PyGObject Gio/GLib to export `org.kde.StatusNotifierItem` at
  `/StatusNotifierItem` and `com.canonical.dbusmenu` at
  `/StatusNotifierItem/menus/micsource`; it has no Gtk 3/AppIndicator client
  dependency. The item registers its unique session-bus name with
  `org.kde.StatusNotifierWatcher`. If no watcher owns that name, it logs to
  `~/.local/share/micsource/tray.log` and exits 1.
- Watches `NameOwnerChanged` and registers again when the watcher restarts.
  Menu layout and SNI property models are pure Python functions covered by
  `linux-install/tests/test_tray_model.py`; D-Bus callbacks serve GetLayout,
  GetGroupProperties, GetProperty, Event, EventGroup and AboutToShow methods.
- Icon: `micsource` (installed SVG) with fallback `audio-input-microphone`;
  the tooltip also carries status text.
- The tray is **opt-in**: `install.sh --with-tray` writes the XDG autostart
  entry at `~/.config/autostart/micsource-tray.desktop`. The Preferences
  toggle probes for a live StatusNotifier watcher in a subprocess through
  `_tray_watcher_ok()` before enabling it; GNOME needs its AppIndicator shell
  extension for a watcher/display area. The tray never falls back by opening
  a second control window.
- Menu: Status (read-only), Start Service, Stop Service (both spawn
  `[CLI_PATH, "start"|"stop"]` — `CLI_PATH` = the data-dir CLI, so the CLI's
  systemd/no-systemd logic is reused), Open Control Window (spawns
  `micsource-app.py`), Open Config Folder (plain `xdg-open`), Quit.
  Quitting the tray does not stop the service.
- Status polling runs in a **background thread** (subprocess adb calls are
  never made on the GLib main loop); results are applied via `GLib.idle_add`.
  The icon and menu show connected/disconnected state.
- The tray has **no audio pump** — no `_vmic_*`, `_pump` or `paplay` code at
  all; monitoring is the background service's job.
- Reads `adb_path` / `serial` / `host_socket_name` from `config.ini`; falls
  back to `adb.path` then `adb` on PATH. All tray ADB requests use the
  `micsource_adb.py` argv builder and configured private server port; no menu
  behavior is changed by this routing.

## CLI dispatcher (`micsource`)

Copied from `linux-install/assets/micsource` into the data dir and symlinked to
`~/.local/bin/micsource`.

Commands: `start`, `stop`, `status`, `run`, `tray`, `window`, `build-apk`,
`install-apk`, `devices`, `device-select SERIAL`, `wireless-pair IP:PORT`,
`wireless-pair-qr`, `wireless-connect IP:PORT`,
`wireless-disconnect [IP:PORT]`, `wireless-discover`, `config`, `help`
(unknown commands exit 2 with usage on stderr).

- Defines its own `info`/`warn`/`err`/`ask`/`confirm` helpers (see the fixed
  bugs below) — `micsource stop`'s SIGKILL path and `install-apk`'s
  signature-conflict recovery prompt call `warn`/`ask` and used to die with
  `command not found` (exit 127).
- `resolve_adb()` precedence: `adb_path` from `config.ini` → `adb.path` file →
  bundled `adb-bundle/platform-tools/adb` → `adb` on PATH. Every CLI request
  also passes `-P <server_port>` (default 5038) through `adb_run()`.
- `status` queries the control socket (`micsource.sock`) with the same
  `status` protocol as the monitor (`device=X forward=Y audio_seconds=N
  [name=<model>]`, recv buffer 256 bytes so the longer line is not
  truncated), then reports the systemd unit state, `adb get-state`, and
  whether `localabstract:micsource` appears in `adb forward --list`.
- `run` execs `python3 micsource-monitor.py --run`, the monitor's foreground
  forwarding mode (connect → stream to paplay/aplay until Ctrl+C).
- `install-apk` reinstalls the staged APK, launches `MainActivity`, and
  re-establishes the `localabstract:micsource -> localabstract:audiosource`
  forward. It first verifies signature integrity with `micsource-apk-verify`;
  this does not pin or authenticate a particular signer identity.
- `devices` runs `adb devices -l` through `adb_run_all` (isolated port);
  `device-select SERIAL` validates the serial is an authorized online device
  and persists it as `[device] serial` (`none` clears it; see
  "ADB port ownership and device selection").
- `wireless-pair IP:PORT` validates the endpoint, then prompts for the
  six-digit code with a **masked, non-echoing** read on a TTY (stdin when
  piped), rejects anything that is not exactly six digits before invoking
  adb, and pipes the code to `adb pair` **via stdin** — it never appears in
  argv, logs, config, or shell history — and is `unset` afterwards.
- `wireless-connect IP:PORT` runs `adb connect`, persists the connected
  endpoint as the selected serial, then (re)creates the
  `localabstract:micsource -> localabstract:audiosource` forward.
  `wireless-disconnect [IP:PORT]` drops the connection, clears the selected
  serial when it matches the endpoint, removes the forward, and restarts an
  active monitor so audio tears down cleanly. `wireless-discover` prints
  `adb mdns services` (already-paired devices; manual entry always works).
- `wireless-pair-qr` generates a single-use `WIFI:T:ADB;S:studio-<random>;P:…;;`
  payload (via `micsource_pairing.py`), renders it as a terminal QR (vendored
  `segno`), then polls `adb mdns services` for the phone's
  `_adb-tls-pairing._tcp` instance matching the generated service name, pipes
  the password to `adb pair` on **stdin** (never argv/logs), and connects the
  separate `_adb-tls-connect._tcp` endpoint. If no pairing service appears it
  prints the manual `wireless-pair`/`wireless-connect` fallback and exits 0; a
  failed pair leaves any existing serial/forward untouched. `MICSOURCE_PAIR_SERVICE_NAME`/`MICSOURCE_PAIR_PASSWORD` env vars let the GUI reuse the same
  material it rendered (test-only determinism hooks; unset in production).
- The control window (`micsource-app.py`) is a **state-driven connection
  flow**: a primary **Connect Phone** button renders the pairing QR in-window
  (segno → GdkPixbuf → `Gtk.Picture`, memory only) and drives
  `wireless-pair-qr`; the connection row advances idle → pairing → connected /
  error with a **Cancel** control. **Manual setup** is a secondary expander with
  the **Pair** (address + hidden code), **Connect**, **Discover**, and
  **Disconnect** rows; the Device group has an `Adw.ComboRow` (**Connected
  device** — selecting a row applies it, long serials ellipsize instead of
  widening the window) plus **Refresh devices**. All rows shell out to this CLI
  (the QR flow passes the secret via `extra_env`).

## Monitor service (`micsource-monitor.py`)

- Runs as the user under systemd; no root required.
- Main loop every 5 s: if the device is online, ensure the forward exists,
  call `start_audio()` unconditionally and then `_route_guard()`; when the
  device goes offline, call `stop_audio()` (full teardown of players *and*
  virtual-mic modules, so `phone-mic`/`phone-out` disappear promptly).
  `start_device_service()` launches `MainActivity` with `--ez start true`;
  the activity calls `RecordService.start(this)` on the activity
  (`MainActivity.wantsStart(requested, micGranted)`). This is the only
  working auto-start path: `am start-foreground-service`/`start-service` on
  the non-exported `RecordService` fails with *Requires permission not
  exported from uid …*, and the foreground notification can exist while
  `RecordThread` never binds `localabstract:audiosource`.
- `_route_guard()`: defense against the audio policy re-routing our paplay
  streams. PipeWire (1.6.8) was observed moving the `--device=phone-out`
  stream onto the desktop's default speakers via module-stream-restore /
  WirePlumber, which left `phone-mic` silent (stdin pipe fills, pump drops
  chunks) and leaked the phone audio to the physical speakers — the actual
  cause behind "no voice activity in GNOME Settings / dead volume slider"
  reports. The guard maps each live player PID to its
  `pactl list sink-inputs` entry; if the stream sits on a sink other than
  `phone-out` it repairs the routing with `pactl move-sink-input`
  (logged). Runs every loop tick; belt-and-braces beside the stream lock.
- Player environment (`_PLAYER_ENV`): spawned players get
  `PULSE_PROP` = `media.role=MicSource node.dont-move=true
  node.dont-fallback=true` so the stream keeps its own identity and is
  never re-routed or default-sink-fallbacked (verified honored by
  PipeWire 1.6.8: the props appear on the sink-input).
- Player argv gained `--latency=200`: default pw-cat buffering was ~4 s
  (`pulse.attr.tlength=176400 prebuf=174638`), which made the virtual mic
  go live only long after the service started; with the flag the stream
  runs at 5.3 ms quanta (`tlength=1416 prebuf=946`). Starting the app on the device is rate-limited to once per
  ~30 seconds (previously it spammed `am start` every 5 s while offline).
- **Desktop notifications:** `_notify_transition()` tracks the previous
  `(online, forwarded)` state and runs `notify-send` only when the state
  changes (e.g. "Device connected — forwarding audio." / "Device
  disconnected."). The first check after startup is silent; notifications are
  best-effort and never crash the monitor.
- **The monitor is the only owner of the audio pump.** It keeps the
  `_vmic_*` helpers, the `paplay` children and the pump thread; the app
  window and tray were fully stripped of any streaming code. With the
  default config it spawns exactly one `paplay --device=phone-out` child
  (the virtual-mic chain); a second plain `paplay` (speakers) appears only
  when `play_to_speakers = true`. There is no pause/resume protocol any
  more — earlier revisions let the window/tray pause the monitor while they
  streamed "for testing"; that whole path is removed.
- Audio playback (plain `paplay`; the old `aplay`/`pactl play -` fallbacks
  were removed): `pw-cat` needs **no** stdin-file token (`-` breaks it);
  player stdin is set `O_NONBLOCK`.
- **Bounded player queue (latency governor).** Each player stdin is a pipe
  resized to `PLAYER_PIPE_BYTES` (16 KB ≈ 186 ms of s16le 44.1 kHz mono).
  The kernel pipe used to be the unbounded queue: after a Wi-Fi burst it
  held 51,576 bytes ≈ 585 ms, and because the phone's capture rate equals
  the playback rate the backlog never drained — the audible "delay that
  never goes away" bug. `_pump` now checks `_pipe_occupancy` (FIONREAD)
  before writing, `_write_player` writes only the even-aligned prefix that
  fits, and surplus bytes are dropped (`_note_dropped`) instead of queued.
  Dropping whole even-aligned chunks keeps stereo/s16 sample alignment.
  Budget is measured: 4 KB over-dropped (~5.8%); 16 KB gave **0.22 % drops
  and a 147 ms peak queue** over 120 s of Wi-Fi streaming.
- **Dead-player recovery:** `_live_players` filters exited players each
  loop; when every player has died, `start_audio()` respawns the chain and
  `_pump(epoch)` (epoch-guarded by `_pump_epoch`) pauses instead of piping
  into a corpse. Verified live by killing `paplay`: a new player appeared
  within 8 s, `audio_seconds` kept growing and the journal logged
  `no live audio players; pausing pump`.
- Known PipeWire quirk: capturing directly from `phone-out.monitor` with
  `parecord` may deliver zeros even while the chain is healthy — the
  remap-source consumes the sink node internally. `phone-mic` itself is
  the ground truth for testing (apps and meters read it, not the sink
  monitor).
- Exposes a control Unix socket at `~/.local/share/micsource/micsource.sock`
  (mode 600) accepting commands: `status` → `device=1 forward=1
  audio_seconds=N dropped_seconds=M name=<model>` (N = seconds of phone
  audio received from the device, including the small share later dropped;
  M = whole seconds discarded by the latency governor; both come from byte
  counters, no raw-byte fields are exposed;
  the `name=` field is appended only while the device is online and the
  model is known);
  `level` → smoothed input level `0.000–1.000` for the app's visualizer
  (see below); `restart`. Socket
  creation/unlink failures are caught and logged instead of crashing, and
  stale sockets are removed both at startup and shutdown.
- Device-name reporting (for the pill subtitle and the app's Device row):
  `device_name()` probes `ro.product.marketname` → `ro.product.model` →
  `ro.product.vendor.model` → `ro.product.brand` via `adb shell getprop`
  (marketname is the human model string on Pixel-type devices; other
  devices skip straight to model). Results are cached per serial in a
  `STATE` dict and the cache is reset when a new serial is seen, so a
  reconnect re-probes; an empty result is not cached. One probe per
  connect, not per status query.
- Live level metering (for the control window's visualizer): `_update_level()`
  folds each pumped s16le chunk (array + math, dBFS −60…−15 → 0..1) with a
  fast-attack/slow-release EMA (0.45/0.15) under `_level_lock`;
  `_current_level()` decays the value after 0.5 s idle, so the meter falls
  toward zero when the phone stops streaming. Called from the pump loop
  right after `_pcm_bytes += len(data)`.
- `--run` foreground mode (used by the CLI's `micsource run`): sets up the
  forward, spawns the pump/player, and streams until Ctrl+C; skips the
  control socket and monitor loop entirely.

## ADB port ownership and device selection

**Port ownership.** All MicSource ADB traffic goes through one isolated
local server port: `[adb] server_port` in `config.ini`, default **5038**;
`5037` is reserved for the user's system ADB server and MicSource never
binds or kills it. `adb_run()` (one-request path) prefixes every invocation
with `-P <port>` and the selected `-s <serial>`; `adb_run_all()` (multi-
device path: `devices`, `pair`, `connect`, `disconnect`, `mdns`) uses `-P`
without `-s`. The system default port is rejected by validation
(`test_adb_routing.py`), a busy port fails with a message naming the
MicSource port (never a silent fallback to 5037), and the server binds
loopback only. Coexistence is by design: MicSource's server and the system
server run side by side on different ports.

**Bundled adb stays private.** `step_adb` records the selected absolute adb
path in `~/.local/share/micsource/adb.path`; the bundle lives under
`~/.local/share/micsource/adb-bundle/`. MicSource never creates a bare
`~/.local/bin/adb` link anymore (a legacy MicSource-owned one is removed on
upgrade; a foreign link/file is preserved untouched), never changes global
`PATH`, packages, or system services.

**Selected serial flow.** `[device] serial` in `config.ini` is the single
source of truth. `resolve_device_serial()` reads it (empty = ADB's
single-device default); `write_device_serial()` rewrites the `[device]`
section in place. Writers: `device-select` (validated against
`adb devices -l`, `none` clears) and `wireless-connect` (persists the
connected endpoint); `wireless-disconnect` clears it when it matches the
dropped endpoint. `adb_run()` appends `-s <serial>` to every request, so
status, forward, install, and monitoring all target the selected device.
Tests: `test_wireless_cli.py` (selection + forward over the stubbed adb).

**Package-ID compatibility.** The Android `applicationId`/namespace
(`fr.dzx.audiosource`) and the device socket name (`audiosource`) are
deliberately unchanged while the visible product name is **MicSource**: the
host launches, installs, and forwards against these identifiers, and
changing the package ID makes Android treat the app as a different one (no
in-place update). Renaming the package is a separate migration touching
install scripts, monitor, tray, GUI, config template, and docs together.

## Config file (`config.ini`)

INI format with sections `[general]`, `[adb]`, `[device]`, `[socket]`,
`[audio]`. Keys: `app_name`, `android_package`, `adb_path`, `server_port`, `serial`,
`host_socket_name` (default `micsource`), `device_socket_name` (default
`audiosource`), `backend`, `[audio] play_to_speakers` (default `false` —
no speaker playback unless the user opts in), `[audio] virtual_mic`
(default `true`). Mode 600 (user-readable only). Parsed
with `configparser` in all three scripts; booleans are read with the
`_cfg_bool()` helper (accepts `true/false/yes/no/1/0/off`, missing keys fall
back to the default).

## Virtual microphone (`phone-mic`)

Owned by the monitor only (the sole pump; `_vmic_*` helpers exist in
`micsource-monitor.py` — the app/tray copies were removed):

- **Design:** PipeWire's PulseAudio compat layer registers `module-pipe-source`
  but never reads the FIFO (the source stays silent — verified: captures from
  it deliver pure zeros), so the classic FIFO recipe does not work on
  PipeWire. Instead the virtual source is built from a `module-null-sink`
  (`phone-out`, desc `MicSource-phone-sink`) **plus** `module-remap-source`
  (`master=phone-out.monitor` → source `phone-mic`, desc
  `MicSource-phone-mic`). The pump plays the phone stream into `phone-out`
  with a dedicated `paplay --device=phone-out` child; apps capture from
  `phone-mic` (mono; PipeWire resamples as needed). Verified working
  end-to-end on PipeWire 1.6.8.
- Speaker playback is a separate plain `paplay` child on the default device,
  spawned only when `play_to_speakers = true` (**off by default**). Both children read raw s16le
  44.1 kHz mono PCM on stdin; `pw-cat` needs **no** stdin token (a `-` file
  argument breaks it — plain stdin works natively). Children spawn with
  `stdin=PIPE` set `O_NONBLOCK` (`_set_stdin_nonblocking`) and the pump drops
  chunks on full pipes, so a wedged player can never stall the pump.
- `_vmic_start` takes ownership: leftover `phone-out`/`phone-mic` owner
  modules from an earlier run/kill are unloaded first
  (`_vmic_cleanup_leftovers`), then the chain is recreated.
- `_vmic_stop()` (from `stop_audio()`) unloads both modules — the sources
  exist only while monitoring runs. The monitor installs a SIGTERM/SIGINT
  handler (`_catch` in `main()`) so `systemctl stop`, `micsource stop` or a
  manual kill still performs the unload.
- If the remap step fails (e.g. PulseAudio without `module-remap-source`),
  apps can pick "Monitor of MicSource-phone-sink" directly as input.

## Stall recovery

If the forward exists but `_pcm_bytes` does not grow for ~20 s while the
device is online, the monitor force-stops and relaunches the phone app
(`am force-stop` + `am start` in `start_device_service()`; also done by the
installer and `install-apk` after every APK install, because an APK
replacement leaves the previous recording pipeline wedged).

## Uninstaller (`uninstall.sh`)

- Sources `common.sh` (its duplicated helper/path block is gone); accepts
  `-h/--help` and rejects unknown flags with exit 2. The section-6 header
  (stream-routing lock, autostart entry, GNOME extension) is labelled
  correctly.
- Refuses to run as root; stops and disables the `micsource`
  systemd user service (if systemd available).
- Without systemd, best-effort `pkill -f` on the exact monitor script path
  (never a generic name).
- Removes: systemd unit, desktop file, hicolor icon, control socket, GNOME
  extension dir, config dir, data dir. The adb bundle living inside the data
  dir is removed only when the user confirms; declining moves the bundle (and
  only it) aside to a temporary dir, removes the data dir, then restores it.
- **Ownership guards:** `rm -rf` targets are only deleted when they contain
  MicSource's own marker files (`config.ini` for the config dir;
  `adb.path` / `apk.path` / `project.path` / `micsource.sock` / the
  `micsource` CLI / the installed window, tray and monitor scripts /
  `adb-bundle` for the data dir; `metadata.json` for the extension).
  A directory that happens to share the name is warned about and left
  untouched.
- Removes the CLI symlink `~/.local/bin/micsource` only when it points at the
  data-dir CLI; a symlink pointing elsewhere or a regular file there is left
  in place.
- Does NOT touch the Android device, system packages, or a package-manager
  installed adb.
- Idempotent and safe to run multiple times (verified in a sandboxed HOME).

## Portability notes

- `~/.local/bin` is commonly on PATH (most distro default `.profile`); the
  installer detects and warns when it is not, and users may need
  `export PATH="$HOME/.local/bin:$PATH"`.
- Tray support uses the standard StatusNotifierItem/dbusmenu protocols and
  requires `PyGObject` Gio/GLib plus a session-bus watcher. GNOME has no
  built-in StatusNotifier area and needs its AppIndicator extension; the
  MicSource GNOME tile is the alternative. The micsource-tile extension is an
  ES module for GNOME Shell 47+.
- `systemctl --user` is required for the background service; without it the
  unit file is still installed but not activated.
- `paplay` required for audio; without it the install succeeds but playback
  is disabled (logged). The `aplay` fallback was removed (it cannot target
  the virtual-mic null-sink).
- Abstract Unix sockets (`b"\0name"`) are Linux-specific; this suite targets
  Linux only.
- The GNOME tile extension is an ES-module extension (GNOME Shell 47+,
  quick settings pill, verified on Shell 51); legacy-`imports` extensions (GNOME 40–44) fail on
  modern Shell. GNOME has no native tray without the appindicator extension —
  the tile replaces the tray there.

## Installer refactor (asset-copy model, 2026-11-07)

- Payloads moved out of install.sh's embedded programs into
  `linux-install/assets/` (real files, lintable and testable). install.sh
  shrank from ~3,460 lines to ~720 lines of orchestration; `common.sh` holds
  the shared helpers and paths.
- Honest reporting replaced `|| true` on every step: each step records
  ok/skipped/failed, a summary is printed, and the installer exits 1 iff a
  required step failed. `step_device` reports the real forward result; the
  GNOME extension installs only on a detected GNOME desktop.
- `--no-device` skips adb setup and all device probing/install/forwarding,
  allowing host-side installation without invoking adb.
- APK installs are checked with Android SDK `apksigner`; the installer step
  and CLI share the same verifier asset.
- The platform-tools 37.0.1 archive is pinned and checked against SHA-256 and
  Google's SDK metadata SHA-1 before extraction.
- `fetch()` + `mktemp` scratch dirs + `EXIT` trap replaced three copy-pasted
  curl/wget blocks and fixed-name temp files; strict argument parsing rejects
  unknown flags (exit 2) in both scripts; `uninstall.sh` gained `--help`.
- `linux-install/tests/test_install_sandbox.sh` (20 cases) drives install and
  uninstall in a fake `$HOME` with stub `adb`/`systemctl`/`gnome-extensions`
  ahead of PATH; it covers strict args, the python3 preflight, the required-
  vs-optional exit-code rule, download-failure cleanup, non-GNOME skip, the
  install→uninstall round trip, idempotency, and the ownership guards.
- **Bug fix 1:** the formerly generated CLI defined only `info()`/`err()`,
  but `micsource stop`'s SIGKILL path and `install-apk`'s signature-conflict
  recovery called `warn`/`ask` — those paths died with `command not found`
  (exit 127). The CLI asset now ships `warn`/`ask`/`confirm`.
- **Bug fix 2:** the formerly generated `micsource-build` hardcoded
  `PROJECT_ROOT=/home/hasan/Projects/VIBE/micsource` inside a quoted
  here-document (so it never expanded). It now reads
  `~/.local/share/micsource/project.path`, written by `step_assets`, and
  fails with a clear re-run message when it is missing.

## Added in this revision

- Device-name display: the monitor probes the phone's model name
  (`ro.product.marketname` → `ro.product.model` → …, cached per serial) and
  reports it as `name=<model>` in the `status` control-socket response; the
  pill subtitle prefers the model name ("Service — off" / model /
  "Disconnected" / "starting…"), the pills' menu Device row and the
  control window's Device row show the model (the app parses `name=` out of
  the monitor answer with a 256-byte recv and only falls back to its own
  marketname/model getprop while the monitor is down), and the CLI status
  passthrough uses a 256-byte recv buffer.
- `micsource` CLI dispatcher (`step_cli`): start/stop/status/run/tray/
  install-apk/config/help, with `~/.local/bin` symlink and PATH detection.
- Monitor gained a `--run` foreground mode backing the CLI's `run` command.
- `install.sh` no longer overwrites an existing `~/.config/micsource/
  config.ini` on re-runs (user edits survive; delete the file to regenerate).

## Audit findings fixed in this revision

The following defects were present in the previous version and are fixed:

1. `micsource-tray.py` `_pump_socket`: two `sock.connect()` calls, the first
   built from a nonsensical expression — the second connect on an
   already-connected socket always raised, so audio could never play. Now a
   single clean `sock.connect(b"\0" + name)`.
2. Broken `pactl play -` fallback (no such subcommand) replaced by
   `aplay -t raw -f S16_LE -r 44100 -c 1 -`.
3. Removed unreliable `--device=@DEFAULT_SINK@` from the `paplay` command.
4. Tray "Install adb" menu item ran `install.sh` through `sys.executable`
   (python) — item removed; config-folder item now uses `xdg-open` (the
   previous `gtk-launch` invocation misused a path argument).
5. GNOME `extension.js`: `GLib.spawn_command_line_async` was given a
   `&&`/`||` shell chain although GLib does not spawn a shell — replaced with
   a sync `is-active` check plus async start/stop. `prefs.js` now imports
   `St`. The panel button uses the proper `Main.panel.addToStatusArea` API
   instead of inserting into `quickSettingsMenu.box`.
6. Tray status polling no longer runs adb subprocesses on the Gtk main
   thread (it could freeze the UI for seconds) — moved to a worker thread.
7. Monitor no longer calls `am start` every 5 s while the device is offline
   (rate-limited to ~30 s).
8. Control socket `os.unlink` is now guarded (try/except) at start and at
   shutdown; socket renamed to `micsource.sock`.
9. `step_desktop` no longer copies a PNG under an `.svg` filename; falls back
   to a themed icon instead.
10. `step_adb` cleans up partial downloads and returns cleanly on curl/wget/
    unzip failure instead of aborting the whole installer mid-way.
11. `step_apk` looks for the real gradle output name (`app-release.apk`). It
    now attempts the build instead of skipping: `assembleRelease` with
    `keystore.properties`, otherwise `assembleDebug` (signing made optional in
    `app/build.gradle`; the debug keystore signs the APK). Warns when the
    Android SDK is unconfigured and prints a clear java/SDK hint on failure.
12. Generated tray/monitor scripts now live in `~/.local/share/micsource/`
    (matching the docs) instead of inside the git repo.
13. `uninstall.sh` gained ownership guards before every `rm -rf` and a
    best-effort monitor kill when systemd is absent.
14. Removed unused helpers (`ICON_SIZE`, `wait_for_enter`, `need_tool`).

## Safety / audit checklist

- [x] Installer refuses to run as root.
- [x] All writes are under `~/.local` and `~/.config` (user space only),
  except `${PROJECT_ROOT}/local.properties`, which `step_build_env` creates
  when it installs the portable SDK (writes only if absent; it is the
  checkout's gitignored Android SDK pointer).
- [x] No system package installation without explicit user confirmation.
- [x] adb bundle download is over HTTPS from `dl.google.com` and verified
  against pinned SHA-256 and Google SDK metadata SHA-1 before extraction.
- [x] Every `rm -rf` in the uninstaller is guarded by an ownership check.
- [x] Config file is mode 600; control socket is mode 600.
- [x] Idempotent install and uninstall (verified in a sandboxed HOME).
- [x] Only changes to the Android device are installing the app package and
  an `adb forward` of our own host socket name.
- [x] No destructive commands found in the current scripts (`rm -f` targets are
  explicit file paths; all `rm -rf` targets are guarded variables, never
  user-controlled).
- [x] The payload source of truth is `linux-install/assets/`; deployed copies
  under `~/.local/share/micsource/` are outputs overwritten on re-install (no
  edit-deployed-then-sync workflow, no embedded payload programs in the
  install path except the small variable-expanding templates).
- [x] All shell code (`install.sh`, `uninstall.sh`, `common.sh`, the shell
  assets, and the sandbox test) is `shellcheck`-clean with zero warnings and
  `shfmt`-formatted (verified during the refactor); Python assets pass
  `py_compile`; the GNOME JS assets pass `node --check`.
- [x] `step_sanity` enforces a `python3` preflight (plus Linux and `$HOME`)
  before anything is installed.
- [x] Honest exit codes: every step records ok/skipped/failed, the summary
  lists them, and the installer exits 1 iff a required step failed (it used to
  print "install complete" and exit 0 unconditionally).
- [x] Sandbox-verified: `linux-install/tests/test_install_sandbox.sh` (16
  cases) runs install + uninstall against a fake `$HOME` with stubbed
  `adb`/`systemctl`/`gnome-extensions` first on `PATH`.
- [x] No-device-traffic guarantees: the sandbox stubs `adb` (offline for
  `get-state`) and PATH-scopes every run, so tests never touch a connected
  phone; the installer itself only installs/forwards when a device is already
  online.
- APK signature verification confirms integrity with `apksigner`; it does not
  establish that a signer is MicSource's trusted publisher.

## Suggested improvements

- PipeWire >= 1.6 stream policy: the installer writes
  `~/.config/pipewire/pipewire-pulse.conf.d/10-micsource-stream-lock.conf`
  (stream rule: any stream with `target.object = "phone-out"` receives
  `node.dont-move` / `node.dont-fallback`) and best-effort restarts
  `pipewire-pulse` to apply it; the monitor's route guard additionally
  self-repairs routing every ~5 s.
