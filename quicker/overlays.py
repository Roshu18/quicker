"""One lazy Tk host, isolated from the daemon's COM apartment."""

import json
import queue
import subprocess
import sys
import threading
from pathlib import Path

from quicker import control

host = None
replies = None


def reader(pipe, inbox):
    for line in pipe:
        inbox.put(line.strip())
    inbox.put("overlay host closed")


def show(kind, coords=(), text=""):
    global host, replies
    if kind == "clear" and (not host or host.poll() is not None):
        return ""
    if not host or host.poll() is not None:
        host = subprocess.Popen(
            [sys.executable, "-m", "quicker.overlays"],
            cwd=Path(__file__).resolve().parents[1],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        replies = queue.Queue()
        threading.Thread(target=reader, args=(host.stdout, replies), daemon=True).start()
    payload = [kind, coords, text, control.option("ink"), control.option("paper")]
    host.stdin.write(json.dumps(payload) + "\n")
    host.stdin.flush()
    try:
        result = replies.get(timeout=5)
    except queue.Empty:
        host.kill()
        raise TimeoutError("overlay did not respond") from None
    if result != "ok":
        raise RuntimeError(result)
    if kind == "clear":
        host.stdin.close()
        host = None
    return ""


def serve():
    import tkinter as tk
    import ctypes
    from quicker import style as s

    ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    root.withdraw()
    drawings = {}
    inbox = queue.Queue()
    transparent = "#010302"

    def remove(win):
        drawings.pop(win, None)
        win.destroy()

    def render(kind, coords, text, ink, paper):
        for win, previous in list(drawings.items()):
            if kind == "clear" or (kind == previous == "answer"):
                remove(win)
        if kind == "clear":
            return
        if len(drawings) >= 20:
            remove(next(iter(drawings)))
        note = kind in ("answer", "note")
        if note and not text.strip():
            raise ValueError("provide reply text")
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        x, y = coords[:2] or (sw - 428, sh - 240)
        if note:
            w = min(398 if kind == "answer" else 320, sw - 20)
            h = min(
                348, sh - 100, 66 + 23 * sum(1 + len(line) // max(1, (w - 40) // 9) for line in text.split("\n"))
            )
            if kind == "answer":
                x, y = sw - w - 26, sh - h - 78
        elif kind == "highlight":
            w, h = coords[2] + 32, coords[3] + 32
            x, y = x - 16, y - 16
        elif kind == "circle":
            w, h, x, y = 92, 92, x - 46, y - 46
        else:
            w, h = 108, 82
            dx, dy = (94 if x > 110 else 14), (68 if y > 88 else 14)
            x, y = x - dx, y - dy
        if note and x >= 0 and y >= 0:
            x, y = min(x, sw - w - 4), min(y, sh - h - 4)
        win = tk.Toplevel(root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.geometry(f"{w}x{h}+{x}+{y}")
        if not note:
            win.attributes("-transparentcolor", transparent)
        bg = paper if note else transparent
        c = tk.Canvas(win, width=w, height=h, bg=bg, highlightthickness=0)
        c.pack()
        if note:
            s.card(c, 1, 1, w - 2, h - 2, 14, paper, outline=s.EDGE)
            s.logo(c, 45, 12, 20)
            c.create_text(
                74, 22, text="Quicker" if kind == "answer" else "Note", anchor="w", fill=ink, font=s.font(14, True)
            )
            c.create_line(19, 41, w - 19, 41, fill=s.EDGE)
            body = tk.Text(
                win,
                wrap="word",
                bg=paper,
                fg=ink,
                font=s.font(16),
                spacing2=3,
                relief="flat",
                highlightthickness=0,
                selectbackground=s.SURFACE,
                selectforeground="white",
            )
            body.insert("1.0", text)
            body.config(state="disabled")
            body.place(x=19, y=46, width=w - 42, height=h - 56)
            bar = tk.Scrollbar(win, command=body.yview, width=10)

            def scroll(a, b):
                bar.set(a, b)
                if float(a) > 0 or float(b) < 1:
                    bar.place(x=w - 16, y=46, height=h - 60)
                else:
                    bar.place_forget()

            body.config(yscrollcommand=scroll)
            s.draggable(c, win)
        else:
            for color, width in [(s.BASE, 8), (s.ACCENT, 4)]:
                if kind == "point":
                    c.create_line(
                        w - dx,
                        h - dy,
                        dx,
                        dy,
                        arrow="last",
                        arrowshape=(16, 20, 5),
                        width=width,
                        fill=color,
                        capstyle="round",
                    )
                elif kind == "circle":
                    c.create_oval(16, 16, w - 16, h - 16, outline=color, width=width)
                else:
                    c.create_rectangle(16, 16, w - 16, h - 16, outline=color, width=width)
        s.button(
            c,
            9 if note else 1,
            9 if note else 1,
            24,
            24,
            "×",
            lambda: remove(win),
            paper if note else s.BASE,
            ink if note else s.INK,
            16,
        )
        s.round_window(win, w, h, 14 if note else 1, passive=True)
        drawings[win] = kind
        win.deiconify()

    def pump():
        while not inbox.empty():
            line = inbox.get()
            if line == "overlay host closed":
                root.destroy()
                return
            try:
                render(*json.loads(line))
                print("ok", flush=True)
            except Exception as exc:
                print(str(exc).replace("\n", " "), flush=True)
        root.after(65, pump)

    threading.Thread(target=reader, args=(sys.stdin, inbox), daemon=True).start()
    pump()
    root.mainloop()


if __name__ == "__main__":
    serve()
