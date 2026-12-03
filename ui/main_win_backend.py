from PyQt5.QtWidgets import QMainWindow
from PyQt5 import QtCore, QtGui, QtWidgets
from core_simulator import Simulator
from ui.main_win import Ui_MainWindow
from visualizations import Visualization
from ui.balance_vis import BalanceWidget
from ui.report_vis import ResultsWidget, ReportWidget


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
        self.icon_play = self.style().standardIcon(QtWidgets.QStyle.SP_MediaPlay)
        self.icon_pause = self.style().standardIcon(QtWidgets.QStyle.SP_MediaPause)
        self.icon_stop = self.style().standardIcon(QtWidgets.QStyle.SP_MediaStop)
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

    def update_tester_tabs(self, event, frame_data):
        for widget in self.tester_widgets:
            widget.update_data(frame_data)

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
            
