# Copyright (c) 2022 Eyeware Tech SA. All rights reserved.
#
# Licensed under the MIT License. See LICENSE file for license information.


# User interface
from PySide6 import QtWidgets, QtCore, QtGui, QtMultimedia
from overlay import MinimapSetupOverlay, MinimapHighlightOverlay
from audio_output_selector import AudioOutputSelector
from screen_coordinates import native_to_logical
from settings import (
    ALARM_TIMEOUT_SECONDS_RANGE,
    GAZE_TOLERANCE_PERCENT_RANGE,
    VOLUME_PERCENT_RANGE,
    Settings,
    load_settings,
    save_settings,
)

# Import Eyeware Beam's SDK
from eyeware import beam_eye_tracker

# Built-in libs
import sys
import os
from typing import Any, NoReturn

MAIN_PATH = os.path.abspath(os.path.dirname(__file__))
SETTINGS_PATH = os.path.join(MAIN_PATH, "settings.json")


class MainWindow(QtWidgets.QMainWindow):
    # UI
    _capture_minimap_button: QtWidgets.QPushButton
    _start_stop_button: QtWidgets.QPushButton
    _alarm_time_input: QtWidgets.QDoubleSpinBox
    _minimap_tolerance_spinbox: QtWidgets.QDoubleSpinBox
    _minimap_setup_overlay: MinimapSetupOverlay
    _minimap_highlight_overlay: MinimapHighlightOverlay
    _volume_slider: QtWidgets.QSlider
    _audio_output_selector: AudioOutputSelector
    _connected_label: QtWidgets.QLabel
    _show_alarm_overlay_check: QtWidgets.QCheckBox
    # Alarm and audio feedback
    _alarm_timer: QtCore.QTimer
    _media_player: QtMultimedia.QMediaPlayer
    _audio_output: QtMultimedia.QAudioOutput
    # Eye tracking
    _tracker: beam_eye_tracker.API
    _tracker_polling: QtCore.QTimer
    _last_tracking_update: beam_eye_tracker.Timestamp
    _gaze_on_minimap: bool = False
    # Settings, saved shortly after each change
    _settings: Settings
    _settings_path: str
    _save_settings_timer: QtCore.QTimer

    # Main state
    _running: bool = False

    def __init__(self, settings: Settings, settings_path: str, tracker: beam_eye_tracker.API) -> None:
        super().__init__()
        self.setWindowTitle("Minimap trainer")

        self.setMinimumWidth(400)

        self._init_user_interface(settings)
        self._init_minimap_alarm()
        self._init_eye_tracking(tracker)
        self._init_settings_saving(settings, settings_path)

    def _init_user_interface(self, settings: Settings) -> None:
        """
        Creates the related widget and user interface
        """
        main_frame: QtWidgets.QFrame() = QtWidgets.QFrame(self)
        self._capture_minimap_button: QtWidgets.QPushButton = QtWidgets.QPushButton("Set minimap location", self)
        self._capture_minimap_button.clicked.connect(self._onMinimapSetupOverlayClicked)

        self._start_stop_button = QtWidgets.QPushButton("Start", self)
        self._start_stop_button.clicked.connect(self._onAlarmStartStoppedClicked)

        self._minimap_setup_overlay = MinimapSetupOverlay(
            settings.minimap_size_as_screen_width_ratio, settings.minimap_region, self
        )
        self._minimap_highlight_overlay = MinimapHighlightOverlay(self)

        self._connected_label = QtWidgets.QLabel()

        minimap_settings_box: QtWidgets.QGroupBox = QtWidgets.QGroupBox("Minimap settings", self)
        self._minimap_tolerance_spinbox = QtWidgets.QDoubleSpinBox(minimap_settings_box)
        self._minimap_tolerance_spinbox.setRange(*GAZE_TOLERANCE_PERCENT_RANGE)
        self._minimap_tolerance_spinbox.setValue(settings.gaze_tolerance_percent)
        self._minimap_tolerance_spinbox.valueChanged.connect(self._onGazeToleranceChanged)
        self._minimap_setup_overlay.setGazeTolerance(self._minimap_tolerance_spinbox.value())
        minimap_settings_layout: QtWidgets.QGridLayout = QtWidgets.QGridLayout()
        minimap_settings_layout.addWidget(QtWidgets.QLabel("Gaze tolerance (%)", minimap_settings_box), 0, 0)
        minimap_settings_layout.addWidget(self._minimap_tolerance_spinbox, 0, 1)
        minimap_settings_layout.addWidget(self._capture_minimap_button, 1, 0, 1, 2)
        minimap_settings_box.setLayout(minimap_settings_layout)

        time_box: QtWidgets.QGroupBox = QtWidgets.QGroupBox("Trainer settings", self)
        self._volume_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal, time_box)
        self._volume_slider.setRange(*VOLUME_PERCENT_RANGE)
        self._volume_slider.setValue(settings.volume_percent)
        self._volume_slider.valueChanged.connect(self._onVolumeChanged)

        self._audio_output_selector = AudioOutputSelector(settings.audio_output, time_box)
        self._audio_output_selector.deviceSelected.connect(self._onAudioOutputSelected)

        self._alarm_time_input = QtWidgets.QDoubleSpinBox(time_box)
        self._alarm_time_input.setRange(*ALARM_TIMEOUT_SECONDS_RANGE)
        self._alarm_time_input.setSingleStep(0.1)
        self._alarm_time_input.setValue(settings.alarm_timeout_seconds)

        self._show_alarm_overlay_check = QtWidgets.QCheckBox(self)
        self._show_alarm_overlay_check.setChecked(settings.visual_alarm_enabled)

        time_layout: QtWidgets.QGridLayout = QtWidgets.QGridLayout()
        time_layout.addWidget(QtWidgets.QLabel("Alarm timeout (seconds) ", time_box), 0, 0)
        time_layout.addWidget(self._alarm_time_input, 0, 1)
        time_layout.addWidget(QtWidgets.QLabel("Volume", time_box), 1, 0)
        time_layout.addWidget(self._volume_slider, 1, 1)
        time_layout.addWidget(QtWidgets.QLabel("Audio output", time_box), 2, 0)
        time_layout.addWidget(self._audio_output_selector, 2, 1)
        time_layout.addWidget(QtWidgets.QLabel("Visual alarm", time_box), 3, 0)
        time_layout.addWidget(self._show_alarm_overlay_check, 3, 1)
        time_box.setLayout(time_layout)

        main_layout: QtWidgets.QVBoxLayout = QtWidgets.QVBoxLayout()
        main_layout.addWidget(minimap_settings_box)
        main_layout.addWidget(time_box)
        main_layout.addWidget(self._start_stop_button)
        main_layout.addWidget(self._connected_label)

        main_frame.setLayout(main_layout)

        self.setCentralWidget(main_frame)

    def _init_minimap_alarm(self) -> None:
        """
        Initializes the alarm logic
        """
        self._audio_output = QtMultimedia.QAudioOutput(self)
        self._media_player = QtMultimedia.QMediaPlayer(self)
        self._media_player.setAudioOutput(self._audio_output)
        self._media_player.setLoops(-1)
        self._media_player.setSource(QtCore.QUrl.fromLocalFile(os.path.join(MAIN_PATH, "alarm.mp3")))
        self._onVolumeChanged(self._volume_slider.value())
        selected_device = self._audio_output_selector.currentDevice()
        if selected_device is not None:
            self._onAudioOutputSelected(selected_device)

        self._alarm_timer = QtCore.QTimer(self)
        self._alarm_timer.setSingleShot(True)
        self._alarm_timer.timeout.connect(self._onAlarmTriggered)

    def _init_eye_tracking(self, tracker: beam_eye_tracker.API) -> None:
        """
        Starts polling Eyeware Beam's tracking API
        """
        self._tracker = tracker
        self._last_tracking_update = beam_eye_tracker.NULL_DATA_TIMESTAMP()
        self._tracker_polling = QtCore.QTimer(self)
        self._tracker_polling.timeout.connect(self._updateTrackingData)
        self._tracker_polling.start(33)

    def _init_settings_saving(self, settings: Settings, settings_path: str) -> None:
        """
        Saves the settings shortly after the user changes any of them
        """
        self._settings = settings
        self._settings_path = settings_path
        # Waiting for the user to pause avoids writing the file for every step of a slider drag
        self._save_settings_timer = QtCore.QTimer(self)
        self._save_settings_timer.setSingleShot(True)
        self._save_settings_timer.setInterval(500)
        self._save_settings_timer.timeout.connect(self.saveSettings)

        self._minimap_setup_overlay.regionChanged.connect(
            lambda region: self._updateSettings(minimap_region=region.getRect())
        )
        self._minimap_tolerance_spinbox.valueChanged.connect(
            lambda value: self._updateSettings(gaze_tolerance_percent=value)
        )
        self._alarm_time_input.valueChanged.connect(lambda value: self._updateSettings(alarm_timeout_seconds=value))
        self._volume_slider.valueChanged.connect(lambda value: self._updateSettings(volume_percent=value))
        self._audio_output_selector.deviceSelected.connect(
            lambda device: self._updateSettings(audio_output=device.description())
        )
        self._show_alarm_overlay_check.toggled.connect(
            lambda checked: self._updateSettings(visual_alarm_enabled=checked)
        )

    def _updateSettings(self, **changes: Any) -> None:
        self._settings = self._settings._replace(**changes)
        self._save_settings_timer.start()

    def saveSettings(self) -> None:
        try:
            save_settings(self._settings_path, self._settings)
        except OSError as error:
            self.statusBar().showMessage("Could not save the settings: {}".format(error.strerror), 10000)

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        if self._save_settings_timer.isActive():
            self._save_settings_timer.stop()
            self.saveSettings()
        super().closeEvent(event)

    def _updateTrackingData(self) -> None:
        """
        Fetch (periodically) tracking data, including gaze on the screen
        """
        lost = beam_eye_tracker.TrackingConfidence.LOST_TRACKING
        receiving = (
            self._tracker.get_tracking_data_reception_status()
            == beam_eye_tracker.TrackingDataReceptionStatus.RECEIVING_TRACKING_DATA
        )
        if receiving:
            self._connected_label.setText("Connected to eye tracker...")
            # A 0 ms timeout polls without blocking. The timestamp is updated in place when new data arrives
            if not self._tracker.wait_for_new_tracking_state_set(self._last_tracking_update, 0):
                return
            user_state = self._tracker.get_latest_tracking_state_set().user_state()
            user_tracked = (
                user_state.timestamp_in_seconds != beam_eye_tracker.NULL_DATA_TIMESTAMP()
                and user_state.head_pose.confidence != lost
            )
            if user_tracked:
                # Unified screen coordinates: the Windows virtual screen, in pixels
                screen_gaze = user_state.unified_screen_gaze
                if screen_gaze.confidence != lost:
                    # Converted to Qt's coordinates, which differ when the display scaling is not 100%
                    gaze_point = native_to_logical(screen_gaze.point_of_regard.x, screen_gaze.point_of_regard.y)
                    minimap_region = self._minimap_setup_overlay.getMinimapRegionWithGazeTolerance()
                    gaze_on_minimap = gaze_point is not None and minimap_region.contains(
                        self._minimap_setup_overlay.mapFromGlobal(gaze_point)
                    )
                    if gaze_on_minimap:
                        self._restart_timer()
                return
        else:
            self._connected_label.setText("Disconnected from eye tracker...")
        # We restart the timer if the app is disconnected or the user is not being tracked. Otherwise, it
        # can be a bit annoying
        self._restart_timer()

    def _onMinimapSetupOverlayClicked(self) -> None:
        """
        Whether to open the overlay which allows the user to configure the minimap location
        """
        if not self._minimap_setup_overlay.isVisible():
            self._minimap_setup_overlay.showMaximized()
            self._minimap_setup_overlay.raise_()
        else:
            self._minimap_setup_overlay.hide()

    def _onAlarmStartStoppedClicked(self) -> None:
        """
        Process the user clicking on starting or stopping the gaze sensitive alarm
        """
        self._running = not self._running
        self._alarm_time_input.setEnabled(not self._running)
        self._capture_minimap_button.setEnabled(not self._running)
        self._show_alarm_overlay_check.setEnabled(not self._running)
        if self._running:
            self._restart_timer()
            self._start_stop_button.setText("Stop")
        else:
            self._alarm_timer.stop()
            self._media_player.stop()
            self._minimap_highlight_overlay.hide()
            self._start_stop_button.setText("Start")

    def _onGazeToleranceChanged(self, value: float) -> None:
        self._minimap_setup_overlay.setGazeTolerance(value)

    def _onVolumeChanged(self, value: int) -> None:
        self._audio_output.setVolume(value/100)

    def _onAudioOutputSelected(self, device: QtMultimedia.QAudioDevice) -> None:
        self._audio_output.setDevice(device)

    def _restart_timer(self) -> None:
        """
        Restarts the time the user has left to look at the minimap
        """
        if self._running:
            self._alarm_timer.start(self._alarm_time_input.value() * 1000)
            self._media_player.stop()
            self._minimap_highlight_overlay.hide()

    def _onAlarmTriggered(self) -> None:
        """
        Called when the alarm goes off, i.e, when the player hasn't seen the minimap for longer than the timer
        """
        if self._show_alarm_overlay_check.isChecked():
            self._minimap_highlight_overlay.setGeometry(self._minimap_setup_overlay.getMinimapRegion())
            self._minimap_highlight_overlay.showAndRestart()
        self._media_player.play()


