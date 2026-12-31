"""Own one Wi-Fi session. Pipe EOF also restores Wi-Fi after a GUI crash."""

import sys, os, subprocess, signal, select, json
from pathlib import Path

WINDOWS = sys.platform == "win32"
CACHE = Path.home() / ".local/state/spinshow"
CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
STATE = CACHE / "previous.json"


def interface():
    override = os.environ.get("SPINSHOW_WIFI_INTERFACE")
    if override:
        return override
    if STATE.is_file():
        saved = json.loads(STATE.read_text()).get("interface")
        if saved:
            return saved
    rows = nm("-t", "-e", "no", "-f", "DEVICE,TYPE", "device", "status").splitlines()
    for row in rows:
        name, _, kind = row.rpartition(":")
        if name and kind == "wifi":
            return name
    raise RuntimeError("No Wi-Fi adapter found in NetworkManager.")


class ManualSession:
    """Windows leaves network selection and restoration to the user."""

    def __init__(self):
        from io import StringIO

        self.stdin = StringIO()
        self.returncode = 0

    def poll(self):
        return 0 if self.stdin.closed else None


def windows_address():
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
        route.connect(("10.10.10.1", 50110))
        address = route.getsockname()[0]
    if not address.startswith("10.10.10."):
        raise RuntimeError("Join the MS52 Wi-Fi in Windows, then refresh.")
    return address


def nm(*args):
    p = subprocess.run(
        ["nmcli", "-w", "48", *args], text=True, capture_output=True, timeout=55
    )
    if p.returncode:
        raise RuntimeError(p.stderr.strip() or "NetworkManager unavailable")
    return p.stdout.strip()


def current():
    value = nm("-g", "GENERAL.CON-UUID", "device", "show", interface())
    return "" if value == "--" else value


def restore():
    if not STATE.exists():
        return
    record = json.loads(STATE.read_text())
    previous = record["uuid"]
    fan = record.get("fan")
    if record.get("interface"):
        os.environ["SPINSHOW_WIFI_INTERFACE"] = record["interface"]
    now = current()
    if now != previous and (now in (fan, record.get("from")) or not now):
        if previous:
            try:
                nm("connection", "up", "uuid", previous, "ifname", interface())
            except Exception:
                if current() in (fan, record.get("from")):
                    nm("device", "disconnect", interface())
                raise
        elif now in (fan, record.get("from")):
            nm("device", "disconnect", interface())
    STATE.unlink(missing_ok=True)


def main():
    import fcntl

    if "--restore" not in sys.argv:
        if len(sys.argv) != 4 or sys.argv[1] != "--profile":
            raise SystemExit("Start network management from SpinShow.")
        fan, ssid = sys.argv[2:4]
    lock = open(CACHE / "lock", "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        print("SpinShow is already open.", flush=True)
        return
    stopping = False

    def stop(*args):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    def closed():
        return stopping or bool(select.select([sys.stdin], [], [], 0.15)[0])

    try:
        if "--restore" in sys.argv:
            return
        if STATE.exists():
            restore()
        # Preserve the same adapter while NetworkManager reorders devices.
        os.environ["SPINSHOW_WIFI_INTERFACE"] = interface()
        previous = current()
        source = previous
        while not stopping:
            if source != fan:
                nearby = nm(
                    "-t",
                    "-e",
                    "no",
                    "-f",
                    "BSSID,SSID",
                    "device",
                    "wifi",
                    "list",
                    "ifname",
                    interface(),
                    "--rescan",
                    "yes",
                )
                if not any(line[18:] == ssid for line in nearby.splitlines()):
                    raise RuntimeError(
                        "Display not visible. Check power and try connecting again."
                    )
                if closed() or current() != source:
                    return
                tmp = STATE.with_suffix(".tmp")
                tmp.write_text(
                    json.dumps(
                        {
                            "uuid": previous,
                            "fan": fan,
                            "from": source,
                            "interface": interface(),
                        }
                    )
                )
                tmp.replace(STATE)
                if closed():
                    return
                nm("connection", "up", "uuid", fan, "ifname", interface())
            if current() != fan:
                raise RuntimeError("Fan Wi-Fi unavailable")
            print("ready", flush=True)
            while not closed():
                pass
            if stopping:
                return
            line = sys.stdin.readline()
            if not line:
                return
            source = fan
            fan, ssid = json.loads(line)
            if current() != source:
                raise RuntimeError(
                    "Wi-Fi changed outside SpinShow. Reconnect when ready."
                )
    except Exception as exc:
        print(str(exc), flush=True)
    finally:
        try:
            restore()
        finally:
            lock.close()


if __name__ == "__main__":
    main()
