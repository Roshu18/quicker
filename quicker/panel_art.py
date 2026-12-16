"""Small, resolution-independent illustrations for Quicker."""

from PyQt6.QtCore import Qt, QRectF, QSize
from PyQt6.QtGui import QIcon, QPixmap, QPainter
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QPushButton

SPROUT = """
<path d="M16 10Q11 9 10 4Q16 3 16 10" fill="#97DBAB"/>
<path d="M16 10Q16 2 24 2Q24 9 16 10" fill="#B9F4BC"/>
<path d="M3 22C3 14 8.5 9 16 9C23.5 9 29 14 29 22C29 27 26 29 22 27Q16 31 10 27C6 29 3 27 3 22Z" fill="#F7F5EE"/>
<g fill="#242524"><ellipse cx="11.8" cy="18.8" rx="1.25" ry="1.8"/><ellipse cx="20.2" cy="18.8" rx="1.25" ry="1.8"/></g>
<path d="M14.2 21Q16 23.1 17.8 21" fill="none" stroke="#242524" stroke-width="1.25" stroke-linecap="round"/>
<g fill="#E9AD9F"><ellipse cx="8.8" cy="21.3" rx="1.7" ry="1"/><ellipse cx="23.2" cy="21.3" rx="1.7" ry="1"/></g>
"""
SHAPES = {
    "wave": '<path d="M3 10v4m4.5-9v14M12 2v20m4.5-16v12M21 9v6" stroke-width="2.35"/>',
    "close": '<path d="M6 6l12 12M6 18L18 6"/>',
    "plus": '<path d="M5 12h14M12 5v14"/>',
    "back": '<path d="M20 12H4m7 7-7-7 7-7"/>',
    "up": '<path d="M12 20V4M5 11l7-7 7 7" stroke-width="2.35"/>',
    "down": '<path d="m6 9 6 6 6-6" stroke-width="2"/>',
    "next": '<path d="m9 6 6 6-6 6"/>',
    "check": '<path d="m4 12 5 5L20 6"/>',
    "stop": '<rect x="5" y="5" width="14" height="14" rx="3" fill="currentColor" stroke="none"/>',
    "ask": '<path d="M20.5 11.5a8.5 8.5 0 0 1-12.8 7.3l-5 1.5 1.6-5a8.5 8.5 0 1 1 16.2-3.8Z"/>',
    "act": '<path d="M5 3l15 8-7 2-3 7z" stroke-linejoin="round"/>',
    "guide": '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/>',
    "mic": '<rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5.2 11.4a6.8 6.8 0 0 0 13.6 0M12 18.2V22"/>',
    "sliders": '<path d="M3 7h3m5 0h10M3 17h10m5 0h3"/><circle cx="8.5" cy="7" r="2.5"/><circle cx="15.5" cy="17" r="2.5"/>',
    "timer": '<circle cx="12" cy="13" r="8"/><path d="M10 2h4m-2 0v3m0 8 3-3"/>',
    "palette": '<path d="M12 21a9 9 0 1 1 9-9c0 2-1.8 3-4 3h-2c-2 0-2 2-1 3.5q1 2.5-2 2.5Z"/><path d="M7 12h.1M9 8h.1M14 7.5h.1M17 11h.1" stroke-width="2.6"/>',
    "connect": '<path d="M10.3 13.7a4.3 4.3 0 0 0 6 0l3.6-3.6a4.3 4.3 0 0 0-6-6l-2 2m1.8 4.2a4.3 4.3 0 0 0-6 0l-3.6 3.6a4.3 4.3 0 0 0 6 6l2-2"/>',
    "copy": '<rect x="8" y="8" width="13" height="13" rx="3"/><path d="M15 5V4a1 1 0 0 0-1-1H5a2 2 0 0 0-2 2v9a1 1 0 0 0 1 1h1"/>',
    "rules": '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6m-6 4h6m-6 4h3"/>',
    "spark": '<path d="M10 4Q10 12 2 13Q10 14 10 22Q11 14 19 13Q11 12 10 4Z"/><path d="M19 2v6m-3-3h6"/>',
    "exit": '<path d="M10 3H5q-2 0-2 2v14q0 2 2 2h5M9 12h12m-5-5 5 5-5 5"/>',
    "undo": '<path d="M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l4 2"/>',
    "clear": '<path d="M3 6h18m-15 0 1 14h10l1-14M9 6V3h6v3m-5 4v6m4-6v6"/>',
    "limit": '<rect x="4" y="4" width="16" height="16" rx="4"/><path d="M8 12h8m-4-4v8"/>',
}


