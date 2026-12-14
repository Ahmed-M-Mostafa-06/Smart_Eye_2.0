"""Hologram Studio — control room for the physical Pepper's Ghost box (Tab A7 display).

Left : live preview = the same display page the tablet runs (tablet screen or viewer view).
Right: tablet connection (Wi-Fi hotspot QR / USB), scene control, calibration, box facts, HDMI output.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget,
    QPushButton, QScrollArea, QSlider, QSizePolicy, QVBoxLayout, QWidget,
)

from config.theme import P, rgba
from core.app_state import AppState
from gui import webengine
from gui.base_page import Page
from gui.widgets import Card, KeyValueGrid, Pill, Segmented, button, label
from hologram import box_geometry as geo
from hologram.calibration import Calibration
from hologram.display_server import avatar_file_info
from hologram.link import HologramLink
from hologram.network import qr_image
from hologram.usb_link import setup_reverse

SCENE_NAMES = {"retina": "Retina", "analysis": "Analysis", "results": "Results", "assistant": "Assistant",
               "calibration": "Calibration", "blackout": "Blackout"}


class AspectBox(QWidget):
    """Keeps its single child at a fixed aspect ratio (5:3 = Tab A7 screen), centred."""

    def __init__(self, child: QWidget, ratio: float = 5 / 3) -> None:
        super().__init__()
        self.child, self.ratio = child, ratio
        child.setParent(self)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(360, 216)
        self.setStyleSheet("background: #000; border-radius: 10px;")

    def resizeEvent(self, _e) -> None:  # noqa: ANN001
        w, h = self.width(), self.height()
        cw = min(w, int(h * self.ratio))
        ch = int(cw / self.ratio)
        self.child.setGeometry((w - cw) // 2, (h - ch) // 2, cw, ch)


class HdmiOutputWindow(QWidget):
    """Fallback output: the display page fullscreen on an HDMI / second monitor."""

    closed = Signal()

    def __init__(self, url: str) -> None:
        super().__init__()
        from PySide6.QtWebEngineWidgets import QWebEngineView

        self.setWindowTitle("SMART EYE 2.0 — Hologram output")
        self.setStyleSheet("background:#000;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.view = QWebEngineView()
        self.view.page().setBackgroundColor(Qt.GlobalColor.black)
        self.view.setUrl(QUrl(url))
        lay.addWidget(self.view)

    def keyPressEvent(self, e) -> None:  # noqa: ANN001
        if e.key() == Qt.Key.Key_Escape:
            self.close()

    def closeEvent(self, e) -> None:  # noqa: ANN001
        self.closed.emit()
        super().closeEvent(e)


class HologramPage(Page):
    key = "hologram"
    title = "Hologram Studio"
    subtitle = "Control the Pepper's Ghost box · Galaxy Tab A7 display · calibration and scenes"
    status_changed = Signal(str, str)  # scene, connection summary

    def __init__(self, state: AppState, link: HologramLink | None = None) -> None:
        super().__init__(state, scroll=False)
        self.link = link or getattr(state, "hologram_link", None) or HologramLink(state)
        self.hdmi: HdmiOutputWindow | None = None
        self._updating = False

        row = QHBoxLayout()
        row.setSpacing(16)
        row.addWidget(self._build_preview(), 1)
        row.addWidget(self._build_controls())
        self.body.addLayout(row, 1)

        lk = self.link
        lk.scene_changed.connect(lambda _s: self.sync())
        lk.clients_changed.connect(self._refresh_clients)
        lk.calibration_changed.connect(self._load_calibration)
        lk.server_state_changed.connect(lambda _ok, _m: self._refresh_connection())
        lk.server.error.connect(lambda msg: self.state.notify.emit("error", msg))
        lk.avatar_status_changed.connect(self._refresh_avatar)

        if not lk.server.running:
            lk.start(lan=False)  # local-only server so the preview works; tablet link is opt-in
        self._load_calibration(lk.calibration)
        self._updating = True
        self.volume.setValue(round(lk.voice["volume"] * 100))
        self.rate.setValue(round(lk.voice["rate"] * 100))
        self.volume_val.setText(f"{self.volume.value()}%")
        self.rate_val.setText(f"{self.rate.value() / 100:.2f}×")
        self._updating = False
        self._refresh_avatar()
        self._refresh_connection()
        self.sync()
        QTimer.singleShot(0, self._load_preview)

    # ============================================================ building ==
    def _build_preview(self) -> QWidget:
        card = Card(padding=12)
        head = QHBoxLayout()
        self.scene_pill = Pill("", "info")
        self.conn_pill = Pill("", "neutral")
        head.addWidget(self.scene_pill)
        head.addWidget(self.conn_pill)
        head.addStretch()
        self.view_seg = Segmented([("tablet", "Tablet screen"), ("viewer", "Viewer view")])
        self.view_seg.setToolTip("Tablet screen = exactly what the tablet draws (mirrored). "
                                 "Viewer view = how it looks reflected in the box.")
        head.addWidget(self.view_seg)
        card.add_layout(head)
        if webengine.available():
            from PySide6.QtWebEngineWidgets import QWebEngineView

            self.preview = QWebEngineView()
            self.preview.page().setBackgroundColor(Qt.GlobalColor.black)
            self.preview.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        else:
            self.preview = label("Embedded preview unavailable (Qt WebEngine missing).\n"
                                 "Open the display URL in any browser to preview.", "Muted", wrap=True)
            self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_box = AspectBox(self.preview)
        card.add(self.preview_box, 1)
        note = label("The preview runs the same page and the same scenes as the tablet, through the same "
                     "connection. 2000 × 1200 px = 226.8 × 136.1 mm of hologram.", "Dim", wrap=True)
        card.add(note)
        self.view_seg.changed.connect(lambda _k: self._load_preview())
        return card

    def _build_controls(self) -> QWidget:
        col = QWidget()
        lay = QVBoxLayout(col)
        lay.setContentsMargins(0, 0, 6, 0)
        lay.setSpacing(14)

        # ---------- connection
        conn = Card("Tablet connection", "Pair the Galaxy Tab A7 by scanning the QR code", "plug")
        self.server_pill = Pill("", "neutral")
        conn.add_header_widget(self.server_pill)
        self.link_seg = Segmented([("wifi", "Wi-Fi hotspot"), ("usb", "USB (adb)")])
        conn.add(self.link_seg)
        r = QHBoxLayout()
        self.btn_lan = button("Enable tablet link", "plug", "Primary")
        self.btn_lan.setCheckable(True)
        self.btn_identify = button("Identify", "eye", tooltip="Flash a frame on every connected tablet")
        self.btn_repair = button("New code", "refresh", tooltip="New pairing code — disconnects paired tablets")
        r.addWidget(self.btn_lan)
        r.addWidget(self.btn_identify)
        r.addWidget(self.btn_repair)
        conn.add_layout(r)
        self.addr_combo = QComboBox()
        conn.add(self.addr_combo)
        qr_row = QHBoxLayout()
        self.qr = QLabel()
        self.qr.setFixedSize(176, 176)
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr.setStyleSheet(f"background: {P.bg1}; border: 1px solid {P.border}; border-radius: 12px;")
        qr_row.addWidget(self.qr)
        qr_txt = QVBoxLayout()
        self.url_label = label("", "Mono", wrap=True)
        self.url_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.conn_help = label("", "Dim", wrap=True)
        self.btn_copy = button("Copy URL", None, "Ghost")
        self.btn_usb = button("Run USB setup", "plug")
        qr_txt.addWidget(self.url_label)
        qr_txt.addWidget(self.conn_help)
        qr_txt.addWidget(self.btn_copy, 0, Qt.AlignmentFlag.AlignLeft)
        qr_txt.addWidget(self.btn_usb, 0, Qt.AlignmentFlag.AlignLeft)
        qr_txt.addStretch()
        qr_row.addLayout(qr_txt, 1)
        conn.add_layout(qr_row)
        self.usb_result = label("", "Dim", wrap=True)
        conn.add(self.usb_result)
        conn.add(label("Connected displays", "KeyLabel"))
        self.clients = QListWidget()
        self.clients.setFixedHeight(66)
        conn.add(self.clients)
        lay.addWidget(conn)

        # ---------- scenes
        sc = Card("Scene control", "Auto follows the app: Retina → Analysis → Results · Assistant when talking",
                  "hologram")
        self.scene_seg = Segmented([("auto", "Auto"), ("retina", "Retina"), ("analysis", "Analysis"),
                                    ("results", "Results"), ("assistant", "Assistant")])
        sc.add(self.scene_seg)
        r2 = QHBoxLayout()
        self.btn_cal = button("Calibration screen", "fit")
        self.btn_cal.setCheckable(True)
        self.btn_black = button("Blackout", "stop", "Danger")
        self.btn_black.setCheckable(True)
        self.btn_black.setToolTip("Hide everything — pure black on the tablet")
        r2.addWidget(self.btn_cal)
        r2.addWidget(self.btn_black)
        r2.addStretch()
        sc.add_layout(r2)
        sc.add(label("Assistant scene = the NLP project's avatar (full body). Retina / Analysis / Results are "
                     "H1 placeholders until H2.", "Dim", wrap=True))
        lay.addWidget(sc)

        # ---------- avatar & voice
        av = Card("Avatar & voice", "Original avatar.glb · voice from the tablet speaker", "assistant")
        self.avatar_pill = Pill("", "neutral")
        av.add_header_widget(self.avatar_pill)
        self.avatar_info = KeyValueGrid()
        av.add(self.avatar_info)
        vg = QGridLayout()
        vg.setHorizontalSpacing(10)
        vg.setColumnStretch(1, 1)
        vg.addWidget(label("Volume", "KeyLabel"), 0, 0)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume_val = label("", "Mono")
        self.volume_val.setFixedWidth(46)
        vg.addWidget(self.volume, 0, 1)
        vg.addWidget(self.volume_val, 0, 2)
        vg.addWidget(label("Speech rate", "KeyLabel"), 1, 0)
        self.rate = QSlider(Qt.Orientation.Horizontal)
        self.rate.setRange(60, 150)
        self.rate_val = label("", "Mono")
        self.rate_val.setFixedWidth(46)
        vg.addWidget(self.rate, 1, 1)
        vg.addWidget(self.rate_val, 1, 2)
        av.add_layout(vg)
        tr = QHBoxLayout()
        self.btn_say_en = button("Test English", "volume")
        self.btn_say_ar = button("اختبار عربي", "volume")
        self.btn_say_stop = button("Stop", "stop", "Ghost")
        tr.addWidget(self.btn_say_en)
        tr.addWidget(self.btn_say_ar)
        tr.addWidget(self.btn_say_stop)
        tr.addStretch()
        av.add_layout(tr)
        av.add(label("The tablet's own media volume also applies. Some Android voices ignore the volume "
                     "slider — then use the tablet's volume buttons.", "Dim", wrap=True))
        lay.addWidget(av)

        # ---------- calibration
        cal = Card("Calibration", "Saved automatically · also adjustable on the tablet", "mirror")
        g = QGridLayout()
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(9)
        g.setColumnStretch(1, 1)
        pr = QHBoxLayout()
        self.btn_preset_back = button("Top → box back", None, tooltip="Tablet's top edge faces the back (default)")
        self.btn_preset_front = button("Top → box front", None, tooltip="Tablet rotated 180° in the frame")
        pr.addWidget(self.btn_preset_back)
        pr.addWidget(self.btn_preset_front)
        g.addLayout(pr, 0, 0, 1, 3)
        g.addWidget(label("Rotation", "KeyLabel"), 1, 0)
        self.rot_seg = Segmented([("0", "0°"), ("90", "90°"), ("180", "180°"), ("270", "270°")])
        g.addWidget(self.rot_seg, 1, 1, 1, 2)
        self.cb_flip_h = QCheckBox("Mirror ↔ (needed: one reflection)")
        self.cb_flip_v = QCheckBox("Mirror ↕")
        self.cb_safe = QCheckBox("Show safe area (5 mm)")
        g.addWidget(self.cb_flip_h, 2, 0, 1, 3)
        g.addWidget(self.cb_flip_v, 3, 0, 1, 2)
        g.addWidget(self.cb_safe, 3, 2)
        g.addWidget(label("Size", "KeyLabel"), 4, 0)
        self.scale = QSlider(Qt.Orientation.Horizontal)
        self.scale.setRange(50, 150)
        self.scale_val = label("", "Mono")
        self.scale_val.setFixedWidth(46)
        g.addWidget(self.scale, 4, 1)
        g.addWidget(self.scale_val, 4, 2)
        g.addWidget(label("Offset X / Y", "KeyLabel"), 5, 0)
        offs = QHBoxLayout()
        self.off_x, self.off_y = QDoubleSpinBox(), QDoubleSpinBox()
        for sp in (self.off_x, self.off_y):
            sp.setRange(-40, 40)
            sp.setSingleStep(1)
            sp.setDecimals(0)
            sp.setSuffix(" mm")
            offs.addWidget(sp)
        g.addLayout(offs, 5, 1, 1, 2)
        g.addWidget(label("Brightness", "KeyLabel"), 6, 0)
        self.bright = QSlider(Qt.Orientation.Horizontal)
        self.bright.setRange(20, 100)
        self.bright_val = label("", "Mono")
        self.bright_val.setFixedWidth(46)
        g.addWidget(self.bright, 6, 1)
        g.addWidget(self.bright_val, 6, 2)
        cal.add_layout(g)
        self.btn_cal_reset = button("Reset to box defaults", "refresh", "Ghost")
        cal.add(self.btn_cal_reset)
        lay.addWidget(cal)

        # ---------- box facts
        facts = Card("Box geometry", "From hologram_box_drawing.pdf", "layers")
        s = geo.summary()
        self.facts = KeyValueGrid()
        self.facts.set_items([
            ("Acrylic angle", f"{s['mirror_slope_deg']}°"),
            ("Hologram plane", f"{s['virtual_image_from_back_mm']} mm in front of the back panel"),
            ("Hologram size", f"{s['screen_mm_w']} × {s['screen_mm_h']} mm"),
            ("Image height", f"{s['image_bottom_mm']} → {s['image_top_mm']} mm above the base"),
            ("Scale", f"{s['px_per_mm']} px per mm"),
            ("Double image", f"≈ {s['double_image_offset_mm']} mm (2 mm acrylic)"),
        ])
        facts.add(self.facts)
        lay.addWidget(facts)

        # ---------- HDMI fallback
        hd = Card("HDMI / second-screen output", "Optional fallback if the tablet link is unavailable", "fullscreen")
        hr = QHBoxLayout()
        self.screen_combo = QComboBox()
        for i, scr in enumerate(QGuiApplication.screens()):
            gg = scr.geometry()
            self.screen_combo.addItem(f"Screen {i + 1} · {gg.width()}×{gg.height()}")
        self.btn_hdmi = button("Open output", "fullscreen")
        self.btn_hdmi.setEnabled(webengine.available())
        hr.addWidget(self.screen_combo, 1)
        hr.addWidget(self.btn_hdmi)
        hd.add_layout(hr)
        lay.addWidget(hd)
        lay.addStretch()

        # wiring
        self.btn_lan.toggled.connect(self.set_tablet_link)
        self.btn_identify.clicked.connect(self._identify)
        self.btn_repair.clicked.connect(self._new_code)
        self.btn_copy.clicked.connect(self._copy_url)
        self.btn_usb.clicked.connect(self.run_usb_setup)
        self.addr_combo.currentIndexChanged.connect(lambda _i: self._refresh_qr())
        self.link_seg.changed.connect(lambda _k: self._refresh_connection())
        self.scene_seg.changed.connect(self.link.set_scene_mode)
        self.btn_cal.toggled.connect(self.link.set_calibrating)
        self.btn_black.toggled.connect(self.link.set_blackout)
        self.btn_preset_back.clicked.connect(lambda: self._set_cal(rotation=0, flip_h=True, flip_v=False))
        self.btn_preset_front.clicked.connect(lambda: self._set_cal(rotation=180, flip_h=True, flip_v=False))
        self.rot_seg.changed.connect(lambda k: self._set_cal(rotation=int(k)))
        self.cb_flip_h.toggled.connect(lambda v: self._set_cal(flip_h=v))
        self.cb_flip_v.toggled.connect(lambda v: self._set_cal(flip_v=v))
        self.cb_safe.toggled.connect(lambda v: self._set_cal(show_safe_area=v))
        self.scale.valueChanged.connect(lambda v: self._set_cal(scale=v / 100))
        self.off_x.valueChanged.connect(lambda v: self._set_cal(offset_x_mm=v))
        self.off_y.valueChanged.connect(lambda v: self._set_cal(offset_y_mm=v))
        self.bright.valueChanged.connect(lambda v: self._set_cal(brightness=v / 100))
        self.btn_cal_reset.clicked.connect(lambda: self.link.update_calibration(Calibration()))
        self.btn_hdmi.clicked.connect(self.toggle_hdmi)
        self.volume.valueChanged.connect(lambda v: (self.volume_val.setText(f"{v}%"),
                                                    not self._updating and self.link.set_voice(volume=v / 100)))
        self.rate.valueChanged.connect(lambda v: (self.rate_val.setText(f"{v / 100:.2f}×"),
                                                  not self._updating and self.link.set_voice(rate=v / 100)))
        self.btn_say_en.clicked.connect(lambda: self.test_voice("en"))
        self.btn_say_ar.clicked.connect(lambda: self.test_voice("ar"))
        self.btn_say_stop.clicked.connect(self.link.stop_speech)

        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(col)
        area.setFixedWidth(452)
        return area

    # ============================================================ actions ==
    def set_tablet_link(self, on: bool) -> None:
        if (self.link.mode == "lan") == on:
            self._refresh_connection()
            return
        ok = self.link.start(lan=on)
        if not ok:
            self.state.notify.emit("error", "Could not start the display server (port in use?).")
        elif on:
            self.state.notify.emit("success", "Tablet link enabled — scan the QR code with the tablet.")
        self._load_preview()

    def _identify(self) -> None:
        n = self.link.identify()
        self.state.notify.emit("info" if n else "warning",
                               f"Identify sent to {n} display(s)." if n else "No display connected.")

    def _new_code(self) -> None:
        self.link.regenerate_token()
        self._refresh_connection()
        self._load_preview()
        self.state.notify.emit("info", "New pairing code — scan the new QR code on the tablet.")

    def current_url(self) -> str:
        if self.link_seg.current == "usb":
            return self.link.usb_url()
        data = self.addr_combo.currentData()
        return data or ""

    def _copy_url(self) -> None:
        url = self.current_url()
        if url:
            QGuiApplication.clipboard().setText(url)
            self.state.notify.emit("info", "Display URL copied.")

    def run_usb_setup(self) -> None:
        res = setup_reverse([self.link.http_port, self.link.ws_port])
        self.usb_result.setText(("✔ " if res.ok else "✖ ") + res.message + "\n" + "\n".join(res.steps))
        self.usb_result.setStyleSheet(f"color: {P.success if res.ok else P.warning}; font-size: 11.5px;")
        self.state.notify.emit("success" if res.ok else "warning", res.message)

    def toggle_hdmi(self) -> None:
        if self.hdmi is not None:
            self.hdmi.close()
            return
        url = f"http://127.0.0.1:{self.link.http_port}/display?t={self.link.token}"
        self.hdmi = HdmiOutputWindow(url)
        self.hdmi.closed.connect(self._hdmi_closed)
        screens = QGuiApplication.screens()
        idx = self.screen_combo.currentIndex()
        if 0 <= idx < len(screens):
            self.hdmi.setScreen(screens[idx])
            self.hdmi.setGeometry(screens[idx].geometry())
        self.hdmi.showFullScreen()
        self.btn_hdmi.setText("Close output")

    def _hdmi_closed(self) -> None:
        self.hdmi = None
        self.btn_hdmi.setText("Open output")

    TEST_LINES = {
        "en": "Hello, I am the SMART EYE assistant. I can explain your retinal screening results.",
        "ar": "مرحبا، أنا مساعد سمارت آي. أستطيع شرح نتائج فحص قاع العين.",
    }

    def test_voice(self, lang: str) -> None:
        sid, audible = self.link.speak(self.TEST_LINES[lang], lang)
        if audible != "display":
            self.state.notify.emit("warning", "No tablet connected — the avatar moves its lips silently on the PC.")

    def _refresh_avatar(self) -> None:
        info = avatar_file_info()
        if not info["exists"]:
            self.avatar_pill.set("avatar.glb missing", "danger")
        elif not info["matches_original"]:
            self.avatar_pill.set("File differs from original", "warning")
        else:
            self.avatar_pill.set("Original file ✓", "success")
        rep = self.link.avatar_status.get("display") or self.link.avatar_status.get("assistant") \
            or self.link.avatar_status.get("preview") or {}
        src = "tablet" if "display" in self.link.avatar_status else ("PC" if rep else "—")
        caps = rep.get("capabilities") or {}
        tex = caps.get("textures") or {}
        rendered = rep.get("rendered") or {}
        voices = rep.get("voices") or {}
        status = rep.get("status", "not reported yet")
        if rep.get("error"):
            status = f"error: {rep['error']}"
        items = [("Status", f"{status} ({src})")]
        if caps:
            items += [
                ("Face", f"{caps.get('arkitCount')} ARKit blendshapes · {caps.get('visemeCount')} visemes · "
                         f"eye bones {'✓' if caps.get('hasEyeNodes') else '✗'}"),
                ("Model", f"{caps.get('triangles', 0):,} triangles · {rendered.get('calls', '—')} draw calls"),
                ("Textures", f"{tex.get('mbBefore')} → {tex.get('mbAfter')} MB in GPU memory "
                             f"({tex.get('resized')} resized)"),
            ]
        if rep:
            items.append(("Performance", f"{rep.get('fps', '—')} fps · pixel ratio {rep.get('pixel_ratio')}"
                                         f" · loaded in {rep.get('load_ms', '—')} ms"))
        if voices:
            items.append(("Voices", f"English {'✓' if voices.get('en') else '✗'} · Arabic "
                                    f"{'✓' if voices.get('ar') else '✗'} ({voices.get('count', 0)} on {src})"))
        self.avatar_info.set_items(items)

    def _set_cal(self, **changes) -> None:  # noqa: ANN003
        if not self._updating:
            self.link.adjust_calibration(**changes)

    def shutdown(self) -> None:
        """Called when the app closes (window X, STOP.bat, Ctrl+C). Safe to call twice."""
        if getattr(self, "_shut_down", False):
            return
        self._shut_down = True
        try:
            self.link.stop_speech()  # silence the tablet before the link goes away
        except Exception:  # noqa: BLE001 — shutting down anyway
            pass
        if self.hdmi is not None:
            self.hdmi.close()
        self.link.stop()

    def set_animated(self, _on: bool) -> None:
        """Animations run inside the display page; nothing to toggle on the desktop."""

    # ============================================================ refresh ==
    def _load_preview(self) -> None:
        if webengine.available() and self.link.server.running:
            self.preview.setUrl(QUrl(self.link.preview_url(self.view_seg.current)))

    def _load_calibration(self, cal: Calibration) -> None:
        self._updating = True
        try:
            self.rot_seg.set_current(str(cal.rotation), emit=False)
            self.cb_flip_h.setChecked(cal.flip_h)
            self.cb_flip_v.setChecked(cal.flip_v)
            self.cb_safe.setChecked(cal.show_safe_area)
            self.scale.setValue(round(cal.scale * 100))
            self.scale_val.setText(f"{round(cal.scale * 100)}%")
            self.off_x.setValue(cal.offset_x_mm)
            self.off_y.setValue(cal.offset_y_mm)
            self.bright.setValue(round(cal.brightness * 100))
            self.bright_val.setText(f"{round(cal.brightness * 100)}%")
        finally:
            self._updating = False

    def _refresh_connection(self) -> None:
        lk = self.link
        lan = lk.mode == "lan"
        self.btn_lan.blockSignals(True)
        self.btn_lan.setChecked(lan)
        self.btn_lan.blockSignals(False)
        self.btn_lan.setText("Disable tablet link" if lan else "Enable tablet link")
        self.addr_combo.blockSignals(True)
        self.addr_combo.clear()
        for lbl, url in lk.tablet_urls():
            self.addr_combo.addItem(lbl, url)
        self.addr_combo.blockSignals(False)
        usb = self.link_seg.current == "usb"
        self.addr_combo.setVisible(not usb)
        self.btn_usb.setVisible(usb)
        self.usb_result.setVisible(usb)
        if usb:
            self.conn_help.setText("1) Tablet: USB debugging ON · 2) Run USB setup · 3) Scan the QR with the tablet. "
                                   "Works without Wi-Fi (server can stay local).")
        elif not lan:
            self.conn_help.setText("Turn on Windows Mobile hotspot, connect the tablet to it, then press "
                                   "“Enable tablet link”.")
        elif self.addr_combo.count() == 0:
            self.conn_help.setText("No network found — turn on the Windows Mobile hotspot.")
        else:
            self.conn_help.setText("Scan with the tablet camera → Chrome opens → tap once for fullscreen. "
                                   "Allow the app in the Windows firewall prompt (Private networks).")
        self._refresh_qr()
        self._refresh_clients()

    def _refresh_qr(self) -> None:
        usb = self.link_seg.current == "usb"
        url = self.current_url() if (usb or self.link.mode == "lan") else ""
        self.url_label.setText(url or "—")
        self.btn_copy.setEnabled(bool(url))
        if url:
            img = qr_image(url, scale=5)
            self.qr.setPixmap(QPixmap.fromImage(img).scaled(QSize(168, 168), Qt.AspectRatioMode.KeepAspectRatio,
                                                            Qt.TransformationMode.FastTransformation))
        else:
            self.qr.clear()
            self.qr.setText("QR appears when\nthe link is on")
            self.qr.setStyleSheet(f"background: {P.bg1}; border: 1px solid {P.border}; border-radius: 12px;"
                                  f" color: {P.dim}; font-size: 11px;")

    def _refresh_clients(self) -> None:
        lk = self.link
        self.clients.clear()
        displays = lk.server.displays()
        for c in displays:
            st = c.status
            scr = c.screen or {}
            txt = (f"{c.peer.split(':')[0]}  ·  {scr.get('w')}×{scr.get('h')} @{scr.get('dpr')}x  ·  "
                   f"{c.rtt_ms if c.rtt_ms is not None else '—'} ms  ·  {st.get('fps', '—')} fps  ·  "
                   f"{'fullscreen' if st.get('fullscreen') else 'not fullscreen'}")
            self.clients.addItem(txt)
        if not displays:
            self.clients.addItem("No tablet connected")
        if not lk.server.running:
            self.server_pill.set("Server off", "danger")
        elif lk.mode == "lan":
            self.server_pill.set(f"Tablet link on · {len(displays)} connected",
                                 "success" if displays else "info")
        else:
            self.server_pill.set("Local preview only", "neutral")
        self.btn_identify.setEnabled(bool(displays))
        self.sync()

    def sync(self) -> None:
        scene = self.link.effective_scene
        auto = self.link.scene_mode == "auto" and scene not in ("calibration", "blackout")
        self.scene_pill.set(f"Scene: {SCENE_NAMES[scene]}" + (" (auto)" if auto else ""),
                            "danger" if scene == "blackout" else "info")
        n = len(self.link.server.displays())
        conn = f"Tablet connected ({n})" if n else ("Waiting for tablet" if self.link.mode == "lan" else "Tablet link off")
        self.conn_pill.set(conn, "success" if n else "neutral")
        self.status_changed.emit(SCENE_NAMES[scene], conn)
