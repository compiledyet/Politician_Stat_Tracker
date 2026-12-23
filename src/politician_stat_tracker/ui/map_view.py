"""The clickable map: a set of outlines, drawn without any web content."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QApplication, QGraphicsPathItem, QGraphicsScene, QGraphicsView

from ..shapes import unpack

SIZE = 1000  # width of a map in scene units
LAND, HOVER = QColor("#29313c"), QColor("#35506a")
CHOSEN = QColor("#2b5f8a")
BORDER, BACKDROP = QColor("#5b6675"), QColor("#1a1e25")
MAX_ZOOM = 40
ZOOM_STEP = 1.25

# Alaska and Hawaii are drawn in the empty corner below California: the centre each is
# projected around, its scale, and where that centre goes (in the main map's units).
INSETS = {"AK": ((-154, 63), 0.35, (-0.31, 0.205)), "HI": ((-157.5, 20.6), 1.0, (-0.165, 0.225))}


def projection(centre: tuple[float, float], south: float, north: float):
    """Albers equal-area conic, the usual projection for maps of the U.S."""
    south, north = math.radians(south), math.radians(north)
    middle, lat0 = centre[0], math.radians(centre[1])
    n = (math.sin(south) + math.sin(north)) / 2
    if abs(n) < 0.01:  # at the equator the cone becomes a cylinder
        n = 0.01
    c = math.cos(south) ** 2 + 2 * n * math.sin(south)

    def radius(lat: float) -> float:
        return math.sqrt(max(c - 2 * n * math.sin(lat), 0)) / n

    start = radius(lat0)

    def project(lon: float, lat: float) -> tuple[float, float]:
        angle = n * math.radians((lon - middle + 180) % 360 - 180)
        r = radius(math.radians(lat))
        return r * math.sin(angle), r * math.cos(angle) - start

    return project


def country_path(code: str, outline: list) -> QPainterPath:
    if code in INSETS:
        centre, scale, (left, top) = INSETS[code]
        project = projection(centre, centre[1] - 5, centre[1] + 5)

        def place(lon, lat):
            x, y = project(lon, lat)
            return left + x * scale, top + y * scale
    else:
        place = projection((-96, 37.5), 29.5, 45.5)
    return to_path(outline, place)


def to_path(outline: list, place) -> QPainterPath:
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill)
    for ring in unpack(outline):
        path.addPolygon(QPolygonF([QPointF(*place(lon, lat)) for lon, lat in ring]))
        path.closeSubpath()
    return path


def local_paths(outlines: dict[str, list]) -> dict[str, QPainterPath]:
    """Paths for one state's or county's areas, projected around their own middle."""
    points = [p for outline in outlines.values() for ring in unpack(outline) for p in ring]
    if not points:
        return {}
    lons = [lon for lon, _ in points]
    if max(lons) - min(lons) > 180:  # Alaska's islands continue past the 180th meridian
        lons = [lon - 360 if lon > 0 else lon for lon in lons]
    lats = [lat for _, lat in points]
    south, north = min(lats), max(lats)
    centre = ((min(lons) + max(lons)) / 2, (south + north) / 2)
    place = projection(centre, south, north)
    return {code: to_path(outline, place) for code, outline in outlines.items()}


class Area(QGraphicsPathItem):
    def __init__(self, code: str, name: str, path: QPainterPath, level: int):
        super().__init__(path)
        self.code = code
        self.chosen = False
        self.setToolTip(name)
        self.setAcceptHoverEvents(True)
        self.setZValue(level)
        pen = QPen(BORDER, 1)
        pen.setCosmetic(True)  # the same width at every zoom
        self.setPen(pen)
        self.setBrush(LAND)

    def shape(self) -> QPainterPath:
        # The default also counts the border, whose width here is in pixels, not map units.
        return self.path()

    def paint_state(self, hovered: bool = False) -> None:
        self.setBrush(QBrush(CHOSEN if self.chosen else HOVER if hovered else LAND))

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
            area = Area(code, names[code], scale.map(path), 2 if code in above else 1)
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
