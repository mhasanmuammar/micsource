# GNOME-Adaptive MicSource UI and QR Pairing Plan

**Status:** Implemented (2026-11-29) in five commits — QR contract helper,
`wireless-pair-qr` workflow, state-driven connection window, adaptive layout +
Android guidance, tests + docs. On-device interoperability validation and the
visual/keyboard/high-contrast window checks remain **manual** (no unpaired
device or display was available in the implementation environment); the
code-level contract is pinned by `test_pairing.py` and `test_pairing_cli.py`.

## Goal and scope

Make first-time Wi-Fi setup easier by pairing through a QR code shown by the
Linux host and scanned from Android's Wireless debugging settings. Simplify the
MicSource host window around device status and the next useful action, use
libadwaita's semantic and adaptive widgets where appropriate, and follow the
GNOME Human Interface Guidelines (HIG). Adjust the Android app only for the
pairing instructions and any verified system-settings handoff it needs.

The host remains GTK 4/libadwaita. Preserve USB, existing CLI commands, the
isolated MicSource ADB server (default port 5038), multi-device selection, and
the current audio-forward behavior. Pairing is initiated by the user and
authorized on the phone; MicSource must not weaken Android's trust prompts.

## Current implementation

- `linux-install/assets/micsource-app.py` is the source of truth for the
  host window. It currently presents status, service control, device
  selection, a collapsed Wireless debugging group with separate pairing and
  connection addresses/code, discovery/disconnect actions, and APK install.
  It uses `Adw.ToolbarView`, `Adw.PreferencesGroup`/`ActionRow`, and
  `Adw.Clamp`; fields and actions are spread across a long scrolling page.
- `linux-install/assets/micsource` implements `wireless-pair` and
  `wireless-connect`. Pairing accepts the temporary code on stdin, then
  discovers and connects to the separate endpoint when possible.
- `app/src/main/java/fr/dzx/audiosource/MainActivity.java` is a native Android
  activity with service status and Start/Stop controls plus Wireless debugging
  instructions and a Developer options shortcut. Android's system settings,
  not MicSource, currently own the pairing flow.
- `linux-install/docs/USER.md`, `linux-install/README.md`, and
  `linux-install/docs/AGENT.md` document the manual two-endpoint workflow.

## Design direction

- Put the connected-device state and the primary action first. Make
  disconnected, pairing, connecting, connected, and error states explicit;
  present one clear next action per state.
- Make “Connect phone” a short progressive-disclosure flow: explain
  Android-version and same-network requirements, show the QR and scan
  instructions only during pairing, then automatically discover/connect and
  establish the audio forward when ADB reports a paired device.
- Keep manual pairing-code entry and manual connect-address entry as
  accessible fallbacks when QR scanning or mDNS is unavailable. Keep device
  selection and advanced audio/startup preferences available without
  competing with first-run setup.
- Use GNOME-native patterns: `Adw.StatusPage` for a meaningful empty/setup
  state where suitable; grouped `Adw.ActionRow`/entry-row patterns for
  settings and device properties; `Adw.Clamp` for readable content width; and
  `Adw.Breakpoint` only where available space requires a structural change.
  Prefer the project's existing compatibility conventions over raising the
  minimum libadwaita version without need.
- Design from narrow available widths upward. Keep a single readable
  connection flow at narrow widths; use additional columns or persistent
  secondary content only when the window has room. Do not branch on device
  model or assume the window is maximized. Keep all actions available after
  resizing.
- Keep the Android screen focused on microphone permission, streaming state,
  and Start/Stop. Explain that QR scanning occurs in Android's Wireless
  debugging settings; do not add a redundant in-app camera scanner unless the
  platform's supported pairing flow requires it.

## Implementation plan

### 1. Confirm the QR pairing contract

- Verify the supported Android versions, exact Android Settings scanning
  flow, and QR payload/handshake expected by Android's wireless debugging
  pairing implementation.
- Determine whether a supported, documented ADB/platform interface can create
  the host QR and complete pairing through MicSource's isolated ADB server.
- Build a minimal throwaway interoperability proof with an unpaired Android
  device before designing the production flow. Test authorization, expiration,
  and the transition from pairing to the separate connect endpoint.