def create_tracker() -> beam_eye_tracker.API:
    """
    Connects to the Beam Eye Tracker app
    """
    # The viewport is the area where a game renders. The trainer only reads gaze in screen coordinates,
    # so it leaves the viewport empty
    viewport = beam_eye_tracker.ViewportGeometry()
    viewport.point_00 = beam_eye_tracker.Point(0, 0)
    viewport.point_11 = beam_eye_tracker.Point(0, 0)
    return beam_eye_tracker.API("Minimap trainer", viewport)


def exit_with_error(message: str) -> NoReturn:
    # The executable runs without a console, so the error must be shown in a dialog
    QtWidgets.QMessageBox.critical(None, "Minimap trainer", message)
    sys.exit(1)


if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    try:
        tracker = create_tracker()
    except RuntimeError as error:
        exit_with_error("Could not start the Beam eye tracker client:\n{}".format(error))
    settings, problems = load_settings(SETTINGS_PATH)
    window = MainWindow(settings, SETTINGS_PATH, tracker)
    window.show()
    if problems:
        # Rewriting the file now keeps the same problems from being reported at every launch
        window.saveSettings()
        QtWidgets.QMessageBox.warning(
            window,
            "Minimap trainer",
            "Some settings in {} could not be read and were repaired:\n\n{}".format(
                SETTINGS_PATH, "\n".join(problems)
            ),
        )
    sys.exit(app.exec())
