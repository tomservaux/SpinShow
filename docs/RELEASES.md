# SpinShow 0.1.6

[Download this release](https://github.com/tomservaux/SpinShow/releases/tag/v0.1.6) · [Setup](INSTALL.md) · [User guide](GUIDE.md)

## Crop an image in Preview

Select a still image in **Show** and click **Crop image** on the right toolbar. Drag a frame, move it or pull its edges. Hold Shift to match the source proportions when drawing or preserve the existing crop proportions when resizing. Enter source pixels for precise placement. Apply creates a new PNG. Esc cancels and Ctrl+Z undoes an applied crop. [See the illustrated steps](GUIDE.md#crop-a-still-image).

## Publish changes

Publish in Show or Show Library attempts to connect to the selected display if needed. Windows requires manual Wi-Fi selection. If connection fails, the request is canceled.

Review **Keep**, **Remove** and **Upload** before approving. SpinShow compares the live file list with the locally saved publication and checks source media and rendering settings. Appending to an unchanged show can upload only the new clips. Trimming the end can require no uploads. Changes in the middle require replacing the rest of the playlist. A crossfade can change the preceding clip too.

Keep your local show archives and per-display records. If SpinShow cannot verify the previous publication, it proposes a full replacement. [How verification works](GUIDE.md#publishing-changes).

## Desktop integration

The Linux launcher and application window use the bundled blue-and-gold SpinShow icon. The experimental Windows installer includes the same artwork and the updated guide.

# SpinShow 0.1.5

[Download this release](https://github.com/tomservaux/SpinShow/releases/tag/v0.1.5) · [Setup](INSTALL.md) · [User guide](GUIDE.md)

## Timeline recovery

SpinShow autosaves changes every five minutes by default. Set the interval in **Edit → Settings → History**. Open **View → History** and double-click a dated autosave to restore it. Confirm the restore, then use **Ctrl+Z** if you change your mind. The History size setting controls how many versions each show keeps. [Recovery instructions](GUIDE.md#show-folders-and-recovery)

## Resizable workspace and desktop menus

- [Resize the workspace](GUIDE.md#resize-the-workspace) by dragging the dividers on either side of the preview and above the timeline. The preview adjusts as you drag. Taller tracks give thumbnails more room.
- SpinShow remembers panel sizes alongside the docked tabs. Double-click a divider to reset it. **View → Reset Panel Sizes** keeps your tabs where they are.
- [File, Edit, View, Playback and Help](GUIDE.md#desktop-menus) provide access to show files, editing commands, docked tabs, playback, documentation and updates.
- **Help → About SpinShow** includes © 2026 Creatorpult Games, the full GPL-3.0-only license, a GitHub link and an update check. Installation still requires confirmation.

The Linux installer now reports the installed version. Windows Setup and the installed app listing show the build version. Windows support remains experimental.

Try opening **Ember.spinclip**, docking **History** on the right and enlarging the timeline. Layout changes stay on this computer and do not affect published shows.

# SpinShow 0.1.4

[Download this release](https://github.com/tomservaux/SpinShow/releases/tag/v0.1.4) · [Setup](INSTALL.md) · [User guide](GUIDE.md)

## Try a timed fade with Ember

1. Drag **Ember.spinclip** onto the Preview timeline. Expand the clip in **Show**.
2. Right-click **Ember fox**, choose **Add Animation/Effect** and add **Opacity**. Choose **Fade In/Out** with **Low** at 0% and **High** at 100%.
3. Set **Start** to 1 second, **Fade in** to 0.5 seconds, **Hold** to 3 seconds and **Fade out** to 1.5 seconds. Apply with the checkmark and press **Play**.
4. The fox reaches full opacity at 1.5 seconds and fades away from 4.5 to 6 seconds. Orbit stays visible. Double-click the Opacity entry to adjust the timing.

## Editing and playback

- [Nest groups](GUIDE.md#layer-groups) with **Ctrl+G**. **Ctrl+U** removes one level and asks before deleting the parent’s animations or effects.
- Double-click a Show tree item to edit it. Press **F2** to rename it. Click empty space in the preview to clear the selection.
- [Zoom](GUIDE.md#zoom-size-and-rate) supports In, Out, Both and Pulse. Set sizes up to 10,000% and a rate in percent of the placed size per second. One-shot zooms can disappear at the end.
- [All eight visual effects](GUIDE.md#timed-visual-effects) offer Fade In, Fade Out, Fade In/Out, Fade Out/In and Pulse. The two directions have separate durations.

## Publishing while editing

[Publish](GUIDE.md#preview-test-and-publish) sends a snapshot of the entire show in the background. You can keep editing, save, play Preview or open another show. Keep source files available until the transfer finishes. Display controls that could interrupt the upload are temporarily disabled. Closing SpinShow waits for the approved transfer to finish before restoring Wi-Fi.

Back up projects before saving them in 0.1.4 if you still use older versions. Earlier builds may skip or reject nested groups and new effect settings.

# SpinShow 0.1.3

[Download this release](https://github.com/tomservaux/SpinShow/releases/tag/v0.1.3) · [Setup](INSTALL.md) · [User guide](GUIDE.md)

## Try it with Ember

1. Drag **Ember.spinclip** onto the Preview timeline. Expand the clip in **Show**.
2. Select **Ember fox** and **Orbit** with Ctrl-click. Press **Ctrl+G** and name the group with F2.
3. Right-click the group and choose **Add Animation/Effect**. Pick **Motion Path**, choose **Bézier**, then drag the numbered points and gold handles. Set **Start** to 1 second and **Travel time** to 3 seconds.
4. Apply with the checkmark and press **Play**. The fox and orbit travel together. Pixelate and Dissolve still belong to the fox alone.

## Editing changes

- Combine motion and visual effects on clips, groups or individual layers. Add independent start times, direct or curved waypoint paths and color-specific dissolves.
- Select layers with a rectangle. Left-drag encloses them, right-drag includes any touched layer. Use shared handles to position, resize, rotate or skew a selection.
- Chain shows in the Show tree, collapse color-coded sections on the timeline, merge clips into layers and create title cards. Rename, copy and reorder individual effects.
- Save or reload individual clips and shows. Saving a show keeps its own clip versions. Flatten renders a clip to video and can be reversed through session history.
- Use the right toolbar for media, text, GIFs, export, framing and background tools. The clock on the Preview status row shows clip timing and snap controls.

## Playback and publishing

**Play** previews the selected clip or show locally. **Publish** on the Show tab sends the entire top-level show. In Show Library, select a saved show to publish it while keeping your open draft. Copy to Preview lives on the Live tab.

Publishing replaces the active display’s files after confirmation. Keep original media. The MS52 supplies playlist details but cannot return original files. A reference-only backup cannot restore those files by itself.

## Compatibility

Installers are available for Linux x86-64 and experimental Windows x64. Windows requires manual Wi-Fi switching. Save a backup before editing older projects. Earlier builds may omit or reject new project data. A layer can belong to one group at a time. Each motion path supports 2–24 waypoints.
