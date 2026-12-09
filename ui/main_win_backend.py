from PyQt5.QtWidgets import QMainWindow
from PyQt5 import QtCore, QtGui, QtWidgets
from core_simulator import Simulator
from ui.main_win import Ui_MainWindow
from visualizations import Visualization
from ui.balance_vis import BalanceWidget
from ui.report_vis import ResultsWidget, ReportWidget
from ui.setup_sidebar import SetupSidebar


def tinted_icon(icon, color, size=64):
    ''' recolor a monochrome icon, keeping its shape (alpha) '''
    pixmap = icon.pixmap(size)
    painter = QtGui.QPainter(pixmap)
    painter.setCompositionMode(QtGui.QPainter.CompositionMode_SourceIn)
    painter.fillRect(pixmap.rect(), QtGui.QColor(color))
    painter.end()
    return QtGui.QIcon(pixmap)


class UI(QMainWindow, Ui_MainWindow):
    def __init__(self, sim : Simulator, vis: Visualization):
        super(UI, self).__init__()

        # simulator reference to interact with
        self.sim = sim
        # visualization reference
        self.vis = vis

        # set up user interface from generated code
        self.setupUi(self)

        # Fix icons using standard Qt style
        self.icon_play = tinted_icon(self.style().standardIcon(QtWidgets.QStyle.SP_MediaPlay), '#3cb043')
        self.icon_pause = self.style().standardIcon(QtWidgets.QStyle.SP_MediaPause)
        self.icon_stop = tinted_icon(self.style().standardIcon(QtWidgets.QStyle.SP_MediaStop), '#d9302c')
        self.icon_forward = self.style().standardIcon(QtWidgets.QStyle.SP_MediaSeekForward)
        self.icon_backward = self.style().standardIcon(QtWidgets.QStyle.SP_MediaSeekBackward)
        self.icon_up = self.style().standardIcon(QtWidgets.QStyle.SP_ArrowUp)
        self.icon_down = self.style().standardIcon(QtWidgets.QStyle.SP_ArrowDown)

        self.playToggleButton.setIcon(self.icon_play)
        self.stopButton.setIcon(self.icon_stop)
        self.forwardButton.setIcon(self.icon_forward)
        self.backwardButton.setIcon(self.icon_backward)
        self.settingsToggleButton.setIcon(self.icon_down)

        # custom setup that cannot be done from QT designer
        self.horizontalLayout.addWidget(self.vis)
        self.splitter.setCollapsible(self.splitter.indexOf(self.dataVlay), False) # else dragging it would squeeze the chart past its minimum height
        self.settingsToggled = True

        # MT4 like strategy tester setup - sidebar left of chart and tester tabs, folded by default
        self.setup_sidebar = SetupSidebar()
        self.verticalLayout_2.removeWidget(self.splitter)
        self.mainHlay = QtWidgets.QHBoxLayout()
        self.mainHlay.addWidget(self.setup_sidebar)
        self.mainHlay.addWidget(self.splitter, 1)
        self.verticalLayout_2.addLayout(self.mainHlay)

        # thin progress bar between run buttons and chart - half the window width, centered
        self.progressBar = QtWidgets.QProgressBar()
        self.progressBar.setRange(0, 1000)
        self.progressBar.setValue(0)
        self.progressBar.setTextVisible(False)
        self.progressBar.setFixedHeight(6)
        self.progressBar.setStyleSheet('QProgressBar { background: #c8c8c8; border: none; border-radius: 3px; }'
                                       'QProgressBar::chunk { background: #3cb043; border-radius: 3px; }')
        self.progressLayout = QtWidgets.QHBoxLayout()
        self.progressLayout.addStretch(1)
        self.progressLayout.addWidget(self.progressBar, 2)
        self.progressLayout.addStretch(1)
        self.verticalLayout.insertLayout(self.verticalLayout.indexOf(self.dataVis), self.progressLayout)
        self.progress_start_idx = self.progress_end_idx = 0

        # Strategy tester tabs, same as MT4: Results | Graph | Report
        self.balance_widget = BalanceWidget(self.sim.trader_handler, self.vis)
        self.tab1_layout = QtWidgets.QVBoxLayout(self.tab)
        self.tab1_layout.addWidget(self.balance_widget)
        self.report_widget = ReportWidget(self.sim)
        self.tab2_layout = QtWidgets.QVBoxLayout(self.tab_2)
        self.tab2_layout.addWidget(self.report_widget)
        self.results_widget = ResultsWidget(self.sim.trader_handler)
        self.results_tab = QtWidgets.QWidget()
        self.results_tab_layout = QtWidgets.QVBoxLayout(self.results_tab)
        self.results_tab_layout.addWidget(self.results_widget)
        self.settingTabs.insertTab(0, self.results_tab, "Results")
        # no size hints (same as balance widget) - so tabs don't change initial size of chart vs tabs
        for widget in (self.results_widget, self.report_widget):
            widget.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Ignored)
        self.settingTabs.setTabText(self.settingTabs.indexOf(self.tab), "Graph")
        self.settingTabs.setTabText(self.settingTabs.indexOf(self.tab_2), "Report")
        self.settingTabs.setCurrentWidget(self.tab)
        self.tester_widgets = (self.results_widget, self.balance_widget, self.report_widget)

        self.playToggleButton.setShortcut("Space")
        self.forwardButton.setShortcut("Right")
        self.backwardButton.setShortcut("Left")
        self.stopButton.setShortcut("Ctrl+R")

        # remove focus option to stop "Space" shortcut
        self.playToggleButton.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.forwardButton.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.backwardButton.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.stopButton.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)


    def init_tester_tabs(self, frame_data):
        for widget in self.tester_widgets:
            widget.set_init_frame(frame_data)
        # bars from the start frame to the last bar before stop time
        self.progress_start_idx = frame_data.core_data_idx
        data, stop_time = self.sim.data, self.sim.stop_time
        end_idx = data.get_idx(stop_time, 'LESS_OR_EQUAL')
        self.progress_end_idx = end_idx - 1 if data[end_idx].Date >= stop_time else end_idx
        self.update_progress(frame_data)

    def update_tester_tabs(self, event, frame_data):
        for widget in self.tester_widgets:
            widget.update_data(frame_data)
        self.update_progress(frame_data)

    def update_progress(self, frame_data):
        ''' share of bars done, full when stepped past stop time '''
        total = max(self.progress_end_idx - self.progress_start_idx, 1)
        done = min(max(frame_data.core_data_idx - self.progress_start_idx, 0), total)
        self.progressBar.setValue(round(1000 * done / total))

    def update_play_button(self):
        ''' from simulator state - Play may have been pressed again before this signal arrived '''
        self.playToggleButton.setIcon(self.icon_pause if self.sim.running else self.icon_play)

    @QtCore.pyqtSlot()
    def on_settingsToggleButton_clicked(self):
        if self.settingsToggled:
            self.settingToggleContext = { 'max_height': self.settingsHlay.maximumHeight() }
            self.settingsHlay.setMaximumHeight(self.settingTabs.tabBar().height())
            self.settingsToggleButton.setIcon(self.icon_up)
        else:
            self.settingsHlay.setMaximumHeight(self.settingToggleContext['max_height'])
            self.settingsToggleButton.setIcon(self.icon_down)

        self.settingsToggled = not self.settingsToggled

    @QtCore.pyqtSlot()
    def on_playToggleButton_clicked(self):
        if self.sim.running:
            self.sim.pause()
            self.playToggleButton.setIcon(self.icon_play)
        else:
            self.sim.start()
            self.playToggleButton.setIcon(self.icon_pause)

    @QtCore.pyqtSlot()
    def on_stopButton_clicked(self):
        self.sim.stop()
        self.playToggleButton.setIcon(self.icon_play)
    
    @QtCore.pyqtSlot()
    def on_forwardButton_clicked(self):
        self.sim.step_forward()

    @QtCore.pyqtSlot()
    def on_backwardButton_clicked(self):
        self.sim.step_backward()
            
