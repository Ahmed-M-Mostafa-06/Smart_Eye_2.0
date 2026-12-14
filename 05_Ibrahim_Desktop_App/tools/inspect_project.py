"""PHASE 1 inspection tool.

Scans a folder (the team repo, a Drive download, etc.) and reports:
  1. Trained model files and their REAL format (by content, not just extension).
  2. Input shape / number of outputs, when the matching framework is installed.
  3. Candidate label-order / contract files.
  4. Candidate team modules (Rahma's quality / Grad-CAM, Mariam's inference / API).
  5. The Python environment and which libraries are available.

Usage:
    python tools/inspect_project.py <folder> [--deep] [--json report.json]

``--deep`` actually loads the model (slower; needs tensorflow / torch / onnxruntime).
Nothing is modified; the tool only reads.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import platform
import sys
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

MODEL_EXTENSIONS = {".keras", ".h5", ".hdf5", ".pth", ".pt", ".onnx", ".tflite", ".pb"}
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".idea", ".ipynb_checkpoints"}
LABEL_HINTS = ("label", "class", "contract", "thresholds", "schema")
MODULE_HINTS = {
    "quality": ("quality", "blur", "brightness"),
    "gradcam": ("gradcam", "grad_cam", "grad-cam", "heatmap", "explain"),
    "inference": ("inference", "predict", "model_loader", "loader"),
    "backend_api": ("api", "app.py", "server", "fastapi", "flask", "routes"),
}
LIBRARIES = [
    "PySide6", "numpy", "cv2", "PIL", "reportlab", "arabic_reshaper", "bidi",
    "google.genai", "dotenv", "faster_whisper", "sounddevice", "requests",
    "tensorflow", "keras", "torch", "torchvision", "onnxruntime", "pytest",
]


@dataclass
class ModelFile:
    path: str
    size_mb: float
    extension: str
    detected_format: str
    framework: str
    needs: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class Report:
    root: str
    python: str
    platform: str
    libraries: dict[str, bool]
    models: list[ModelFile]
    label_files: list[str]
    team_modules: dict[str, list[str]]
    warnings: list[str]


# ---------------------------------------------------------------- detection --
def _head(path: Path, n: int = 8) -> bytes:
    try:
        with open(path, "rb") as fh:
            return fh.read(n)
    except OSError:
        return b""


def detect_format(path: Path) -> tuple[str, str, str]:
    """Return (detected_format, framework, pip_package_needed) from file content."""
    ext = path.suffix.lower()
    head = _head(path)

    if path.is_dir():
        if (path / "saved_model.pb").exists():
            return "TensorFlow SavedModel", "tensorflow", "tensorflow"
        return "unknown directory", "unknown", "-"

    if head.startswith(b"\x89HDF"):
        return "Keras HDF5 (.h5)", "tensorflow", "tensorflow"

    if zipfile.is_zipfile(path):
        try:
            names = zipfile.ZipFile(path).namelist()
        except zipfile.BadZipFile:
            names = []
        if "config.json" in names and any(n.endswith(".weights.h5") or n == "model.weights.h5" for n in names):
            return "Keras 3 native (.keras)", "tensorflow", "tensorflow"
        if "config.json" in names and "metadata.json" in names:
            return "Keras 3 native (.keras)", "tensorflow", "tensorflow"
        if any(n.endswith("data.pkl") for n in names):
            return "PyTorch zip checkpoint (.pth/.pt)", "torch", "torch"
        return f"zip archive ({len(names)} entries)", "unknown", "-"

    if ext in {".pth", ".pt"} and head[:1] == b"\x80":
        return "PyTorch legacy pickle (.pth/.pt)", "torch", "torch"
    if ext == ".onnx":
        return "ONNX", "onnx", "onnxruntime"
    if ext == ".tflite" or head[4:8] == b"TFL3":
        return "TensorFlow Lite", "tflite", "tensorflow (or tflite-runtime)"
    if ext == ".pb":
        return "TensorFlow graph protobuf", "tensorflow", "tensorflow"
    return "unrecognised", "unknown", "-"


def _has(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


# -------------------------------------------------------------- deep checks --
def deep_inspect(mf: ModelFile) -> None:
    """Load the model with its framework and record input/output shapes."""
    p = Path(mf.path)
    try:
        if mf.framework == "tensorflow":
            import tensorflow as tf  # type: ignore

            if mf.detected_format.startswith("TensorFlow SavedModel"):
                m = tf.saved_model.load(str(p))
                sig = m.signatures.get("serving_default")
                if sig is not None:
                    mf.details["inputs"] = {k: str(v.shape) for k, v in sig.structured_input_signature[1].items()}
                    mf.details["outputs"] = {k: str(v.shape) for k, v in sig.structured_outputs.items()}
            else:
                m = tf.keras.models.load_model(str(p), compile=False)  # safe_mode stays on
                mf.details["input_shape"] = str(m.input_shape)
                mf.details["output_shape"] = str(m.output_shape)
                mf.details["num_layers"] = len(m.layers)
                last = m.layers[-1]
                act = getattr(last, "activation", None)
                mf.details["last_activation"] = getattr(act, "__name__", str(act))
                convs = [l.name for l in m.layers if "conv" in l.__class__.__name__.lower()]
                if convs:
                    mf.details["last_conv_layer_candidate"] = convs[-1]
        elif mf.framework == "torch":
            import torch  # type: ignore

            obj = torch.load(str(p), map_location="cpu", weights_only=True)  # no arbitrary code
            if isinstance(obj, dict):
                keys = list(obj.keys())
                mf.details["kind"] = "state_dict (architecture code required to load)"
                mf.details["num_tensors"] = len(keys)
                mf.details["last_keys"] = keys[-3:]
                last_w = [k for k in keys if k.endswith("weight")]
                if last_w:
                    mf.details["final_layer_shape"] = list(obj[last_w[-1]].shape)
        elif mf.framework == "onnx":
            import onnxruntime as ort  # type: ignore

            s = ort.InferenceSession(str(p), providers=["CPUExecutionProvider"])
            mf.details["inputs"] = [(i.name, i.shape) for i in s.get_inputs()]
            mf.details["outputs"] = [(o.name, o.shape) for o in s.get_outputs()]
    except Exception as exc:  # report, never crash the inspection
        mf.details["deep_error"] = f"{type(exc).__name__}: {exc}"


# --------------------------------------------------------------------- scan --
def scan(root: Path, deep: bool = False) -> Report:
    models: list[ModelFile] = []
    label_files: list[str] = []
    modules: dict[str, list[str]] = {k: [] for k in MODULE_HINTS}
    warnings: list[str] = []

    for p in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.is_dir():
            if (p / "saved_model.pb").exists():
                fmt, fw, need = detect_format(p)
                size = sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 1e6
                models.append(ModelFile(str(p), round(size, 2), "<dir>", fmt, fw, need))
            continue
        name = p.name.lower()
        if p.suffix.lower() in MODEL_EXTENSIONS and p.name != "saved_model.pb":
            fmt, fw, need = detect_format(p)
            models.append(
                ModelFile(str(p), round(p.stat().st_size / 1e6, 2), p.suffix.lower(), fmt, fw, need)
            )
        elif p.suffix.lower() in {".json", ".csv", ".txt", ".yaml", ".yml"} and any(h in name for h in LABEL_HINTS):
            label_files.append(str(p))
        elif p.suffix.lower() in {".py", ".ipynb"}:
            for key, hints in MODULE_HINTS.items():
                if any(h in name for h in hints):
                    modules[key].append(str(p))

    if not models:
        warnings.append("No trained model file found. The app must stay in MOCK mode (clearly labelled).")
    for mf in models:
        if mf.framework != "unknown" and not _has(mf.needs.split()[0]):
            warnings.append(f"{Path(mf.path).name}: needs '{mf.needs}' which is not installed.")
        if deep:
            deep_inspect(mf)
    if not label_files:
        warnings.append("No label-order / contract file found. Ask Ahmed to confirm config/model_contract.json.")

    return Report(
        root=str(root),
        python=sys.version.split()[0],
        platform=f"{platform.system()} {platform.release()} ({platform.machine()})",
        libraries={lib: _has(lib) for lib in LIBRARIES},
        models=models,
        label_files=label_files,
        team_modules=modules,
        warnings=warnings,
    )


def print_report(r: Report) -> None:
    ok = lambda b: "OK " if b else "-- "  # noqa: E731
    print(f"\n=== SMART EYE 2.0 — Project inspection: {r.root}")
    print(f"Python {r.python} on {r.platform}\n")
    print("Libraries:")
    for lib, present in r.libraries.items():
        print(f"  [{ok(present)}] {lib}")
    print(f"\nModel files ({len(r.models)}):")
    for m in r.models:
        print(f"  • {m.path}  [{m.size_mb} MB]")
        print(f"      format: {m.detected_format} | framework: {m.framework} | install: {m.needs}")
        for k, v in m.details.items():
            print(f"      {k}: {v}")
    print(f"\nLabel / contract candidates ({len(r.label_files)}):")
    for f in r.label_files:
        print(f"  • {f}")
    print("\nTeam modules found:")
    for k, files in r.team_modules.items():
        print(f"  {k}: {len(files)}")
        for f in files[:8]:
            print(f"      - {f}")
    if r.warnings:
        print("\nWarnings:")
        for w in r.warnings:
            print(f"  ! {w}")
    print()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--deep", action="store_true", help="load models to read input/output shapes")
    ap.add_argument("--json", type=Path, help="also save the report as JSON")
    args = ap.parse_args(argv)
    if not args.folder.exists():
        print(f"Folder not found: {args.folder}", file=sys.stderr)
        return 2
    report = scan(args.folder.resolve(), deep=args.deep)
    print_report(report)
    if args.json:
        args.json.write_text(json.dumps(asdict(report), indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"JSON saved to {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
