# MicSource

MicSource turns an Android phone's microphone into a system input device on Linux. The phone streams audio to the computer over ADB (USB or Android 11+ Wireless debugging); Linux exposes it as a virtual microphone named **`phone-mic`** (shown as **MicSource (phone mic)** in app pickers). Speaker playback is optional and off by default.

MicSource is a fork of [AudioSource](https://github.com/gdzx/audiosource). The Android app keeps its original identifiers:

- Android package: `fr.dzx.audiosource`
- Device socket: `audiosource`
- Host socket: `micsource`

## Install on Linux (Flatpak — recommended)

MicSource's Flatpak is the recommended way to install the Linux desktop app. The manifest requires Flatpak 1.16.0 or newer, and `flatpak-builder` to build and install from this repository.

```bash
flatpak-builder --user --install --force-clean builddir flatpak/io.github.mhasanmuammar.MicSource.yml
flatpak run io.github.mhasanmuammar.MicSource
```

The first command builds and installs the app; the second launches it. Flatpak downloads the GNOME runtime and the app's bundled ADB as needed. The app uses the desktop audio socket and USB device access to connect to your phone. If USB ADB reports `no permissions`, install your distribution's standard Android udev rules; Flatpak's USB device access does not replace those rules.

> **Flathub:** The repository includes the Flatpak manifest and metadata. If MicSource is available in your Flathub remote, you can install it from your software center or with `flatpak install flathub io.github.mhasanmuammar.MicSource`. Otherwise, use the build-from-source commands above.

See [`flatpak/README.md`](flatpak/README.md) for bundle-building and Flatpak details.

## Install the Android app

On your phone, download the latest `micsource-*.apk` from [GitHub Releases](https://github.com/mhasanmuammar/micsource/releases/latest), install it, and grant microphone and notification permissions. If Android asks, allow your browser or file manager to install unknown apps.

Enable **Developer options** and **USB debugging**, connect the phone to the PC, and approve the debugging prompt. For Wi-Fi instead, use Android 11+ Wireless debugging; the phone and PC must be on the same network.

## Connect and use MicSource

1. Launch **MicSource** on Linux.
2. Connect the phone over USB and authorize ADB, or use **Connect Phone** in the app to pair over Wireless debugging.
3. Start monitoring from the app. The app shows device and streaming status.
4. Choose **MicSource (phone mic)** or **phone-mic** as the microphone in your browser, VoIP app, recorder, or other Linux application.

The `phone-mic` source exists while monitoring is active. Check for it with:

```bash
pactl list sources short | grep phone-mic
```

Phone audio is not played through the PC speakers by default. Enable speaker playback in the app's **Preferences → Audio** if desired.

For Wi-Fi pairing, troubleshooting, and configuration details, see the [end-user guide](linux-install/docs/USER.md).

## Features

- Use an Android phone as a Linux microphone over USB or Wi-Fi
- Pair over Wireless debugging using a QR code or pairing code
- Select from multiple connected devices
- Expose the stream as `phone-mic` for desktop applications
- Optional speaker playback
- Desktop control window with device and live monitoring status
- Optional GNOME 47+ quick-settings tile and StatusNotifier tray
- Isolated ADB server on port `5038`, leaving the system ADB server on `5037` untouched
- Automatic app relaunch and player recovery while monitoring

## Alternative: Linux host installer

The shell installer remains available for users who prefer a non-Flatpak setup or need its host-side CLI and systemd service. It installs the control window, CLI, monitor, and desktop integrations into your home directory:

```bash
git clone https://github.com/mhasanmuammar/micsource.git
cd micsource/linux-install
chmod +x install.sh uninstall.sh
./install.sh
```

To stage host files without probing or setting up a connected phone, use `./install.sh --no-device`. The installer can provision a private ADB bundle and a portable JDK/Android SDK build environment when needed. See [`linux-install/README.md`](linux-install/README.md) for requirements, wireless setup, CLI commands, and uninstall instructions.

## Build the Android APK

To build from source, install JDK 17 and Android SDK platform/build-tools 34, then run:

```bash
./gradlew assembleDebug
./gradlew assembleRelease
```

The debug APK is written to `app/build/outputs/apk/debug/app-debug.apk`; the release APK is written to `app/build/outputs/apk/release/app-release.apk`. Release signing is optional: Gradle uses `keystore.properties` when present and otherwise uses the automatic debug signing configuration.

## Repository layout

| Path | Description |
|---|---|
| `app/` | Android application source |
| `flatpak/` | Flatpak manifest, app metadata, and bundled Linux host app |
| `linux-install/` | Alternative Linux host installer, CLI, desktop GUI, monitor, documentation, and tests |
| `linux-install/docs/USER.md` | Detailed end-user guide |
| `linux-install/docs/AGENT.md` | Maintainer and technical reference |
| `audiosource` | Legacy standalone Linux build/run helper |

## License

MIT. See [`LICENSE`](LICENSE).
