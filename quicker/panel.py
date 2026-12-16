"""Floating Quicker composer. All preferences and setup stay in the same window."""

import ctypes
import os
import win32gui
import subprocess
import threading
import time
import win32event
import win32api
from PyQt6.QtCore import Qt, QTimer, QEvent, QPoint, QSize, QWinEventNotifier, QObject, pyqtSignal
from PyQt6.QtGui import QColor, QPalette, QKeySequence, QShortcut, QPainter
from PyQt6.QtWidgets import (
    QApplication,
    QWidget,
    QLabel,
    QFrame,
    QHBoxLayout,
    QVBoxLayout,
    QMenu,
    QPlainTextEdit,
    QSystemTrayIcon,
    QColorDialog,
    QLineEdit,
)
from quicker import control, meter
from quicker.assistant import listen, handoff, mcp_config, run_task, prewarm
from quicker.panel_art import Action, QSS, icon

USER = ctypes.windll.user32
MUTEX = r"Local\QuickerDesktopPanel"
WAKE = MUTEX + "Wake"


def background(fn, *args):
    threading.Thread(target=fn, args=args, daemon=True).start()


def hotkey(events):
    # A blocking Win32 message queue needs neither a widget HWND nor a polling timer.
    for modifiers, name in ((0x4002, "Ctrl + Space"), (0x4006, "Ctrl + Alt + Space")):
        if USER.RegisterHotKey(None, 1, modifiers, 0x20):
            events.put((None, "shortcut", name))
            break
    else:
        events.put((None, "shortcut", "Tray only"))
        return
    try:
        while True:
            code, msg = win32gui.GetMessage(0, 0, 0)
            if code <= 0:
                return
            if msg[1] == 0x0312:
                events.put((None, "toggle", ""))
    finally:
        USER.UnregisterHotKey(None, 1)


class Events(QObject):
    received = pyqtSignal(object, str, str)

    def put(self, packet):
        self.received.emit(*packet)


def row(spacing=6):
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    layout.setContentsMargins(0, 0, 0, 0)
    return layout


def block(name="", margin=0, spacing=8):
    frame = QFrame()
    frame.setObjectName(name)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(spacing)
    return frame, layout


