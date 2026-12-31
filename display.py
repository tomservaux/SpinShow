import socket, struct, time, select, logging
from queue import Empty
from discovery import find, crc
from network import current, interface, windows_address, WINDOWS
from profiles import target
import json, subprocess


def packet(code, payload=b""):
    b = struct.pack("<BBH", 104, code, len(payload)) + payload
    return b + crc(b)


class WifiDisconnected(RuntimeError):
    """The selected Wi-Fi is no longer active before the handshake."""


class Display:
    def __init__(self, cancel=None, identify=False):
        self.profile = target.get()
        self.identify = identify
        self.cancel = cancel
        self.buf = b""
        self.s = None

    def __enter__(self):
        # The paired fan can miss a UDP announcement while still accepting TCP.
        # Only retry the read-only handshake, never playback or upload commands.
        for attempt in range(2):
            if self.cancel and self.cancel.is_set():
                raise InterruptedError
            if not self.profile:
                raise RuntimeError("Select a paired display first.")
            if WINDOWS:
                return self._open(windows_address())
            if current() != self.profile["wifi"]:
                raise WifiDisconnected(
                    "Fan Wi-Fi disconnected. Use Connect to fan to reconnect."
                )
            info = json.loads(
                subprocess.check_output(
                    ["ip", "-j", "-4", "addr", "show", "dev", interface()]
                )
            )
            address = next(
                (
                    a["local"]
                    for d in info
                    for a in d["addr_info"]
                    if a["local"].startswith("10.10.10.")
                ),
                None,
            )
            if not address:
                raise RuntimeError(
                    "Waiting for a fan Wi-Fi address. Refresh in a few seconds."
                )
            if attempt:
                try:
                    find(self.profile["serial"])
                except OSError:
                    pass
            try:
                return self._open(address)
            except OSError as exc:
                if attempt:
                    raise RuntimeError(
                        f"Connected to fan Wi-Fi, but MS52 did not finish connecting. Refresh to retry. ({exc})"
                    ) from exc

    def _open(self, address):
        self.buf = b""
        self.s = socket.create_connection(
            ("10.10.10.1", 50110), 5, source_address=(address, 0)
        )
        self.s.settimeout(0.8)
        try:
            for cmd in (16, 17, 18):
                self.s.sendall(packet(cmd, b"\x02" if cmd == 16 else b""))
                data = self.receive(cmd, 12)
            serial = data[8:14].hex().upper()
            if (
                len(data) < 76
                or serial in ("000000000000", "FFFFFFFFFFFF")
                or data[69] != 0
                or struct.unpack_from("<HHH", data, 70) != (638, 672, 672)
            ):
                raise ValueError("Unsupported fan. Expected MS52 with 672 × 672 input.")
            if serial != self.profile["serial"] and not (
                self.identify and not self.profile["serial"]
            ):
                raise ValueError(
                    "Display ID mismatch. Check the selected Wi-Fi profile."
                )
            self.serial = serial
            self.params = data
            return self
        except Exception:
            self.s.close()
            raise

    def __exit__(self, *args):
        self.s.close()

    def take_packet(self):
        if len(self.buf) < 4:
            return None
        n = int.from_bytes(self.buf[2:4], "little") + 6
        if len(self.buf) < n:
            return None
        msg, self.buf = self.buf[:n], self.buf[n:]
        if msg[0] != 104 or crc(msg[:-2]) != msg[-2:]:
            raise ValueError("Invalid display reply")
        return msg[1], msg[4:-2]

    def receive(self, code, timeout):
        end = time.monotonic() + timeout
        beat = time.monotonic()
        while time.monotonic() < end:
            if self.cancel and self.cancel.is_set():
                raise InterruptedError
            while (message := self.take_packet()) is not None:
                if message[0] == code:
                    return message[1]
            if code in (16, 17, 18) and time.monotonic() - beat > 1.5:
                self.s.sendall(packet(code, bytes([2]) if code == 16 else b""))
                beat = time.monotonic()
            elif time.monotonic() - beat > 2:
                self.s.sendall(packet(20))
                beat = time.monotonic()
            try:
                part = self.s.recv(65535)
            except socket.timeout:
                continue
            if not part:
                raise ConnectionError("Display closed connection. Refresh to retry.")
            self.buf += part
        raise TimeoutError(f"MS52 response timed out ({code}). Refresh to retry.")

    def playlist(self):
        self.s.sendall(packet(49))
        buf = b""
        for i in range(256):
            data = self.receive(49, 65 if not i else 40)

            if not i and data in (b"", b"\0\0"):
                return []
            if len(data) < 2 or data[1] != i:
                raise ValueError("Incomplete playlist")
            buf += data[2:]
            if i + 1 == data[0]:
                break
        if len(buf) % 180:
            raise ValueError("Unexpected playlist format")
        return [
            (
                buf[i : i + 101].split(b"\0")[0].decode("utf8", "replace"),
                buf[i + 108 : i + 116],
                int.from_bytes(buf[i + 104 : i + 106], "little"),
            )
            for i in range(0, len(buf), 180)
        ]

    def playback(self):
        self.s.sendall(packet(53, bytes([0, 0])))
        reply = self.receive(53, 8)
        if len(reply) != 2 or reply[0] not in (0, 1):
            raise ValueError("Unexpected MS52 playback status.")
        return tuple(reply)

    def set_playback(self, mode, number):
        self.s.sendall(packet(53, bytes((mode, number))))
        # A queued status announcement can refer to the previous file.
        end = time.monotonic() + 12
        while time.monotonic() < end:
            try:
                response = self.receive(53, min(1.3, end - time.monotonic()))
                if response == bytes([mode - 1, number]):
                    return tuple(response)
            except TimeoutError:
                pass
            self.s.sendall(packet(53, bytes([0, 0])))
            time.sleep(0.2)
        raise TimeoutError(
            "Playback not confirmed. Refresh display to check the current item."
        )


