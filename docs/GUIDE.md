# SpinShow user guide

[Overview](../README.md) · [Install](INSTALL.md) · [Displays](#displays-and-settings) · [Create a show](#create-a-show) · [Publishing](#preview-test-and-publish) · [Groups](#layer-groups) · [Paths](#motion-paths) · [Animation](#clip-animation-and-playback)

Start with **Preview**, the mint local timeline. **Live**, in amber, reports the active display. Hover over any icon to see its action. The top gear changes application settings. The sliders next to Save change only this show.

![The editing workspace](workspace.png)

## Resize the workspace

1. Drag the divider between the left panel and the preview. A wider panel gives long clip and layer names more room.
2. For a second panel, right-click **History** or another tab and choose **Dock right**. Drag its inner edge left or right. Empty docks disappear when you move their last tab away.
3. Drag the horizontal divider above the timelines upward to enlarge clip thumbnails. Drag down to return to a compact timeline. When **Live** is visible, both timelines share the available space.
4. Double-click a divider to reset that dimension. **View → Reset Panel Sizes** restores all three sizes while keeping tabs in place. To reset tab placement too, right-click a tab and choose **Restore default layout**.

SpinShow stores sizes and tab placement in your local workspace. Opening a different show keeps them. Resizing only changes the editing view. The display resolution, clip transforms and exported media stay the same.

## Desktop menus

- **File** creates, opens and saves shows. **Save Show As** writes a separate copy. Import media, add text or export a playlist here.
- **Edit** offers undo, redo, clipboard actions, layer grouping and app settings. When typing a show name, clipboard actions apply to the text.
- **View** brings a docked tab to the front on its current side and opens the full-size preview.
- **Playback** controls local preview and offers Test Live. Use the Show toolbar to publish.
- **Help** opens this guide, keyboard shortcuts, the GitHub repository and update checks. **About SpinShow** shows the version, copyright and full license. **Check for Updates** starts a check and leaves the installation decision to you.

## Editing workspace

Drag a tab to the highlighted left or right dock. Drop on another tab to change its position. Right-click a tab to dock directly or restore the default layout. SpinShow remembers the layout separately from the show. The right toolbar holds Add media, Text, GIFs, Link original and Export. Add media and Text each offer a new clip or a layer on the current clip. The circular framing icon switches between Fit inside circle and Use full width.

The **Show** tab displays one top-level show. Its header follows the show name. Each show counts all clips in its branch, including nested shows. Clips show their layer and FX totals. Hover over a layer’s FX count for separate effect and animation counts. Use the upper **+** to insert clips and **−** to remove a clip or chained show after confirmation. Select a show to add clips at its end or select a clip to insert after it.

**Chain shows.** Click the chain icon in Show to append a saved show. In Show Library, select a show and click its chain icon. You can also drag a show onto the Show tree or Preview timeline. Drop on a show in the tree to nest it. Drag a branch to reorder it. Each branch is an independent editable copy. The parent show controls framing, while copied clips keep their timing, layers, effects and backgrounds. Save the parent to retain the structure.

**Timeline colors.** Each show has a matching color in the tree and timeline. Use the small minus at the start of a show to collapse it to one block, and plus to expand it for clip editing. Drag a collapsed branch to reposition it. Playback and scrubbing use the original clip timings in both views.

**Merge clips.** Drag a clip vertically out of Preview’s timeline, then drop it onto another clip to add its layers above the target. A horizontal drag reorders clips. To combine several, Ctrl-click individual clips or Shift-click a range in the tree or timeline, then click **Merge clips** or right-click the selection. Numbers indicate the selected clips’ original left-to-right order. Drag rows in the dialog to set the order from front to back. The check mark commits the merge. The leftmost selected clip keeps its timeline position, duration, fades and background. When dragging a selection onto another clip, the drop target supplies these settings. Each clip’s layers stay together in their original order. Use Ctrl+Z to undo.

**Layers.** Expand a clip in Show to see its layers from front to back. Use the lower **+** or right-click the clip or preview to add an image, GIF, video or text. New layers start at 65% scale. Select a layer to adjust its handles, type an angle or apply motion. Unnamed layers use numbered media labels. Hover or edit to see the source filename. Right-click and choose **Edit layer** to change its contents or name. Names stay with the layer when you reorder or save it. Use the arrows to change order and − to remove a layer. The last layer stays until the clip is deleted. Click empty space or the overlapping squares to show every border. Clip timing, fades and transitions apply to the composite.

**Rename items.** In the Show tree, click a name once to select it, pause, then click it again. You can also right-click and choose **Rename** or press **F2**. Press Enter to save or Escape to cancel. This works for the main show, nested shows, clips, layers, animations and effects. Source filenames stay the same.

**Double-click to edit.** Use the arrows beside names to expand or collapse branches. Double-click the main show for Show settings. A chained show opens its branch and lets you edit its name. Double-click a clip in Show or on the Preview timeline for timing, fades and whole-clip effects. Double-click a layer to edit its text or media settings, a group to edit its shared effects, or an animation or effect to open that exact entry. You can also double-click artwork in the preview. For grouped artwork this opens the outer group. Select a child in the tree to edit it separately. Double-clicking a handle still resets that control.

### Crop a still image

Select an image layer in **Show**, then click the crop icon above Remove image background on the right toolbar. You can also right-click the layer and choose **Crop image**. For a single-image clip, selecting the clip is enough.

![Inline crop frame with handles, thirds grid and pixel fields](crop.png)

The original image opens directly in the main preview. Drag over it to mark the area to keep. Hold **Shift** while drawing to match the source aspect ratio. Hold **Shift** while resizing to preserve the current crop ratio. Drag inside the selection to move it, or pull an edge or corner to resize it. Arrow keys move the frame one pixel and Shift with an arrow moves it ten. For exact placement, enter **X**, **Y**, **Width** and **Height** in source pixels, measured from the upper left. Use the reset arrow for the full frame, Esc to cancel or the checkmark to apply.

SpinShow saves a PNG with transparency preserved under the show’s **Clips** folder and replaces only the selected layer's image. The original file, timing, transforms and effects are preserved. Use **Ctrl+Z** to undo. Supported still formats include PNG, JPEG, BMP and WebP.

### Layer groups

![An Ember group with two editable child layers and a shared Flight animation](layer-group.png)

1. Select two or more layers in one clip. Click empty space in the preview to clear the selection and keep the clip visible. Ctrl-click individual layers in the tree or preview, Shift-click a range, or drag a selection rectangle.
2. Press **Ctrl+G** or right-click the selection and choose **Group layers**. When selected layers are separated by others, SpinShow brings them together at the frontmost selected layer, preserving their order. This can change how they overlap other artwork.
3. Select the new group for shared handles. Press **F2** to rename it. Expand it to edit individual layers. Right-click the group and choose **Add Animation/Effect** to apply motion, opacity, blur or any other entry to the combined result. A 50% group opacity fades overlapping images together. A layer behind the group stays unchanged.
4. To reuse a group, select its row and press **Ctrl+D** to duplicate, or **Ctrl+C** and **Ctrl+V** to copy between clips. Save the clip or show to keep the group and its effects.
5. To separate the layers, select the group row and press **Ctrl+U** or choose **Ungroup layers**. SpinShow asks before discarding group effects. Each child keeps its own edits. **Ctrl+Z** undoes ungrouping during the session.

To nest groups, Ctrl-click two group rows or a group and a layer under the same parent. Press **Ctrl+G**. Expand the new parent to edit its children. Each child group applies its own animations and effects first. The parent then processes the combined image. For example, give each child a different rotation and add a single Motion Path to the parent.

Select the parent and press **Ctrl+U** to remove just that level. The confirmation lists the group modifiers that will be deleted. **Cancel** keeps everything. Groups without modifiers ungroup immediately. Ctrl+Shift+G also works. Save a separate copy before opening projects with nested groups in an older version.

### Animation stacks

**Layer animations and effects.** Right-click a layer in Show or right-click the preview with a layer selected. Choose **Add Animation/Effect**. Each choice in the picker appends an entry. **Motion** changes position, size, rotation or shape. **Visual effects** change pixels or transparency and can also vary over time. Mix both on the same layer or add the same type more than once. Select a row under the preview to edit it, use the arrows to reorder it, and click the checkmark to apply the whole list.

### Clip effects and animations

Right-click a clip in Show or on the Preview timeline and choose **Add effect** or **Add animation**. Select a preset, adjust it and apply. Amber rows below the layers act on the combined clip. Mint rows under a layer affect only that layer. New rows go at the bottom. Drag a row above or below another in the same list, or press Ctrl+Up or Ctrl+Down.

### Motion paths

![Bézier path editor with numbered waypoints, adjustable gold handles and a travel time of three seconds](motion-path.png)

**Motion Path.** Right-click a clip, group or child layer, choose **Add Animation/Effect**, then pick **Motion Path**. A path on the parent moves all its children together. A path on one child moves just that layer. Other motion on the same layer adds to the path.

1. Drag the numbered points in the preview. Click empty space to append a point or use **+** to insert one after the selected point. Choose a point by number to edit its X and Y offsets in pixels from the original center. Positive X moves right and positive Y moves down.
2. Use the arrows to reorder points and **−** to remove one. Each path supports 2–24 points. Choose **Direct** for straight segments. Choose **Bézier** and drag a gold square to bend the path. The two handles mirror each other for smooth joins. The curved arrow smooths all handles again.
3. Set **Start** and **Travel time**. Each segment gets an equal share of the travel time. **Once** holds the final point, **Repeat** jumps back to the first point, and **Back and forth** reverses direction at each end. The clip ends playback even if the path is longer. Click the checkmark to apply.

**Start time.** Select an animation or effect in the editor and set **Start** in seconds from the beginning of its clip. The default is 0. Each entry has its own clock, so you can start a pan immediately and add rotation at 2 seconds. Until then, the other entries continue to run. A start at or beyond the clip duration leaves the effect inactive. Existing shows keep their original timing, including end-aligned exits.

Right-click an effect or animation and choose **Copy**. Right-click a layer, clip, nested show or the main show to paste it. A show paste adds an independent copy to every clip in that branch, including nested shows. Each copy retains its own clip-relative start time. Ctrl+Z reverses the whole paste. A merged source clip passes its effects to each of its incoming layers, so overlapping layers may look different after a merge.

With an effect or animation selected, use Enter to edit, F2 to rename, Ctrl+C to copy, Ctrl+X to cut, Ctrl+V to paste, Ctrl+D to duplicate and Delete to remove. Ctrl+Z undoes an edit and Ctrl+Shift+Z redoes it. These commands apply to the active tree selection. While typing a name, Enter saves it and Escape cancels it.

**Stacking order.** Right-click a layer or a selection of layers. **Move back** and **Move forward** move one step. **Move to back** and **Move to front** place the selection at either end while keeping its internal order. The frontmost layer appears first in the tree.

**Select multiple layers.** In the Show tree or on the display, Ctrl-click to toggle layers, Shift-click to select a range in layer order, or press Ctrl+A to select all layers in the active clip. The check-in-corners icon below the tree also selects all. When layers overlap, the display selects the frontmost layer under the pointer. Use the tree to reach layers behind it. The arrows move selected layers together. The minus icon asks before removing them. Each clip needs at least one layer. Click one layer to edit its handles.

**Remove image background** on the right toolbar processes a still image locally with rembg and the u2netp model. Click a pixel in either pane to sample the original color. Adjust **Tolerance** while watching the live checkerboard preview. Zero removes exact matches only. Higher values include more shades. **Solid background** removes the selected color throughout the image, including enclosed areas and matching details in the foreground. **Subject** isolates the foreground instead. Check the transparency grid before applying. SpinShow writes a separate PNG. New text graphics use transparent PNG or animated MOV files.

**Show settings**, beside Save Show, controls the current show’s default background, framing, snap interval and timing for newly added clips. Use the rear color swatch on the right to override the selected clip’s background. Open the background menu above the eyedropper to clear the background or inherit the show default. Clear backgrounds appear as a subtle checkerboard in local previews. Solid black and other colors stay opaque. The checkerboard never appears in exports or on the fan. Show framing applies to all clips, including imported ones.

**History** contains separate Clip and Show lists. Use the arrows or click a revision. Restoring one clip leaves other clips untouched and creates a reversible show change. Ctrl+Z and Ctrl+Shift+Z navigate the show while Show has focus. Set the number of steps in Settings → History (1–500, default 60). Clip and Show undo steps reset when a show opens. The separate [Autosaves list](#show-folders-and-recovery) remains available across sessions.

**Save and Reload.** Right-click a clip or show to save it or restore a saved version. Saving a show embeds a new snapshot of every clip, including its media, layers, effects and settings. Standalone library clips keep their own versions. Choose **Save** on a linked clip and confirm to overwrite that file, or **Save clip as…** to create a separate copy. **Reload** restores the linked file. **Reload from saved show** restores the embedded snapshot when both sources are available. SpinShow keeps the path associations on this PC. Reload asks for confirmation and supports Undo.

**Title cards.** Select the main show or a nested show to see the first frame of its first clip. Right-click the show and choose **Title card** to use a clip from that show or choose a saved `.spinclip`. SpinShow copies the clip, including layers and effects, and loops it in the editor when the show is selected. Removing the card restores the first-frame preview. A title card adds no playback time. Insert it as a timeline clip as well if it should play on the fan.

**Select layers with a rectangle.** Drag from empty space with the left mouse button to select layers fully inside the rectangle. Hold Alt to start over an image. Drag with the right button to select any layer the box touches. Selection uses transformed layer borders, including transparent padding. Shift adds layers, Ctrl toggles them, and Esc cancels the rectangle. A right-click without dragging opens the menu.

**Combined handles and Flatten.** Select a clip in the Show tree or on the timeline to display its handles. Ctrl+A selects every child layer. Select a subset with Ctrl-click, Shift-click or a rectangle to get one box around that selection. Its handles move, scale, rotate or skew only the selected layers. Shift+A toggles the parent handles. Select one child to edit it independently. Right-click a clip and choose **Flatten** to render its layers, effects and animations into one silent 672 × 672 MP4 in `~/Videos/SpinShow/Flattened`. Transparent areas render black. Timing, fades and transitions stay editable on the timeline. Wait until rendering finishes before switching clips. Undo and Redo work in clip history and show history during the session. Keep the video file for Redo. Save an editable copy before flattening if you need to restore the layers after restarting.

**Clip Library** stores self-contained `.spinclip` files in `~/Videos/SpinShow/Clip Library`. Save a clip from its context menu or the right toolbar. Drag the file from the library or Dolphin onto the Preview timeline, or double-click a library entry to insert it after the selected clip. The clip keeps its layers, timing, color, text and effects. Edits do not overwrite the library entry.

**Show Library** lists saved shows and working copies. Double-click a show to open it. Confirm replacement if Preview contains clips. Explicit saves put metadata and each distinct source file into a ZIP archive. Link missing originals before saving. The automatic backup before replacing a display playlist can retain references to unavailable originals. Keep the Package Media directory in place for autosaves that use imported clips.

## Displays and settings

### Linux pairing and additional displays

1. Use the desktop Wi-Fi menu to join each fan once. Save the credentials in NetworkManager and return to your usual network. SpinShow uses saved connection IDs. It does not ask for your password.
2. Open the gear beside the top display selector, the bottom gear on the right, or Ctrl+comma. In **Displays** click **+**. Give each fan a distinct name and select its own saved Wi-Fi profile.
3. Confirm the display entry. Set **Default display at startup** if desired. Apply settings with the check mark.
4. Select the display in the top toolbar. Use **Connect to fan** at bottom left if necessary. Verify the hardware ID at the pairing prompt. Decline if it is unexpected.
5. Repeat steps 1–4 for another display. If already connected, use **Restore Wi-Fi** before changing the saved networks in the desktop. The selector changes one active display at a time. Switching does not publish media.
6. Leave **Connect to default at startup** enabled for automatic connection or use the offline launcher. Switching between fans retains the original network for restoration. Closing SpinShow or clicking **Restore Wi-Fi** asks NetworkManager to reconnect it. A connection you choose manually takes precedence.

Right-click the active display selector and choose **Rename display**, or select a display in **Settings → Displays**, press **F2** and apply the settings. Names must be unique and contain 1–32 characters. Renaming keeps the Wi-Fi profile and display folder intact. Disconnect before removing the active display. Removing the profile leaves the network credentials and local files intact.

### Windows manual Wi-Fi

Add a display in Settings. Supply its name and a unique Wi-Fi label for identification. The label does not change Windows networking. Join the correct fan Wi-Fi in Windows, choose its profile in SpinShow and click Connect. Confirm the hardware ID. The app expects a route to the MS52 at 10.10.10.1 from a 10.10.10.x address. If connection fails, check the network and click Refresh. Disconnect before switching devices and rejoin your normal network manually afterward.

### Display data

Each paired fan has a folder under `~/Videos/SpinShow/Displays/MS52-<hardware ID>` for its playlist, history, cached media and publication records. Removing a profile retains those files. Editable shows are shared. A clip copied from another fan uses its original local cache for rendering. Test Live requires clips already on the selected fan.

Show defaults set framing, padding and snap for new shows. Clip defaults set duration, fades and crossfade for inserted items. Existing edits keep their values.

## Sampling colors

Select the eyedropper on the right. Click a visible pixel inside SpinShow to set the foreground used for new text. Right-click to set the current clip background or, if there is no clip, the show default. Escape cancels. The tool samples the visible composite, including any overlay or checkerboard under the pointer.

The front swatch is the text color. The rear swatch is the current background. Click either to choose a color. Click the bent double arrow at the upper right of the overlapping swatches to swap the colors. If you swap a transparent background to the front, choose a visible color before saving text. The text dialog has its own eyedropper for editing existing text. Background removal uses a separate original-image sampler.

## Keyboard

Press F1 for the shortcut list. With Preview focused, Space toggles playback and Esc stops. Ctrl+G groups layers and Ctrl+U ungroups them. Left and Right seek one second, or five with Shift. Comma and period step frames. Up and Down select clips, Ctrl with Up or Down reorders them. Enter edits, Delete asks before removal, and Ctrl+D duplicates. Use Ctrl+Z to undo and Ctrl+Shift+Z to redo. Ctrl+N starts a new show, Ctrl+O opens, Ctrl+S saves, and Ctrl+Shift+S saves a copy. Text and numeric fields keep their editing keys.

## Create a show

1. Drag local pictures, GIFs or videos onto the window. Drag list entries to reorder them. **Remove** only removes a local timeline entry.
2. Choose **Text graphic → Add text as a new clip**. Click inside the circle to type. Enter adds a line. Use **Search emoji**, then choose emoji motion separately from the overall animation. Click a control outside the circle to see motion. Save to add the design. Right-click the clip in Preview and choose **Edit** to reopen it.
3. **GIFs** searches animated Noto graphics or files in a folder. The Noto picker downloads selected previews over the internet. It uses [Google Noto](https://googlefonts.github.io/noto-emoji-animation/). The bundled color emoji font is distributed under the [SIL Open Font License](../Emoji-LICENSE).
4. Select an item and click the clock at the right of the Preview status row to set its duration and fades in seconds. Shorter durations trim videos and longer durations repeat them. Crossfades overlap the next item, shortening total playback. Each fade is limited to half a clip. Leave fade in and fade out at zero for an uninterrupted crossfade.
5. Select a clip or show and press **Play** for a local preview. Click or drag the timeline to seek. **Full size** opens a 672 × 672 preview with a 638-pixel circular viewing area. **Fit inside circle** keeps all four corners visible. **Use full width** can crop corners.
6. **Save Show** creates a compressed, editable `.spinshow` package including the media. **Export silent MP4** saves a portable copy under Videos/SpinShow.
7. Use **Publish** only when ready to change the display.

## Finding emoji and GIFs

Search results filter as you type. After three characters, a ranked suggestion appears and the first result previews automatically. Hover or use the up and down arrows to preview other matches. Tab completes the search. Choose **Insert emoji** or **Add GIF to playlist** to confirm.


## Preview, test and publish

Use **Copy to Preview** in the Live toolbar to load the display’s show for local editing. The orange **Publish** icon in the Show toolbar replaces Live with the entire top-level show after confirmation, including every nested show. Selecting a clip or branch limits local Play only. Each control follows its own tab when docked. To publish a saved show without loading it into Preview, select a show in **Show Library** and click its orange **Publish** icon. The button stays disabled until you select a visible show. Check the saved show name, duration and active display in the confirmation. Your open Preview stays intact.

**Connect on Publish.** Select a display, then click Publish in Show or Show Library. SpinShow uses the current session when possible. If needed, it connects to the selected display first, even when automatic connection at startup is off. On Windows, join the fan’s Wi-Fi manually. SpinShow verifies the display and reads its live playlist before asking for confirmation. If the connection fails, check power and Wi-Fi, then click Publish again. The failed request is canceled.

**Keep working during Publish.** SpinShow takes a snapshot of the Show timeline when you click Publish. You can edit, save, open another show or play Preview while the confirmed show renders and uploads. Later changes stay local until you publish again. Keep the original source files available until publishing finishes. Stop controls local playback. The display stays reserved for publishing, so switching displays, disconnecting, refreshing Live, copying Live, clearing Live, testing live playback and starting another publish are unavailable. Closing the window during an approved upload lets it finish before SpinShow restores Wi-Fi.

The Live timeline and status row appear only while the Live tab is selected in either dock. Display monitoring continues when the tab is hidden. Choose **Copy to Preview** above the list to edit a local copy. When the stored playlist matches a publication made here, SpinShow reopens the editable show from its local metadata.

Drag local media into Preview. New items start at 15 seconds unless changed in Settings. Drag a clip to move it or drag an edge to trim. Click the clock at the right of the Preview status row to show or hide clip duration, fades, crossfade and snap. Snap is in seconds. Zero disables it. All show edits and automatic saves stay on this PC.

- **Play / Pause** previews the selected clip or show. Select a layer or effect to preview its clip. Select a nested show to play its clips in order, or the top-level show for the entire sequence. Crossfades apply only between clips inside the selection. Pause resumes from the playhead. Stop returns to the selection’s start.
- **Test Live** temporarily plays existing MS52 items in Preview order, using the requested durations. No temporary media slot has been verified. The entire test is blocked if it needs an upload, including new media, fades, transforms or custom padding. Use local Play for those edits.
- **Stop** during a test or the end of a test requests the original playback mode and item. The fan can restart an item but cannot report or restore its exact frame. Keep Wi-Fi connected through restoration.
- **Publish** requires confirmation. The bottom bar tracks rendering, frame encoding, upload and verification. Its percentage uses fixed stage weights and reaches 100% once the display confirms playback. SpinShow sends up to 255 individual clips, totaling up to ten minutes, in timeline order. A still without animation or fades uses a single frame with a duration. Each crossfade is included in the outgoing clip, and the next clip starts after the overlap. SpinShow verifies each file and starts playback at the first entry. The confirmation shows how many files will be kept, removed and uploaded. All replacements are prepared before any files are removed. The display can be blank during upload and may remain blank if the transfer fails. If interrupted, refresh to check the display before retrying.

### Publishing changes

SpinShow compares the ordered IDs, names and durations returned by the fan with the last local publication record for that display. It checks media content, layer settings, timing, framing, effects and crossfades. It can also verify older publications using the corresponding local portable archive. If the previous show cannot be verified, the confirmation will show a full replacement. Cancel to leave the display alone.

- **Append** a clip after 12 unchanged clips and the confirmation should show **Keep 12 · Remove 0 · Upload 1**. An outgoing crossfade can also change the previous clip.
- **Change clip 7** in a 12-clip show and the first six can stay. SpinShow rebuilds the rest in order. A transition into clip 7 may move the first change back to clip 6.
- **Shorten** the show by dropping its final clips and SpinShow removes just those files if the remaining clips match. An identical show needs no uploads. Publish still checks the playlist and starts playback from the first clip.

The MS52 commands verified by SpinShow can append and remove files. There is no verified command to move a stored file to a different position. Reordering in Preview changes your editable show. Publishing that order may require uploading the clips from the first difference onward.

### Clearing a show

The trash icon in the Show header stops Preview and clears its timeline. Ctrl+Z restores it. Source media, saved show files and Live are unaffected.

The Live trash icon stops the show by removing every playlist file from the selected display. This is permanent. The Live trash icon offers to save the playlist first if needed. Publish automatically saves both the outgoing playlist and the new show unless matching saved copies exist. New copies go in separate folders under `~/Videos/SpinShow/Shows` as editable `.spinshow` archives. Autosaves and older `.fanstudio` files can still reference the original media, so keep those sources in place. Missing originals cannot be downloaded from the fan. Review the warning and expand Details to see which files SpinShow will keep or remove. Cancel to keep the display unchanged.

Choose **Do not show this again** when confirming a clear to use two clicks on that panel’s trash icon. The first click turns the icon red. Click the same icon again to proceed. Click elsewhere, switch windows or press Esc to disarm. Restore either warning in **Settings → Warnings**. The save offer and Publish confirmation remain separate.

### Editing and caching

Hover over an action icon for its name and description. Type digits and a decimal point directly into any spin box. Enter rounds to the field precision and clamps to its range. The arrow step controls increments, so you can still enter hundredths of a second. Clear padding displays as black on the MS52. Use the rear swatch on the right toolbar to choose a background color.

On connection, SpinShow records the ordered MS52 playlist under `~/Videos/SpinShow/Displays/MS52-<hardware ID>` and checks saved shows for matching entries and durations. The **Published** subfolder contains the editable show metadata and a matching playlist record for SpinShow. Keep this folder and the associated portable archives for recovery and incremental uploads. SpinShow stores the display name in the local playlist file `current.json`. On the next Publish, SpinShow also embeds the name as JSON in a JPEG comment in the first frame of the first clip. The MS52 playlist interface cannot read this comment back or store a separate JSON file. Renaming alone leaves playback unchanged. The fan provides playlist information without the original media. Select a copied item in Preview and use the chain icon to link its original. SpinShow keeps 672 × 672 copies in `~/Videos/SpinShow/Displays/MS52-<hardware ID>/Cached Clips` for thumbnails and hover previews. Keep source files for editable projects.

### Image sizing and automatic imports

Select a still in the Show tree. Drag a mint corner handle in the circular preview to resize from 10% to 250% with proportions locked. When the longer side comes within 5% of the 638-pixel display diameter, it snaps to that size. Release to keep it, or continue dragging after 500 ms to resize freely for the rest of the drag. Double-click a handle to restore 100%. Scaling is saved per clip. Enlarged areas outside the circle are cropped. Resized clips require Publish to appear on the fan.

Copy down reuses cached media by fan ID. For missing clips, it looks for matching filenames in Videos/SpinShow/Originals, local Downloads, Pictures and Videos. Opening a cloud file can download it. Matches are converted to 672 × 672. A filename match does not establish that the file is identical to the display copy. Use Link original to correct a match or add missing media. The MS52 playlist response provides metadata only.

### Show folders and recovery

Open **Edit → Settings → History** to change **Timeline autosave (minutes)**. The default is **5 minutes**. Enter a whole number from 1 to 1,440. The first edit starts the timer. Further edits do not delay the save. SpinShow also saves the working copy when closing or switching shows.

1. Choose **View → History**. Under **Autosaves**, the newest timeline appears first, with the date and local time.
2. Double-click an entry, press Enter on a selected entry or use the restore arrow. Confirm to replace the preview timeline. Cancel keeps your current edits.
3. SpinShow saves the current timeline before restoring the older one. To reverse a restore, use the Show undo arrow or press **Ctrl+Z** with the editor focused. Restoring leaves the live display and explicitly saved files unchanged.

**History size** also limits the number of autosaves per show (1–500, default 60). As new versions accumulate, the oldest are removed. Switching the selected clip alone does not create another version.

Each show has a folder under `~/Videos/SpinShow/Shows`. **Working copy.json** records the latest timeline and selected clip. The **Autosaves** subfolder holds earlier versions. On startup, SpinShow restores the last working copy with playback stopped. Keep original media and cached clips available because these snapshots reference media files. Use **File → Save Show As** for a portable `.spinshow` archive with available media included.

### Moving, skewing and rotating

Select an image, GIF or video in the Show tree. Stop playback to edit the selected frame. Drag the image itself or its center cross to move it. Drag a selected group to move the layers together. Blue guides snap each axis within 5% of the display diameter to the screen center. Amber guides align centers or edges within 8 display pixels of another Preview clip. The dashed outline and clip number identify the reference. The nearest guide wins on each axis. Release to keep the alignment or keep dragging past 500 ms to move through it. The guides use the clips’ starting positions and transformed frame bounds, including rotation and skew. A local image or decoded thumbnail is needed for each reference. The blue top handle skews horizontally and the blue right handle skews vertically. Drag an amber circular arrow to rotate about the clip center. Hold Shift while rotating to turn around the image center. The dial, ticks and angle label follow the image. The pointer’s distance from the active ring sets the increment. Outside the circle, rotation snaps to 5°. The first 10 mm inside the circle snaps to 15°, and farther inside it snaps to 45°. SpinShow uses the monitor’s reported physical dimensions to measure the rim. A temporary dial shows the active increments with 0° at the top and clockwise angles increasing. An amber marker and small angle label stay visible while the clip is selected for editing. Zero is the original orientation, positive is clockwise, and negative is counterclockwise. Click the angle label and type a signed value with up to four decimal places. Enter applies it without snapping. Esc or clicking away cancels. Angles outside ±180° wrap to the equivalent orientation. These guides appear only in the editor. The status line shows the angle and snap increment as you drag. Mint squares resize proportionally. The display fits all transformed layers in the clip, down to 60% of the normal preview diameter. Selecting different layers keeps the same zoom. Beyond that limit the handles stay at the panel edge. Bringing the clip back into view restores the zoom. This zoom only affects editing, leaving playback and published media at their original framing. Double-click any handle to reset only that adjustment.

These edits are specific to each clip in the show. They are saved with the timeline and rendered into previews, exports and uploads. A stored MS52 clip with edits needs a linked local copy to render.

In the text editor, choose a preset family and use the adjacent mode selector for **Zoom**, **Rotate**, **Flip**, **Slide**, **Scroll** or **Wipe**. Text presets repeat at the selected loop duration. Older Breathe text uses Zoom → Pulse.

### Clip animation and playback

Select a layer and open the motion tool. Use **+** to add animations that play together. Select a row to edit its settings. Choosing a new preset appends an entry. The preview shows the combined result. Apply saves the list with the layer. Expand the layer in **Show** to see its animations. Double-click a branch or right-click it and choose **Edit** to edit it, use the arrows to change the order of transforms, or use **−** to remove just that animation. Double-click the center handle to recenter without changing other edits.

#### Timed visual effects

Choose **Add Animation/Effect** on a layer, a group or a whole clip. Opacity, Blur, Dissolve, Color Dissolve, Pixelate, Grayscale, Sepia and Invert all offer these five modes. Look under **Mode**, **Dissolve mode** or **Pixel motion**. Existing constant, dissolve and pixel motion settings are still available.

| Mode | What happens |
| --- | --- |
| Fade In | Low to high, then stays high |
| Fade Out | High to low, then stays low |
| Fade In/Out | Low to high, holds, then returns to low |
| Fade Out/In | High to low, holds, then returns to high |
| Pulse | Repeats low to high, hold, then low |

**Start** is measured from the beginning of the clip. Until then the effect stays at its initial level. **Fade in** controls the time from low to high. **Fade out** controls the time from high to low. Set each independently in Fade In/Out, Fade Out/In and Pulse. Older effects open with the original time in both fields. **Hold** is the time spent at the turning point. The editor shows the total timing and warns when the clip ends early.

For example, set **Opacity → Fade In/Out**, **Low** to 0%, **High** to 100%, **Start** to 1 second, **Fade in** to 0.5 seconds, **Hold** to 3 seconds and **Fade out** to 1.5 seconds. The layer stays invisible for a second, fades in by 1.5 seconds, stays visible until 4.5 seconds, then fades out by 6 seconds.

![Ember fox with a half-second fade in, three-second hold and one-and-a-half-second fade out](fade.png)

Fade In increases the selected effect. For Opacity this makes the image more visible. For Dissolve and Color Dissolve it removes more pixels. Use Fade Out to reveal those pixels. Pixelate changes the block size, Blur changes the radius, and Grayscale, Sepia and Invert change strength. A group’s opacity applies to its combined contents.

**Color Dissolve.** Right-click a clip and choose **Add effect → Color Dissolve**. For a single layer, select it and use **+** in its animation editor. Click a color in the preview or click the swatch to enter a color. The eyedropper lets you sample the original preview or another part of SpinShow. Set **Start** in seconds from the beginning of the clip. **Duration** sets how long removal takes. A shorter duration is faster. For example, Start 2 s and Duration 0.5 s removes the chosen color between 2 and 2.5 seconds.

Use **Fully dissolved** to tune the same 0–255 tolerance slider used by Remove Background. Zero selects exact matches, 12 is the default, and higher values include more shades. Choose **Before dissolve** to sample again or **Timed playback** to check the timing. These preview choices never change the saved timing. Matching pixels disappear progressively and stay transparent for the rest of the clip. A layer reveals the content underneath it. A whole-clip dissolve reveals the clip background.

The **Visual effects** section in the + menu includes Color Dissolve, Dissolve, Pixelate, Blur, Opacity, Grayscale, Sepia and Invert. Effects run in list order on the layer before motion. Place **Dissolve** below **Pixelate** to remove whole blocks from the nearest Pixelate above it. As the grid shrinks or grows, every pattern follows the current blocks. Move Dissolve above Pixelate or remove Pixelate to restore its independent **Pixel size** (1–128 px). For Pixelate, set the start size and choose **Once**, **Repeat**, or **Back and forth**. Set the end size and transition time for one direction. A smaller end size brings details back into focus. For Dissolve, choose a **Pattern** from Random, Checkerboard, Chase, Explode, Lightning, four directional wipes, Diagonal, Blinds, Spiral, Diamond, Iris and Clock. Hide removes blocks in pattern order. Reveal reverses that order. Select a constant amount or choose Reveal, Hide or Reveal and hide and set the transition duration. Transparent areas reveal the layers underneath.

#### Zoom size and rate

Choose **Add Animation/Effect → Zoom** on a layer, group or clip. **100%** means its placed size. **Rate** is the percentage of that size added or removed per second. **Start** is measured from the beginning of the clip. The item keeps its placed size until that time.

| Mode | Sizes | Playback |
| --- | --- | --- |
| In | Start size → Max size | Grows once |
| Out | Start size → Min size | Shrinks once |
| Both | Min size → Max size → Min size | Makes one round trip |
| Pulse | Min size ↔ Max size | Repeats. **Zoom out first** starts at the maximum. |

Sizes range from 0% to 10,000%. At 0% the item is invisible. **Disappear at end** hides the item for the rest of the clip after In, Out or Both finishes. Otherwise it holds its final size. The editor shows the time needed and warns when the clip is too short.

To zoom through an image, choose **In**, start at **100%**, set **Max size** to **1,100%** and **Rate** to **500%/s**, then enable **Disappear at end**. The image grows for two seconds and reveals whatever is underneath. Give the clip more than two seconds after Start so you can see the disappearance.

![Zoom In from 100% to 1,100% over two seconds with Disappear at end enabled](zoom.png)

Older zooms keep their original easing until you change their size, rate, mode or disappearance setting. The text editor’s preset animations use their own loop duration. For precise zoom timing on text, add Zoom to the text layer in the Show tree.

Use **Pan** for right, left, up or diagonal travel and **Stretch** for horizontal, vertical or squash and stretch. **Rotate** offers continuous spin, rock or turn and return. **Spiral** has In, Out and Both modes. Set the duration per transition, turns, radius and direction. Enable **Rotate while spiraling** to spin the clip about its own center throughout playback, with independent RPM and direction. Short clips automatically limit the transition time to fit.

Live is amber and Preview is mint. Each has a compact status line and a moving playhead. During a show timed by this PC the playheads follow the show clock. The fan reports its current entry without elapsed time, so the standalone playlist position marked ≈ is estimated from the most recent clip change. When joining a running multi-clip playlist, the active clip is highlighted immediately and the playhead syncs on the next change. Single-item loops use an estimate from connection time. Refresh after using the remote.

### Scrubbing and synchronization

Drag the time ruler or the vertical playhead to preview a frame. The clip edges remain trim grips. Releasing during Preview playback resumes at the new position. When stopped, the preview stays on the chosen frame. Stop returns to editing.

The app watches the connected MS52 for item changes without switching Wi-Fi. Its playback marker stays inside the reported entry, with an estimated time based on observed changes. Test Live starts at the first cue regardless of the Preview position. The display does not report frame position or confirm a same-item rewind.

Select a layer in the Show tree and choose **Edit layer** for text or media settings. Use **Add Animation/Effect** on a clip for shared motion. Delete clip requires confirmation and removes only the selected occurrence from the local timeline.
