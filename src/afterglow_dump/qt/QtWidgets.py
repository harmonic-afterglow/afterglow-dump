"""`QtWidgets` from the chosen binding (see `afterglow_dump.qt`)."""
from . import API

if API == "PyQt5":
    from PyQt5.QtWidgets import *
else:
    from PyQt6.QtWidgets import *
