# Build and test

Use Python 3.13. The desktop app uses PySide6, Pillow and the executable supplied by imageio-ffmpeg. The optional subject mask is downloaded by rembg when first used. No physical display or model weights are needed to run the automated tests.

## Run the editor from source on Linux

~~~bash
git clone https://github.com/tomservaux/SpinShow.git
cd SpinShow
uv venv --python 3.13 .venv
uv pip install -r requirements.txt
.venv/bin/python studio.py --offline
~~~

With standard Python, use **python3.13 -m venv .venv** followed by **.venv/bin/python -m pip install -r requirements.txt** instead of the two uv commands.

## Verify

~~~bash
QT_QPA_PLATFORM=offscreen .venv/bin/python smoke.py
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest -v
~~~

The smoke check opens a temporary workspace and renders a frame from the packaged example. Linux unit tests use simulated hardware and temporary projects. They exercise the editor, rendering, archives, Wi-Fi restoration, display identity checks and publish safeguards. The suite also checks nested group rendering and undo, Zoom endpoints, independent fade durations and editing during a simulated publish. It does not verify a real display or Windows networking.

## Verify the workspace

Run `QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest test_menus test_controls.Controls.test_tabs test_controls.Controls.test_live_timeline_tab`. These tests drag all three dividers, restore saved sizes, switch Live on and off, and exercise menu commands and About links. They also verify the autosave interval, retention, recovery after reopening a show, cancellation and undo. The update and browser actions use mocks.

## Verify grouped rendering

Run the focused editor and render tests after changing project data or compositing.

~~~bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest -v \
  test_controls.Controls.test_layer_groups \
  test_controls.Controls.test_motion_path_editor \
  test_playback.PlaybackTests.test_group_composite \
  test_playback.PlaybackTests.test_motion_path_render
~~~

The renderer applies each child’s filters and transforms, composites each group on transparency, applies its stack, then combines the remaining layers and applies the parent clip stack. Group membership is stored in each clip’s metadata as disjoint runs of back-to-front layer indices. Renaming, reordering and deleting layers must keep these indices valid. Use `motion.pack` and `motion.motions` for variable-length timing data.

## Verify cropping and publishing

Run `QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest test_crop test_publication test_playback.PlaybackTests.test_remove_only_reviewed_entries test_playback.PlaybackTests.test_replace_before_transfer`. The crop tests cover direct manipulation, Shift, source pixels, transparency, undo and portable saves. Publication tests simulate the display and check appends, edits in the middle, trimming, unchanged shows, crossfades and a playlist that changes after review.

When changing how clips render, review the versioned input signatures in `incremental.py`. A different rendered result for identical inputs requires a new signature version and a conservative fallback for older records.

## Build installers

On Linux install Bash, GNU tar, gzip, coreutils and NSIS 3 with its Unicode plugins. From the repository root run the following commands.

~~~bash
bash packaging/build.sh
(cd dist && sha256sum --check SHA256SUMS)
~~~

Use **bash packaging/build.sh --linux-only** to skip NSIS. Linux setup extracts to a temporary directory, installs dependencies into a new virtual environment, runs the offline smoke check and updates the menu launcher. Windows setup uses the py launcher and an isolated environment under the user's LocalAppData directory. Both require internet access.

To build just the Windows installer in a Windows source checkout, create a dist directory and run **makensis packaging\windows.nsi** from the repository root. To test from source on Windows, use these PowerShell commands.

~~~powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 smoke.py
.\.venv\Scripts\python.exe -X utf8 studio.py --offline
~~~

## Source map

| Modules | Responsibilities |
| --- | --- |
| studio, docking, shortcuts, history | Workspace, editing commands and revisions |
| preview_tree, effect_tree, merge_clips, saved_items | Show structure, effect editing, merging, title cards and individual revisions |
| layers, handles, colors, cutout, graphics | Layer and text editing, geometry and color tools |
| motion_dialog, path_editor | Animation stacks, clip-relative timing, waypoints and Bézier handles |
| clip_transform, motion, layer_filters, composition | Shared transform, filter and compositing logic |
| timeline, scrub, previews | Sequencing, rendering and playback |
| packages, showstore, library, show_archive | Portable projects, recovery and per-device caches |
| network, profiles, discovery, display | Connection management, pairing, playlist and playback |
| incremental, publication, transfer | Preflight, per-clip encoding, upload and verification |

Please test changes against a temporary workspace. Keep real device profiles, original media, local logs and network identifiers out of commits.
