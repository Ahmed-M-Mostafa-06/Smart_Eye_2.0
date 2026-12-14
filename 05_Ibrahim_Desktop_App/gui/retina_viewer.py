"""Retina Viewer: upload, zoom/pan, image info, side-by-side and Grad-CAM overlay."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QSlider, QVBoxLayout, QWidget,
)

from config.theme import P
from core.app_state import AppPhase, AppState
from gui.base_page import Page
from gui.widgets import Card, ImageView, KeyValueGrid, MockBadge, Pill, Segmented, button, label
from integration.mock_service import ensure_demo_image


class ViewerPane(QWidget):
    def __init__(self, caption: str) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        head = QHBoxLayout()
        self.caption = Pill(caption, "info")
        self.badge = MockBadge()
        self.badge.hide()
        head.addWidget(self.caption)
        head.addWidget(self.badge)
        head.addStretch()
        lay.addLayout(head)
        self.view = ImageView("Upload a retinal fundus image to begin")
        lay.addWidget(self.view, 1)


class RetinaViewerPage(Page):
    key = "viewer"
    title = "Retina Viewer"
    subtitle = "Inspect the fundus image, compare views and overlay the Grad-CAM heatmap"

    def __init__(self, state: AppState) -> None:
        super().__init__(state, scroll=False)

        # ---- toolbar
        bar = Card(padding=10, spacing=0)
        tl = QHBoxLayout()
        tl.setSpacing(8)
        self.btn_upload = button("Upload", "upload")
        self.btn_demo = button("Demo", "image", tooltip="Synthetic demo image — not a patient")
        self.btn_upload.clicked.connect(self.upload)
        self.btn_demo.clicked.connect(lambda: self.state.load_image(ensure_demo_image()))
        tl.addWidget(self.btn_upload)
        tl.addWidget(self.btn_demo)
        tl.addSpacing(10)
        self.btn_zoom_out = button("", "zoom_out", "Ghost", "Zoom out")
        self.zoom_label = label("—", "Mono")
        self.zoom_label.setFixedWidth(52)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.btn_zoom_in = button("", "zoom_in", "Ghost", "Zoom in")
        self.btn_fit = button("Fit", "fit", "Ghost", "Fit to window")
        self.btn_100 = button("1:1", None, "Ghost", "Actual pixels")
        for w in (self.btn_zoom_out, self.zoom_label, self.btn_zoom_in, self.btn_fit, self.btn_100):
            tl.addWidget(w)
        tl.addSpacing(10)
        self.mode = Segmented([("single", "Single"), ("compare", "Compare"), ("overlay", "Overlay")])
        tl.addWidget(self.mode)
        self.compare_with = Segmented([("processed", "Model input"), ("gradcam", "Grad-CAM")])
        tl.addWidget(self.compare_with)
        self.opacity_box = QWidget()
        ol = QHBoxLayout(self.opacity_box)
        ol.setContentsMargins(6, 0, 0, 0)
        ol.addWidget(label("Opacity", "Dim"))
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(0, 100)
        self.opacity.setValue(55)
        self.opacity.setFixedWidth(110)
        ol.addWidget(self.opacity)
        tl.addWidget(self.opacity_box)
        tl.addStretch()
        self.btn_run = button("Run analysis", "play", "Primary")
        self.btn_run.clicked.connect(self.state.run_analysis)
        tl.addWidget(self.btn_run)
        bar.add_layout(tl)
        self.body.addWidget(bar)

        # ---- main area
        main = QHBoxLayout()
        main.setSpacing(16)
        views = Card(padding=14)
        vl = QHBoxLayout()
        vl.setSpacing(14)
        self.left = ViewerPane("ORIGINAL")
        self.right = ViewerPane("MODEL INPUT PREVIEW")
        vl.addWidget(self.left, 1)
        vl.addWidget(self.right, 1)
        views.add_layout(vl, 1)
        main.addWidget(views, 1)

        side = QVBoxLayout()
        side.setSpacing(16)
        self.info_card = Card("Image information", "Read from the file itself", "info")
        self.info = KeyValueGrid()
        self.info_card.add(self.info)
        side.addWidget(self.info_card)
        self.sess_card = Card("Session", None, "layers")
        self.sess = KeyValueGrid()
        self.sess_card.add(self.sess)
        side.addWidget(self.sess_card)
        note = Card("About the views", None, "flask")
        self.note = label("", "Muted", wrap=True)
        note.add(self.note)
        side.addWidget(note)
        side.addStretch()
        sw = QWidget()
        sw.setLayout(side)
        sw.setFixedWidth(320)
        main.addWidget(sw)
        self.body.addLayout(main, 1)

        # ---- wiring
        self.btn_zoom_in.clicked.connect(lambda: self._zoom("in"))
        self.btn_zoom_out.clicked.connect(lambda: self._zoom("out"))
        self.btn_fit.clicked.connect(lambda: self._zoom("fit"))
        self.btn_100.clicked.connect(lambda: self._zoom("100"))
        self.left.view.zoom_changed.connect(lambda z: self.zoom_label.setText(f"{z * 100:.0f}%"))
        self.mode.changed.connect(lambda _k: self.apply_mode())
        self.compare_with.changed.connect(lambda _k: self.apply_mode())
        self.opacity.valueChanged.connect(lambda v: self.left.view.set_overlay_opacity(v / 100))
        state.session_changed.connect(self._on_session)
        state.phase_changed.connect(self._on_phase)
        self._loaded_path: str | None = None
        self._on_session(state.session)
        self._on_phase(state.phase)

    # ---------------------------------------------------------- actions --
    def upload(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select retinal fundus image", "",
                                              "Images (*.png *.jpg *.jpeg *.bmp *.tif *.tiff)")
        if path:
            self.state.load_image(path)

    def _zoom(self, how: str) -> None:
        for v in (self.left.view, self.right.view):
            if not v.has_image:
                continue
            {"in": v.zoom_in, "out": v.zoom_out, "fit": v.fit, "100": lambda vv=v: vv.set_zoom(1.0)}[how]()

    # ------------------------------------------------------------ helpers --
    def _input_size(self) -> tuple[int, int]:
        inp = self.state.contract.get("input", {})
        return int(inp.get("width", 224)), int(inp.get("height", 224))

    def _processed_preview(self) -> str | None:
        s = self.state.session
        if not s or not s.image_path:
            return None
        out = Path(self.state.settings.sessions_dir) / s.session_id / "model_input_preview.png"
        if not out.exists():
            img = cv2.imdecode(np.fromfile(s.image_path, np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                return None
            w, h = self._input_size()
            small = cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)
            out.parent.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(out), small)
        return str(out)

    def apply_mode(self) -> None:
        s = self.state.session
        mode = self.mode.current
        has_cam = bool(s and s.gradcam and s.gradcam.overlay_path)
        self.right.setVisible(mode == "compare")
        self.compare_with.setVisible(mode == "compare")
        self.opacity_box.setVisible(mode == "overlay")
        w, h = self._input_size()
        pending = "" if self.state.contract_confirmed else " · size PENDING"

        if mode == "overlay":
            if not has_cam:
                self.state.notify.emit("warning", "Run the analysis first to get a Grad-CAM heatmap.")
                self.mode.set_current("single")
                return
            self.left.view.set_overlay(s.gradcam.heatmap_path, self.opacity.value() / 100)
            self.left.caption.set("ORIGINAL + GRAD-CAM", "info")
            self.left.badge.setVisible(s.is_mock)
        else:
            self.left.view.set_overlay(None)
            self.left.caption.set("ORIGINAL", "info")
            self.left.badge.hide()

        if mode == "compare":
            if self.compare_with.current == "gradcam":
                if has_cam:
                    self.right.view.set_image_path(s.gradcam.overlay_path)
                    self.right.caption.set(f"GRAD-CAM · {s.gradcam.target_label}", "violet")
                    self.right.badge.setVisible(s.is_mock)
                else:
                    self.right.view.set_pixmap(None)
                    self.right.view._placeholder = "Run the analysis to see Grad-CAM"
                    self.right.caption.set("GRAD-CAM · not available", "neutral")
                    self.right.badge.hide()
            else:
                self.right.view._placeholder = "Load an image first"
                self.right.view.set_image_path(self._processed_preview())
                self.right.caption.set(f"MODEL INPUT PREVIEW · {w}×{h}{pending}", "neutral")
                self.right.badge.hide()

    # ------------------------------------------------------------- slots --
    def _on_session(self, s) -> None:  # noqa: ANN001
        if s is None or s.image_path is None:
            self.left.view.set_pixmap(None)
            self.right.view.set_pixmap(None)
            self.info.set_items([("Status", "No image loaded")])
            self.sess.set_items([("Session", "—")])
        else:
            if s.image_path != self._loaded_path:
                self.left.view.set_image_path(s.image_path)
                self._loaded_path = s.image_path
            i = s.image_info
            self.info.set_items([
                ("File", i.get("file_name", "-")),
                ("Format", i.get("format", "-")),
                ("Resolution", f"{i.get('width')} × {i.get('height')} px"),
                ("Channels", f"{i.get('channels')} · {i.get('bit_depth')}-bit"),
                ("File size", f"{i.get('file_size_kb')} KB"),
                ("Mean brightness", f"{i.get('mean_brightness')} / 255"),
            ])
            self.sess.set_items([
                ("Session ID", s.session_id),
                ("Quality", s.quality.status.value if s.quality else "not assessed"),
                ("Results", ("MOCK data" if s.is_mock else "model") if s.prediction else "not run"),
            ])
        w, h = self._input_size()
        self.note.setText(
            f"<b>Model input preview</b> resizes the image to {w}×{h} px as listed in the model contract "
            f"({'confirmed' if self.state.contract_confirmed else 'PENDING Ahmed’s confirmation'}). "
            "The exact preprocessing runs in Mariam’s inference pipeline (Phase 3).<br><br>"
            "<b>Grad-CAM</b> shows regions that influenced a score — it is an explanation aid, "
            "not proof of disease location."
        )
        self.apply_mode()

    def _on_phase(self, phase: AppPhase) -> None:
        busy = phase is AppPhase.ANALYZING
        has_img = bool(self.state.session and self.state.session.image_path)
        self.btn_run.setEnabled(has_img and not busy)
        self.btn_run.setText("Analyzing…" if busy else "Run analysis")
        for b in (self.btn_zoom_in, self.btn_zoom_out, self.btn_fit, self.btn_100):
            b.setEnabled(has_img)
