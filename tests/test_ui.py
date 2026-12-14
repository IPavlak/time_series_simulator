'''
UI: main window wired the same way app.py does it, chart (Visualization) and Graph tab (BalanceWidget).
Runs on the offscreen Qt platform, simulation thread and queued signals included.
'''
import contextlib
import re
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pandas as pd
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest

from tests import helpers as h

h.qapp()
import data_manager as dm  # noqa: E402
from data_manager import Timeframe  # noqa: E402
from utils import FrameData, Parameters  # noqa: E402
from tests.test_setup_sidebar import click_check  # noqa: E402
from tests.test_report_widgets import data_file as scenario_file, PLAN, STATISTICS, report_values, results_rows  # noqa: E402

START, STOP = pd.Timestamp('2019-01-03 10:00'), pd.Timestamp('2019-01-03 15:00')


def build_app(data_file=None, start=START, stop=STOP, use_ticks=False, indicators=(), traders=(), interval=0.0,
              size=(1200, 800), visualize=True):
    ''' Same objects and signal connections as app.py's __main__ - but its SimulatorSetup (tests/test_app_setup.py) '''
    from app import Communicate
    from core_simulator import Simulator
    from visualizations import Visualization
    from ui.main_win_backend import UI

    vis = Visualization()
    comm = Communicate()
    comm.update_vis_signal.connect(vis.update_frame)
    comm.init_frame_signal.connect(vis.set_init_frame)
    comm.reset_frame_signal.connect(vis.set_init_frame, QtCore.Qt.QueuedConnection)
    with h.quiet():
        sim = Simulator(comm, vis, 1.2)
    ui = UI(sim, vis)
    comm.update_vis_signal.connect(ui.update_tester_tabs)
    comm.init_frame_signal.connect(ui.init_tester_tabs)
    comm.reset_frame_signal.connect(ui.init_tester_tabs, QtCore.Qt.QueuedConnection)
    comm.run_ended_signal.connect(ui.update_run_state)
    comm.progress_signal.connect(ui.update_progress)
    with h.quiet():
        sim.setup_simulator(data_file or h.ramp_csv(), pd.Timestamp(start), pd.Timestamp(stop), interval=interval,
                            start_balance=10000.0, use_ticks=use_ticks, timeframe=Timeframe.H1, visualize=visualize)
        for name, path, params in indicators:
            sim.add_indicator(name, path, params)
        for name, path, params in traders:
            sim.add_trader(name, path, params)
    ui.resize(*size)
    ui.show()
    h.process_events()
    return SimpleNamespace(ui=ui, sim=sim, vis=vis, comm=comm)


def visible_candles(vis):
    ''' {bar index: (open, high, low, close)} of candles shown on the chart '''
    return {int(round(item.pos().x())): (item.open, item.high, item.low, item.close)
            for item in vis.candle_pool if item.isVisible()}


@contextlib.contextmanager
def drawn_time_labels():
    ''' (time, date) of time-axis labels painted meanwhile - each is drawn as two lines, 'HH:MM' then 'dd-mm' '''
    texts, labels = [], []
    draw_text = QtGui.QPainter.drawText
    def record(painter, *args):
        texts.append(args[-1])
        return draw_text(painter, *args)
    with mock.patch.object(QtGui.QPainter, 'drawText', record):
        yield labels
    labels.extend((t, d) for t, d in zip(texts, texts[1:]) if re.fullmatch(r'\d\d:\d\d', t) and re.fullmatch(r'\d\d-\d\d', d))


def bar_labels(first, last):
    ''' time labels of bars first..last (both included) '''
    return {(dm.data[i].Date.strftime('%H:%M'), dm.data[i].Date.strftime('%d-%m')) for i in range(first, last + 1)}


def path_items(vis):
    return [item for item in vis.scene.items() if isinstance(item, QtWidgets.QGraphicsPathItem)]


def drawn_paths(vis):
    return [item for item in path_items(vis) if not item.path().isEmpty()]


def icon_is(button, icon):
    return button.icon().cacheKey() == icon.cacheKey()


def wheel(vis, delta, modifiers=Qt.NoModifier):
    pos = QtCore.QPointF(100, 100)
    vis.wheelEvent(QtGui.QWheelEvent(pos, pos, QtCore.QPoint(0, 0), QtCore.QPoint(0, delta), Qt.NoButton,
                                     modifiers, Qt.NoScrollPhase, False))


def tabs_enabled(ui):
    return [ui.settingTabs.isTabEnabled(i) for i in range(ui.settingTabs.count())]


def color_pixels(widget, color):
    image = widget.grab().toImage()
    return sum(image.pixelColor(x, y).name() == color for x in range(image.width()) for y in range(0, image.height(), 2))


class AppTestCase(h.TestCase):
    def tearDown(self):
        app = getattr(self, 'app', None)
        if app:
            app.sim.pause()
            app.ui.close()
            app.ui.deleteLater()
            h.process_events()

    def step(self, n=1, backward=False):
        button = self.app.ui.backwardButton if backward else self.app.ui.forwardButton
        with h.quiet():
            for _ in range(n):
                QTest.mouseClick(button, Qt.LeftButton)
        h.process_events()

    def play_to_end(self, timeout=20):
        sim = self.app.sim
        with h.quiet():
            QTest.mouseClick(self.app.ui.playToggleButton, Qt.LeftButton)
            self.assertTrue(sim.running)
            h.wait_for(lambda: not sim.running, timeout=timeout, process_qt=True)
            h.process_events(50)
        self.assertFalse(sim.running)


class MainWindowTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.app = build_app(indicators=[('ind', 'indicators/indicator_example1.py', Parameters())],
                             traders=[('ex', 'traders/trader_example1.py', Parameters())])
        self.ui = self.app.ui

    def test_tester_tabs(self):
        ui, tabs = self.ui, self.ui.settingTabs
        self.assertEqual([tabs.tabText(i) for i in range(tabs.count())], ['Graph', 'Results', 'Report'])
        self.assertEqual(tabs.currentIndex(), 0)
        self.assertIs(tabs.widget(0), ui.tab)
        for i, content in enumerate((ui.balance_widget, ui.results_widget, ui.report_widget)):
            self.assertTrue(tabs.widget(i).isAncestorOf(content))

    def assert_buttons_centered(self, toolkit):
        button = toolkit.fullscreen_button
        self.assertEqual(toolkit.width() - 1 - button.geometry().right(), button.x() - 1) # after the 1 px line

    def test_toolkit_column_same_for_all_tabs(self):
        ''' at the right of the open tab, flush with its edges: Fullscreen in all tabs, Settings in Graph only '''
        ui, tabs, toolkit = self.ui, self.ui.settingTabs, self.ui.toolkit
        bar = tabs.tabBar()
        self.step(3) # graph paints once there is balance
        width = toolkit.width()
        for i in (1, 2, 0):
            QTest.mouseClick(bar, Qt.LeftButton, pos=bar.tabRect(i).center())
            h.process_events()
            tab = tabs.widget(i)
            self.assertIs(toolkit.parentWidget(), tab)
            self.assertTrue(toolkit.isVisible())
            self.assertEqual(toolkit.geometry(), QtCore.QRect(tab.width() - width, 0, width, tab.height()))
            content = (ui.balance_widget, ui.results_widget, ui.report_widget)[i]
            self.assertLess(content.mapTo(tab, content.rect().topRight()).x(), toolkit.x())
            self.assertTrue(toolkit.fullscreen_button.isVisible())
            self.assertEqual(ui.graph_settings_button.isVisible(), i == 0)
        self.assertLess(toolkit.fullscreen_button.geometry().bottom(), ui.graph_settings_button.geometry().top())
        self.assert_buttons_centered(toolkit)

        # graph reaches the line - between it and the strip's own background
        self.assertEqual(ui.balance_widget.geometry().right() + 1, toolkit.x())
        image, y = ui.tab.grab().toImage(), ui.tab.height() - 5 # below the buttons
        palette = toolkit.palette()
        self.assertEqual(image.pixelColor(toolkit.x() - 1, y).name(), '#ffffff')
        self.assertEqual(image.pixelColor(toolkit.x(), y).name(), palette.color(QtGui.QPalette.Mid).name())
        self.assertEqual(image.pixelColor(toolkit.x() + width // 2, y).name(), palette.color(QtGui.QPalette.Window).name())

    def test_tabs_fullscreen_and_back(self):
        ''' tabs alone in the same window, small margins at left and top only - and still switching '''
        ui, vis, tabs, toolkit = self.ui, self.app.vis, self.ui.settingTabs, self.ui.toolkit
        bar = tabs.tabBar()
        in_window, toolkit_width, button_size = tabs.geometry(), toolkit.width(), toolkit.fullscreen_button.size()
        idx = self.app.sim.frame_data.core_data_idx
        ui.activateWindow()
        self.assertTrue(QTest.qWaitForWindowActive(ui, 2000))
        QTest.keyClick(ui, Qt.Key_Escape) # not fullscreen - Escape is left alone
        h.process_events()
        self.assertFalse(ui.tabs_fullscreen)
        self.assertIs(tabs.parentWidget(), ui.settingsHlay)

        def click_button():
            QTest.mouseClick(toolkit.fullscreen_button, Qt.LeftButton)
        def double_click(i):
            def click_twice(): # as a mouse does it - mouseDClick alone has no first click, which opens the tab
                QTest.mouseClick(bar, Qt.LeftButton, pos=bar.tabRect(i).center())
                QTest.mouseDClick(bar, Qt.LeftButton, pos=bar.tabRect(i).center())
            return click_twice
        # (enter, tab open then, leave) - double click on a tab opens it too
        for enter, opened, leave in ((click_button, 0, click_button),
                                     (double_click(0), 0, lambda: QTest.keyClick(ui, Qt.Key_Escape)),
                                     (double_click(1), 1, double_click(0)),
                                     (double_click(2), 2, click_button)):
            enter()
            h.process_events()
            self.assertTrue(ui.tabs_fullscreen)
            self.assertEqual(tabs.currentIndex(), opened)
            self.assertIs(tabs.window(), ui)
            self.assertTrue(tabs.isVisible())
            self.assertTrue(bar.isVisible())
            self.assertEqual(tabs.geometry(), ui.centralWidget().rect().adjusted(12, 6, 0, 0))
            self.assertFalse(ui.setup_sidebar.isVisible())
            self.assertFalse(ui.splitter.isVisible()) # chart, run buttons
            self.assertTrue(icon_is(toolkit.fullscreen_button, toolkit.icon_exit_fullscreen))
            self.assertEqual(toolkit.width(), toolkit_width + 8) # more room at both sides of the buttons
            self.assertEqual(toolkit.fullscreen_button.size(), button_size) # same buttons
            self.assert_buttons_centered(toolkit)

            # tabs switch, the toolkit with them
            other = (opened + 1) % 3
            QTest.mouseClick(bar, Qt.LeftButton, pos=bar.tabRect(other).center())
            h.process_events()
            self.assertTrue(ui.tabs_fullscreen)
            self.assertEqual(tabs.currentIndex(), other)
            self.assertIs(toolkit.parentWidget(), tabs.currentWidget())
            self.assertEqual(ui.graph_settings_button.isVisible(), other == 0)
            QTest.mouseClick(bar, Qt.LeftButton, pos=bar.tabRect(opened).center())
            h.process_events()

            idx += 1
            with h.quiet():
                QTest.keyClick(ui, Qt.Key_Right) # tabs follow the simulation in fullscreen too
                h.process_events(250)
            self.assertEqual(ui.balance_widget.data_idx, idx)

            leave()
            h.process_events()
            self.assertFalse(ui.tabs_fullscreen)
            self.assertIs(tabs.parentWidget(), ui.settingsHlay)
            self.assertTrue(tabs.isVisible())
            self.assertEqual(tabs.geometry(), in_window)
            self.assertTrue(ui.setup_sidebar.isVisible())
            self.assertTrue(ui.splitter.isVisible())
            self.assertTrue(icon_is(toolkit.fullscreen_button, toolkit.icon_fullscreen))
            self.assertEqual(toolkit.width(), toolkit_width)
            self.assert_buttons_centered(toolkit)
        self.step(1) # chart was hidden meanwhile - keeps drawing
        self.assertEqual(max(visible_candles(vis)), idx + 1)

    def test_graph_settings(self):
        graph = self.ui.balance_widget
        dialog = graph.settings_dialog
        self.step(3)
        def open_dialog():
            QTest.mouseClick(self.ui.graph_settings_button, Qt.LeftButton)
            h.process_events()
            self.assertTrue(dialog.isVisible())
        def pick_color(color):
            current = dialog.color
            with mock.patch.object(QtWidgets.QColorDialog, 'getColor', return_value=QtGui.QColor(color)) as get_color:
                QTest.mouseClick(dialog.color_button, Qt.LeftButton)
            self.assertEqual(get_color.call_args[0][0], current) # color dialog opens on the current color
        def click(button):
            QTest.mouseClick(button, Qt.LeftButton)
            h.process_events()
            self.assertFalse(dialog.isVisible())
        def fields():
            return dialog.color.name(), dialog.width_spin.value()
        def line():
            return graph.line_color.name(), graph.line_width

        # OK applies
        open_dialog()
        self.assertLess(dialog.ok_button.x(), dialog.cancel_button.x()) # MT4's order
        self.assertLess(dialog.cancel_button.x(), dialog.reset_button.x())
        self.assertEqual(fields(), ('#0000ff', 2))
        pick_color('#ff8000')
        dialog.width_spin.setValue(4)
        self.assertEqual(line(), ('#0000ff', 2)) # not before OK
        click(dialog.ok_button)
        self.assertEqual(line(), ('#ff8000', 4))
        self.assertGreater(color_pixels(graph, '#ff8000'), 20)
        self.assertEqual(color_pixels(graph, '#0000ff'), 0)

        # Cancel discards, next opening shows the graph's settings again
        open_dialog()
        self.assertEqual(fields(), ('#ff8000', 4))
        pick_color('#00ff00')
        dialog.width_spin.setValue(7)
        click(dialog.cancel_button)
        self.assertEqual(line(), ('#ff8000', 4))
        open_dialog()
        self.assertEqual(fields(), ('#ff8000', 4))

        # color dialog canceled - color stays
        pick_color(None)
        self.assertEqual(fields(), ('#ff8000', 4))

        # Reset puts the defaults in the fields, OK applies them
        QTest.mouseClick(dialog.reset_button, Qt.LeftButton)
        self.assertTrue(dialog.isVisible())
        self.assertEqual(fields(), ('#0000ff', 2))
        self.assertEqual(line(), ('#ff8000', 4))
        click(dialog.ok_button)
        self.assertEqual(line(), ('#0000ff', 2))

        # Enter in the width field is OK, Escape is Cancel
        open_dialog()
        dialog.width_spin.setValue(3)
        QTest.keyClick(dialog.width_spin, Qt.Key_Return)
        h.process_events()
        self.assertFalse(dialog.isVisible())
        self.assertEqual(line(), ('#0000ff', 3))
        open_dialog()
        dialog.width_spin.setValue(5)
        QTest.keyClick(dialog, Qt.Key_Escape)
        h.process_events()
        self.assertFalse(dialog.isVisible())
        self.assertEqual(line(), ('#0000ff', 3))

    def test_chart_is_in_the_window(self):
        self.assertIs(self.app.vis.parent(), self.ui.dataVis)
        self.assertTrue(self.app.vis.isVisible())
        self.assertGreater(self.app.vis.viewport().height(), 100)

    def test_buttons(self):
        ui = self.ui
        self.assertTrue(icon_is(ui.playToggleButton, ui.icon_play))
        self.assertTrue(icon_is(ui.stopButton, ui.icon_stop))
        self.assertTrue(icon_is(ui.forwardButton, ui.icon_forward))
        self.assertTrue(icon_is(ui.backwardButton, ui.icon_backward))
        self.assertTrue(icon_is(ui.settingsToggleButton, ui.icon_down))
        shortcuts = {b.objectName(): shortcut.key().toString() for b, shortcut in ui.run_shortcuts.items()}
        self.assertEqual(shortcuts, {'playToggleButton': 'Space', 'forwardButton': 'Right',
                                     'backwardButton': 'Left', 'stopButton': 'Ctrl+R'})
        for b in (ui.playToggleButton, ui.forwardButton, ui.backwardButton, ui.stopButton):
            self.assertEqual(b.focusPolicy(), Qt.NoFocus, b.objectName()) # Space must not press a focused button

    def test_initial_frame_on_screen(self):
        start_idx = self.app.sim.frame_data.core_data_idx
        candles = visible_candles(self.app.vis)
        self.assertEqual(max(candles), start_idx)
        self.assertEqual(sorted(candles), list(range(min(candles), start_idx + 1)))
        bar = dm.data[start_idx]
        self.assertEqual(candles[start_idx], (bar.Open, bar.High, bar.Low, bar.Close))
        self.assertEqual(self.ui.balance_widget.start_idx, start_idx)
        self.assertEqual(self.ui.report_widget.start_idx, start_idx)

    def test_step_buttons(self):
        start_idx = self.app.sim.frame_data.core_data_idx
        self.step(3)
        self.assertEqual(self.app.vis.frame_idx, start_idx + 3)
        self.assertEqual(max(visible_candles(self.app.vis)), start_idx + 3)
        self.step(backward=True)
        self.assertEqual(self.app.vis.frame_idx, start_idx + 2)
        self.assertEqual(max(visible_candles(self.app.vis)), start_idx + 2)
        self.assertEqual(self.ui.balance_widget.data_idx, start_idx + 2)

    def test_play_pause_button(self):
        ui, sim = self.ui, self.app.sim
        sim.interval = 0.05
        QTest.mouseClick(ui.playToggleButton, Qt.LeftButton)
        self.assertTrue(sim.running)
        self.assertTrue(icon_is(ui.playToggleButton, ui.icon_pause))
        h.wait_for(lambda: self.app.vis.frame_idx > sim.frame_data.core_data_idx - 5, timeout=5, process_qt=True)
        QTest.mouseClick(ui.playToggleButton, Qt.LeftButton)
        self.assertFalse(sim.running)
        self.assertTrue(icon_is(ui.playToggleButton, ui.icon_play))

    def test_chart_does_not_scroll_while_running(self):
        ''' redrawing for a scroll reads traders while the simulator thread changes them - wheel and bar off until paused '''
        ui, sim, vis = self.ui, self.app.sim, self.app.vis
        sim.interval = 0.05
        density = vis.bars_per_inch
        QTest.mouseClick(ui.playToggleButton, Qt.LeftButton)
        wheel(vis, 120, Qt.ControlModifier)
        self.assertEqual(vis.bars_per_inch, density)
        self.assertFalse(vis.horizontalScrollBar().isEnabled())
        self.assertEqual(tabs_enabled(ui), [True] * 3) # visualized - tabs switch while it runs
        QTest.mouseClick(ui.playToggleButton, Qt.LeftButton) # pause
        self.assertTrue(vis.horizontalScrollBar().isEnabled())
        wheel(vis, 120, Qt.ControlModifier)
        self.assertLess(vis.bars_per_inch, density)

    def test_stop_button(self):
        ui, sim = self.ui, self.app.sim
        start_idx = sim.frame_data.core_data_idx
        self.step(3)
        QTest.mouseClick(ui.playToggleButton, Qt.LeftButton)
        with h.quiet():
            QTest.mouseClick(ui.stopButton, Qt.LeftButton)
        h.process_events(50)
        self.assertFalse(sim.running)
        self.assertTrue(icon_is(ui.playToggleButton, ui.icon_play))
        self.assertEqual(sim.frame_data.core_data_idx, start_idx)
        self.assertEqual(self.app.vis.frame_idx, start_idx) # reset frame drawn after frames already queued
        self.assertEqual(max(visible_candles(self.app.vis)), start_idx)
        self.assertEqual(ui.report_widget.start_idx, start_idx)

    def test_keyboard_shortcuts_work_with_focus_in_tabs(self):
        ui, sim = self.ui, self.app.sim
        ui.activateWindow()
        self.assertTrue(QTest.qWaitForWindowActive(ui, 2000))
        start_idx = sim.frame_data.core_data_idx
        ui.settingTabs.setCurrentWidget(ui.results_tab)
        ui.results_widget.setFocus()
        with h.quiet():
            QTest.keyClick(ui.results_widget, Qt.Key_Right)
            h.process_events(250) # shortcut "animates" the click
        self.assertEqual(sim.frame_data.core_data_idx, start_idx + 1)
        ui.settingTabs.setCurrentWidget(ui.tab_2)
        ui.report_widget.setFocus()
        with h.quiet():
            QTest.keyClick(ui.report_widget, Qt.Key_Right)
            h.process_events(250)
            QTest.keyClick(ui.report_widget, Qt.Key_Left)
            h.process_events(250)
        self.assertEqual(sim.frame_data.core_data_idx, start_idx + 1)
        sim.interval = 0.05
        with h.quiet():
            QTest.keyClick(ui.report_widget, Qt.Key_Space)
            h.process_events(250)
        self.assertTrue(sim.running)
        with h.quiet():
            QTest.keyClick(ui.report_widget, Qt.Key_R, Qt.ControlModifier)
            h.process_events(250)
        self.assertFalse(sim.running)
        self.assertEqual(sim.frame_data.core_data_idx, start_idx)

    def test_keyboard_shortcuts_work_in_tabs_fullscreen(self):
        ''' run buttons are hidden then '''
        ui, sim = self.ui, self.app.sim
        ui.activateWindow()
        self.assertTrue(QTest.qWaitForWindowActive(ui, 2000))
        QTest.mouseClick(ui.toolkit.fullscreen_button, Qt.LeftButton)
        h.process_events()
        self.assertFalse(ui.playToggleButton.isVisible())
        start_idx = sim.frame_data.core_data_idx
        with h.quiet():
            QTest.keyClick(ui, Qt.Key_Right)
            h.process_events(250) # shortcut "animates" the click
            QTest.keyClick(ui, Qt.Key_Right)
            h.process_events(250)
        self.assertEqual(sim.frame_data.core_data_idx, start_idx + 2)
        self.assertEqual(ui.balance_widget.data_idx, start_idx + 2)
        with h.quiet():
            QTest.keyClick(ui, Qt.Key_Left)
            h.process_events(250)
        self.assertEqual(sim.frame_data.core_data_idx, start_idx + 1)
        sim.interval = 0.05
        with h.quiet():
            QTest.keyClick(ui, Qt.Key_Space)
            h.process_events(250)
        self.assertTrue(sim.running)
        self.assertTrue(icon_is(ui.playToggleButton, ui.icon_pause))
        with h.quiet():
            QTest.keyClick(ui, Qt.Key_R, Qt.ControlModifier)
            h.process_events(250)
        self.assertFalse(sim.running)
        self.assertEqual(sim.frame_data.core_data_idx, start_idx)
        QTest.keyClick(ui, Qt.Key_Escape)
        h.process_events()
        self.assertTrue(icon_is(ui.playToggleButton, ui.icon_play))

    def test_held_key_keeps_stepping(self):
        ''' auto repeat (faster than a press is shown) mustn't restart the press - else a held Right steps only on release '''
        ui, sim = self.ui, self.app.sim
        start_idx = sim.frame_data.core_data_idx
        shortcut = ui.run_shortcuts[ui.forwardButton]
        with h.quiet():
            for _ in range(15): # key held for ~0.5 s
                shortcut.activated.emit()
                h.process_events(30)
            h.process_events(250) # released
        steps = sim.frame_data.core_data_idx - start_idx
        self.assertGreaterEqual(steps, 2)
        self.assertLess(steps, 15) # one a shown press, as a button's own shortcut does
        self.assertFalse(ui.forwardButton.isDown())

    def test_settings_toggle_collapses_and_restores_tabs(self):
        ui = self.ui
        height = ui.settingsHlay.maximumHeight()
        QTest.mouseClick(ui.settingsToggleButton, Qt.LeftButton)
        h.process_events()
        self.assertEqual(ui.settingsHlay.maximumHeight(), ui.settingTabs.tabBar().height())
        self.assertTrue(icon_is(ui.settingsToggleButton, ui.icon_up))
        QTest.mouseClick(ui.settingsToggleButton, Qt.LeftButton)
        h.process_events()
        self.assertEqual(ui.settingsHlay.maximumHeight(), height)
        self.assertTrue(icon_is(ui.settingsToggleButton, ui.icon_down))

    def test_setup_sidebar_folded_left_of_chart_and_tabs(self):
        ui, vis = self.ui, self.app.vis
        sidebar = ui.setup_sidebar
        self.assertTrue(sidebar.isVisible())
        self.assertFalse(sidebar.panel.isVisible())
        self.assertLess(sidebar.geometry().right(), ui.splitter.geometry().left())
        folded_width = vis.width()
        QTest.mouseClick(sidebar.toggle_button, Qt.LeftButton)
        h.process_events()
        self.assertTrue(sidebar.panel.isVisible())
        self.assertAlmostEqual(vis.width(), folded_width - sidebar.panel.width(), delta=10)
        start_idx = self.app.sim.frame_data.core_data_idx
        self.step(1) # chart keeps drawing in its new width
        self.assertEqual(max(visible_candles(vis)), start_idx + 1)

    def test_keyboard_shortcuts_after_using_setup_sidebar(self):
        ''' Space is Play after picking a timeframe or ticking a check box - text inputs keep their keys '''
        ui, sim, sidebar = self.ui, self.app.sim, self.ui.setup_sidebar
        ui.activateWindow()
        self.assertTrue(QTest.qWaitForWindowActive(ui, 2000))
        QTest.mouseClick(sidebar.toggle_button, Qt.LeftButton)
        h.process_events()
        start_idx = sim.frame_data.core_data_idx
        sim.interval = 0.05

        def press(key, modifier=Qt.NoModifier):
            with h.quiet():
                QTest.keyClick(QtWidgets.QApplication.focusWidget() or ui, key, modifier)
                h.process_events(250)

        QTest.mouseClick(sidebar.timeframe_combo, Qt.LeftButton) # opens the list
        h.process_events()
        QTest.keyClick(sidebar.timeframe_combo.view(), Qt.Key_Escape)
        h.process_events()
        press(Qt.Key_Space)
        self.assertTrue(sim.running)
        press(Qt.Key_R, Qt.ControlModifier)
        self.assertFalse(sim.running)

        click_check(sidebar.use_ticks_check)
        h.process_events()
        press(Qt.Key_Right)
        self.assertEqual(sim.frame_data.core_data_idx, start_idx + 1)
        press(Qt.Key_Space)
        self.assertTrue(sim.running)
        self.assertTrue(sidebar.use_ticks_check.isChecked())
        with h.quiet():
            sim.pause()

        sidebar.data_file_edit.setFocus()
        h.process_events()
        press(Qt.Key_Space)
        self.assertEqual(sidebar.data_file_edit.text(), ' ')
        self.assertFalse(sim.running)

    def test_play_to_end(self):
        start_idx = self.app.sim.frame_data.core_data_idx
        self.play_to_end()
        last = dm.data.get_idx(STOP - pd.Timedelta(hours=1))
        self.assertEqual(self.app.vis.frame_idx, last) # last frame stays on screen
        self.assertEqual(self.app.sim.frame_data.core_data_idx, start_idx) # Play would start over
        self.assertEqual(self.ui.balance_widget.data_idx, last)

    def test_play_button_icon_after_end(self):
        ''' simulator pauses itself at stop time - the button used to keep the pause icon '''
        self.play_to_end()
        self.assertTrue(icon_is(self.ui.playToggleButton, self.ui.icon_play))
        self.app.sim.interval = 0.05
        QTest.mouseClick(self.ui.playToggleButton, Qt.LeftButton) # Play again
        self.assertTrue(icon_is(self.ui.playToggleButton, self.ui.icon_pause))
        self.ui.update_run_state() # a late run-ended signal must not undo it
        self.assertTrue(icon_is(self.ui.playToggleButton, self.ui.icon_pause))

    def test_tester_tabs_follow_simulation(self):
        ui = self.ui
        for tab in (ui.results_tab, ui.tab_2, ui.tab):
            ui.settingTabs.setCurrentWidget(tab)
            self.step(1)
        ui.settingTabs.setCurrentWidget(ui.tab_2)
        h.process_events()
        self.assertEqual(report_values(ui.report_widget)['Bars in test'], '3')
        ui.settingTabs.setCurrentWidget(ui.results_tab)
        h.process_events()
        self.assertEqual(len(results_rows(ui.results_widget)), sum(
            1 + (o.status.name in ('CLOSED', 'DELETED')) for t in self.app.sim.trader_handler.traders.values()
            for o in t.orders.values()))

    def test_chart_keeps_drawing_after_its_pane_was_collapsed(self):
        ''' _update_view returns early for a viewport lower than 20 px without clearing _updating_view, so a chart
            squeezed that small never updated again - the chart now has a minimum height the splitter can't go past '''
        vis, splitter = self.app.vis, self.ui.splitter
        sizes = splitter.sizes()
        splitter.setSizes([0, sum(sizes)])
        h.process_events()
        self.assertGreaterEqual(vis.viewport().height(), 20)
        splitter.setSizes(sizes)
        h.process_events()
        start_idx = self.app.sim.frame_data.core_data_idx
        self.step(2)
        self.assertFalse(vis._updating_view)
        self.assertEqual(max(visible_candles(vis)), start_idx + 2)

    def test_chart_keeps_drawing_after_window_was_shrunk(self):
        size = self.ui.size()
        self.ui.resize(300, 60) # window can't get smaller than the chart's minimum height allows
        h.process_events()
        self.assertGreaterEqual(self.app.vis.viewport().height(), 20)
        self.ui.resize(size)
        h.process_events()
        start_idx = self.app.sim.frame_data.core_data_idx
        self.step(2)
        self.assertFalse(self.app.vis._updating_view)
        self.assertEqual(max(visible_candles(self.app.vis)), start_idx + 2)


class ScenarioUiTest(AppTestCase):
    ''' scripted trades from test_report_widgets through the whole UI '''

    def test_report_results_and_graph_after_play(self):
        self.app = build_app(scenario_file(), start='2019-01-03 01:00', stop='2019-01-03 12:00',
                             traders=[('alpha', h.scripted_trader_file(), Parameters({'plan': PLAN}))])
        ui = self.app.ui
        ui.settingTabs.setCurrentWidget(ui.tab_2) # Report visible while playing
        self.play_to_end()
        values = report_values(ui.report_widget)
        self.assertEqual({k: values[k] for k in STATISTICS}, STATISTICS)
        self.assertEqual(values['Bars in test'], '11')
        ui.settingTabs.setCurrentWidget(ui.results_tab)
        h.process_events()
        self.assertEqual(len(results_rows(ui.results_widget)), 15)
        self.assertEqual(ui.balance_widget.balance[-1], 9995.0)
        self.assertEqual(len(ui.balance_widget.balance), self.app.vis.frame_idx + 1)

    def test_without_visualization_only_progress_moves_until_the_end(self):
        ''' chart and tester tabs stay at the start frame while it plays, tabs can't be switched - at the end they show
            what a visualized run does '''
        def play(visualize):
            self.app = build_app(scenario_file(), start='2019-01-03 01:00', stop='2019-01-03 12:00', visualize=visualize,
                                 indicators=[('ind', 'indicators/indicator_example1.py', Parameters())],
                                 traders=[('alpha', h.scripted_trader_file(), Parameters({'plan': PLAN}))])
            ui, vis, sim = self.app.ui, self.app.vis, self.app.sim
            update = sim.indicator_handler.update
            sim.indicator_handler.update = lambda frame_data: (time.sleep(0.03), update(frame_data)) # progress shows midway
            seen = [] # (progress, chart frame, balance frame, tabs enabled) while playing
            def record():
                seen.append((ui.progressBar.value(), vis.frame_idx, ui.balance_widget.data_idx, tuple(tabs_enabled(ui))))
                return not sim.running
            with h.quiet():
                QTest.mouseClick(ui.playToggleButton, Qt.LeftButton)
                tab_bar = ui.settingTabs.tabBar()
                QTest.mouseClick(tab_bar, Qt.LeftButton, pos=tab_bar.tabRect(ui.settingTabs.indexOf(ui.tab_2)).center())
                self.assertEqual(ui.settingTabs.currentWidget(), ui.tab if not visualize else ui.tab_2)
                ui.settingTabs.setCurrentWidget(ui.tab)
                h.wait_for(record, timeout=20, process_qt=True)
                h.process_events(50)
            self.assertEqual(tabs_enabled(ui), [True] * 3)
            ui.settingTabs.setCurrentWidget(ui.tab_2)
            h.process_events()
            report = report_values(ui.report_widget)
            ui.settingTabs.setCurrentWidget(ui.results_tab)
            h.process_events()
            paths = sorted((r.left(), r.top(), r.width(), r.height()) for r in
                           (item.path().boundingRect() for item in drawn_paths(vis)))
            return seen, dict(frame=vis.frame_idx, candles=visible_candles(vis), paths=paths, report=report,
                              results=results_rows(ui.results_widget), balance=ui.balance_widget.balance.copy(),
                              progress=ui.progressBar.value())

        _, visualized = play(True)
        self.tearDown()
        seen, end = play(False)
        start = self.app.sim.frame_data.core_data_idx # rewound to it
        graph_only = (True, False, False) # Graph is open, the others greyed out
        self.assertTrue(any(0 < progress < 1000 for progress, *_ in seen))
        self.assertEqual({tuple(rest) for progress, *rest in seen if progress < 1000}, {(start, start, graph_only)})
        self.assertTrue(np.array_equal(end.pop('balance'), visualized.pop('balance'), equal_nan=True))
        self.assertEqual(end, visualized)
        self.assertGreater(len(end['paths']), 1) # indicator and order lines
        self.assertEqual(end['progress'], 1000)

    def test_without_visualization_report_is_not_rebuilt_for_resize_or_fullscreen(self):
        ''' Report open while playing without visualization - resizing and tab fullscreen used to rebuild it from the trades
            made so far: only the progress bar shows the run, the report comes with the frame it pauses or ends at '''
        self.app = build_app(scenario_file(), start='2019-01-03 01:00', stop='2019-01-03 12:00', visualize=False,
                             traders=[('alpha', h.scripted_trader_file(), Parameters({'plan': PLAN}))])
        ui, sim = self.app.ui, self.app.sim
        trader, = sim.trader_handler.traders.values()
        update = sim.indicator_handler.update
        sim.indicator_handler.update = lambda frame_data: (time.sleep(0.05), update(frame_data))
        ui.settingTabs.setCurrentWidget(ui.tab_2)
        h.process_events()
        before = report_values(ui.report_widget)
        with h.quiet():
            QTest.mouseClick(ui.playToggleButton, Qt.LeftButton)
            self.assertTrue(h.wait_for(lambda: trader.closed_orders, timeout=10))
            ui.resize(1000, 700)
            h.process_events()
            ui.toggle_tabs_fullscreen()
            h.process_events()
            self.assertTrue(sim.running)
            self.assertEqual(report_values(ui.report_widget), before)
            ui.toggle_tabs_fullscreen()
            h.wait_for(lambda: not sim.running, timeout=20, process_qt=True)
            h.process_events(50)
        values = report_values(ui.report_widget)
        self.assertEqual({k: values[k] for k in STATISTICS}, STATISTICS)

    def test_results_time_column_fits_when_tab_is_first_opened(self):
        ''' orders made while the Results tab was hidden (app starts on Graph): opening it used to show the Time column
            at its empty-table width ("20…") until the widget was resized - when too few rows for a scroll bar '''
        self.app = build_app(scenario_file(), start='2019-01-03 01:00', stop='2019-01-03 12:00',
                             traders=[('alpha', h.scripted_trader_file(), Parameters({'plan': PLAN}))])
        ui = self.app.ui
        results = ui.results_widget
        self.step(2)
        ui.settingTabs.setCurrentWidget(ui.results_tab)
        h.process_events(100)
        self.assertEqual(results.model().rowCount(), 2)
        self.assertGreaterEqual(results.horizontalHeader().sectionSize(1), results.sizeHintForColumn(1))
        self.step(1)
        h.process_events(100)
        self.assertGreaterEqual(results.horizontalHeader().sectionSize(1), results.sizeHintForColumn(1))
        self.assertEqual(results.horizontalHeader().sectionResizeMode(1), QtWidgets.QHeaderView.ResizeToContents)

    def test_deleted_pending_order_line_disappears(self):
        ''' QtPlotter used to update only as many path items as get_data returned columns - when an order dropped out
            (pending order deleted, order closed before the visible bars) its old line stayed on the chart '''
        plan = {'2019-01-03 07:00': [('SELL_STOP', 1000.0, 1.1100, 1.0900, 1.1000)], '2019-01-03 08:00': [('close', 0)]}
        self.app = build_app(scenario_file(), start='2019-01-03 01:00', stop='2019-01-03 12:00',
                             traders=[('alpha', h.scripted_trader_file(), Parameters({'plan': plan}))])
        self.step(7)
        self.assertEqual(len(drawn_paths(self.app.vis)), 1) # flat line at strike
        self.step(2)
        trader, = self.app.sim.trader_handler.traders.values()
        self.assertEqual(trader.pending_orders, [])
        self.assertEqual(drawn_paths(self.app.vis), [])


class IndicatorPlotTest(AppTestCase):
    def test_indicator_line_follows_frames(self):
        self.app = build_app(indicators=[('ind', 'indicators/indicator_example1.py', Parameters())])
        self.step(2)
        path, = drawn_paths(self.app.vis)
        last = path.path().elementAt(path.path().elementCount() - 1)
        idx = self.app.vis.frame_idx
        self.assertEqual((last.x, last.y), (idx, dm.data[idx].Close))

    def test_second_indicator_does_not_leave_a_frozen_line(self):
        ''' add_indicator redraws the initial frame with reset=True, and Visualization used to handle reset by
            forgetting plotters' path items (p.paths = []) while they stayed drawn in the scene '''
        self.app = build_app(indicators=[('a', 'indicators/indicator_example1.py', Parameters()),
                                         ('b', 'indicators/indicator_example1.py', Parameters())])
        self.step(2)
        self.assertEqual(len(path_items(self.app.vis)), 2)


class TickChartTest(AppTestCase):
    def setUp(self):
        super().setUp()
        self.app = build_app(use_ticks=True)

    def test_current_candle_is_built_from_ticks(self):
        self.step(30)
        vis, f = self.app.vis, self.app.sim.frame_data
        c = f.curr_candle
        self.assertEqual(visible_candles(vis)[f.core_data_idx], (c.Open, c.High, c.Low, c.Close))
        o, hi, lo, cl = h.ramp_candle('2019-01-03 10:00', '2019-01-03 10:29')
        self.assertAlmostEqual(c.Close, cl)
        self.assertAlmostEqual(c.High, hi)


class VisualizationTest(h.TestCase):
    def setUp(self):
        super().setUp()
        from visualizations import Visualization
        h.load_ramp()
        self.vis = Visualization()
        self.vis.resize(800, 500)
        self.vis.show()
        h.process_events()

    def tearDown(self):
        self.vis.close()
        self.vis.deleteLater()

    def frame(self, idx, reset=False, candle=None):
        f = FrameData()
        f.core_data_idx, f.time, f.curr_candle, f.reset = idx, dm.data[idx].Date, candle, reset
        return f

    def test_update_frame_draws_bars_up_to_frame_and_signals_done(self):
        done = threading.Event()
        self.vis.update_frame(done, self.frame(60))
        self.assertTrue(done.is_set())
        candles = visible_candles(self.vis)
        self.assertEqual(max(candles), 60)
        self.assertEqual(sorted(candles), list(range(min(candles), 61)))
        bar = dm.data[60]
        self.assertEqual(candles[60], (bar.Open, bar.High, bar.Low, bar.Close))

    def test_y_range_fits_visible_bars(self):
        self.vis.update_frame(None, self.frame(60))
        candles = visible_candles(self.vis)
        rect = self.vis.sceneRect()
        self.assertAlmostEqual(rect.top(), min(c[2] for c in candles.values()))
        self.assertAlmostEqual(rect.bottom(), max(c[1] for c in candles.values()))

    def test_going_back_hides_later_bars(self):
        self.vis.update_frame(None, self.frame(60))
        self.vis.update_frame(None, self.frame(50, reset=True))
        self.assertEqual(max(visible_candles(self.vis)), 50)

    def test_crosshair_toggles_with_middle_button(self):
        self.vis.set_init_frame(self.frame(60))
        QTest.mouseClick(self.vis.viewport(), Qt.MiddleButton, pos=QtCore.QPoint(100, 100))
        self.assertTrue(self.vis.crosshair_enabled)
        self.assertTrue(self.vis.hasMouseTracking())
        QTest.mouseMove(self.vis.viewport(), QtCore.QPoint(150, 120))
        self.vis.axis_overlay.grab() # paints crosshair labels
        QTest.mouseClick(self.vis.viewport(), Qt.MiddleButton, pos=QtCore.QPoint(100, 100))
        self.assertFalse(self.vis.crosshair_enabled)

    def wheel(self, delta, modifiers=Qt.NoModifier):
        wheel(self.vis, delta, modifiers)

    def test_ctrl_wheel_zooms_within_limits(self):
        self.vis.set_init_frame(self.frame(100))
        density = self.vis.bars_per_inch
        self.wheel(120, Qt.ControlModifier)
        self.assertLess(self.vis.bars_per_inch, density)
        for _ in range(100):
            self.wheel(120, Qt.ControlModifier)
        self.assertEqual(self.vis.bars_per_inch, 1.0)
        for _ in range(100):
            self.wheel(-120, Qt.ControlModifier)
        self.assertEqual(self.vis.bars_per_inch, 100.0)
        self.assertGreater(len(visible_candles(self.vis)), 100) # zoomed out - all bars up to frame shown
        self.assertEqual(max(visible_candles(self.vis)), 100)

    def test_wheel_pans_back_in_history(self):
        self.vis.set_init_frame(self.frame(110))
        self.wheel(600) # wheel up = towards older bars
        h.process_events()
        self.assertLess(max(visible_candles(self.vis)), 110)

    def test_no_scrolling_while_locked(self):
        ''' while the simulator runs - wheel pan and zoom, scroll keys, the bar greyed out '''
        self.vis.set_init_frame(self.frame(110))
        hbar, density = self.vis.horizontalScrollBar(), self.vis.bars_per_inch
        value = hbar.value()
        self.vis.set_locked(True)
        self.wheel(600)
        self.wheel(120, Qt.ControlModifier)
        QTest.keyClick(self.vis, Qt.Key_Left)
        h.process_events()
        self.assertEqual((hbar.value(), self.vis.bars_per_inch, max(visible_candles(self.vis))), (value, density, 110))
        self.assertFalse(hbar.isEnabled())
        self.vis.set_locked(False)
        self.assertTrue(hbar.isEnabled())
        QTest.keyClick(self.vis, Qt.Key_Left)
        h.process_events()
        self.assertLess(hbar.value(), value)

    def test_resize_while_locked_keeps_lines(self):
        ''' while the simulator runs lines are read from traders and indicators only for its frames - its thread changes
            them meanwhile. A resize still refits candles, unlocking draws lines for what came into view '''
        from visualizations import VisualizationParams
        reads = []
        class Line:
            def get_data(self, time, n):
                reads.append(n)
                return np.full((n, 1), dm.data[110].Close)
        self.vis.add_plot(Line(), [VisualizationParams()])
        self.vis.set_init_frame(self.frame(110))
        def resize(width):
            n = len(reads)
            self.vis.resize(width, 500)
            h.process_events()
            return len(reads) > n
        self.assertTrue(resize(700)) # unlocked - lines redrawn
        self.vis.set_locked(True)
        self.assertFalse(resize(1000))
        self.assertEqual(max(visible_candles(self.vis)), 110)
        self.assertGreater(len(visible_candles(self.vis)), reads[-1]) # wider - more bars than the lines cover
        n = len(reads)
        self.vis.update_frame(None, self.frame(111)) # frames still draw them
        self.assertEqual(len(reads), n + 1)
        self.vis.set_locked(False)
        self.assertEqual(len(reads), n + 2)

    def test_grid_lines_are_within_view(self):
        self.vis.set_init_frame(self.frame(60))
        x_lines, y_lines = self.vis.calculate_grid_lines()
        visible = self.vis.mapToScene(self.vis.viewport().rect()).boundingRect()
        self.assertTrue(x_lines and y_lines)
        self.assertTrue(all(visible.left() <= x <= visible.right() for x in x_lines))
        self.assertTrue(all(min(visible.top(), visible.bottom()) - 1e-9 <= y <= max(visible.top(), visible.bottom()) + 1e-9
                            for y in y_lines))

    def test_time_labels_only_for_bars_up_to_frame(self):
        ''' grid lines in the empty margin right of the last candle have no label - it would be a time of a future bar '''
        self.vis.set_init_frame(self.frame(60))
        x_lines, _ = self.vis.calculate_grid_lines()
        self.assertGreater(max(x_lines), 60) # there is a grid line in the margin
        with drawn_time_labels() as labels:
            self.vis.grab()
        self.assertTrue(labels)
        self.assertLessEqual(set(labels), bar_labels(0, 60))

    def test_paints_without_errors(self):
        self.vis.set_init_frame(self.frame(60))
        image = self.vis.grab().toImage()
        self.assertFalse(image.isNull())
        colors = {image.pixelColor(x, y).name() for x in range(0, image.width(), 7) for y in range(0, image.height(), 7)}
        self.assertIn('#000000', colors) # candles / labels drawn


class BalanceWidgetTest(h.TestCase):
    def setUp(self):
        super().setUp()
        from ui.balance_vis import BalanceWidget
        self.BalanceWidget = BalanceWidget

    def widget_for(self, sim):
        w = self.BalanceWidget(sim.trader_handler, None)
        w.resize(600, 250)
        w.set_init_frame(sim.comm.init_frame_signal.emitted[-1][0])
        w.show()
        return w

    def blue_pixels(self, widget):
        image = widget.grab().toImage()
        return sum(image.pixelColor(x, y).name() == '#0000ff' for x in range(image.width()) for y in range(0, image.height(), 2))

    def test_follows_balance(self):
        from tests.test_report_widgets import scenario_sim, play
        sim = scenario_sim()
        w = self.widget_for(sim)
        play(sim, [w], 11)
        self.assertEqual(w.start_idx, 0)
        self.assertEqual(w.data_idx, 11)
        self.assertEqual(list(w.balance), [10000.0] * 4 + [9997.0] * 2 + [9991.0] + [9989.0] * 3 + [9995.0] * 2)
        self.assertGreater(self.blue_pixels(w), 50)
        w.close()

    def test_flat_balance_and_single_point(self):
        sim = h.make_sim()
        w = self.widget_for(sim)
        self.assertEqual(self.blue_pixels(w), 0) # one point - nothing to draw, no error
        h.step(sim, 3)
        w.update_data(sim.comm.frames()[-1])
        self.assertGreater(self.blue_pixels(w), 20)
        w.close()

    def test_start_at_first_bar_of_data(self):
        ''' start frame index is -1 (no bar before start) - used as start index it gave balance[-1:], one point, and
            the time axis KeyError (data.Date[-1]) '''
        sim = h.make_sim(start=h.RAMP_START, stop=h.RAMP_START + pd.Timedelta(hours=10))
        self.assertEqual(sim.frame_data.core_data_idx, -1)
        w = self.widget_for(sim)
        self.assertEqual(w.start_idx, 0)
        h.step(sim, 5)
        w.update_data(sim.comm.frames()[-1])
        self.assertEqual(len(w.balance[w.start_idx:]), 5) # bars 0..4
        with drawn_time_labels() as labels:
            self.assertGreater(self.blue_pixels(w), 20)
        self.assertEqual(labels, [('00:00', '02-01')])
        w.close()

    def test_time_labels_only_for_bars_up_to_frame(self):
        ''' axis spans at least 50 bars - labels past the current bar would be times of future bars '''
        sim = h.make_sim()
        w = self.widget_for(sim)
        h.step(sim, 3)
        w.update_data(sim.comm.frames()[-1])
        with drawn_time_labels() as labels:
            w.grab()
        self.assertTrue(labels)
        self.assertLessEqual(set(labels), bar_labels(w.start_idx, w.data_idx))

    def drawn_value_labels(self, widget):
        ''' (y, text) of balance-axis labels painted by a grab, bottom first '''
        labels = []
        draw_text = QtGui.QPainter.drawText
        def record(painter, *args):
            if len(args) == 3 and re.fullmatch(r'-?\d+\.\d\d', args[2]):
                labels.append((args[1], args[2]))
            return draw_text(painter, *args)
        with mock.patch.object(QtGui.QPainter, 'drawText', record):
            widget.grab()
        return labels

    def test_value_labels_spaced(self):
        ''' balance-axis labels keep apart - middle ones left out on a short graph, bottom and top always there '''
        from tests.test_report_widgets import scenario_sim, play
        sim = scenario_sim()
        w = self.widget_for(sim)
        play(sim, [w], 11)
        tall = self.drawn_value_labels(w)
        self.assertEqual(len(tall), 6)
        font = QtGui.QFont(w.font())
        font.setPointSize(8)
        for height in (130, 100, 60):
            w.resize(600, height)
            h.process_events()
            short = self.drawn_value_labels(w)
            self.assertLess(len(short), 6, height)
            self.assertEqual([short[0][1], short[-1][1]], [tall[0][1], tall[-1][1]], height)
            if len(short) > 2: # just bottom and top are drawn even if crowded
                ys = [y for y, _ in short]
                self.assertTrue(all(a - b >= QtGui.QFontMetrics(font).height() for a, b in zip(ys, ys[1:])), short)
        w.close()


if __name__ == '__main__':
    unittest.main()
