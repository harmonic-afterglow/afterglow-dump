"""The window itself."""


def _hints(window):
    from afterglow_dump.qt.QtGui import QPalette
    from afterglow_dump.qt.QtWidgets import QLabel
    return [label for label in window.findChildren(QLabel)
            if label.foregroundRole() == QPalette.ColorRole.PlaceholderText]


def test_the_quiet_text_takes_its_colour_from_the_palette_so_it_follows_dark_and_light(qapp):
    from afterglow_dump import app
    from afterglow_dump.qt.QtGui import QColor, QPalette
    window = app.Window()
    hints = _hints(window)
    assert len(hints) == 3                       # under each button, and the version
    assert all(not label.styleSheet() for label in hints)
    # a live switch: the palette changes under the open window
    dark = QPalette(qapp.palette())
    dark.setColor(QPalette.ColorRole.PlaceholderText, QColor(200, 200, 200))
    window.setPalette(dark)
    role = hints[0].foregroundRole()
    assert hints[0].palette().color(role) == QColor(200, 200, 200)
