# SpinShow user guide

[Overview](../README.md) · [Install](INSTALL.md) · [Displays](#displays-and-settings) · [Create a show](#create-a-show) · [Publishing](#preview-test-and-publish) · [Animation](#clip-animation-and-playback)

Start with **Preview**, the mint local timeline. **Live**, in amber, reports the active display. Hover over any icon to see its action. The top gear changes application settings. The sliders next to Save change only this show.

![The editing workspace](workspace.png)

## Editing workspace

Drag a tab to the highlighted left or right dock. Drop on another tab to change its position. Right-click a tab to dock directly or restore the default layout. SpinShow remembers the layout separately from the show. The toolbar beneath the left dock holds Add media, Text, GIFs, Export, Copy to Preview and Publish. It follows the right dock if all tabs move there.

**Layers** lists the selected Preview clip front to back. Use + or right-click the clip or preview to add an image, GIF, video or text. New layers start at 65% scale. Select a layer to adjust its handles, type an angle or apply motion. Unnamed layers use numbered media labels. Hover or edit to see the source filename. Double-click a layer to rename it in place. Right-click and choose **Edit layer** to change its contents or name. Names stay with the layer when you reorder or save it. Use the arrows to change order and − to remove a layer. The last layer stays until the clip is deleted. Click empty space or the overlapping squares to show every border. Clip timing, fades and transitions apply to the composite.

**Remove image background** on the right toolbar processes a still image locally with rembg and the u2netp model. Click a pixel in either pane to sample the original color. Adjust **Tolerance** while watching the live checkerboard preview. Zero removes exact matches only. Higher values include more shades. **Solid background** removes the selected color throughout the image, including enclosed areas and matching details in the foreground. **Subject** isolates the foreground instead. Check the transparency grid before applying. SpinShow writes a separate PNG. New text graphics use transparent PNG or animated MOV files.

**Show settings**, beside Save Show, controls the current show’s default background, framing, snap interval and timing for newly added clips. Use the color and clear icons in Preview to override only the selected clip’s background. Use the reset arrow next to them to inherit the default again. Clear backgrounds appear as a subtle checkerboard in local previews. Solid black and other colors stay opaque. The checkerboard never appears in exports or on the fan. Show framing applies to all clips, including imported ones.

**History** contains separate Clip and Show lists. Use the arrows or click a revision. Restoring one clip leaves other clips untouched and creates a reversible show change. Ctrl+Z and Ctrl+Shift+Z navigate the show while Preview has focus. Set the number of steps in Settings → History (1–500, default 60). History is local to the current editing session and resets when a show opens.

**Clip Library** stores self-contained `.spinclip` files in `~/Videos/SpinShow/Clip Library`. Save a clip from its context menu or the right toolbar. Drag the file from the library or Dolphin onto the Preview timeline, or double-click a library entry to insert it after the selected clip. The clip keeps its layers, timing, color, text and effects. Edits do not overwrite the library entry.

**Show Library** lists saved shows and working copies. Drop a `.spinshow` onto SpinShow to open the whole show. Confirm replacement if Preview contains clips. Explicit saves put metadata and each distinct source file into a ZIP archive. Link missing originals before saving. The automatic backup before replacing a display playlist can retain references to unavailable originals. Keep the Package Media directory in place for autosaves that use imported clips.

## Displays and settings

### Linux pairing and additional displays

1. Use the desktop Wi-Fi menu to join each fan once. Save the credentials in NetworkManager and return to your usual network. SpinShow uses saved connection IDs. It does not ask for your password.
2. Open the gear beside the top display selector, the bottom gear on the right, or Ctrl+comma. In **Displays** click **+**. Give each fan a distinct name and select its own saved Wi-Fi profile.
3. Confirm the display entry. Set **Default display at startup** if desired. Apply settings with the check mark.
4. Select the display in the top toolbar. Use **Connect to fan** at bottom left if necessary. Verify the hardware ID at the pairing prompt. Decline if it is unexpected.
5. Repeat steps 1–4 for another display. If already connected, use **Restore Wi-Fi** before changing the saved networks in the desktop. The selector changes one active display at a time. Switching does not publish media.
6. Leave **Connect to default at startup** enabled for automatic connection or use the offline launcher. Switching between fans retains the original network for restoration. Closing SpinShow or clicking **Restore Wi-Fi** asks NetworkManager to reconnect it. A connection you choose manually takes precedence.

To rename or remove a display, disconnect first, select it in Settings and use Edit or Remove. Removing the profile leaves the network credentials and local files intact.

### Windows manual Wi-Fi

Add a display in Settings. Supply its name and a unique Wi-Fi label for identification. The label does not change Windows networking. Join the correct fan Wi-Fi in Windows, choose its profile in SpinShow and click Connect. Confirm the hardware ID. The app expects a route to the MS52 at 10.10.10.1 from a 10.10.10.x address. If connection fails, check the network and click Refresh. Disconnect before switching devices and rejoin your normal network manually afterward.

### Display data

Each paired fan has a folder under `~/Videos/SpinShow/Displays/MS52-<hardware ID>` for its playlist, history, cached media and publication records. Removing a profile retains those files. Editable shows are shared. A clip copied from another fan uses its original local cache for rendering. Test Live requires clips already on the selected fan.

Show defaults set framing, padding and snap for new shows. Clip defaults set duration, fades and crossfade for inserted items. Existing edits keep their values.

## Sampling colors

Select the eyedropper on the right. Click a visible pixel inside SpinShow to set the foreground used for new text. Right-click to set the current clip background or, if there is no clip, the show default. Escape cancels. The tool samples the visible composite, including any overlay or checkerboard under the pointer.

The front swatch is the text color. The rear swatch is the current background. Click either to choose a color. Click the bent double arrow at the upper right of the overlapping swatches to swap the colors. If you swap a transparent background to the front, choose a visible color before saving text. The text dialog has its own eyedropper for editing existing text. Background removal uses a separate original-image sampler.

## Keyboard

Press F1 for the shortcut list. With Preview focused, Space toggles playback and Esc stops. Left and Right seek one second, or five with Shift. Comma and period step frames. Up and Down select clips, Ctrl with Up or Down reorders them. Enter edits, Delete asks before removal, and Ctrl+D duplicates. Use Ctrl+Z to undo and Ctrl+Shift+Z to redo. Ctrl+N starts a new show, Ctrl+O opens, Ctrl+S saves, and Ctrl+Shift+S saves a copy. Text and numeric fields keep their editing keys.

## Create a show

1. Drag local pictures, GIFs or videos onto the window. Drag list entries to reorder them. **Remove** only removes a local timeline entry.
2. Choose **Text graphic**. Click inside the circle to type. Enter adds a line. Use **Search emoji**, then choose emoji motion separately from the overall animation. Click a control outside the circle to see motion. Save to add the design. Right-click the clip in Preview and choose **Edit** to reopen it.
3. **GIFs** searches animated Noto graphics or files in a folder. The Noto picker downloads selected previews over the internet. It uses [Google Noto](https://googlefonts.github.io/noto-emoji-animation/). The bundled color emoji font is distributed under the [SIL Open Font License](../Emoji-LICENSE).
4. Select an item to set its duration and fades in seconds. Shorter durations trim videos and longer durations repeat them. Crossfades overlap the next item, shortening total playback. Each fade is limited to half a clip. Leave fade in and fade out at zero for an uninterrupted crossfade.
5. Press **Play** to render the sequence locally. Click or drag the timeline to seek. **Full size** opens a 672 × 672 preview with a 638-pixel circular viewing area. **Fit inside circle** keeps all four corners visible. **Use full width** can crop corners.
6. **Save Show** creates a compressed, editable `.spinshow` package including the media. **Export silent MP4** saves a portable copy under Videos/SpinShow.
7. Use **Publish** only when ready to change the display.

## Finding emoji and GIFs

Search results filter as you type. After three characters, a ranked suggestion appears and the first result previews automatically. Hover or use the up and down arrows to preview other matches. Tab completes the search. Choose **Insert emoji** or **Add GIF to playlist** to confirm.


## Preview, test and publish

Two adjacent icons on the toolbar beneath the left panel transfer whole shows. Hover over either icon for details. **Copy to Preview** loads the Live show for local editing. **Publish** replaces Live with the Preview show after confirmation.

The Live timeline shows stored videos and playback position. Choose **Copy to Preview** below the list to edit a local copy. When the stored playlist matches a publication made here, SpinShow reopens the editable show from its local metadata.

Drag local media into Preview. New items start at 15 seconds unless changed in Settings. Drag a clip to move it or drag an edge to trim. Snap is in seconds. Zero disables it. All show edits and automatic saves stay on this PC.

- **Play / Pause** controls the local preview. Stop resets the local timeline.
- **Test Live** temporarily plays existing MS52 items in Preview order, using the requested durations. No temporary media slot has been verified. The entire test is blocked if it needs an upload, including new media, fades, transforms or custom padding. Use local Play for those edits.
- **Stop** during a test or the end of a test requests the original playback mode and item. The fan can restart an item but cannot report or restore its exact frame. Keep Wi-Fi connected through restoration.
- **Publish** requires confirmation. The bottom bar tracks rendering, frame encoding, upload and verification. Its percentage uses fixed stage weights and reaches 100% once the display confirms playback. SpinShow sends up to 255 individual clips, totaling up to ten minutes, in timeline order. A still without animation or fades uses a single frame with a duration. Each crossfade is included in the outgoing clip, and the next clip starts after the overlap. SpinShow verifies each file and starts playback at the first entry. With existing files, **Clear and publish** prepares all replacement files before permanently deleting the reviewed playlist and transferring the clips. The display can be blank during upload and may remain blank if the transfer fails. If interrupted, refresh to check the display before retrying.

### Clearing a show

The trash icon in the Preview header stops Preview and clears its timeline. Ctrl+Z restores it. Source media, saved show files and Live are unaffected.

The Live trash icon stops the show by removing every playlist file from the selected display. This is permanent. The Live trash icon offers to save the playlist first if needed. Publish automatically saves both the outgoing playlist and the new show unless matching saved copies exist. New copies go in separate folders under `~/Videos/SpinShow/Shows` as editable `.spinshow` archives. Autosaves and older `.fanstudio` files can still reference the original media, so keep those sources in place. Missing originals cannot be downloaded from the fan. Review the warning and expand Details to see which files will be removed. Cancel to keep the display unchanged.

Choose **Do not show this again** when confirming a clear to use two clicks on that panel’s trash icon. The first click turns the icon red. Click the same icon again to proceed. Click elsewhere, switch windows or press Esc to disarm. Restore either warning in **Settings → Warnings**. The save offer and Publish confirmation remain separate.

### Editing and caching

Hover over an action icon for its name and description. Type digits and a decimal point directly into any spin box. Enter rounds to the field precision and clamps to its range. The arrow step controls increments, so you can still enter hundredths of a second. Clear padding displays as black on the MS52. Use the droplet to choose a color.

On connection, SpinShow records the ordered MS52 playlist under `~/Videos/SpinShow/Displays/MS52-<hardware ID>` and checks saved shows for matching entries and durations. Metadata stays on the PC. The fan provides playlist information without the original media. Select a copied item in Preview and use the chain icon to link its original. SpinShow keeps 672 × 672 copies in `~/Videos/SpinShow/Displays/MS52-<hardware ID>/Cached Clips` for thumbnails and hover previews. Keep source files for editable projects.

### Image sizing and automatic imports

Select a still in Your Show. Drag a mint corner handle in the circular preview to resize from 10% to 250% with proportions locked. When the longer side comes within 5% of the 638-pixel display diameter, it snaps to that size. Release to keep it, or continue dragging after 500 ms to resize freely for the rest of the drag. Double-click a handle to restore 100%. Scaling is saved per clip. Enlarged areas outside the circle are cropped. Resized clips require Publish to appear on the fan.

Copy down reuses cached media by fan ID. For missing clips, it looks for matching filenames in Videos/SpinShow/Originals, local Downloads, Pictures and Videos. Opening a cloud file can download it. Matches are converted to 672 × 672. A filename match does not establish that the file is identical to the display copy. Use Link original to correct a match or add missing media. The MS52 playlist response provides metadata only.

### Show folders and recovery

Each show has a folder under `~/Videos/SpinShow/Shows`. SpinShow autosaves the timeline and selected clip in `Working copy.json` after edits and on close. The next start restores the last working copy in Preview mode with playback stopped. Use Load Show to reopen a different working copy or a manual `.spinshow` save. Keep local media in place. Cached clips are shared across shows.

### Moving, skewing and rotating

Select an image, GIF or video in Your Show. Stop playback to edit the selected frame. Drag the center cross to move it. Blue guides snap each axis within 5% of the display diameter to the screen center. Amber guides align centers or edges within 8 display pixels of another Preview clip. The dashed outline and clip number identify the reference. The nearest guide wins on each axis. Release to keep the alignment or keep dragging past 500 ms to move through it. The guides use the clips’ starting positions and transformed frame bounds, including rotation and skew. A local image or decoded thumbnail is needed for each reference. The blue top handle skews horizontally and the blue right handle skews vertically. Drag an amber circular arrow to rotate about the clip center. The pointer’s distance from the display circle sets the increment. Outside the circle, rotation snaps to 5°. The first 10 mm inside the circle snaps to 15°, and farther inside it snaps to 45°. SpinShow uses the monitor’s reported physical dimensions to measure the rim. A temporary dial shows the active increments with 0° at the top and clockwise angles increasing. An amber marker and small angle label stay visible while the clip is selected for editing. Zero is the original orientation, positive is clockwise, and negative is counterclockwise. Click the angle label and type a signed value with up to four decimal places. Enter applies it without snapping. Esc or clicking away cancels. Angles outside ±180° wrap to the equivalent orientation. These guides appear only in the editor. The status line shows the angle and snap increment as you drag. Mint squares resize proportionally. The editing view automatically zooms out to keep handles within the center panel, down to 60% of the normal preview diameter. Beyond that limit the handles stay at the panel edge. Bringing the clip back into view restores the zoom. This zoom only affects editing, leaving playback and published media at their original framing. Double-click any handle to reset only that adjustment.

These edits are specific to each clip in the show. They are saved with the timeline and rendered into previews, exports and uploads. A stored MS52 clip with edits needs a linked local copy to render.

### Clip animation and playback

Select a layer and open the motion tool. Use **+** to add animations that play together. Select a row to change its preset or settings. The preview shows the combined result. Apply saves the list with the layer. Expand the layer in **Layers** to see its animations. Double-click a branch or right-click it and choose **Edit animation** to edit it, use the arrows to change the order of transforms, or use **−** to remove just that animation. Double-click the center handle to recenter without changing other edits.

The **Layer effects** section in the + menu includes Dissolve, Pixelate, Blur, Opacity, Grayscale, Sepia and Invert. Effects run in list order on the layer before motion. Place **Dissolve** below **Pixelate** to remove whole blocks from the nearest Pixelate above it. As the grid shrinks or grows, every pattern follows the current blocks. Move Dissolve above Pixelate or remove Pixelate to restore its independent **Pixel size** (1–128 px). For Pixelate, set the start size and choose **Once**, **Repeat**, or **Back and forth**. Set the end size and transition time for one direction. A smaller end size brings details back into focus. For Dissolve, choose a **Pattern** from Random, Checkerboard, Chase, Explode, Lightning, four directional wipes, Diagonal, Blinds, Spiral, Diamond, Iris and Clock. Hide removes blocks in pattern order. Reveal reverses that order. Select a constant amount or choose Reveal, Hide or Reveal and hide and set the transition duration. Transparent areas reveal the layers underneath.

Choose **Rotate** for continuous rotation. **Spiral in**, **Spiral out**, and **Spiral in and out** move the clip around its placed center. Set the duration per transition, turns, radius and direction. Enable **Rotate while spiraling** to spin the clip about its own center throughout playback, with independent RPM and direction. Short clips automatically limit the transition time to fit.

Live is amber and Preview is mint. Each has a compact status line and a moving playhead. During a show timed by this PC the playheads follow the show clock. The fan reports its current entry without elapsed time, so the standalone playlist position marked ≈ is estimated from the most recent clip change. When joining a running multi-clip playlist, the active clip is highlighted immediately and the playhead syncs on the next change. Single-item loops use an estimate from connection time. Refresh after using the remote.

### Scrubbing and synchronization

Drag the time ruler or the vertical playhead to preview a frame. The clip edges remain trim grips. Releasing during Preview playback resumes at the new position. When stopped, the preview stays on the chosen frame. Stop returns to editing.

The app watches the connected MS52 for item changes without switching Wi-Fi. Its playback marker stays inside the reported entry, with an estimated time based on observed changes. Test Live starts at the first cue regardless of the Preview position. The display does not report frame position or confirm a same-item rewind.

Right-click a Preview clip in the timeline or show list and choose Edit for the text designer or clip timing and animation settings. Delete clip requires confirmation and removes only the selected occurrence from the local timeline.
