"""The line icon on the window's settings button.

Google's Material Symbols (`symbols/`, Apache 2.0, see its NOTICE.md), as in Afterglow,
drawn in the text colour of the palette, so it follows a light or dark theme and greys
out on a disabled button. Afterglow draws them with Qt's SVG module; Afterglow Dump's
builds leave that module out, so the one path of the drawing is read here instead: the
few commands these icons use, nothing more of SVG.
"""
from __future__ import annotations

import re
from functools import cache
from pathlib import Path

from .qt.QtCore import QPointF, QRect, QRectF, QSize, Qt
from .qt.QtGui import (
    QBrush,
    QGuiApplication,
    QIcon,
    QIconEngine,
    QPainter,
    QPainterPath,
    QPalette,
    QPixmap,
    QTransform,
)

FOLDER = Path(__file__).parent / "symbols"
_TOKEN = re.compile(r"[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)")
_NUMBERS = {"M": 2, "L": 2, "H": 1, "V": 1, "Q": 4, "T": 2, "Z": 0}


def parse(data: str) -> QPainterPath:
    """The path of an SVG `d` attribute: M, L, H, V, Q, T and Z, absolute or relative."""
    path = QPainterPath()
    tokens = _TOKEN.findall(data)
    at, x, y, start, control, command = 0, 0.0, 0.0, (0.0, 0.0), None, ""
    while at < len(tokens):
        if tokens[at].isalpha():
            command = tokens[at]
            at += 1
        elif not command:
            raise ValueError("a path starts with a command")
        kind, relative = command.upper(), command.islower()
        if kind not in _NUMBERS:
            raise ValueError(f"path command {command!r} is not one these icons use")
        count = _NUMBERS[kind]
        values = [float(token) for token in tokens[at:at + count]]
        if len(values) != count:
            raise ValueError(f"path command {command!r} is cut short")
        at += count
        dx, dy = (x, y) if relative else (0.0, 0.0)
        quadratic = None
        if kind == "Z":
            path.closeSubpath()
            x, y = start
        elif kind == "M":
            x, y = values[0] + dx, values[1] + dy
            start = (x, y)
            path.moveTo(x, y)
            command = "l" if relative else "L"       # further pairs are lines
        elif kind == "L":
            x, y = values[0] + dx, values[1] + dy
            path.lineTo(x, y)
        elif kind == "H":
            x = values[0] + dx
            path.lineTo(x, y)
        elif kind == "V":
            y = values[0] + dy
            path.lineTo(x, y)
        elif kind == "Q":
            quadratic = (values[0] + dx, values[1] + dy)
            x, y = values[2] + dx, values[3] + dy
            path.quadTo(QPointF(*quadratic), QPointF(x, y))
        else:                                        # T: the last control point, mirrored
            quadratic = (2 * x - control[0], 2 * y - control[1]) if control else (x, y)
            x, y = values[0] + dx, values[1] + dy
            path.quadTo(QPointF(*quadratic), QPointF(x, y))
        control = quadratic
    path.setFillRule(Qt.FillRule.WindingFill)
    return path


@cache
def _drawing(name: str) -> tuple[QPainterPath, QRectF]:
    file = FOLDER / f"{name}.svg"
    if not file.is_file():
        raise KeyError(f"no symbol {name!r} in {FOLDER}")
    source = file.read_text(encoding="utf-8")
    box = re.search(r'viewBox="([^"]+)"', source)
    shape = re.search(r'<path d="([^"]+)"', source)
    if not box or not shape:
        raise ValueError(f"{file.name} is not one path in a viewBox")
    return parse(shape.group(1)), QRectF(*(float(value) for value in box.group(1).split()))


class _SymbolEngine(QIconEngine):
    """Draws the icon at whatever size is asked, in the palette's colour for the icon's
    state - sharp on a scaled screen, right in either theme."""

    def __init__(self, name: str, role):
        super().__init__()
        self.name = name
        self.role = role

    def paint(self, painter: QPainter, rect: QRect, mode, state):
        group = (QPalette.ColorGroup.Disabled if mode == QIcon.Mode.Disabled
                 else QPalette.ColorGroup.Active)
        path, box = _drawing(self.name)
        side = min(rect.width(), rect.height())
        scale = side / box.width()
        transform = QTransform()
        transform.translate(rect.x() + (rect.width() - side) / 2 - box.x() * scale,
                            rect.y() + (rect.height() - side) / 2 - box.y() * scale)
        transform.scale(scale, scale)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillPath(transform.map(path),
                         QBrush(QGuiApplication.palette().color(group, self.role)))
        painter.restore()

    def pixmap(self, size: QSize, mode, state) -> QPixmap:
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        self.paint(painter, QRect(0, 0, size.width(), size.height()), mode, state)
        painter.end()
        return pixmap

    def clone(self):
        return _SymbolEngine(self.name, self.role)


def icon(name: str, role=QPalette.ColorRole.ButtonText) -> QIcon:
    """The named icon (a file in `symbols/`), drawn in ``role``'s colour."""
    _drawing(name)                        # a missing one is said now, not when drawn
    return QIcon(_SymbolEngine(name, role))
