package io.github.compiledyet.politicianstattracker.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.FilledTonalIconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathFillType
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.toSize
import io.github.compiledyet.politicianstattracker.Drawing
import kotlin.math.cos
import kotlin.math.sin

val Land = Color(0xFF29313C)
private val Outline = Color(0xFFFFFFFF) // of the chosen area: a fill would look like a party
private val Border = Color(0xFF5B6675)
private val Edge = Color(0xFF14171C) // between coloured areas, where Border hardly shows
private val Backdrop = Color(0xFF1A1E25)
private const val MAX_ZOOM = 40f
private const val ZOOM_STEP = 1.6f
private const val UNIT = 100f // of the drawing, in one unit here, so that floats stay exact enough

/** "#RRGGBB", or the plain colour of land for an empty text. */
fun areaColor(hex: String) =
    if (hex.isEmpty()) Land else Color(0xFF000000 or hex.drop(1).toLong(16))

class MapShapes(drawing: Drawing) {
    class Area(val id: String, private val rings: List<List<Int>>, val color: Color) {
        val path = pathOf(rings)
        val bounds: Rect = path.getBounds()

        /** Whether the point is inside an odd number of rings, so that holes do not count. */
        fun holds(point: Offset): Boolean {
            if (!bounds.contains(point)) return false
            val x = point.x * UNIT
            val y = point.y * UNIT
            var inside = false
            for (ring in rings) {
                var x1 = ring[ring.size - 2].toFloat()
                var y1 = ring[ring.size - 1].toFloat()
                for (i in ring.indices step 2) {
                    val x2 = ring[i].toFloat()
                    val y2 = ring[i + 1].toFloat()
                    if ((y1 > y) != (y2 > y) && x < x1 + (y - y1) / (y2 - y1) * (x2 - x1)) {
                        inside = !inside
                    }
                    x1 = x2
                    y1 = y2
                }
            }
            return inside
        }
    }

    val name = drawing.name
    val size = Size(drawing.width / UNIT, drawing.height / UNIT)
    val backdrop = pathOf(drawing.backdrop)
    val areas = drawing.areas.map { Area(it.id, it.rings, areaColor(it.color)) }
    val legend = drawing.legend

    /** The top area at a point, or failing that within `reach` of it: fingers are not exact. */
    fun at(point: Offset, reach: Float): Area? {
        areas.lastOrNull { it.holds(point) }?.let { return it }
        for (step in 0 until 8) {
            val angle = step * Math.PI.toFloat() / 4
            val near = point + Offset(cos(angle), sin(angle)) * reach
            areas.lastOrNull { it.holds(near) }?.let { return it }
        }
        return null
    }
}

private fun pathOf(rings: List<List<Int>>) = Path().apply {
    fillType = PathFillType.EvenOdd
    for (ring in rings) {
        moveTo(ring[0] / UNIT, ring[1] / UNIT)
        for (i in 2 until ring.size step 2) lineTo(ring[i] / UNIT, ring[i + 1] / UNIT)
        close()
    }
}

/** How the map lies in its window: points of the map times `scale`, plus `offset`. */
class MapWindow(private val map: Size, private val window: Size) {
    private val fit = minOf(window.width / map.width, window.height / map.height) * 0.94f
    var zoom by mutableFloatStateOf(1f)
        private set
    var offset by mutableStateOf(centred(1f))
        private set
    val scale get() = fit * zoom

    private fun centred(zoom: Float) = Offset(
        (window.width - map.width * fit * zoom) / 2, (window.height - map.height * fit * zoom) / 2)

    /** Zoom around a point of the window that stays put, then move. */
    fun change(factor: Float, around: Offset = Offset(window.width / 2, window.height / 2),
               move: Offset = Offset.Zero) {
        val new = (zoom * factor).coerceIn(1f, MAX_ZOOM)
        val moved = around - (around - offset) * (new / zoom) + move
        zoom = new
        offset = Offset(
            keep(moved.x, map.width * scale, window.width),
            keep(moved.y, map.height * scale, window.height))
    }

    /** A map smaller than the window stays in the middle. A larger one never leaves a gap. */
    private fun keep(at: Float, length: Float, room: Float): Float {
        val margin = room * 0.03f
        return if (length <= room) (room - length) / 2
        else at.coerceIn(room - length - margin, margin)
    }

    fun toMap(point: Offset) = (point - offset) / scale
}

/** The clickable map. Everything on it is also in the panel's list, for screen readers. */
@Composable
fun MapView(map: MapShapes, chosen: String?, modifier: Modifier = Modifier, onTap: (String) -> Unit) {
    var room by remember { mutableStateOf(Size.Zero) }
    val window = remember(map, room) { if (room.minDimension > 0) MapWindow(map.size, room) else null }
    val tapped by rememberUpdatedState(onTap)
    Box(modifier.clipToBounds()) {
        Canvas(
            Modifier.fillMaxSize().testTag("map").onSizeChanged { room = it.toSize() }
                .semantics { contentDescription = "Map. The list has the same places." }
                .pointerInput(window) {
                    window ?: return@pointerInput
                    detectTransformGestures { around, move, zoom, _ ->
                        window.change(zoom, around, move)
                    }
                }
                .pointerInput(window) {
                    window ?: return@pointerInput
                    detectTapGestures { point ->
                        map.at(window.toMap(point), 12.dp.toPx() / window.scale)?.let { tapped(it.id) }
                    }
                },
        ) {
            if (window == null) return@Canvas
            val scale = window.scale
            val line = Stroke(1.dp.toPx() / scale) // the same width at every zoom
            val visible = Rect(window.toMap(Offset.Zero), window.toMap(Offset(size.width, size.height)))
            withTransform({
                translate(window.offset.x, window.offset.y)
                scale(scale, scale, Offset.Zero)
            }) {
                drawPath(map.backdrop, Backdrop)
                drawPath(map.backdrop, Border, style = line)
                for (area in map.areas) if (visible.overlaps(area.bounds)) {
                    drawPath(area.path, area.color)
                    drawPath(area.path, if (area.color == Land) Border else Edge, style = line)
                }
                map.areas.find { it.id == chosen }?.let {
                    drawPath(it.path, Outline, style = Stroke(3.dp.toPx() / scale))
                }
            }
        }
        Column(Modifier.align(Alignment.BottomEnd).padding(8.dp), Arrangement.spacedBy(4.dp)) {
            FilledTonalIconButton({ window?.change(ZOOM_STEP) }) {
                Text("+", Modifier.semantics { contentDescription = "Zoom in" },
                    style = MaterialTheme.typography.titleLarge)
            }
            FilledTonalIconButton({ window?.change(1 / ZOOM_STEP) }) {
                Text("−", Modifier.semantics { contentDescription = "Zoom out" },
                    style = MaterialTheme.typography.titleLarge)
            }
        }
    }
}
