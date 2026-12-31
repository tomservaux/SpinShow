from PySide6.QtWidgets import QPushButton
from PySide6.QtGui import QIcon, QPixmap, QPainter
from PySide6.QtCore import QSize, Qt
from PySide6.QtSvg import QSvgRenderer

hotkeys = {
    "Play": "Space",
    "Pause": "Space",
    "Stop": "Esc",
    "Keyboard shortcuts": "F1",
    "Load Show": "Ctrl+O",
    "Save Show": "Ctrl+S",
    "Remove": "Delete",
    "Export silent MP4": "Ctrl+E",
    "Add media": "Ctrl+I",
    "Text graphic": "Ctrl+T",
    "New show": "Ctrl+N",
    "Settings": "Ctrl+,",
}
paths = {
    "Group layers": "M3 3h12v12H3z M9 9h12v12H9z",
    "Clip timing": "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 6v6l4 2",
    "Fit inside circle": "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M6 7h12v10H6z",
    "Use full width": "M2 5h20v14H2zM5 12h14m-3-3 3 3-3 3M8 9l-3 3 3 3",
    "Eyedropper":"M15 8l4-5a2 2 0 0 1 3 3l-5 4 M10 5l9 9 M12 7 3 16l-1 6 6-1 9-9 M6 14l4 4",
    "Swap foreground and background":"M3 7h17m-5-5 5 5-5 5M21 17H4m5-5-5 5 5 5",
    "Undo clip": "M19 12H5m6-6-6 6 6 6",
    "Redo clip": "M5 12h14m-6-6 6 6-6 6",
    "Undo show": "M19 12H5m6-6-6 6 6 6",
    "Redo show": "M5 12h14m-6-6 6 6-6 6",
    "Crop image": "M6 2v14a2 2 0 0 0 2 2h14M2 6h14a2 2 0 0 1 2 2v14M10 14l11-11",
    "Remove image background": "M3 8V3h5M16 3h5v5M3 16v5h5M16 21h5v-5 M7 17l8-8 2 2-8 8zM6 6v5M3.5 8.5h5M14 4v3M12.5 5.5h3",
    "Edit layer": "M4 16 17 3l4 4L8 20l-5 1zM14 6l4 4",
    "Center layer": "M12 2v6m0 8v6M2 12h6m8 0h6M12 5a7 7 0 1 1 0 14a7 7 0 1 1 0-14",
    "Reset transform": "M4 10a8 8 0 1 1 1 6M4 4v6h6M9 10h6v5H9z",
    "Duplicate clip": "M4 15H2V2h13v2M7 7h14v14H7zM10 14h8m-4-4v8",
    "Add layer": "M4 12h16M12 4v16",
    "Remove layer": "M4 12h16",
    "Raise layer": "M12 20V4m-7 7 7-7 7 7",
    "Lower layer": "M12 4v16m-7-7 7 7 7-7",
    "Select all layers": "M3 7V3h4m10 0h4v4m0 10v4h-4M7 21H3v-4M7 12l3 3 7-7",
    "Show all borders": "M3 3h13v13H3zM8 16v5h13V8h-5",
    "Settings": "M10 2h4l.5 3 2 .9 2.6-1.5 2 3.5-2.4 2 .1 3.4 2.3 2-2 3.5-3-1.1-1.6.9-.5 3.4h-4l-.5-3.4-1.6-.9-3 1.1-2-3.5 2.3-2 .1-3.4-2.4-2 2-3.5 2.6 1.5 2-.9z M15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0",
    "Keyboard shortcuts": "M2 5h20v14H2z M6 9h.1M10 9h.1M14 9h.1M18 9h.1M6 12h.1M10 12h.1M14 12h.1M18 12h.1M8 15h8",
    "New show": "M5 2h9l5 5v15H5zM14 2v6h5M9 14h6M12 11v6",
    "Add display": "M2 4h18v11H2z M8 19h5 M11 15v4M19 15v8M15 19h8",
    "Rename display": "M9 3h6m-3 0v18m-3 0h6M8 7H2v10h6m8-10h6v10h-6",
    "Edit display": "M4 16L17 3l4 4L8 20l-5 1zM14 6l4 4",
    "Remove display": "M4 6h16 M9 6V3h6v3 M6 6l1 15h10l1-15M10 10v7M14 10v7",
    "Cancel": "M5 5l14 14M19 5L5 19",
    "Apply settings": "M4 12l5 5L20 6",
    "Clip animation": "M3 12h4M2 7h7M2 17h7M15 4l7 8-7 8-7-8z M14 9l4 3-4 3z",
    "Apply animation": "M4 12l5 5L20 6",
    "Cancel animation": "M5 5l14 14M19 5L5 19",
    "Reset animation": "M3 10a9 9 0 1 1 2 7 M3 4v7h7",
    "Cached Clips": "M2 6h8l2 2h10v12H2z M2 10h20 M10 13l4 2-4 2z",
    "Copy playlist from MS52": "M3 3h13v3H3zM3 10h9M3 15h9M3 20h9M18 9v12m-4-4 4 4 4-4",
    "Publish": "M12 15V3m-6 6 6-6 6 6M3 15v4a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4",
    "Load Show": "M2 17V5h8l2 2h8v3M2 19l3-8h17l-3 8z",
    "Save Show": "M4 3h13l4 4v14H4z M8 3v6h8V3 M8 21v-8h9v8",
    "Add media": "M12 4H3v16h17v-7M4 17l5-6 4 4 2-2 5 5 M18 2v8M14 6h8",
    "Text graphic": "M4 8V4h16v4M12 4v16M8 20h8",
    "GIFs": "M2 6h20v14H2z M6 3h12 M9 10l6 3-6 3z",
    "Remove": "M4 6h16 M9 6V3h6v3 M6 6l1 15h10l1-15M10 10v7M14 10v7",
    "Padding": "M12 3C8 8 5 11 5 15a7 7 0 0 0 14 0c0-4-3-7-7-12z M8 15q0 3 3 3",
    "Clear": "M3 3h18v18H3zM3 21L21 3",
    "Export silent MP4": "M4 14v6h16v-6M12 3v13M7 11l5 5 5-5",
    "Play selected": "M5 5h2M5 12h2M5 19h2M11 5l10 7-10 7z",
    "Loop selected": "M3 10V8q0-3 3-3h14l-3-3M20 5l-3 3M21 14v2q0 3-3 3H4l3 3M4 19l3-3M11 11l1-1v4",
    "Resume playlist": "M3 5h17M3 10h10M3 15h7M3 20h7M15 13l6 4-6 4z",
    "Link original": "M9 14l6-6 M8 10L5 13a4 4 0 0 0 6 6l3-3 M16 14l3-3a4 4 0 0 0-6-6l-3 3",
    "Full size • 672 × 672": "M3 9V3h6 M15 3h6v6 M21 15v6h-6M9 21H3v-6",
    "↑ Take Live": "M12 21V4M5 11l7-7 7 7",
    "↓ Back to Preview": "M12 3v17M5 13l7 7 7-7",
    "Preview": "M2 4h20v13H2z M12 17v4M7 21h10",
    "Test Live": "M12 10a2 2 0 1 0 .01 4 2 2 0 0 0-.01-4 M8 7a6 6 0 0 0 0 10 M16 7a6 6 0 0 1 0 10M5 4a10 10 0 0 0 0 16M19 4a10 10 0 0 1 0 16",
    "Both": "M2 3h15v5H7v8H2zM8 9h14v12H8z M13 12l5 3-5 3z",
    "Pause": "M6 4h4v16H6zM14 4h4v16h-4z",
    "Play": "M6 3l15 9-15 9z",
    "Stop": "M5 5h14v14H5z",
    "Send show to MS52": "M3 20l18-16-5 17-6-6-7-3 18-8M10 15L21 4",
    "Connect to fan": "M2 8q10-9 20 0 M5 12q7-6 14 0 M8 16q4-4 8 0 M12 20h.1",
    "Restore Wi-Fi": "M3 11a9 9 0 1 1 2 7 M3 4v7h7 M9 13q3-3 6 0M12 16h.1",
    "Refresh display": "M3 10a9 9 0 0 1 16-4l2 3M21 3v6h-6M21 14a9 9 0 0 1-16 4l-2-3M3 21v-6h6",
    "Choose text color": "M12 3C1 3-1 18 10 21c6 1-2-7 6-6C25 16 23 3 12 3z M7 10h.3M11 7h.3M16 9h.3",
    "Search emoji": "M12 2a10 10 0 1 1-.01 0M8 9h.3M16 9h.3M7 14q5 6 10 0",
    "Back": "M20 12H4M11 5l-7 7 7 7",
    "Rendering…": "M12 2a10 10 0 1 1-.01 0M12 6v6l4 2",
}
paths["Clear Preview"] = paths["Clear show"] = paths["Remove"]
paths["Check for updates"] = paths["Refresh display"]
paths["Install update"] = paths["Export silent MP4"]
paths["Swap foreground and background"] = "M2 7h10q5 0 5 5v10M7 2 2 7l5 5M12 17l5 5 5-5"
paths["Refresh library"] = paths["Refresh display"]
paths["Merge clips"] = "M3 4h6v5H3zM15 4h6v5h-6zM6 10v3h12v-3M12 13v3M7 16h10v5H7z"
paths["Add clip"] = paths["Add layer"]
paths["Remove clip"] = paths["Remove layer"]
paths["Chain show"] = paths["Link original"]
paths["Insert clip"] = "M3 4h18v16H3zM8 4v16M12 12h6m-3-3v6"
paths["Show settings"] = (
    "M3 6h5m4 0h9M3 12h10m4 0h4M3 18h3m4 0h11M8 4h4v4H8zM13 10h4v4h-4zM6 16h4v4H6z"
)
paths["Inherit background"] = paths["Reset transform"]
paths["Save clip"] = "M4 3h12l5 5v13H3V3z M8 3v6h8V3 M10 12l5 3-5 3z"
paths["Add animation"] = paths["Add layer"]
paths["Remove animation"] = paths["Remove layer"]
paths["Move animation up"] = paths["Raise layer"]
paths["Move animation down"] = paths["Lower layer"]
paths["Add media layer"] = paths["Add media"]
paths["Add text layer"] = paths["Text graphic"]
hints = {
    "Show settings": "Show settings • Framing, default background, snap and new clip timing",
    "Inherit background": "Use the show background for this clip",
    "Save clip": "Save this entire clip with its layers and effects to Clip Library",
    "Merge clips": "Merge clips • Ctrl-click or Shift-click clips, then arrange their layer order",
    "Add clip": "Add clips to this show or after the selected clip",
    "Remove clip": "Remove the selected clip or chained show from Preview",
    "Chain show": "Chain show • Append an editable copy to Preview",
    "Insert clip": "Insert an editable copy after the selected Preview clip",
    "Add media layer": "Add an image, GIF or video over this clip",
    "Add text layer": "Add a text layer over this clip",
    "Edit layer": "Edit the selected layer • Enter",
    "Center layer": "Center the selected layer",
    "Reset transform": "Reset the selected layer’s position, scale, rotation and skew",
    "Duplicate clip": "Duplicate the entire clip with its layers • Ctrl+D",
    "Select all layers": "Select all layers in this clip • Ctrl+A",
    "Show all borders": "Deselect the layer and show all layer borders",
    "Clear Preview": "Clear Preview • Remove every clip from the Preview timeline",
    "Clear show": "Clear show • Stop playback and remove all files from the active display",
    "Clip animation": "Layer animations and effects • Rotate, dissolve, pixelate or blur",
    "Reset animation": "Reset this effect to its defaults",
    "Clear": "Reset padding to clear",
    "Test Live": "Test Live • Temporarily cue stored clips without uploading. Stop restores the previous playback mode.",
    "Pause": "Pause local preview",
    "Play": "Preview the selected clip or show on this PC",
    "Both": "Both • Preview on the PC and play on the MS52",
    "Preview": "Preview • Play only on this PC",
    "Stop": "Stop preview or end Test Live and restore previous playback",
    "Loop selected": "Loop selected item on the fan",
    "Resume playlist": "Resume the default MS52 playlist",
    "Link original": "Link an original for the selected Preview clip",
    "GIFs": "Search animated GIFs",
    "Remove": "Remove selected clip from your show",
    "Restore Wi-Fi": "Disconnect from fan and restore previous Wi-Fi",
    "Copy playlist from MS52": "Copy to Preview • Load the entire Live playlist for editing, keeping its order and durations. The display keeps playing.",
    "Publish": "Publish the entire show • All clips and nested shows replace Live after confirmation, regardless of selection.",
    "↑ Take Live": "Take the timeline live using timed playback from this PC",
    "↓ Back to Preview": "Return to preview or recall the last live show",
    "Play selected": "Play selected fan item once",
}


def icon(name, color="#d4dee9"):
    key = "Padding" if name.startswith("Padding") else name
    path = paths.get(key, "M4 12l5 5L20 6")
    fill = color if key in ("Play", "Stop") else "none"
    weight = 2.4 if key == "Publish" else 1.75
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{path}" fill="{fill}" stroke="{color}" stroke-width="{weight}" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    QSvgRenderer(svg.encode()).render(p)
    p.end()
    return QIcon(pix)


class Action(QPushButton):
    def __init__(self, name):
        super().__init__()
        self.setFixedSize(32, 30)
        self.setIconSize(QSize(23, 23) if name == "Publish" else QSize(18, 18))
        self.setCursor(Qt.PointingHandCursor)
        self.setText(name)

    def setText(self, name):
        self.setProperty("command", name)
        self.setAccessibleName(name)
        self.setToolTip(
            hints.get(name, name) + ("  ·  " + hotkeys[name] if name in hotkeys else "")
        )
        self.setIcon(
            icon(
                name,
                "#351c0b"
                if name == "Publish"
                else "#09231f"
                if name in ("Apply animation", "Play", "Pause")
                else "#ffac91"
                if name in ("Clear show", "Clear Preview")
                else "#d4dee9",
            )
        )
