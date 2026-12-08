"""`QtGui` from the chosen binding (see `afterglow_dump.qt`)."""
from . import API

if API == "PyQt5":
    from PyQt5.QtGui import *
else:
    from PyQt6.QtGui import *
