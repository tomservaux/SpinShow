"""Display selection is scoped to each worker, including reconnects."""

from contextvars import ContextVar
from uuid import UUID
from library import read_json

from PySide6.QtGui import QColor


target = ContextVar("display", default=None)


def on_display(profile, fn, *args):
    token = target.set(profile)
    try:
        return fn(*args)
    finally:
        target.reset(token)


def settings(path):
    data = read_json(path)
    result = dict(
        displays=[],
        default=None,
        active=None,
        fit=0,
        padding="clear",
        snap=0,
        history_size=60,
        autosave_minutes=5,
        timing=[15.0, 0.0, 0.0, 0.0],
    )
    if not data:
        return result
    try:
        if (
            type(data.get("history_size")) is not int
            or not 1 <= data["history_size"] <= 500
        ):
            data["history_size"] = 60
        minutes = data.get("autosave_minutes")
        if type(minutes) is not int or not 1 <= minutes <= 1440:
            data["autosave_minutes"] = 5
        displays = data["displays"]
        for p in displays:
            if (
                str(UUID(p["wifi"])) != p["wifi"]
                or not p["name"]
                or not p["ssid"]
                or (p["serial"] and len(bytes.fromhex(p["serial"])) != 6)
            ):
                raise ValueError
        if displays and data["default"] not in [p["wifi"] for p in displays]:
            raise ValueError
        data["active"] = data["default"]
        if (
            data["fit"] not in (0, 1)
            or not 0 <= data["snap"] <= 3600
            or (data["padding"] != "clear" and not QColor(data["padding"]).isValid())
        ):
            raise ValueError
        t = data["timing"]
        if (
            len(t) != 4
            or not 0.15 <= t[0] <= 3600
            or not all(0 <= x <= 30 for x in t[1:])
        ):
            raise ValueError
        return data
    except (KeyError, TypeError, ValueError, AttributeError):
        result.update(displays=[], active=None, default=None)
        return result


def selected(data):
    return next((p for p in data["displays"] if p["wifi"] == data["active"]), None)
