"""LAN address discovery and QR codes for pairing the tablet."""

from __future__ import annotations

import io
from dataclasses import dataclass

from PySide6.QtGui import QImage
from PySide6.QtNetwork import QAbstractSocket, QNetworkInterface

WINDOWS_HOTSPOT_PREFIX = "192.168.137."   # default subnet of Windows "Mobile hotspot"


@dataclass(frozen=True)
class LanAddress:
    ip: str
    interface: str

    @property
    def is_hotspot(self) -> bool:
        return self.ip.startswith(WINDOWS_HOTSPOT_PREFIX)

    @property
    def label(self) -> str:
        tag = "  ·  Windows hotspot" if self.is_hotspot else ""
        return f"{self.ip}  ({self.interface}){tag}"


def lan_addresses() -> list[LanAddress]:
    """IPv4 addresses of interfaces that are up; Windows hotspot first."""
    out: list[LanAddress] = []
    for iface in QNetworkInterface.allInterfaces():
        flags = iface.flags()
        if not (flags & QNetworkInterface.InterfaceFlag.IsUp) or (flags & QNetworkInterface.InterfaceFlag.IsLoopBack):
            continue
        for entry in iface.addressEntries():
            ip = entry.ip()
            if ip.protocol() != QAbstractSocket.NetworkLayerProtocol.IPv4Protocol or ip.isLoopback():
                continue
            text = ip.toString()
            if text.startswith("169.254."):  # link-local, no DHCP — useless for the tablet
                continue
            out.append(LanAddress(text, iface.humanReadableName() or iface.name()))
    out.sort(key=lambda a: (not a.is_hotspot, not a.ip.startswith("192.168."), a.ip))
    return out


def display_url(host: str, port: int, token: str) -> str:
    return f"http://{host}:{port}/display?t={token}"


def qr_image(text: str, scale: int = 6) -> QImage:
    """QR code as a QImage (dark modules on white, with quiet zone)."""
    import segno

    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="png", scale=scale, border=3, dark="#000000", light="#FFFFFF")
    img = QImage()
    img.loadFromData(buf.getvalue(), "PNG")
    return img