def icon(name, color="#E8E8EB", size=20):
    if name == "sprout":
        body, view = SPROUT, 32
    else:
        body, view = (
            f'<g fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{SHAPES[name].replace("currentColor", color)}</g>',
            24,
        )
    svg = QSvgRenderer(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view} {view}">{body}</svg>'.encode()
    )
    pix = QPixmap(size * 3, size * 3)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    svg.render(p, QRectF(0, 0, size * 3, size * 3))
    p.end()
    pix.setDevicePixelRatio(3)
    return QIcon(pix)


class Action(QPushButton):
    def __init__(self, label, fn, shape="", hint="", kind="flat", size=19):
        super().__init__(label)
        self.setObjectName(kind)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(hint)
        self.setAccessibleName(hint or label)
        self.setFixedHeight(36)
        self.setAutoDefault(False)
        if shape:
            self.setIcon(icon(shape, "#1C1D20" if kind == "primary" else "#E6E6E9", size))
            self.setIconSize(QSize(size, size))
            if not label:
                self.setFixedWidth(36)
        self.clicked.connect(lambda: fn())


QSS = """
QWidget { font-family: "Segoe UI"; color: #F5F5F6; font-size: 14px; }
QWidget#sheet {background:#1F2022; border:1px solid #404144; border-radius:26px;}
QWidget#compact {background:qlineargradient(x1:0,y1:0,x2:0.12,y2:1,stop:0 #444C52,stop:0.22 #353B41,stop:0.82 #272A2F,stop:1 #32353A); border:1px solid #696E73; border-radius:27px;}
QLineEdit#quick {background:transparent; border:0; color:#F5F6F9; placeholder-text-color:#F5F6F9; font-size:17px; font-weight:600;}
QWidget#block {background:#2B2C2F; border-radius:17px;}
QWidget#compose {background:#303134; border-radius:21px; border:1px solid #3A3B3E;}
QPlainTextEdit {background:transparent; border:0; selection-background-color:#4C746D; placeholder-text-color:#B5B6B9; font-size:19px;}
QPlainTextEdit#code {background:#18191B; font-family:"Cascadia Mono","Consolas"; font-size:13px; padding:12px; border-radius:13px;}
QLabel { background:transparent; border:0; }
QLabel#title {font-size:18px; font-weight:600; }
QLabel#hint {color:#A7A8AD; font-size:13px;}
QLabel#keys {color:#BDBEC3; font-size:12px; background:#2B2C2E; border:1px solid #424347; border-radius:6px; padding:2px 7px;}
QLabel#section {color:#B7B8BD; font-size:13px; font-weight:600;}
QPushButton {border:0; border-radius: 12px; padding:0 9px; background:transparent; font-weight:500;}
QPushButton:focus {outline:none;}
QPushButton#circle, QPushButton#plus { padding:0; border-radius:18px;}
QPushButton#plus {border:1px solid #545558; }
QPushButton#subtle {background:#3A3B3F; border-radius:15px; padding:0 13px;}
QPushButton#quiet {color:#BBBDC3; font-size:13px;}
QPushButton#stop {color:#FFD1C6; background:#522F2B; border-radius:16px;}
QPushButton:hover, QPushButton#subtle:hover, QPushButton#plus:hover, QPushButton#quiet:hover {background:#45464A; color:white;}
QPushButton:pressed { background:#525357; }
QPushButton#primary {background:#F6F6F6; color:#17181A; border-radius:18px; padding:0 14px; font-weight:600;}
QPushButton#primary:hover {background:#D6F3E5;}
QPushButton#primary:disabled {background:#9A9B9F;}
QPushButton#pill {background:#444548; border-radius:17px; padding:0 13px;}
QPushButton#pill:hover {background:#535459;}
QMenu {background-color:#28292C; border:1px solid #494A4C; padding:6px; border-radius:14px; color:#ECECEF; font-size:14px;}
QMenu::item {padding:9px 24px 9px 12px; border-radius:8px;}
QMenu::item:selected {background:#414246;}
QMenu::icon {padding-left:9px;}
QMenu::separator {height:1px;background:#424347;margin:5px 10px;}
QToolTip {background:#121214;color:#FFFFFF;border:1px solid #47484A;padding:6px;}
QScrollBar:vertical {width:5px; background:transparent;}
QScrollBar::handle:vertical {background:#595A5D; border-radius:2px;min-height:16px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent;}
"""
