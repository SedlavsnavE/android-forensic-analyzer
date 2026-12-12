"""Modelos de tabla genéricos para miles de filas (QAbstractTableModel + proxy de filtro)."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
)
from PySide6.QtGui import QColor

Index = QModelIndex | QPersistentModelIndex
SORT_ROLE = Qt.ItemDataRole.UserRole + 1
ROW_ROLE = Qt.ItemDataRole.UserRole + 2


@dataclass(frozen=True)
class Column:
    header: str
    value: Callable[[Any], Any]
    color: Callable[[Any], str | None] | None = None
    tooltip: Callable[[Any], str | None] | None = None


def display(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return valor.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(valor, bool):
        return "sí" if valor else "no"
    if isinstance(valor, (tuple, list)):
        return ", ".join(display(v) for v in valor)
    return str(valor)


class RecordTableModel(QAbstractTableModel):
    def __init__(self, columns: Sequence[Column], parent: Any = None) -> None:
        super().__init__(parent)
        self.columns = list(columns)
        self.rows: list[Any] = []

    def set_rows(self, rows: Sequence[Any]) -> None:
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()

    def row_object(self, fila: int) -> Any:
        return self.rows[fila]

    def rowCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008, N802
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: Index = QModelIndex()) -> int:  # noqa: B008, N802
        return 0 if parent.isValid() else len(self.columns)

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        fila = self.rows[index.row()]
        col = self.columns[index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            return display(col.value(fila))
        if role == SORT_ROLE:
            valor = col.value(fila)
            if isinstance(valor, (int, float)) and not isinstance(valor, bool):
                return valor
            if isinstance(valor, datetime):
                return valor.timestamp()
            return display(valor).lower()
        if role == ROW_ROLE:
            return fila
        if role == Qt.ItemDataRole.ForegroundRole and col.color:
            color = col.color(fila)
            return QColor(color) if color else None
        if role == Qt.ItemDataRole.ToolTipRole:
            return col.tooltip(fila) if col.tooltip else display(col.value(fila))
        return None

    def headerData(  # noqa: N802
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.columns[section].header
        return None


class FilterProxy(QSortFilterProxyModel):
    """Búsqueda de texto en todas las columnas + filtro por valor de una columna."""

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self.setSortRole(SORT_ROLE)
        self.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._texto = ""
        self._predicado: Callable[[Any], bool] | None = None

    def _cambiar_filtro(self, cambio: Callable[[], None]) -> None:
        # Qt >= 6.10: begin/endFilterChange; versiones anteriores: invalidateFilter.
        if hasattr(self, "beginFilterChange"):
            self.beginFilterChange()
            cambio()
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)
        else:  # pragma: no cover - depende de la versión de Qt
            cambio()
            self.invalidateFilter()

    def set_text(self, texto: str) -> None:
        def cambio() -> None:
            self._texto = texto.strip().lower()

        self._cambiar_filtro(cambio)

    def set_predicate(self, predicado: Callable[[Any], bool] | None) -> None:
        def cambio() -> None:
            self._predicado = predicado

        self._cambiar_filtro(cambio)

    def filterAcceptsRow(self, fila: int, padre: Index) -> bool:  # noqa: N802
        modelo = self.sourceModel()
        if not isinstance(modelo, RecordTableModel):
            return True
        if self._predicado and not self._predicado(modelo.rows[fila]):
            return False
        if not self._texto:
            return True
        return any(
            self._texto in display(c.value(modelo.rows[fila])).lower() for c in modelo.columns
        )
