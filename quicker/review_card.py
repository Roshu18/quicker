"""A one-shot local approval. Closing or timing out always declines."""

import time
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QDialog, QPlainTextEdit, QVBoxLayout, QApplication
from quicker.panel import block, row, picture, label
from quicker.panel_art import Action, QSS, icon
from quicker.review import ALLOW_ALWAYS


class ReviewCard(QDialog):
    def __init__(self, title, command):
        super().__init__(
            None, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setWindowTitle("Quicker · Review")
        self.setWindowIcon(icon("sprout", size=32))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(QSS)
        self.setFixedWidth(min(436, QApplication.primaryScreen().availableGeometry().width() - 20))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sheet, body = block("sheet", 20, 14)
        outer.addWidget(sheet)
        head = row()
        head.addWidget(picture("sprout", 30))
        head.addWidget(label("Review action", "title"))
        head.addStretch()
        head.addWidget(Action("", self.reject, "close", "Cancel", "circle"))
        body.addLayout(head)
        reason = label(title)
        reason.setWordWrap(True)
        body.addWidget(reason)
        code = QPlainTextEdit()
        code.setObjectName("code")
        code.setPlainText(command)
        code.setReadOnly(True)
        code.setFixedHeight(min(188, 56 + 20 * (len(command) // 38 + command.count("\n"))))
        body.addWidget(code)
        actions = row()
        cancel = Action("Cancel", self.reject, kind="subtle")
        cancel.setFocus()
        actions.addWidget(cancel)
        actions.addStretch()
        self.always = Action("Allow always", self.approve_always, kind="subtle")
        self.always.setToolTip("Stop asking. Turn reviews back on in the panel: Settings → Review.")
        self.always.setEnabled(False)
        actions.addWidget(self.always)
        self.allow = Action("Allow once  ·  3", self.approve, kind="primary")
        self.allow.setFixedWidth(145)
        self.allow.setEnabled(False)
        actions.addWidget(self.allow)
        body.addLayout(actions)
        self.deadline = time.monotonic() + 3
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_countdown)
        self.timer.start(100)
        QTimer.singleShot(90000, self.reject)

    def update_countdown(self):
        remaining = self.deadline - time.monotonic()
        if remaining > 0:
            self.allow.setText(f"Allow once  ·  {int(remaining) + 1}")
        else:
            self.timer.stop()
            self.allow.setEnabled(True)
            self.always.setEnabled(True)
            self.allow.setText("Allow once")

    def approve(self):
        if time.monotonic() >= self.deadline:
            self.accept()

    def approve_always(self):
        if time.monotonic() >= self.deadline:
            self.done(ALLOW_ALWAYS)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
            event.ignore()
            return
        super().keyPressEvent(event)


def ask(title, command):
    _app = QApplication.instance() or QApplication([])
    card = ReviewCard(title, command)
    result = card.exec()
    if result == ALLOW_ALWAYS:
        return ALLOW_ALWAYS
    return 0 if result == QDialog.DialogCode.Accepted else 1