def playlist():
    with Display() as d:
        items = d.playlist()
        return items, d.playback() if items else None


def remove_entries(d, expected, report, *, keep=0):
    """Remove only reviewed entries in descending order. Never retry a deletion."""
    if not expected or len(expected) > 255:
        raise ValueError("Expected between 1 and 255 files.")
    if d.playlist() != expected:
        raise ValueError("Playlist changed. Review the files again.")
    if not 0 <= keep <= len(expected):
        raise ValueError("Invalid number of files to retain.")
    total = len(expected) - keep
    for number in range(len(expected), keep, -1):
        # MissYou playlist editor uses 0 and a one-based file number.
        d.s.sendall(packet(50, bytes([0, number])))
        response = d.receive(50, 30)
        if not response or response[0] != 0:
            raise ValueError("File removal was not confirmed. Refresh the display.")
        if d.playlist() != expected[: number - 1]:
            raise ValueError("Unexpected playlist after removal. Refresh the display.")
        report(len(expected) - number + 1, total)


def clear_show(entries, report):
    with Display() as d:
        remove_entries(d, entries, report)
    return [], None


def select_item(index, expected, mode):
    with Display() as d:
        return cue_item(d, index, expected, mode)


def cue_item(d, index, expected, mode):
    if d.playlist() != expected:
        raise ValueError("Playlist changed. Refresh first.")
    state = d.playback()
    if mode == 0:
        if not state[0]:
            return state
        # Continue with the next entry in normal sequential playback.
        return d.set_playback(1, state[1] % len(expected) + 1)
    number = index + 1
    if mode == 2:
        if state == (1, number):
            return state
        if state != (0, number):
            d.set_playback(1, number)
    return d.set_playback(mode, number)


