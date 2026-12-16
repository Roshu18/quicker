"""Shared drawing primitives for the Quicker panel and desktop notes."""

from PIL import Image, ImageDraw, ImageTk
import win32gui
import win32con

INK = "#F6F3ED"
SOFT = "#B5B3B1"
ACCENT = "#9ADABC"
SURFACE = "#363739"
PAPER = "#202123"
BASE = "#18191B"
ROSE = "#64372B"
EDGE = "#454648"


def font(size=14, bold=False):
    return ("Segoe UI Semibold" if bold else "Segoe UI", -size)


def card(c, x, y, w, h, radius, color, **kwargs):
    r = min(radius, w / 2, h / 2)
    coords = [
        x + r,
        y,
        x + w - r,
        y,
        x + w,
        y,
        x + w,
        y + r,
        x + w,
        y + h - r,
        x + w,
        y + h,
        x + w - r,
        y + h,
        x + r,
        y + h,
        x,
        y + h,
        x,
        y + h - r,
        x,
        y + r,
        x,
        y,
    ]
    return c.create_polygon(*coords, smooth=True, splinesteps=24, fill=color, **kwargs)


def logo(c, x, y, size=22):
    image = Image.new("RGBA", (96, 96))
    draw = ImageDraw.Draw(image)
    draw.ellipse((27, 6, 47, 28), fill=ACCENT)
    draw.ellipse((45, 2, 69, 26), fill="#BEECB7")
    draw.rounded_rectangle((8, 26, 88, 88),radius=29,fill="#F7F5EE")
    for left in (31, 59):
        draw.ellipse((left, 49, left+7, 60),fill=BASE)
    draw.arc((41, 57, 55, 69),0,180,fill=BASE,width=3)
    c.mark = ImageTk.PhotoImage(image.resize((size, size), Image.Resampling.LANCZOS))
    c.create_image(x, y, anchor="nw", image=c.mark)


def frame_handle(win):
    return win32gui.GetParent(win.winfo_id()) or win.winfo_id()


def round_window(win, w, h, radius=22, passive=False):
    win.update_idletasks()
    hwnd = frame_handle(win)
    if passive:
        flags = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
        win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, flags | 0x08000000 | win32con.WS_EX_TOOLWINDOW)
    win32gui.SetWindowRgn(hwnd, win32gui.CreateRoundRectRgn(0, 0, w + 1, h + 1, radius * 2, radius * 2), True)


def button(c, x, y, w, h, text, fn, bg=SURFACE, fg=INK, size=13):
    tag = "b" + str(len(c.find_all()))
    face = card(c, x, y, w, h, 7, bg, tags=tag)
    label = c.create_text(x + w / 2, y + h / 2 - 1, text=text, font=font(size, True), fill=fg, tags=tag)

    def hover(inside):
        c.config(cursor="hand2" if inside else "")
        c.itemconfig(face, outline=SOFT if inside else "", width=1)

    c.tag_bind(tag, "<Enter>", lambda e: hover(True))
    c.tag_bind(tag, "<Leave>", lambda e: hover(False))
    c.tag_bind(tag, "<Button-1>", lambda e: fn())
    return face, label


def draggable(c, win, limit_y=None):
    def grab(e):
        c.offset = (e.x_root - win.winfo_x(), e.y_root - win.winfo_y())

    def move(e):
        if not hasattr(c, "offset"):
            return
        x, y = e.x_root - c.offset[0], e.y_root - c.offset[1]
        if limit_y is not None:
            x = min(max(0, x), max(0, win.winfo_screenwidth() - win.winfo_width()))
            y = min(max(0, y), limit_y)
        win.geometry(f"+{x}+{y}")

    c.bind("<Button-1>", grab, add="+")
    c.bind("<B1-Motion>", move)
