"""Background execution helpers so the UI thread never blocks.

Results are delivered on the UI thread: the signals object is created on the
UI thread, kept alive until delivery, and connected with an explicit
QueuedConnection.
"""

from __future__ import annotations

import logging
import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal

log = logging.getLogger(__name__)

_ALIVE: set["FunctionWorker"] = set()  # keep workers (and their signals) alive until delivered


class WorkerSignals(QObject):
    finished = Signal(object)
    failed = Signal(str)


class FunctionWorker(QRunnable):
    def __init__(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.signals = WorkerSignals()
        self.setAutoDelete(False)

    def run(self) -> None:  # noqa: D401 - Qt API
        try:
            result = self.fn(*self.args, **self.kwargs)
        except Exception as exc:  # surface every failure to the UI
            log.error("Worker failed: %s\n%s", exc, traceback.format_exc())
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.signals.finished.emit(result)


def run_in_background(
    fn: Callable[..., Any],
    *args: Any,
    on_done: Callable[[Any], None] | None = None,
    on_error: Callable[[str], None] | None = None,
    **kwargs: Any,
) -> FunctionWorker:
    """Run ``fn`` on the thread pool; callbacks run on the UI thread."""
    worker = FunctionWorker(fn, *args, **kwargs)
    _ALIVE.add(worker)

    def _done(result: Any) -> None:
        _ALIVE.discard(worker)
        if on_done:
            on_done(result)

    def _fail(msg: str) -> None:
        _ALIVE.discard(worker)
        if on_error:
            on_error(msg)

    queued = Qt.ConnectionType.QueuedConnection
    worker.signals.finished.connect(_done, queued)
    worker.signals.failed.connect(_fail, queued)
    QThreadPool.globalInstance().start(worker)
    return worker
