"""Read-only MissYou announcements on the active Wi-Fi LAN."""

import socket, struct, secrets, subprocess, json, time, ipaddress


def crc(data):
    value = 65535
    for b in data:
        value ^= b
        for _ in range(8):
            value = (value >> 1) ^ (0xA001 if value & 1 else 0)
    return struct.pack("<H", value)


def announcement(data):
    if (
        len(data) < 45
        or data[:2] != b"h\x01"
        or int.from_bytes(data[2:4], "little") != len(data) - 6
        or crc(data[:-2]) != data[-2:]
    ):
        return
    return data[6:31].split(b"\0")[0].decode("utf8", "replace").strip() or "MissYou"


def find(serial=None):
    from network import interface

    adapter = interface()
    devices = json.loads(
        subprocess.check_output(["ip", "-j", "-4", "addr", "show", "up"])
    )
    info = next(
        (
            a
            for d in devices
            if d["ifname"] == adapter
            for a in d["addr_info"]
            if "broadcast" in a
        ),
        None,
    )
    if not info:
        raise RuntimeError("Connect to Wi-Fi first.")
    net = ipaddress.ip_network((info["local"], info["prefixlen"]), strict=False)
    if not net.is_private:
        raise RuntimeError("Select a private Wi-Fi network.")
    msg = struct.pack("<BBH", 104, 0, 4) + secrets.token_bytes(4)
    found = {}
    with (
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener,
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender,
    ):
        listener.bind(("", 50105))
        sender.bind((info["local"], 0))
        sender.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for _ in range(3):
            sender.sendto(msg + crc(msg), (info["broadcast"], 50100))
            end = time.monotonic() + 1.5
            while time.monotonic() < end:
                listener.settimeout(max(0.01, end - time.monotonic()))
                try:
                    data, (host, _) = listener.recvfrom(2048)
                except socket.timeout:
                    break
                name = announcement(data)
                if (
                    name == "MS52"
                    and ipaddress.ip_address(host) in net
                    and (not serial or data[31:37] == bytes.fromhex(serial))
                ):
                    return {host: name}
    return found


if __name__ == "__main__":
    print(find())
