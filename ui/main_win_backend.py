from PyQt5.QtWidgets import QMainWindow
from PyQt5 import QtCore, QtGui, QtWidgets
from core_simulator import Simulator
from ui.main_win import Ui_MainWindow
from visualizations import Visualization
from ui.balance_vis import BalanceWidget
from ui.report_vis import ResultsWidget, ReportWidget
from ui.setup_sidebar import SetupSidebar, cog_icon
from ui.toolkit import Toolkit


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

        # Strategy tester tabs, as MT4's but Graph first: Graph | Results | Report
        self.balance_widget = BalanceWidget(self.sim.trader_handler, self.vis)
        self.results_widget = ResultsWidget(self.sim.trader_handler)
        self.report_widget = ReportWidget(self.sim)
        self.results_tab = QtWidgets.QWidget()
        self.settingTabs.insertTab(1, self.results_tab, "Results")
        self.settingTabs.setTabText(self.settingTabs.indexOf(self.tab), "Graph")
        self.settingTabs.setTabText(self.settingTabs.indexOf(self.tab_2), "Report")
        # each tab: its content, then the toolkit while the tab is open - flush with the tab's edges
        for tab, content in ((self.tab, self.balance_widget), (self.results_tab, self.results_widget),
                             (self.tab_2, self.report_widget)):
            # no size hints - so tabs don't change initial size of chart vs tabs
            content.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Ignored)
            if content is not self.balance_widget: # in margins - graph reaches the edges
                frame = QtWidgets.QWidget()
                QtWidgets.QVBoxLayout(frame).addWidget(content)
                content = frame
            layout = QtWidgets.QHBoxLayout(tab)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)
            layout.addWidget(content, 1)
        self.settingTabs.setCurrentWidget(self.tab)
        self.tester_widgets = (self.results_widget, self.balance_widget, self.report_widget)

        # one toolkit column for all tester tabs, in the open one: Fullscreen, then the tab's own buttons
        self.toolkit = Toolkit()
        self.toolkit.setSizePolicy(QtWidgets.QSizePolicy.Fixed, QtWidgets.QSizePolicy.Ignored) # as tabs' content above
        self.toolkit.fullscreen_button.clicked.connect(self.toggle_tabs_fullscreen)
        self.graph_settings_button = self.toolkit.add_button(cog_icon(), 'Settings', self.tab)
        self.graph_settings_button.clicked.connect(self.balance_widget.open_settings)
        self.settingTabs.currentChanged.connect(self.move_toolkit)
        self.move_toolkit()
        self.settingTabs.tabBarDoubleClicked.connect(self.toggle_tabs_fullscreen)
        self.tabs_fullscreen = False
        # only while fullscreen - else Escape would be taken from the rest of the window
        self.escape_shortcut = QtWidgets.QShortcut(QtGui.QKeySequence(QtCore.Qt.Key_Escape), self,
                                                   self.toggle_tabs_fullscreen)
        self.escape_shortcut.setEnabled(False)

        # the window's, not the buttons' own - a button's shortcut is off while it is hidden (graph in fullscreen).
        # Press is shown and held key repeats at most once a press, as with a button's own shortcut.
        self.run_shortcuts = {}
        for button, key in ((self.playToggleButton, "Space"), (self.forwardButton, "Right"),
                            (self.backwardButton, "Left"), (self.stopButton, "Ctrl+R")):
            self.run_shortcuts[button] = QtWidgets.QShortcut(QtGui.QKeySequence(key), self,
                                                             lambda b=button: b.isDown() or b.animateClick())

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
        self.update_progress(frame_data.core_data_idx)

    def update_tester_tabs(self, event, frame_data):
        for widget in self.tester_widgets:
            widget.update_data(frame_data)
        self.update_progress(frame_data.core_data_idx)

    def update_progress(self, data_idx):
        ''' share of bars done up to bar data_idx, full when stepped past stop time '''
        total = max(self.progress_end_idx - self.progress_start_idx, 1)
        done = min(max(data_idx - self.progress_start_idx, 0), total)
        self.progressBar.setValue(round(1000 * done / total))

    def move_toolkit(self):
        ''' to the right edge of the open tab, with that tab's buttons '''
        tab = self.settingTabs.currentWidget()
        tab.layout().addWidget(self.toolkit)
        self.toolkit.show_buttons_of(tab)
        self.toolkit.show() # moved to another parent, it is hidden

    def toggle_tabs_fullscreen(self):
        ''' tester tabs alone in the whole window, still switching - the rest is hidden meanwhile, not rebuilt '''
        fullscreen = self.tabs_fullscreen = not self.tabs_fullscreen
        self.escape_shortcut.setEnabled(fullscreen)
        self.toolkit.set_fullscreen(fullscreen)
        if fullscreen:
            self.central_margins = self.verticalLayout_2.contentsMargins() # small margins at left and top only meanwhile
        self.verticalLayout_2.setContentsMargins(QtCore.QMargins(12, 6, 0, 0) if fullscreen else self.central_margins)
        self.setup_sidebar.setVisible(not fullscreen)
        self.splitter.setVisible(not fullscreen)
        # back at the right of its collapse button
        (self.verticalLayout_2 if fullscreen else self.horizontalLayout_2).addWidget(self.settingTabs)
        self.settingTabs.show() # moved to another parent, it is hidden

    def update_run_state(self):
        '''
        Play button, chart and tester tabs from simulator state - Play may have been pressed again before the run-ended
        signal arrived. While running the chart reads traders only for frames (no scrolling, resize keeps its lines):
        they change on the simulator thread meanwhile. Without visualization only the progress bar shows the run - tabs
        but the open one are greyed out, and the open one isn't rebuilt for showing or resizing.
        '''
        running = self.sim.running
        frozen = running and not self.sim.visualize
        self.playToggleButton.setIcon(self.icon_pause if running else self.icon_play)
        self.vis.set_locked(running)
        self.results_widget.frozen = self.report_widget.frozen = frozen
        for i in range(self.settingTabs.count()):
            self.settingTabs.setTabEnabled(i, not frozen or i == self.settingTabs.currentIndex())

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
            self.sim.pause() # returns once the frame in progress is done - scrolling and tabs are safe again
        else:
            self.sim.start()
        self.update_run_state()

    @QtCore.pyqtSlot()
    def on_stopButton_clicked(self):
        self.sim.stop()
        self.update_run_state()
    
    @QtCore.pyqtSlot()
    def on_forwardButton_clicked(self):
        self.sim.step_forward()

    @QtCore.pyqtSlot()
    def on_backwardButton_clicked(self):
        self.sim.step_backward()
            