def label(text, kind=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(kind)
    return widget


def picture(name, size=20):
    widget = label("")
    widget.setPixmap(icon(name, "#CBCCD0", size).pixmap(QSize(size, size)))
    widget.setFixedSize(size, size)
    return widget


def popup(parent, choices):
    menu = QMenu(parent)
    menu.setWindowFlag(Qt.WindowType.FramelessWindowHint)
    menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    for choice in choices:
        if not choice:
            menu.addSeparator()
            continue
        text, name, fn = choice
        action = menu.addAction(icon(name, size=17), text) if name else menu.addAction(text)
        action.triggered.connect(lambda checked=False, fn=fn: fn())
    menu.aboutToHide.connect(menu.deleteLater)
    menu.popup(parent.mapToGlobal(QPoint(0, parent.height() + 5)))


class Editor(QPlainTextEdit):
    def keyPressEvent(self, event):
        if (
            event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            if not self.window().mic:
                self.window().submit()
        else:
            super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        USER.SetPropW(int(self.window().winId()), "QuickerEditing", 1)

    def focusOutEvent(self, event):
        USER.RemovePropW(int(self.window().winId()), "QuickerEditing")
        super().focusOutEvent(event)


class Panel(QWidget):
    def __init__(self, preview=False):
        super().__init__(
            None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setWindowTitle("Quicker")
        self.setWindowIcon(icon("sprout", size=32))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(QSS)
        self.large_width = min(566, QApplication.primaryScreen().availableGeometry().width())
        self.setFixedWidth(self.large_width)
        self.opts = control.preferences()
        self.shortcut = "Ctrl + Space"
        self.previous = USER.GetForegroundWindow()
        self.previous_text = ""
        self.events = Events(self)
        self.events.received.connect(self.handle)
        self.mic = None
        self.allowed = False
        self.hold = 0
        self.drag = None
        self.page = "composer"
        self.flavor = "JSON"
        self.preview = preview
        self.tray = None
        self.wake = None
        self.compact = False
        self.reset_time = 0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 12, 16, 22)
        self.build_compact(outer)
        self.sheet, self.layout_box = block("sheet")
        self.layout_box.setContentsMargins(12, 10, 12, 12)
        outer.addWidget(self.sheet)
        top = row(6)
        top.setContentsMargins(7, 0, 0, 0)
        self.logo = picture("sprout", 33)
        self.back = Action("", self.go_back, "back", "Back", "circle", 21)
        self.title = label("Quicker", "title")
        self.keys = label(self.shortcut, "keys")
        self.keys.setFixedHeight(23)
        self.stop_btn = Action("Stop", self.stop, "stop", "Stop Quicker actions", "stop", 15)
        self.stop_btn.setFixedHeight(32)
        self.settings_btn = Action("", lambda: self.navigate("settings"), "sliders", "Settings", "circle", 21)
        close = Action("", self.hide_panel, "close", "Hide Quicker", "circle", 21)
        for btn in (self.logo, self.back, self.title):
            top.addWidget(btn)
        top.addStretch()
        for btn in (self.stop_btn, self.keys, self.settings_btn, close):
            top.addWidget(btn)
        self.layout_box.addLayout(top)
        self.pages = {}
        self.build_composer()
        self.build_settings()
        self.build_connection()
        self.build_voice()
        self.status = label("", "hint")
        self.status.setContentsMargins(13, 1, 10, 3)
        self.status.setWordWrap(True)
        self.status.hide()
        self.layout_box.addWidget(self.status)
        self.stop_btn.hide()
        self.navigate("composer")
        self.collapse()
        self.move_to_top()
        for keys, fn in (
            ("Ctrl+D", self.voice),
            ("Ctrl+,", lambda: self.navigate("settings")),
            ("Ctrl+Shift+C", self.copy_plain),
            ("Escape", self.escape_panel),
        ):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.activated.connect(fn)
        if not preview:
            self.wake = win32event.CreateEvent(None, False, False, WAKE)
            self.notifier = QWinEventNotifier(int(self.wake), self)
            self.notifier.activated.connect(lambda *_: self.reveal())
            self.busy = win32event.CreateEvent(None, True, False, control.ACTIVE)
            self.create_tray()
            self.clock = QTimer(self)
            self.clock.timeout.connect(self.tick)
            background(hotkey, self.events)
            if self.opts.get("destination") == "Claude Code":
                # Start Claude Code now so the first task skips the cold start.
                background(prewarm, self.opts.get("model", "default"))

    def paintEvent(self, event):
        # Avoid blurring the full composer on each caret blink.
        paint = QPainter(self)
        paint.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint.setPen(Qt.PenStyle.NoPen)
        for spread in (12, 9, 6, 3, 1):
            paint.setBrush(QColor(0, 0, 0, 20 - spread))
            paint.drawRoundedRect(
                self.rect().adjusted(16 - spread, 16 - spread, spread - 16, spread - 18), 26 + spread, 26 + spread
            )

    def build_compact(self, outer):
        self.bar = QFrame()
        self.bar.setObjectName("compact")
        self.bar.setFixedHeight(54)
        layout = QHBoxLayout(self.bar)
        layout.setContentsMargins(13, 4, 9, 4)
        layout.setSpacing(4)
        layout.addWidget(picture("sprout", 30))
        self.quick = QLineEdit()
        self.quick.setObjectName("quick")
        self.quick.setAccessibleName("Expand Quicker")
        self.quick.setPlaceholderText("Ask anything")
        palette = self.quick.palette()
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#F3F4F6"))
        self.quick.setPalette(palette)
        self.quick.installEventFilter(self)
        self.quick.textEdited.connect(self.expand_text)
        self.quick.returnPressed.connect(lambda: self.navigate("composer"))
        layout.addWidget(self.quick, 1)
        self.bar_stop = Action("", self.stop, "stop", "Stop Quicker", "circle", 19)
        self.bar_stop.hide()
        layout.addWidget(self.bar_stop)
        layout.addWidget(Action("", self.voice, "mic", "Dictate (Ctrl + D)", "circle", 22))
        layout.addWidget(Action("", self.hide_panel, "close", "Hide", "circle", 17))
        self.bar.hide()
        outer.addWidget(self.bar)

    def eventFilter(self, obj, event):
        if obj is getattr(self, "quick", None):
            if event.type() == QEvent.Type.MouseButtonPress:
                self.navigate("composer")
                return True
            if event.type() == QEvent.Type.KeyPress and event.matches(QKeySequence.StandardKey.Paste):
                self.navigate("composer")
                self.entry.paste()
                return True
        return super().eventFilter(obj, event)

    def expand_text(self, text):
        self.quick.clear()
        self.navigate("composer")
        self.entry.insertPlainText(text)

    def set_compact(self, compact):
        center = self.geometry().center().x()
        self.compact = compact
        self.bar.setVisible(compact)
        self.sheet.setVisible(not compact)
        self.setFixedWidth(min(380, self.large_width) if compact else self.large_width)
        self.move(center - self.width() // 2, self.y())
        self.fit()

    def collapse(self):
        if self.mic or self.entry.toPlainText():
            return
        self.set_compact(True)
        self.quick.setFocus()

    def page_box(self, name, style="", margin=10):
        widget, layout = block(style, margin, 10)
        self.pages[name] = widget
        self.layout_box.addWidget(widget)
        return layout

    def build_composer(self):
        body = self.page_box("composer", "compose", 12)
        body.setContentsMargins(12, 11, 12, 11)
        self.entry = Editor()
        self.entry.setAccessibleName("Message")
        self.entry.setTabChangesFocus(True)
        self.entry.setFixedHeight(57)
        self.entry.setFrameStyle(0)
        self.entry.document().setDocumentMargin(5)
        palette = self.entry.palette()
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#B3B4B8"))
        self.entry.setPalette(palette)
        body.addWidget(self.entry)
        bar = row(5)
        self.plus = Action("", self.more, "plus", "More actions", "plus", 21)
        self.mode_btn = Action("", self.mode_menu, hint="Choose Ask, Guide or Act", kind="pill")
        self.destination = Action("", self.destinations, hint="Choose an AI or copy a prompt")
        self.voice_btn = Action("", self.voice, "mic", "Dictate  (Ctrl + D)", "circle", 22)
        self.send = Action("", self.submit, "up", "Copy prompt", "primary", 23)
        self.send.setFixedSize(38, 38)
        self.send.setStyleSheet("padding:0; border-radius:19px;")
        for btn in (self.mode_btn, self.destination):
            btn.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            btn.setIcon(icon("down", size=15))
            btn.setIconSize(QSize(15, 15))
        self.mode_btn.setFixedHeight(34)
        self.task = None  # cancellation event of the running Claude Code task
        self.answered = False
        self.choose("Auto")
        self.refresh_destination()
        bar.addWidget(self.plus)
        bar.addWidget(self.mode_btn)
        bar.addStretch()
        bar.addWidget(self.destination)
        bar.addWidget(self.voice_btn)
        bar.addWidget(self.send)
        body.addLayout(bar)
        self.entry.textChanged.connect(self.refresh_input)
        self.refresh_input()

    def build_settings(self):
        body = self.page_box("settings")

        def group(title):
            body.addWidget(label(title, "section"))
            frame, layout = block("block", 10, 3)
            layout.setContentsMargins(15, 9, 9, 9)
            body.addWidget(frame)
            return layout

        def field(layout, name, text, *buttons):
            line = row(10)
            line.addWidget(picture(name, 18))
            line.addWidget(label(text))
            line.addStretch()
            for btn in buttons:
                line.addWidget(btn)
            layout.addLayout(line)

        def arrow(fn, hint):
            return Action("", fn, "next", hint, "circle", 18)

        self.fields = {}
        group1 = group("Controls")
        for key, shape, title in (
            ("speed", "timer", "Action speed"),
            ("pointer", "act", "Pointer motion"),
            ("review", "limit", "Review"),
            ("model", "ask", "Claude model"),
        ):
            btn = Action("", lambda k=key: self.setting_menu(k), "down", title, "subtle", 15)
            btn.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            btn.setFixedHeight(31)
            btn.setFixedWidth(132)
            self.fields[key] = btn
            field(group1, shape, title, btn)
        self.count = label("12")
        self.count.setMinimumWidth(28)
        self.count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        field(
            group1,
            "limit",
            "Calls before review",
            Action("−", lambda: self.step(-1), hint="Fewer calls"),
            self.count,
            Action("+", lambda: self.step(1), hint="More calls"),
        )
        colors = []
        for key, title in (("ink", "Reply text"), ("paper", "Reply background")):
            btn = Action("", lambda k=key: self.color(k), hint=title)
            btn.setFixedSize(28, 28)
            colors.append(btn)
            self.fields[key] = btn
        field(group1, "palette", "Reply text and background", *colors)
        group2 = group("Personalization")
        field(
            group2,
            "connect",
            "Connect an AI with MCP",
            arrow(lambda: self.navigate("connect"), "Connection settings"),
        )
        field(group2, "rules", "Custom instructions", arrow(self.rules, "Edit instructions"))
        bottom = row()
        self.reset_btn = Action("Reset preferences", self.reset, hint="Reset preferences and draft", kind="quiet")
        bottom.addWidget(self.reset_btn)
        bottom.addStretch()
        bottom.addWidget(Action("Quit Quicker", self.quit, "exit", kind="quiet", size=16))
        bottom.addWidget(Action("Done", lambda: self.navigate("composer"), kind="primary"))
        body.addLayout(bottom)
        self.refresh_settings()

    def build_connection(self):
        body = self.page_box("connect")
        desc = label(
            "Choose your app’s format. Add the configuration to a client that supports local MCP servers, then reconnect it.",
            "hint",
        )
        desc.setWordWrap(True)
        body.addWidget(desc)
        line = row()
        self.formats = {}
        for name in ("JSON", "TOML", "VS Code"):
            btn = Action(name, lambda n=name: self.format(n))
            self.formats[name] = btn
            line.addWidget(btn)
        line.addStretch()
        line.addWidget(
            Action("Copy config", lambda: self.copy(mcp_config(self.flavor)), "copy", kind="primary", size=16)
        )
        body.addLayout(line)
        self.code = QPlainTextEdit()
        self.code.setObjectName("code")
        self.code.setReadOnly(True)
        self.code.setFixedHeight(219)
        body.addWidget(self.code)
        warning = label(
            "Quicker can control apps and run code. Connect only clients you trust. For ordinary chats, choose Any AI and paste your prompt.",
            "hint",
        )
        warning.setWordWrap(True)
        body.addWidget(warning)
        self.format("JSON")

    def build_voice(self):
        body = self.page_box("voice")
        desc = label(
            "Windows may send audio to Microsoft for recognition. Dictation writes into your draft. Mute or hide Quicker to stop listening."
        )
        desc.setWordWrap(True)
        body.addWidget(desc)
        line = row()
        line.addStretch()
        line.addWidget(Action("Cancel", self.go_back))
        line.addWidget(Action("Start dictation", self.start_voice, "mic", kind="primary"))
        body.addLayout(line)

    def navigate(self, page):
        if self.compact:
            self.set_compact(False)
        if page != "composer":
            self.mute()
        self.page = page
        for name, widget in self.pages.items():
            widget.setVisible(name == page)
        main = page == "composer"
        self.logo.setVisible(main)
        self.keys.setVisible(main and self.stop_btn.isHidden())
        self.settings_btn.setVisible(main)
        self.back.setVisible(not main)
        self.title.setText(
            dict(composer="Quicker", settings="Settings", connect="Connect an AI", voice="Windows dictation")[page]
        )
        self.status.hide()
        self.hold = 0
        self.reset_btn.setText("Reset preferences")
        self.reset_time = 0
        if main:
            self.entry.setFocus()
        elif page == "settings":
            self.opts = control.preferences()
            self.refresh_settings()
        self.fit()

    def go_back(self):
        self.navigate("settings" if self.page == "connect" else "composer")

    def escape_panel(self):
        if self.page == "composer" and not self.compact and not self.mic and not self.entry.toPlainText():
            self.collapse()
        elif self.page == "composer":
            self.hide_panel()
        else:
            self.go_back()

    def fit(self):
        self.layout_box.invalidate()
        self.layout_box.activate()
        self.setFixedHeight((54 if self.compact else self.layout_box.sizeHint().height()) + 34)
        if self.isVisible():
            area = self.screen().availableGeometry()
            self.move(
                max(area.left() - 10, min(self.x(), area.right() - self.width() + 10)),
                max(area.top() - 6, min(self.y(), area.bottom() - self.height() + 12)),
            )

    def move_to_top(self):
        area = self.screen().availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.top() + 10)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self.drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag)

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.fit()

    def choose(self, mode):
        self.mode = mode
        self.mode_btn.setText(mode)
        self.quick.setPlaceholderText(
            {"Auto": "Ask or do anything", "Ask": "Ask anything", "Guide": "Guide me", "Act": "Control computer"}[mode]
        )
        self.entry.setPlaceholderText(
            {
                "Auto": "Ask anything, or tell me what to do on your PC",
                "Ask": "Ask anything",
                "Guide": "What would you like me to show you?",
                "Act": "What should I do on your computer?",
            }[mode]
        )
        self.entry.setFocus()

    def refresh_input(self):
        self.send.setEnabled(bool(self.entry.toPlainText().strip()) and not self.mic)
        height = max(57, min(146, int(self.entry.document().documentLayout().documentSize().height()) * 26 + 16))
        if self.entry.height() != height:
            self.entry.setFixedHeight(height)
            self.fit()

    def mode_menu(self):
        popup(
            self.mode_btn,
            [
                (desc, m.lower(), lambda v=m: self.choose(v))
                for m, desc in (
                    ("Auto", "Answer, or act when needed"),
                    ("Ask", "Ask a question"),
                    ("Guide", "Guide me on screen"),
                    ("Act", "Act on my computer"),
                )
            ],
        )

    def destinations(self):
        choices = [("Copy for any AI", "copy", lambda: self.select_destination("Any AI")), None]
        for name in control.CHOICES["destination"][1:]:
            choices.append(
                (
                    name,
                    "check" if self.opts["destination"] == name else "",
                    lambda v=name: self.select_destination(v),
                )
            )
        choices.extend([None, ("Connect with MCP", "connect", lambda: self.navigate("connect"))])
        popup(self.destination, choices)

    def select_destination(self, value):
        self.set_pref("destination", value)
        self.refresh_destination()

    def refresh_destination(self):
        name = self.opts["destination"]
        self.destination.setText(name)
        hint = (
            "Copy for any AI"
            if name == "Any AI"
            else "Run it now with Claude Code"
            if name == "Claude Code"
            else ("Open draft in Claude Desktop" if name == "Claude Desktop" else "Copy prompt and open " + name)
        )
        self.send.setAccessibleName(hint)
        self.send.setToolTip(hint + "  (Enter)")

    def more(self):
        choices = [("Copy plain text", "copy", self.copy_plain)]
        if self.previous_text:
            choices.append(("Restore last prompt", "undo", lambda: self.entry.setPlainText(self.previous_text)))
        choices.extend(
            [
                ("Clear drawings", "clear", self.clear),
                ("Forget saved tasks", "undo", self.forget_tasks),
                ("Stop Quicker actions", "stop", self.stop),
                None,
                ("Connect an AI", "connect", lambda: self.navigate("connect")),
                ("Settings", "sliders", lambda: self.navigate("settings")),
            ]
        )
        popup(self.plus, choices)

    def copy(self, text):
        QApplication.clipboard().setText(text)
        if QApplication.clipboard().text() != text:
            self.info("Clipboard busy. Try again.")
            return False
        self.info("Copied to clipboard")
        return True

    def copy_plain(self):
        if self.page == "composer" and self.entry.toPlainText():
            self.copy(self.entry.toPlainText())

    def submit(self):
        text = self.entry.toPlainText().strip()
        if not text or self.mic:
            return
        name = self.opts["destination"]
        if name == "Claude Code":
            self.run_here(text)
            return
        try:
            notice = handoff(name, self.mode, text, self.previous, self.copy, os.startfile)
        except (OSError, ValueError) as exc:
            self.info(str(exc))
            return
        if self.mode != "Ask" or name == "Claude Desktop":
            meter.start()
        self.previous_text = text
        self.entry.clear()
        self.info(notice, 5)
        if name != "Any AI":
            self.hide_panel()
        else:
            self.entry.setFocus()

    def run_here(self, text):
        """Run the request with Claude Code on this PC; progress streams back as events."""
        if self.task:
            self.info("Already working. Press Stop first.")
            return
        self.task = threading.Event()
        self.answered = False
        self.previous_text = text
        self.entry.clear()
        meter.start()
        self.info("Starting…", 600)
        background(run_task, self.events, self.task, self.mode, text, self.opts.get("model", "default"))

    def show_answer(self, text):
        def run():
            from q import send_with_autostart

            try:
                send_with_autostart("answer <<QANSWER\n" + text.replace("\nQANSWER", "\n QANSWER") + "\nQANSWER")
            except OSError:
                pass

        background(run)

    def info(self, text, seconds=3):
        if self.compact:
            self.navigate("composer")
        self.hold = time.monotonic() + seconds
        self.status.setText(text[:150])
        self.status.show()
        self.fit()

    def voice(self):
        if self.mic:
            self.mute()
        elif self.page == "composer":
            if self.allowed:
                self.start_voice()
            else:
                self.navigate("voice")

    def start_voice(self):
        if self.mic:
            return
        self.navigate("composer")
        self.allowed = True
        self.mic = threading.Event()
        self.voice_btn.setIcon(icon("wave", "#B9F4CE", 21))
        self.voice_btn.setToolTip("Mute  (Ctrl + D)")
        self.voice_btn.setAccessibleName("Mute")
        self.refresh_input()
        self.info("Starting dictation…", 15)
        # Let cancellation close the microphone helper before Python exits.
        threading.Thread(target=listen, args=(self.events, self.mic), daemon=False).start()

    def mute(self):
        if self.mic:
            self.mic.set()
            self.mic = None
            self.voice_btn.setIcon(icon("mic", size=22))
            self.voice_btn.setToolTip("Dictate  (Ctrl + D)")
            self.voice_btn.setAccessibleName("Dictate")
            self.refresh_input()
            self.status.hide()
            self.hold = 0
            self.fit()

    def handle(self, source, kind, text):
        if source is None:
            if kind == "toggle":
                self.toggle()
            elif kind == "shortcut":
                self.shortcut = text
                self.keys.setText(text)
            elif kind == "notice":
                self.info(text)
        elif source is self.mic:
            if kind == "phrase" and text:
                self.entry.insertPlainText(text + " ")
                self.info("Listening…", 20)
            elif kind in ("partial", "ready"):
                self.info(text, 20)
            elif kind == "error":
                self.mute()
                self.info("Dictation unavailable. Try Win + H in the text field. " + text[:66], 9)
            elif kind == "ended":
                self.mute()
        elif self.task is not None and source is self.task:
            if kind == "step":
                self.answered = self.answered or text.lower().startswith("answer")
                self.info(text, 600)
            elif kind == "thinking":
                self.info(text, 600)
            elif kind in ("replayed", "timing"):
                self.finished_note = text
            elif kind == "done":
                meter.finish()
                # Claude normally replies with Quicker's answer card; show the final text if it did not.
                if text and not self.answered:
                    self.show_answer(text)
                note = getattr(self, "finished_note", "")
                self.info(note if note.startswith("Done") else f"Done in {note}" if note else "Done", 5)
                self.finished_note = ""
            elif kind == "failed":
                meter.finish()
                self.info(text[:150] or "Stopped", 8)
            elif kind == "ended":
                self.task = None

    def tick(self):
        now = time.monotonic()
        if not self.isVisible():
            return
        state = meter.read()
        active = win32event.WaitForSingleObject(self.busy, 0) == 0
        running = active or bool(state and "end" not in state)
        self.bar_stop.setVisible(running)
        self.stop_btn.setVisible(running)
        self.keys.setVisible(not running and self.page == "composer")
        if self.compact:
            return
        if self.hold > now or self.mic:
            return
        if active and not (state and "end" not in state):
            # The daemon is busy, but not with a task from this panel: say so instead of "Working…".
            busy = "Your task is waiting: another app is using Quicker" if self.task else "Another app is using Quicker"
            if self.status.text() != busy or not self.status.isVisible():
                self.info(busy, 0)
        elif running and self.page == "composer":
            calls, limit = state["calls"], state["limit"]
            self.info(
                f"{state['last']}   ·   {int(time.time() - state['start'])}s   ·   {calls}/{limit} calls"
                + ("   ·   Halfway" if calls * 2 >= limit else ""),
                0,
            )
        elif self.status.isVisible():
            self.status.hide()
            self.fit()

    def set_pref(self, key, value):
        self.opts = control.preferences()
        self.opts[key] = value
        control.save(self.opts)
        self.refresh_settings()

    def refresh_settings(self):
        for key in ("speed", "pointer", "review", "model"):
            self.fields[key].setText(self.opts[key].title())
        for key in ("ink", "paper"):
            self.fields[key].setStyleSheet(
                f"background:{self.opts[key]};border:2px solid #67686D; border-radius:14px;padding:0;"
            )
        self.count.setText(str(self.opts["turns"]))
        self.refresh_destination()

    def setting_menu(self, key):
        popup(
            self.fields[key],
            [
                (v.title(), "check" if v == self.opts[key] else "", lambda x=v: self.set_pref(key, x))
                for v in control.CHOICES[key]
            ],
        )

    def step(self, direction):
        self.set_pref("turns", min(100, max(2, self.opts["turns"] + direction)))

    def color(self, key):
        value = QColorDialog.getColor(QColor(self.opts[key]), self, "Reply color")
        if value.isValid():
            self.set_pref(key, value.name())

    def reset(self):
        if self.reset_time < time.monotonic():
            self.reset_time = time.monotonic() + 5
            self.reset_btn.setText("Confirm reset")
            QTimer.singleShot(5100, lambda: self.reset_btn.setText("Reset preferences"))
            return
        self.opts = control.DEFAULTS.copy()
        control.save(self.opts)
        self.previous_text = ""
        self.entry.clear()
        self.refresh_destination()
        self.navigate("settings")
        self.info("Preferences and draft reset")

    def format(self, flavor):
        self.flavor = flavor
        self.code.setPlainText(mcp_config(flavor))
        for name, btn in self.formats.items():
            btn.setStyleSheet("background:#393B40" if name == flavor else "")

    def rules(self):
        control.HOME.mkdir(exist_ok=True, parents=True)
        path = control.HOME / "instructions.md"
        path.touch(exist_ok=True)
        subprocess.Popen(["notepad.exe", str(path)])

    def clear(self):
        def run():
            from q import send_with_autostart

            try:
                result = send_with_autostart("clear")
            except OSError as exc:
                result = str(exc)
            self.events.put((None, "notice", "Drawings cleared" if result == "ok" else result))

        background(run)

    def forget_tasks(self):
        from quicker import fastlane

        fastlane.save_skills({})
        self.info("Saved tasks cleared. Next runs ask Claude again.")

    def stop(self):
        self.mute()
        if self.task:
            self.task.set()  # ends the Claude Code process as well as Quicker's current batch
        control.stop()
        self.info("Stop requested for Quicker actions")

    def create_tray(self):
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip("Quicker")
        menu = QMenu(self)
        menu.addAction("Open Quicker", self.reveal)
        menu.addAction("Stop actions", self.stop)
        menu.addAction("Quit", self.quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.toggle() if reason == QSystemTrayIcon.ActivationReason.Trigger else None
        )
        self.tray.show()

    def hide_panel(self):
        if not self.preview:
            self.clock.stop()
        self.mute()
        self.hide()

    def reveal(self):
        if not self.isVisible():
            self.previous = USER.GetForegroundWindow()
        self.navigate("composer")
        self.collapse()
        self.opts = control.preferences()
        self.refresh_destination()
        self.show()
        if not self.preview:
            self.tick()
            self.clock.start(650)
        self.raise_()
        self.activateWindow()
        (self.quick if self.compact else self.entry).setFocus()
        self.fit()

    def toggle(self):
        if self.isVisible():
            self.hide_panel()
        else:
            self.reveal()

    def closeEvent(self, event):
        self.hide_panel()
        event.ignore()

    def quit(self):
        self.mute()
        if self.tray:
            self.tray.hide()
        QApplication.quit()


def main():
    mutex = win32event.CreateMutex(None, False, MUTEX)
    if win32api.GetLastError() == 183:
        event = win32event.CreateEvent(None, False, False, WAKE)
        win32event.SetEvent(event)
        return
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    panel = Panel()
    app.aboutToQuit.connect(panel.mute)
    panel.reveal()
    app.exec()
    mutex.Close()
