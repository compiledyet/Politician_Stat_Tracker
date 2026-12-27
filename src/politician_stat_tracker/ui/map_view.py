"""The clickable map: a set of outlines, drawn without any web content."""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QApplication, QGraphicsPathItem, QGraphicsScene, QGraphicsView

from ..projection import country_projection, local_projection
from ..shapes import unpack

SIZE = 1000  # width of a map in scene units
LAND, HOVER = QColor("#29313c"), QColor("#3d4757")
OUTLINE = QColor("#ffffff")  # of the chosen area: a fill would look like a party
BORDER, BACKDROP = QColor("#5b6675"), QColor("#1a1e25")
EDGE = QColor("#14171c")  # between coloured areas, where BORDER hardly shows
MAX_ZOOM = 40
ZOOM_STEP = 1.25

def country_path(code: str, outline: list) -> QPainterPath:
    return to_path(outline, country_projection(code))


def to_path(outline: list, place) -> QPainterPath:
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill)
    for ring in unpack(outline):
        path.addPolygon(QPolygonF([QPointF(*place(lon, lat)) for lon, lat in ring]))
        path.closeSubpath()
    return path


def local_paths(outlines: dict[str, list]) -> dict[str, QPainterPath]:
    """Paths for one state's or county's areas."""
    place = local_projection(list(outlines.values()))
    return {code: to_path(outline, place) for code, outline in outlines.items()} if place else {}


class Area(QGraphicsPathItem):
    def __init__(self, code: str, name: str, path: QPainterPath, level: int,
                 colour: str = ""):
        super().__init__(path)
        self.code = code
        self.chosen = False
        self.land = QColor(colour) if colour else LAND
        self.hover = self.land.lighter(125) if colour else HOVER
        self.setToolTip(name)
        self.setAcceptHoverEvents(True)
        self.setZValue(level)
        self.edge = EDGE if colour else BORDER
        self.level = level
        self.outline(self.edge, 1)
        self.setBrush(self.land)

    def outline(self, colour: QColor, width: int) -> None:
        pen = QPen(colour, width)
        pen.setCosmetic(True)  # the same width at every zoom
        self.setPen(pen)

    def shape(self) -> QPainterPath:
        # The default also counts the border, whose width here is in pixels, not map units.
        return self.path()

    def paint_state(self, hovered: bool = False) -> None:
        self.setBrush(QBrush(self.hover if hovered else self.land))
        self.outline(OUTLINE if self.chosen else self.edge, 3 if self.chosen else 1)
        self.setZValue(self.level + (0.5 if self.chosen else 0))  # so that neighbours leave it whole

    def hoverEnterEvent(self, event) -> None:
        self.paint_state(hovered=True)

    def hoverLeaveEvent(self, event) -> None:
        self.paint_state()


class MapView(QGraphicsView):
    """Shows areas and reports clicks. Drag to move, wheel or buttons to zoom."""

    clicked = Signal(str)

    def __init__(self):
        super().__init__()
        self.setAccessibleName("Map")
        self.setAccessibleDescription("The list below the map offers the same places.")
        self.areas: dict[str, Area] = {}
        self._pressed = None
        self._zoom = 1.0
        self.setScene(QGraphicsScene(self))
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the list is the keyboard's way in
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QColor("#14171c"))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.viewport().setCursor(Qt.CursorShape.ArrowCursor)

    def show_areas(
        self, paths: dict[str, QPainterPath], names: dict[str, str],
        backdrop: QPainterPath | None = None, above: frozenset[str] | set[str] = frozenset(),
        colours: dict[str, str] | None = None,
    ) -> None:
        """`backdrop` is drawn behind and cannot be clicked. Areas in `above` go on top."""
        scene = QGraphicsScene(self)
        self.areas = {}
        bounds = QPainterPath()
        for path in [backdrop] if backdrop else paths.values():
            bounds.addRect(path.boundingRect())
        width = max(bounds.boundingRect().width(), bounds.boundingRect().height()) or 1
        scale = QTransform.fromScale(SIZE / width, SIZE / width)
        if backdrop:
            scene.addPath(scale.map(backdrop), QPen(Qt.PenStyle.NoPen), QBrush(BACKDROP))
        for code, path in paths.items():
            area = Area(code, names[code], scale.map(path), 2 if code in above else 1,
                        (colours or {}).get(code, ""))
            scene.addItem(area)
            self.areas[code] = area
        old = self.scene()
        self.setScene(scene)
        old.deleteLater()
        self._home = scale.mapRect(bounds.boundingRect())
        margin = SIZE * 0.02
        self._home.adjust(-margin, -margin, margin, margin)
        scene.setSceneRect(self._home)
        self.reset_zoom()

    def choose(self, code: str | None) -> None:
        for area in self.areas.values():
            if area.chosen != (area.code == code):
                area.chosen = area.code == code
                area.paint_state()

    # Zoom

    def reset_zoom(self) -> None:
        self._zoom = 1.0
        if self.areas:
            self.fitInView(self._home, Qt.AspectRatioMode.KeepAspectRatio)

    def zoom_by(self, factor: float) -> None:
        new = min(max(self._zoom * factor, 1.0), MAX_ZOOM)
        if new == 1.0:
            self.reset_zoom()
        else:
            self.scale(new / self._zoom, new / self._zoom)
            self._zoom = new

    def wheelEvent(self, event) -> None:
        if steps := event.angleDelta().y() / 120:
            self.zoom_by(ZOOM_STEP ** steps)
        event.accept()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._zoom == 1.0:
            self.reset_zoom()

    # Clicks, told apart from drags by how far the pointer moved

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        event.accept()  # the first click already chose a place

    def mouseReleaseEvent(self, event) -> None:
        super().mouseReleaseEvent(event)
        self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        pressed, self._pressed = self._pressed, None
        point = event.position().toPoint()
        if pressed is None or event.button() != Qt.MouseButton.LeftButton or \
                (point - pressed).manhattanLength() >= QApplication.startDragDistance():
            return
        item = self.itemAt(point)
        if isinstance(item, Area):
            self.clicked.emit(item.code)
