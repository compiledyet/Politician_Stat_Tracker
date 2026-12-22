from __future__ import annotations

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHeaderView, QTableView

GRIP = 6  # pixels on each side of a divider
MINIMUM = 40
ACCENT = QColor("#5aa9e6")


class ResizeHeader(QHeaderView):
    """Column headings that can be resized from either edge.

    The column under the pointer is the one that changes: just left of a divider that is
    the left column's right edge, just right of it the right column's left edge. That
    column is highlighted, here and by the table, and no other column's width changes.
    """

    def __init__(self, table: QTableView):
        super().__init__(Qt.Orientation.Horizontal, table)
        self.table = table
        self.target = -1  # the column that is, or would be, resized
        self.from_left = False
        self.used = False  # the user has set a width, so stop sharing out the space
        self._drag: tuple[int, int, int] | None = None  # pointer x, width, scroll at the start
        self.setSectionsClickable(True)
        self.setHighlightSections(False)
        self.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft)
        self.setMinimumSectionSize(MINIMUM)
        # Fixed only turns off Qt's own dragging, which knows just the right edge.
        self.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.viewport().setMouseTracking(True)

    def edge_at(self, x: int) -> tuple[int, bool]:
        """(column, whether it is the left edge), or (-1, False) away from the edges."""
        last = self.count() - 1
        for column in range(self.count()):
            left = self.sectionViewportPosition(column)
            right = left + self.sectionSize(column)
            if right - GRIP <= x < right or (column == last and right <= x < right + GRIP):
                return column, False
            if column and left <= x < left + GRIP:
                return column, True
        return -1, False

    def _aim(self, column: int, from_left: bool) -> None:
        if (column, from_left) == (self.target, self.from_left):
            return
        self.target, self.from_left = column, from_left
        if column < 0:
            self.viewport().unsetCursor()
        else:
            self.viewport().setCursor(Qt.CursorShape.SplitHCursor)
        self.viewport().update()
        self.table.viewport().update()

    def mousePressEvent(self, event) -> None:
        x = round(event.position().x())
        self._aim(*self.edge_at(x))
        if self.target < 0:
            super().mousePressEvent(event)
        elif event.button() == Qt.MouseButton.LeftButton:
            self._drag = (round(event.globalPosition().x()), self.sectionSize(self.target),
                          self.table.horizontalScrollBar().value())

    def mouseMoveEvent(self, event) -> None:
        if self._drag:
            start, width, scroll = self._drag
            moved = round(event.globalPosition().x()) - start
            size = max(width - moved if self.from_left else width + moved, MINIMUM)
            self.used = True
            self.resizeSection(self.target, size)
            if self.from_left:
                # Keep the far edge still where there is room to scroll, so that the
                # dragged edge stays under the pointer.
                self.table.updateGeometries()
                self.table.horizontalScrollBar().setValue(scroll + size - width)
            self.table.viewport().update()
        elif event.buttons():
            super().mouseMoveEvent(event)
        else:
            self._aim(*self.edge_at(round(event.position().x())))
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag:
            self._drag = None
            self._aim(*self.edge_at(round(event.position().x())))
        else:
            super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        """On an edge, fit the highlighted column to its contents."""
        column, _ = self.edge_at(round(event.position().x()))
        if column < 0:
            super().mouseDoubleClickEvent(event)
            return
        self.used = True
        self.resizeSection(column, max(self.sectionSizeHint(column),
                                       self.table.sizeHintForColumn(column) + 8, MINIMUM))

    def leaveEvent(self, event) -> None:
        if not self._drag:
            self._aim(-1, False)
        super().leaveEvent(event)

    def paintSection(self, painter: QPainter, rect: QRect, column: int) -> None:
        painter.save()
        super().paintSection(painter, rect, column)
        painter.restore()
        if column == self.target:
            painter.fillRect(rect, tint(90))
            edge = rect.left() if self.from_left else rect.right() - 2
            painter.fillRect(edge, rect.top(), 3, rect.height(), ACCENT)


def tint(alpha: int) -> QColor:
    colour = QColor(ACCENT)
    colour.setAlpha(alpha)
    return colour
