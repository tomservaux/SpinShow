# SpinShow

**A desktop show editor and Wi-Fi controller for the Missyou MS52 rotating LED display.** Compose a circular scene, animate its layers, arrange clips on a timeline and publish a loop to a paired fan. You can design an entire show offline.

[Download installers](https://github.com/tomservaux/SpinShow/releases/latest) · [Installation](docs/INSTALL.md) · [User guide](docs/GUIDE.md) · [Build and test](docs/BUILD.md) · [GPL-3.0](LICENSE)

![SpinShow showing a fox with editable Pixelate and Dissolve effects, an eight-second Preview timeline](docs/workspace.png)

## New in 0.1.5

Drag the dividers beside the preview to resize the left and right panels. Drag the divider above the timeline to make thumbnails larger. SpinShow remembers your layout. Double-click a divider to reset it or use **View → Reset Panel Sizes** to reset all three.

**File**, **Edit**, **View**, **Playback** and **Help** bring common commands together. Open **Help → About SpinShow** for the version, license, GitHub repository and update check.

**History → Autosaves** lets you restore a previous timeline without leaving SpinShow. Autosave defaults to five minutes. Change it under **Edit → Settings → History**.

[Restore an autosave](docs/GUIDE.md#show-folders-and-recovery) · [Resize the workspace](docs/GUIDE.md#resize-the-workspace) · [Desktop menus](docs/GUIDE.md#desktop-menus) · [Release notes](docs/RELEASES.md)

## Choose a build

| Platform | Installer | Display connection |
| --- | --- | --- |
| Linux x86-64 | [SpinShow-Linux-x86_64.run](https://github.com/tomservaux/SpinShow/releases/latest/download/SpinShow-Linux-x86_64.run) | NetworkManager can switch to the selected fan and restore the previous Wi-Fi. |
| Windows x64 · experimental | [SpinShow-Windows-x64-experimental.exe](https://github.com/tomservaux/SpinShow/releases/latest/download/SpinShow-Windows-x64-experimental.exe) | Join the fan Wi-Fi manually. Hardware control on Windows is unverified. |

Both installers run per user and fetch dependencies over the internet. Install **uv or Python 3.13** on Linux or **64-bit Python 3.13 with the py launcher** on Windows first. See [installation and troubleshooting](docs/INSTALL.md) for prerequisites, checksums, locations, upgrades and removal.

From SpinShow 0.1.0 onward, open **Settings → Updates** to check GitHub and install a newer stable release. Enable startup checks here for a notification when a release is available. [How updates work](docs/INSTALL.md#updates)

## Try it in eight seconds

<img align="right" src="docs/ember.gif" width="225" alt="A fox appears from shrinking square blocks against a dark sky and dissolves again">

1. Open SpinShow. A clean installation starts with no display profiles.
2. Drag [Ember.spinclip](examples/Ember.spinclip) from the installed examples folder onto the mint Preview timeline. Press **Space** to play.
3. Stop playback. In **Show**, expand the clip and then **Ember fox**. Double-click **Pixelate**. Change its end size, then choose the check mark.
4. Drag the playhead. **Dissolve** follows the changing pixel grid. The orbit stays visible on its own layer.
5. Name the show and press **Ctrl+S**. Reopen the resulting `.spinshow` to keep editing, or export a silent MP4.

<br clear="right">

## What you can make

- **Layered scenes.** Mix images, video, GIFs, multiline text and emoji. Pick colors from the app, remove a background across the image or isolate a subject locally.
- **Animated graphics.** Combine paths, rotation, spirals, zooms, blur, animated pixelation, color removal and patterned dissolves. Set each start time independently. Move, scale, skew and rotate with on-canvas handles and alignment guides.
- **Timed shows.** Chain shows, create title cards, merge clips, trim, snap and scrub. Click the clock beside the Preview status to show timing controls. Set individual durations, fades and crossfades. Reuse complete clips across projects and step through clip or show history.
- **Display management.** Pair multiple displays, choose one active fan, inspect its playlist, cache available sources and publish the full show as separate files with progress feedback.

## Connect a fan

On Linux, save the fan’s Wi-Fi in NetworkManager first. Open the **gear beside the display selector → Displays → +**. Enter a name, select the saved network, accept and save settings. Choose that fan in the selector, connect and verify the hardware ID. Repeat for a second display. [Detailed pairing steps for both systems](docs/GUIDE.md#displays-and-settings).

| Action | Effect on the physical display |
| --- | --- |
| Play, edit, save or export | Local only. Play previews the selected clip or show. |
| Copy to Preview | Reads the playlist and matches available local media |
| Test Live | Temporarily cues compatible clips already stored on the fan |
| Publish in Show | Replaces Live with the entire top-level show after confirmation, regardless of the preview selection |
| Publish in Show Library | Publishes the selected saved show after confirmation while preserving the open draft |
| Clear Live | Deletes the display files after confirmation |

> **Keep your originals.** The MS52 returns playlist metadata but cannot supply the original videos through SpinShow. Review the local backup before replacing or clearing the live playlist. An interrupted upload can leave the display empty or partially populated.

## Hardware and scope

Developed with a Missyou MS52 on Fedora KDE. SpinShow checks the fan identity and expects a 672 × 672 input with a 638-pixel visible circle. Motion renders at 20 fps. Other firmware, display sizes and Wi-Fi protocols are unverified. A single active display is supported at a time. The Live playhead estimates position from item changes.

This is an independent project. [License and third-party notices](NOTICE.md) · [Report a problem](https://github.com/tomservaux/SpinShow/issues)
