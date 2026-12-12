"""Tareas en segundo plano (QThreadPool + QRunnable): la interfaz nunca se bloquea.

Cada tarea recibe un :class:`TaskContext` con el que informa del progreso, escribe en
el log en vivo y comprueba si se ha pedido cancelar. Los errores no cierran la
aplicación: se emiten como señal y la ventana los muestra.
"""

import logging
import threading
import traceback
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class TaskCancelledError(Exception):
    """La tarea se detuvo a petición del usuario."""


class TaskSignals(QObject):
    progress = Signal(int, int, str)
    log = Signal(str)
    finished = Signal(object)
    failed = Signal(str, str)  # mensaje, traza
    cancelled = Signal()
    done = Signal()  # siempre, al terminar de cualquier forma


class TaskContext:
    def __init__(self, signals: TaskSignals) -> None:
        self._signals = signals
        self._cancel = threading.Event()

    def progress(self, actual: int, total: int, texto: str = "") -> None:
        self.check_cancelled()
        self._signals.progress.emit(actual, total, texto)

    def log(self, texto: str) -> None:
        self._signals.log.emit(texto)

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel.is_set()

    def check_cancelled(self) -> None:
        if self._cancel.is_set():
            raise TaskCancelledError


class _LogForwarder(logging.Handler):
    """Reenvía los mensajes del motor (``afa.*``) al log en vivo de la tarea."""

    def __init__(self, ctx: TaskContext) -> None:
        super().__init__(logging.INFO)
        self.ctx = ctx
        self.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        if record.thread == threading.get_ident():
            self.ctx.log(self.format(record))


class Task(QRunnable):
    def __init__(self, name: str, fn: Callable[[TaskContext], Any]) -> None:
        super().__init__()
        self.name = name
        self.fn = fn
        self.signals = TaskSignals()
        self.context = TaskContext(self.signals)
        self.setAutoDelete(False)

    def run(self) -> None:
        motor = logging.getLogger("afa")
        reenvio = _LogForwarder(self.context)
        nivel = motor.level
        motor.addHandler(reenvio)
        if motor.getEffectiveLevel() > logging.INFO:
            motor.setLevel(logging.INFO)
        try:
            resultado = self.fn(self.context)
        except TaskCancelledError:
            self.signals.cancelled.emit()
        except Exception as exc:
            self.signals.failed.emit(str(exc) or type(exc).__name__, traceback.format_exc())
        else:
            self.signals.finished.emit(resultado)
        finally:
            motor.removeHandler(reenvio)
            motor.setLevel(nivel)
            self.signals.done.emit()


class TaskManager(QObject):
    """Lanza tareas y lleva la cuenta de las activas (para la barra de estado)."""

    busy_changed = Signal(bool, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.pool = QThreadPool.globalInstance()
        self.active: list[Task] = []

    def start(
        self,
        name: str,
        fn: Callable[[TaskContext], Any],
        on_done: Callable[[Any], None] | None = None,
        on_error: Callable[[str, str], None] | None = None,
    ) -> Task:
        tarea = Task(name, fn)
        if on_done:
            tarea.signals.finished.connect(on_done)
        if on_error:
            tarea.signals.failed.connect(on_error)
        tarea.signals.done.connect(lambda: self._terminar(tarea))
        self.active.append(tarea)
        self.busy_changed.emit(True, name)
        self.pool.start(tarea)
        return tarea

    def _terminar(self, tarea: Task) -> None:
        if tarea in self.active:
            self.active.remove(tarea)
        self.busy_changed.emit(bool(self.active), self.active[-1].name if self.active else "")

    def wait(self, msecs: int = 30000) -> bool:
        return self.pool.waitForDone(msecs)
