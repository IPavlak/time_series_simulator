import sys
from time import sleep
import threading

import numpy as np
import pandas as pd

from PyQt5 import QtCore, QtGui
from PyQt5.QtWidgets import QMainWindow, QApplication, QDesktopWidget

# App
# from ui.main import *
from ui.main_win_backend import *
from visualizations import *
from core_simulator import *

########################################

# Data

data_file = 'data/EURUSD/EURUSD1.csv' # M1 - all other timeframes are built from it
timeframe = Timeframe.H1

########################################


def testRun(start_vis, stop_vis):
    sleep(1) # wait for first draw to init animation

    frame_vis_event = threading.Event()
    frame_vis_event.set()
    
    # comm.start_vis_signal.emit()
    for i in range(8):
        # print(i)
        # self.vis.update_frame_idx(i)
        frame_vis_event.wait()
        comm.update_vis_signal.emit(frame_vis_event, i+10)
        sleep(0.05) #TODO: check for 0.01 error
    # comm.start_vis_signal.emit()
    # for i in range(8):
    #     self.vis.update_frame_idx(i)
    #     sleep(0.5)
    vis.stop()



# You need to setup a signal slot mechanism, to
# send data to your GUI in a thread-safe way.
# Believe me, if you don't do this right, things
# go very very wrong..
class Communicate(QtCore.QObject):
    update_vis_signal = QtCore.pyqtSignal(threading.Event, FrameData)
    init_frame_signal = QtCore.pyqtSignal(FrameData)
    reset_frame_signal = QtCore.pyqtSignal(FrameData) # connected queued, so it lands after frames the sim thread already sent
    run_ended_signal = QtCore.pyqtSignal() # simulation paused itself at stop time
    # add_plot_signal = QtCore.pyqtSignal(object, object)  # data_source, vis_params

''' End Class '''


def runSim():
    start_time = pd.Timestamp('2019-1-3 00:00')
    stop_time = pd.Timestamp('2019-1-6 00:00')
    sim.setup_simulator(data_file, start_time, stop_time, interval=0.2, start_balance=10000.0, use_ticks=False, timeframe=timeframe,
                        spread=0.0)
    sim.add_indicator(indicator_name='indicator_ex1', indicator='indicators/indicator_example1.py')
    sim.add_trader(trader_name='trader_ex1', trader='traders/trader_example1.py')
    # sim.start()


if __name__ == '__main__':
    app = QApplication(sys.argv)

    print("screen size ", QDesktopWidget().screenGeometry(-1), QDesktopWidget().availableGeometry())
    g = app.desktop().availableGeometry(-1)
    # print(g)
    # print(self.frameSize())


    ### Main Visualization - candles, indicators, traders within central screen
    vis = Visualization()

    ### Communication  (Slots and signals - Qt framework)
    comm = Communicate()
    comm.update_vis_signal.connect(vis.update_frame)
    comm.init_frame_signal.connect(vis.set_init_frame)
    comm.reset_frame_signal.connect(vis.set_init_frame, QtCore.Qt.QueuedConnection)
    # comm.add_plot_signal.connect(vis.add_plot)

    ### Simulator
    sim = Simulator(comm, vis, 1.2)

    ### User Interface
    ui = UI(sim, vis)
    comm.update_vis_signal.connect(ui.update_tester_tabs)
    comm.init_frame_signal.connect(ui.init_tester_tabs)
    comm.reset_frame_signal.connect(ui.init_tester_tabs, QtCore.Qt.QueuedConnection)
    comm.run_ended_signal.connect(ui.update_play_button)

    runSim()

    ui.show()
    
    sys.exit(app.exec_())
