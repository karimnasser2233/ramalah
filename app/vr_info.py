#!/usr/bin/env python3
"""Ramalah VR launch info (stdlib only + optional QR library).

VR needs a real browser with WebXR, so the standalone app window cannot
host it. This module is the bridge: it finds the laptop's LAN IPv4
address, builds the VR URLs, and (when a QR library is available)
renders a QR code for the LAN URL so Karim can point the Quest Browser
at it and tap Enter VR without typing anything.

Public API:
    get_vr_info() -> {"local_url", "lan_url", "qr_data_url"|None,
                      "lan_ip", "qr_available", "note"}

No network traffic is needed to find the LAN address: a UDP socket is
"connected" to a public address without sending anything, which reveals
the local interface address. If that fails, 127.0.0.1 is used and the
note says the LAN URL is unavailable.
"""

import base64
import io
import socket

ORB_PORT = 3000


def get_lan_ip():
    """Return the machine's LAN IPv4 address, or '127.0.0.1' as fallback."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # No packet is ever sent; connect() only picks the local interface.
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        return ip or "127.0.0.1"
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        sock.close()


def _qr_data_url(url):
    """Render a QR code PNG as a data URL, or None if no QR lib is present.

    Tries segno first (pure Python, BSD), then qrcode (MIT). Both are
    optional dependencies — the VR panel works without them, showing the
    URL as text instead.
    """
    try:
        import segno  # type: ignore

        buf = io.BytesIO()
        segno.make(url).save(buf, kind="png", scale=6, border=2)
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except ImportError:
        pass
    try:
        import qrcode  # type: ignore

        buf = io.BytesIO()
        qrcode.make(url).save(buf, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except ImportError:
        return None


def get_vr_info():
    """Return local + LAN VR URLs and (when possible) a QR code for the LAN URL."""
    lan_ip = get_lan_ip()
    local_url = "http://localhost:3000/vr"
    lan_url = "http://%s:3000/vr" % lan_ip
    qr = _qr_data_url(lan_url)
    note = None
    if lan_ip == "127.0.0.1":
        note = "LAN address not detected — the Quest must be on the same Wi-Fi as this laptop; showing localhost only."
    elif qr is None:
        note = "QR library not installed (pip install segno) — scan is unavailable, open the LAN URL by typing it in the Quest Browser."
    return {
        "local_url": local_url,
        "lan_url": lan_url,
        "qr_data_url": qr,
        "lan_ip": lan_ip,
        "qr_available": qr is not None,
        "note": note,
    }


def open_vr_in_browser():
    """Open the VR room in the default browser (WebXR needs a real browser)."""
    import webbrowser

    info = get_vr_info()
    webbrowser.open(info["local_url"])
    return info


if __name__ == "__main__":
    import json

    print(json.dumps(get_vr_info(), indent=2, ensure_ascii=False))
