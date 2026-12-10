# Copyright (c) 2022 Eyeware Tech SA. All rights reserved.
#
# Licensed under the MIT License. See LICENSE file for license information.

# Qt libraries
from PySide6 import QtCore, QtGui

# Built-in libraries
from typing import Iterable, Optional, Tuple


def _native_to_logical(point: QtCore.QPoint, screens: Iterable[Tuple[QtCore.QRect, float]]) -> Optional[QtCore.QPoint]:
    """
    Converts a point from native pixels to Qt's device-independent pixels, given each screen's Qt geometry and
    scale factor. Returns None if the point is on no screen.

    Qt keeps each screen's top-left corner at its native position and scales only the distances inside the
    screen, so the conversion is done relative to the corner of the screen holding the point.
    """
    for geometry, scale in screens:
        corner = geometry.topLeft()
        native_geometry = QtCore.QRect(corner, geometry.size() * scale)
        if native_geometry.contains(point):
            return corner + (point - corner) / scale
    return None


def native_to_logical(x: int, y: int) -> Optional[QtCore.QPoint]:
    """
    Converts a point of the Windows virtual screen, in native pixels as eye trackers report it, to the
    device-independent pixels Qt widgets use. Both are the same at 100% display scaling.
    """
    screens = ((screen.geometry(), screen.devicePixelRatio()) for screen in QtGui.QGuiApplication.screens())
    return _native_to_logical(QtCore.QPoint(x, y), screens)
