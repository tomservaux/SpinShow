# Install SpinShow

[Overview](../README.md) · [User guide](GUIDE.md) · [Build from source](BUILD.md)

Use the [latest GitHub release](https://github.com/tomservaux/SpinShow/releases/latest). Download the installer for your platform and **SHA256SUMS**. Finish setup while connected to the internet. Many fans provide Wi-Fi without internet access.

## Upgrading to 0.1.6

Save open work before updating. Keep a backup of any shows you also use on an older installation. Version 0.1.6 reads earlier projects, but older versions may reject or omit nested groups, new Zoom settings or timed visual effects. Keep original media alongside working copies. A portable **.spinshow** save includes available source files.

After installing, open **Help → About SpinShow** and verify that it says **0.1.6**. Open the bundled Ember example offline, select the fox layer and click the crop icon. The image should open directly in Preview. Press Esc to leave it unchanged.

Keep the **Displays** folder and your saved shows when upgrading. SpinShow uses them to [verify existing clips](GUIDE.md#publishing-changes), including older publications with matching portable archives. If verification fails, review the full replacement counts before approving Publish.

## Linux

Use an x86-64 desktop with a working Qt 6 graphics stack. For display control you also need NetworkManager, nmcli, iproute2 and a Wi-Fi adapter. The editor runs offline without a fan. Use an ordinary desktop account. Allow several GB for the environment, download cache and renders.

On a minimal Ubuntu desktop, install Qt multimedia and graphics prerequisites before running setup. The VA-API libraries are needed even for software rendering.

~~~bash
sudo apt-get update
sudo apt-get install libegl1 libxkbcommon0 libgl1 libxcb-cursor0 libpulse0 libva-drm2 libva2 fonts-noto-core
~~~

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) or CPython 3.13 with venv and pip. The installer prefers uv, which can provision Python 3.13. The fallback expects the command `python3.13`.
2. From the folder containing both downloads, verify the installer and run it.

   ```bash
   grep ' SpinShow-Linux-x86_64.run$' SHA256SUMS | sha256sum -c -
   bash SpinShow-Linux-x86_64.run
   ```

3. Wait for the bundled example render and installation confirmation. Open **SpinShow** from Applications or run `~/.local/bin/spinshow`. Use `~/.local/bin/spinshow --offline` to skip startup pairing. Desktops supporting launcher actions also offer **Edit offline**.
4. Find the example at `~/.local/share/spinshow/current/examples/Ember.spinclip`. Drag it into the app. For hardware setup see [Displays and settings](GUIDE.md#displays-and-settings).

### What gets installed

| Location | Contents |
| --- | --- |
| `~/.local/share/spinshow/current` | Link to the active release, virtual environment, documentation and example |
| `~/.local/bin/spinshow` | Launcher |
| `~/.local/share/applications/spinshow.desktop` | Desktop menu entry |
| `~/.config/autostart/spinshow-restore.desktop` | Login helper that attempts to restore interrupted Wi-Fi sessions |
| `~/.local/state/spinshow` | Session lock, previous network ID, startup preference and network log |
| `~/Videos/SpinShow` | Settings, shows, display caches, imported packages and reusable clips |

Close SpinShow before upgrading. Run the new installer as the same user. It builds and checks the new environment before switching the launcher. To uninstall, close the editor and run the following command.

```bash
bash ~/.local/share/spinshow/current/uninstall.sh
```

The uninstaller leaves your projects, settings, media, model weights and package manager caches in place.

## Windows x64 · experimental

1. Install [64-bit Python 3.13](https://www.python.org/downloads/windows/) with **pip** and the **py launcher**. Verify with `py -3.13 --version` in PowerShell. Standard CPython is required.
2. Download `SpinShow-Windows-x64-experimental.exe` and `SHA256SUMS`. Compare the hexadecimal values printed by these PowerShell commands.

   ```powershell
   Get-FileHash .\SpinShow-Windows-x64-experimental.exe -Algorithm SHA256
   Select-String -Path .\SHA256SUMS -Pattern 'Windows'
   ```

3. The installer is unsigned. Verify its source and checksum before running it. Run it as your regular user. Accept the license and allow time for dependency downloads and a sample render. A failed check stops setup.
4. Launch **SpinShow** from the Start menu. **Ember example** opens the folder containing the editable clip. The program is installed under `%LOCALAPPDATA%\Programs\SpinShow`. Projects are under `%USERPROFILE%\Videos\SpinShow`.
5. To upgrade, close the app and rerun setup. Remove it from Windows Installed apps or the SpinShow Start menu. Projects are retained.

The installer targets 64-bit Python. Display switching and restoration are manual. See [Windows pairing](GUIDE.md#windows-manual-wi-fi). Keep a local copy of your work before testing on hardware.

## Troubleshooting

- **The installer cannot resolve packages.** Return to an internet connection, check the Python version and use the normal public Python package index. Install the latest release if a dependency is unavailable.
- **Qt platform errors on Linux.** Start from a terminal to see the missing library. Check your distribution’s Qt Wayland or XCB dependencies, especially xcb-cursor, graphics and audio libraries. For diagnostics try `QT_DEBUG_PLUGINS=1 ~/.local/bin/spinshow --offline`.
- **Multiple Wi-Fi adapters.** Run `nmcli device status` to find the interface. Launch with `SPINSHOW_WIFI_INTERFACE=wlan1 ~/.local/bin/spinshow`, substituting your actual interface. By default SpinShow uses the first Wi-Fi device listed by NetworkManager.
- **Network did not restore.** Select your previous Wi-Fi manually. If the prior session crashed, close SpinShow and run `~/.local/bin/spinshow --restore-wifi`. A network you manually selected is left alone.
- **Background removal or online GIFs fail.** Connect to the internet for the initial u2netp download or remote GIF lookup. The background-removal model runs locally. Keep original source media.
- **A clip says MS52 only.** Use Link original or place matching sources in `~/Videos/SpinShow/Originals` and copy the playlist again. Confirm filenames and contents before publishing.
- **Report a bug.** Include OS, release, steps, expected result and actual result. Remove Wi-Fi names, device IDs, personal paths and private images from screenshots or logs.

## Updates

Choose **Help → Check for Updates** to start a check, or open **Settings → Updates** and click the circular arrows beside **Check for updates**. Enable **Check for updates when SpinShow starts** and save with the check mark to run one background check per launch. This option defaults to off. An available update appears beside the Settings gear. Click the notice to review release notes. Offline launches skip the check and connection failures stay silent. Downloads and installation still require confirmation. You need internet access, so use Ethernet or switch away from the display network if necessary.

1. Review the installed version, new version, download size and release notes.
2. Click the download icon beside **Install update** and confirm. Canceling Settings during the download leaves the current installation in place.
3. SpinShow verifies the installer size and SHA-256 digest against the official GitHub release metadata. A mismatch blocks installation. The digest checks file integrity and relies on the security of the GitHub project.
4. After verification, SpinShow saves settings and the current workspace, then exits. Undo history ends with the session. Linux restores the prior Wi-Fi connection, runs setup and reopens the installed editor. On Windows, finish the experimental setup wizard and reopen SpinShow from Start.

Source checkouts stay unchanged. An update from a checkout installs the per-user application. If a check fails, verify internet connectivity and retry later or use the [latest release](https://github.com/tomservaux/SpinShow/releases/latest) to install manually.
