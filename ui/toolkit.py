from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt

from ui.setup_sidebar import tool_button


def fullscreen_icon(inward=False, color='#606060', size=64):
    ''' two arrows on a diagonal pointing out to the corners - or in to the middle, to leave fullscreen '''
    pixmap = QtGui.QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.translate(size / 2, size / 2)
    painter.scale(size / 64, size / 64)
    painter.setPen(QtGui.QPen(QtGui.QColor(color), 8, Qt.SolidLine, Qt.FlatCap))
    tip, end, leg = (6, 29, 20) if inward else (29, 6, -20) # arrow head's tip, shaft's far end, head's legs along x and y
    head = QtGui.QPainterPath()
    head.addPolygon(QtGui.QPolygonF([QtCore.QPointF(tip, -tip), QtCore.QPointF(tip + leg, -tip),
                                     QtCore.QPointF(tip, -tip - leg)]))
    for _ in range(2): # top right arrow, then turned around to bottom left
        painter.drawLine(QtCore.QPointF(tip + leg / 3, -tip - leg / 3), QtCore.QPointF(end, -end))
        painter.fillPath(head, QtGui.QColor(color))
        painter.rotate(180)
    painter.end()
    return QtGui.QIcon(pixmap)


class Toolkit(QtWidgets.QFrame):
    '''
    Column of buttons at the right of tester tabs, one for all of them: Fullscreen, then the open tab's own buttons.
    Like side toolbars of IDEs and TradingView: full height strip in window color, one line between it and the tab's
    content, flat buttons highlighted under the mouse.
    '''
    def __init__(self):
        super().__init__(objectName='toolkit')
        self.setStyleSheet('#toolkit { background: palette(window); border-left: 1px solid palette(mid); }'
                           'QToolButton { border: none; border-radius: 3px; }'
                           'QToolButton:hover { background: rgba(0, 0, 0, 25); }'
                           'QToolButton:pressed { background: rgba(0, 0, 0, 50); }')
        self.buttons_layout = QtWidgets.QVBoxLayout(self)
        self.buttons_layout.setSpacing(2)
        self.buttons_layout.addStretch(1)
        self.tab_buttons = [] # (button, tab it is shown in)
        self.icon_fullscreen, self.icon_exit_fullscreen = fullscreen_icon(), fullscreen_icon(inward=True)
        self.fullscreen_button = self.add_button(self.icon_fullscreen, 'Fullscreen')
        self.set_fullscreen(False)

    def add_button(self, icon, tip, tab=None):
        ''' below the others - shown only while tab is open, when one is given '''
        button = tool_button(icon, tip)
        button.setFixedSize(button.iconSize() + QtCore.QSize(6, 6))
        self.buttons_layout.insertWidget(self.buttons_layout.count() - 1, button) # above the stretch
        if tab is not None:
            self.tab_buttons.append((button, tab))
        return button

    def show_buttons_of(self, tab):
        for button, button_tab in self.tab_buttons:
            button.setVisible(button_tab is tab)

    def set_fullscreen(self, fullscreen):
        ''' wider at the sides in fullscreen, same buttons '''
        side = 6 if fullscreen else 2
        self.buttons_layout.setContentsMargins(side + 1, 2, side, 2) # +1 at left for the line
        self.fullscreen_button.setIcon(self.icon_exit_fullscreen if fullscreen else self.icon_fullscreen)
        self.fullscreen_button.setToolTip('Exit fullscreen (Esc)' if fullscreen else 'Fullscreen')
