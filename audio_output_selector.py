# Copyright (c) 2022 Eyeware Tech SA. All rights reserved.
#
# Licensed under the MIT License. See LICENSE file for license information.

# Qt libraries
from PySide6 import QtWidgets, QtCore, QtMultimedia

# Built-in libraries
from typing import Optional


class AudioOutputSelector(QtWidgets.QComboBox):
    """
    Dropdown of the audio output devices, scanned again each time it opens
    """
    deviceSelected = QtCore.Signal(QtMultimedia.QAudioDevice)

    def __init__(self, preferred_description: str, parent: QtWidgets.QWidget = None) -> None:
        """
        Selects the device with the given description if it is plugged in, else the default device
        """
        super().__init__(parent)
        preferred = next(
            (
                device
                for device in QtMultimedia.QMediaDevices.audioOutputs()
                if device.description() == preferred_description
            ),
            None,
        )
        self._refresh(preferred)
        # activated is only emitted for the user's choices, not when the list is rebuilt
        self.activated.connect(lambda index: self.deviceSelected.emit(self.itemData(index)))

    def currentDevice(self) -> Optional[QtMultimedia.QAudioDevice]:
        return self.currentData()

    def showPopup(self) -> None:
        previous = self.currentDevice()
        self._refresh(previous)
        current = self.currentDevice()
        if previous is not None and current is not None and current.id() != previous.id():
            # The selected device was unplugged: switch to the default one
            self.deviceSelected.emit(current)
        super().showPopup()

    def _refresh(self, selected: Optional[QtMultimedia.QAudioDevice]) -> None:
        """
        Lists the current devices and selects the given one, or the default device if it is gone
        """
        default_id = QtMultimedia.QMediaDevices.defaultAudioOutput().id()
        self.clear()
        for device in QtMultimedia.QMediaDevices.audioOutputs():
            label = device.description() + (" (default)" if device.id() == default_id else "")
            self.addItem(label, device)

        device_ids = [self.itemData(index).id() for index in range(self.count())]
        for wanted_id in (selected.id() if selected is not None else None, default_id):
            if wanted_id in device_ids:
                self.setCurrentIndex(device_ids.index(wanted_id))
                return
