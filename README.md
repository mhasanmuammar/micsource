# MicSource

MicSource turns an Android phone's microphone into a system input device on Linux.

The phone runs the MicSource Android app and streams microphone audio over ADB (USB or Android 11+ Wireless debugging). The Linux host forwards that stream to PipeWire/PulseAudio as a virtual microphone named **`phone-mic`** (displayed as **MicSource (phone mic)** in app pickers). Speaker playback is optional and off by default.

MicSource is a fork of [AudioSource](https://github.com/gdzx/audiosource) and keeps the original Android package and device socket identifiers:

- Android package: `fr.dzx.audiosource`
- Device socket: `audiosource`
- Host socket: `micsource`

## Features

- Use one Android phone as a Linux microphone over USB or Wi-Fi
- Select from multiple connected USB and Wireless debugging devices
- Expose the stream as `phone-mic` for browsers, VoIP apps, recorders, and other Linux apps
- Optionally play the phone audio through the PC speakers
- Desktop control window with connection and live monitoring status
- Optional GNOME 47+ quick-settings tile and StatusNotifier tray
- Isolated ADB server on port `5038`, leaving the system ADB server on `5037` untouched
- Automatic app relaunch and player recovery while monitoring is active

## Repository layout

| Path | Description |
|---|---|
| `app/` | Android application source |
| `linux-install/` | Linux installer, CLI, desktop GUI, tray, monitor, documentation, and tests |
| `linux-install/assets/` | Source of truth for installed host-side scripts |
| `linux-install/docs/USER.md` | Detailed end-user guide |
| `linux-install/docs/AGENT.md` | Maintainer and technical reference |
| `flatpak/` | Flatpak build and submission notes |
| `audiosource` | Legacy standalone Linux build/run helper |

## Linux installation

### Requirements

- A Linux desktop
- Python 3
- GTK 4 and libadwaita for the desktop control window
- `pactl` for the virtual microphone (PulseAudio or PipeWire-Pulse)
- `adb` and USB debugging authorization, or Android 11+ Wireless debugging
- `paplay` or `aplay` only if speaker playback is enabled

JDK 17 and Android SDK platform/build-tools 34 are only needed when building the APK on the PC. The installer can provision a portable build environment in `~/.local/share/micsource/build-env/`.

### Install

```bash
git clone https://github.com/mhasanmuammar/micsource.git
cd micsource/linux-install
chmod +x install.sh uninstall.sh
./install.sh
```

The installer:

1. Detects or offers to install a private ADB bundle.
2. Detects or offers to install a portable JDK 17/Android SDK build environment.
3. Uses the staged APK, builds an APK, or provides the release APK workflow.
4. Installs MicSource on the Android device.
5. Configures the private ADB server and device socket forward.
6. Installs the CLI, control window, systemd service, desktop launcher, and optional desktop integrations.

For a host-only setup that does not probe or configure a connected phone, use:

```bash
./install.sh --no-device
```

The tray is opt-in. Enable it during installation with:

```bash
./install.sh --with-tray
```

or enable it later from **MicSource → Preferences**.

## First-time phone setup

1. Enable **Developer options** and **USB debugging** on the Android phone.
2. Connect the phone to the PC by USB and approve the host prompt.
3. Open the latest APK release:

   https://github.com/mhasanmuammar/micsource/releases/latest

4. Download `micsource-*.apk`, install it, and grant **Microphone** and **Notifications** permissions.
5. Launch **MicSource** from the Android app drawer.

The Android app is also installed automatically when the Linux installer has an available APK and device.

## Starting MicSource

Launch **MicSource** from the Linux app drawer, or start the background monitor directly:

```bash
systemctl --user enable --now micsource
```

Open the control window again at any time:

```bash
micsource window
```

The control window and tray show service/device status and control the systemd monitor. The monitor is the only component that starts and owns the audio stream.

## Wireless debugging

Android 11 or newer supports Wi-Fi pairing. The phone and PC must be on the same network.

### Pair with QR

```bash
micsource wireless-pair-qr
```

In Android **Developer options → Wireless debugging → Pair device with QR code**, scan the QR shown in the terminal or control window.

### Pair with a code

On the phone, open **Wireless debugging → Pair device with pairing code** and note the pairing address and six-digit code:

```bash
micsource wireless-pair 192.168.1.20:41000
```

The code is entered at a masked prompt and is not saved.

Then connect using the separate **Connect IP:port** shown by Android:

```bash
micsource wireless-connect 192.168.1.20:38000
```

The paired device and socket forward are restored automatically. MicSource can discover already-paired ADB devices with:

```bash
micsource wireless-discover
```

## Command-line interface

After installation, the CLI is available as `~/.local/bin/micsource`:

```bash
micsource start                       # start the background monitor
micsource stop                        # stop the monitor
micsource status                      # show service, device, forward, and audio status
micsource run                         # foreground stream (Ctrl+C to stop)
micsource window                      # open the desktop control window
micsource tray                        # launch the optional tray
micsource devices                     # list USB and Wi-Fi devices
micsource device-select SERIAL        # choose the phone; use "none" to clear
micsource wireless-pair IP:PORT       # pair with a Wireless debugging code
micsource wireless-pair-qr           # pair by scanning a QR code
micsource wireless-connect IP:PORT   # connect to a Wireless debugging endpoint
micsource wireless-disconnect [IP]    # disconnect from a Wi-Fi endpoint
micsource wireless-discover           # discover paired devices through mDNS
micsource build-apk                   # build and stage the Android APK
micsource install-apk                 # install the staged APK and restore forwarding
micsource config                      # open the MicSource config folder
micsource help
```

If `micsource` is not found, add `~/.local/bin` to your `PATH`:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

## Using the microphone

While the monitor is running, a PipeWire/PulseAudio source named `phone-mic` appears for Linux applications:

```bash
pactl list sources short | grep phone-mic
```

Select **MicSource (phone mic)** or **phone-mic** as the microphone in a browser, VoIP application, recorder, or `pavucontrol`. The virtual source is created only while monitoring and is removed when monitoring stops.

Default audio behavior:

- The phone stream becomes the `phone-mic` input.
- Phone audio is **not** played through PC speakers.
- A live monitoring meter and forwarded/audio counters are available in the control window and `micsource status`.

To enable optional speaker playback, edit `~/.config/micsource/config.ini`:

```ini
[audio]
play_to_speakers = true
virtual_mic = true
backend = auto
```

Common configuration fields:

```ini
[adb]
adb_path =
server_port = 5038

[device]
serial =

[socket]
host_socket_name = micsource
device_socket_name = audiosource
```

Do not change `device_socket_name=audiosource` or the Android package; they are encoded in the application.

## Build the Android APK

Requirements:

- JDK 17
- Android SDK platform 34
- Android SDK build-tools 34
- Gradle wrapper included in this repository

With the SDK available, build a debug or release APK:

```bash
./gradlew assembleDebug
./gradlew assembleRelease
```

Debug APK output:

```text
app/build/outputs/apk/debug/app-debug.apk
```

Release APK output:

```text
app/build/outputs/apk/release/app-release.apk
```

Release signing is optional. If `keystore.properties` exists in the repository root, Gradle uses it; otherwise the project uses the automatic debug signing configuration.

The Linux installer can also build and stage the app:

```bash
cd linux-install
micsource build-apk
```

## Troubleshooting

- **No ADB device:** enable USB debugging, unlock the phone, and approve the host. For Wi-Fi, run `micsource wireless-discover` or pair manually.
- **Multiple devices:** choose one with `micsource devices` and `micsource device-select SERIAL`.
- **No `phone-mic` source:** start the monitor and verify `pactl list sources short | grep phone-mic`.
- **No sound through speakers:** set `play_to_speakers=true` and verify `paplay` or `aplay` is installed.
- **GTK control window missing:** install Python 3 GI bindings and GTK 4/libadwaita for your distribution.
- **Audio stopped after a phone app reinstall:** run `micsource stop && micsource start` to restore the forward and relaunch the app.

Detailed setup and troubleshooting information is available in [`linux-install/docs/USER.md`](linux-install/docs/USER.md).

## Uninstall

```bash
cd linux-install
./uninstall.sh
```

The uninstaller stops the service and removes MicSource host files, but does not remove the app from the Android phone.

## License

MIT. See [`LICENSE`](LICENSE).