- Do not invent a QR payload, expose a workstation private key, or depend on
  an undocumented/private protocol. If no supported mechanism exists, stop
  before implementation and return with the closest supported alternative;
  retain the current manual code flow meanwhile.

### 2. Add a testable pairing workflow

- Encapsulate QR payload creation/display and pairing state transitions behind
  a small host-side helper, keeping ADB execution in the existing CLI layer.
- Keep short-lived pairing material in memory only. Do not put codes, pairing
  secrets, or private-key material in arguments, config, logs, notifications,
  persistent QR images, or crash output.
- On successful pairing, discover the phone's separate connect endpoint,
  connect it, persist only the selected ADB serial, and establish the
  `localabstract:micsource` → `localabstract:audiosource` forward. On missing
  mDNS, show the manual connection fallback.
- Preserve `wireless-pair`, `wireless-connect`, `wireless-discover`,
  `wireless-disconnect`, configured ADB port routing, and USB behavior.
  Errors and cancellation must leave the existing connection usable.

### 3. Simplify the host window

- Replace the current long collection of parallel wireless fields and buttons
  with a state-driven connection flow and a compact connected-device/status
  view.
- Keep the primary service action and live audio/device status prominent.
  Move infrequent discovery, disconnect, manual endpoints, APK management,
  and advanced preferences to contextual or secondary surfaces rather than
  deleting those capabilities.
- Use appropriate libadwaita widgets, labels, accessible names, keyboard
  focus order, and non-blocking success/error feedback. Avoid clickable
  decorative rows, redundant buttons, and settings-style presentation for
  primary tasks.

### 4. Adapt layout and Android guidance

- Apply `Adw.Breakpoint` to actual width-driven structural changes (for
  example, moving secondary device details or actions), with graceful
  behavior on supported older libadwaita versions.
- Keep content clamped at desktop widths and scrollable at reduced heights;
  verify the GNOME-recommended 1024×600 desktop minimum and a narrow window
  representative of tiling/split-screen.
- Update Android Wireless debugging help and its Developer options shortcut
  to match the verified QR flow. Do not imply MicSource can enable debugging
  or silently approve pairing.

### 5. Tests, documentation, and device validation

- Add focused tests for QR payload/expiry handling (without logging secrets),
  state transitions, cancellation, successful pair→connect→forward, fallback
  when QR/mDNS is unavailable, and preservation of configured ADB routing.
- Add UI-state tests for empty, pairing, connecting, connected, failure, and
  narrow-layout behavior using existing project test conventions.
- Update `linux-install/docs/USER.md`, `linux-install/README.md`, and
  `linux-install/docs/AGENT.md` only after the supported flow is confirmed.
- Validate on a freshly unpaired Android 11+ device: QR pairing from Android
  Settings, user approval, successful connection/audio forwarding, timeout,
  cancellation, forgotten workstation/revoke, changed network, unavailable
  mDNS, and manual fallback. Confirm no secrets appear in logs or persistent
  files.
- Verify the host window with keyboard navigation, screen reader labels,
  high-contrast mode, resizing, and narrow/short layouts; run existing Linux
  tests and relevant Android tests.

## Acceptance criteria

- A first-time user can find the connection action, understand prerequisites,
  scan the host QR in Android Wireless debugging settings, approve pairing,
  and reach an active audio forward without manually transcribing both
  endpoints, when the platform supports this flow.
- Manual pairing and connection remain available when QR scanning or
  discovery is unavailable; existing CLI, USB, and multi-device behavior
  continues to work.
- Pairing secrets are ephemeral and absent from logs, arguments, and config.
- The host UI prioritizes status and the next action, remains usable at narrow
  and short window sizes, and uses GNOME/libadwaita patterns semantically.
- Android keeps system authorization in Android Settings and remains focused
  on microphone control and streaming state.

## References

- [GNOME HIG: Scaling & Adaptiveness](https://developer.gnome.org/hig/guidelines/adaptive.html)
- [GNOME HIG: Design patterns](https://developer.gnome.org/hig/patterns/)
- [Android: Connect to a device over Wi-Fi](https://developer.android.com/tools/adb#connect-to-a-device-over-wi-fi)
- [Android Studio: Run apps on a hardware device](https://developer.android.com/studio/run/device#wireless)