def live_show(entries, cues, stop, progress, jumps=None):
    """Cue by stored ID, retaining one verified connection during the show."""
    with Display() as d:
        current_items = d.playlist()
        if current_items != entries:
            raise ValueError("Fan playlist changed. Refresh first.")
        original_mode, original_n = d.playback()
        if not 1 <= original_n <= len(entries):
            raise ValueError("Unable to identify the current show. Test canceled.")
        ids = [item[1] for item in entries]
        numbers = [ids.index(key) + 1 for key, duration in cues]
        active = False
        starts = []
        elapsed = 0
        for _, duration in cues:
            starts.append(elapsed)
            elapsed += duration

        def requested(default):
            if jumps is None:
                return default
            while True:
                try:
                    default = jumps.get_nowait()
                except Empty:
                    return default

        cue_index = 0
        try:
            while not stop.is_set():
                cue_index = requested(cue_index)
                if not 0 <= cue_index < len(cues):
                    break
                number = numbers[cue_index]
                duration = cues[cue_index][1]
                active = True
                d.set_playback(1, number)
                if stop.is_set():
                    break
                d.set_playback(2, number)
                previous = beat = time.monotonic()
                elapsed = starts[cue_index]
                progress(elapsed, number, cue_index)
                remaining = duration
                while remaining > 0:
                    if stop.wait(0.06):
                        break
                    jump = requested(None)
                    if jump is not None:
                        cue_index = jump
                        break
                    now = time.monotonic()
                    remaining -= now - previous
                    previous = now
                    progress(elapsed + duration - max(0, remaining), number, cue_index)
                    if now - beat > 2:
                        d.s.sendall(packet(20))
                        d.receive(20, 6)
                        beat = now
                else:
                    cue_index += 1
        finally:
            if active:
                try:
                    d.set_playback(1, original_n)
                    if original_mode:
                        d.set_playback(2, original_n)
                    if d.playback() != (original_mode, original_n):
                        raise RuntimeError("Playback change unconfirmed")
                except (OSError, RuntimeError, ValueError):
                    # Restore by stable media ID if a transport interruption closed
                    # the first session. Never upload or modify the playlist.
                    try:
                        state = select_item(
                            original_n - 1, entries, 2 if original_mode else 1
                        )
                        if state != (original_mode, original_n):
                            raise RuntimeError()
                    except Exception as exc:
                        raise RuntimeError(
                            "Test ended. Could not verify return to the original show. Check the display."
                        ) from exc
    return entries, (original_mode, original_n)


def monitor_status(fan, cancel, report):
    # The fan also pushes clip changes between replies. Read immediately,
    # independent of the request cadence, and never pace queued replies.
    previous = None
    last = next_query = time.monotonic()
    while not cancel.is_set():
        now = time.monotonic()
        if now - last > 8:
            raise TimeoutError("Lost playback status")
        if now >= next_query:
            fan.s.sendall(packet(53, b"\x00\x00"))
            next_query = now + 0.4
        latest = None
        while not cancel.is_set():
            while (message := fan.take_packet()) is not None:
                code, data = message
                if code == 53 and len(data) == 2 and data[0] in (0, 1):
                    latest = tuple(data)
            timeout = 0 if latest else min(0.2, max(0, next_query - time.monotonic()))
            if not select.select([fan.s], [], [], timeout)[0]:
                break
            chunk = fan.s.recv(65535)
            if not chunk:
                raise ConnectionError("Display disconnected")
            fan.buf += chunk
        if latest and not cancel.is_set():
            last = time.monotonic()
            if latest != previous:
                logging.getLogger("spinshow.clock").debug(
                    "Playback %s at %.3f", latest, last
                )
                previous = latest
            report(latest, last)


def follow_playback(cancel, report):
    """A status connection can only read playback state."""
    while not cancel.is_set():
        try:
            with Display(cancel) as fan:
                monitor_status(fan, cancel, report)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            if cancel.is_set():
                return
            report(None, time.monotonic())
            cancel.wait(5)


def identify():
    with Display(identify=True) as fan:
        return fan.serial
