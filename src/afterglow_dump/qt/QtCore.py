"""`QtCore` from the chosen binding (see `afterglow_dump.qt`)."""
from . import API

if API == "PyQt5":
    from PyQt5 import QtCore as _binding
    from PyQt5.QtCore import *
else:
    from PyQt6 import QtCore as _binding
    from PyQt6.QtCore import *

# By name as well: the star import leaves it out.
pyqtSignal = _binding.pyqtSignal
