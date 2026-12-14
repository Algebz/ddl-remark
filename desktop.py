"""Tk desktop client. Widget dimensions are expressed in 96-dpi units."""

from __future__ import annotations

import json
import os
import sqlite3
import tkinter as tk
import traceback
from datetime import timedelta
from tkinter import font, messagebox, ttk

from board import Board
from planner import (
    DATA,
    FULL,
    GRAY,
    HOME,
    LIMIT,
    MIN,
    STOPS,
    WEEK,
    beijing,
    blend,
    clock_time,
    duration,
    effort,
    paint,
    visible,
)

BG = "#F3F5FA"
WHITE = "#FFFFFF"
INK = "#172746"
MID = "#536481"
MUTED = "#63738D"
LINE = "#DFE5EF"
BLUE = "#315AD2"
RED = "#C82F43"
GREEN = "#137559"
DAYS = "一二三四五六日"


def create_root():
    if os.name == "nt":
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()
    root = tk.Tk()
    root.withdraw()
    root.title("七天计划")
    if os.name == "nt" and (HOME / "plan.ico").exists():
        root.iconbitmap(default=str(HOME / "plan.ico"))
    return root


def box(c, x, y, w, h, fill, r=0, **kw):
    if not r:
        return c.create_rectangle(x, y, x + w, y + h, fill=fill, outline="", **kw)
    r = min(r, w / 2, h / 2)
    pts = (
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
    )
    return c.create_polygon(*pts, smooth=True, splinesteps=20, fill=fill, outline="", **kw)


def clipped(s, f, width):
    if f.measure(s) <= width:
        return s
    lo, hi = 0, len(s)
    while hi > lo + 1:
        mid = (hi + lo) // 2
        if f.measure(s[:mid] + "…") <= width:
            lo = mid
        else:
            hi = mid
    return s[:lo] + "…"


class App:
    def __init__(self, root, db, clock=beijing, data=DATA):
        self.root, self.db, self.clock = root, db, clock
        self.state = data / "state.json"
        self.now = clock()
        self.scale = round(root.winfo_fpixels("1i") / 96, 2)
        self.fonts = {}
        self.board = False
        self.editor = None
        self.offset = 0
        self.boxes = []
        self.rows = []
        self.timer = None
        self.last_deleted = None
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.report_callback_exception = self.on_error
        p = self.px
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(
            "Vertical.TScrollbar",
            gripcount=0,
            background="#C4CEDE",
            troughcolor=BG,
            bordercolor=BG,
            lightcolor=BG,
            darkcolor=BG,
            arrowsize=p(12),
            arrowcolor=MID,
        )
        style.configure(
            "TCombobox",
            padding=p(6),
            bordercolor="#BDCADF",
            lightcolor=WHITE,
            darkcolor=WHITE,
            background=WHITE,
            fieldbackground=WHITE,
            arrowsize=p(15),
        )
        style.map(
            "TCombobox", fieldbackground=[("readonly", WHITE)], foreground=[("readonly", INK)]
        )
        root.option_add("*TCombobox*Listbox.font", self.font(14))
        top = tk.Frame(root, bg=WHITE)
        top.pack(fill="x")
        logo = self.canvas(top, WHITE, width=p(39), height=p(39))
        logo.pack(side="left", padx=(p(24), p(12)), pady=p(21))
        self.logo(logo, 0, 0, p(39))
        left = tk.Frame(top, bg=WHITE)
        left.pack(side="left")
        self.label(left, "七天计划", 22, INK, True).pack(anchor="w")
        self.date = self.label(left, "", 12, MUTED)
        self.date.pack(anchor="w", pady=(p(2), 0))
        self.add_button = self.button(top, "＋ 新建任务", self.edit, True)
        self.add_button.pack(side="right", padx=(p(16), p(24)))
        tabs = tk.Frame(top, bg="#EAF0FA", padx=p(3), pady=p(3))
        tabs.pack(side="right")
        self.tabs = []
        for i, name in enumerate(("任务清单", "紧迫方块")):
            b = self.button(tabs, name, lambda i=i: self.switch(i), small=True)
            b.pack(side="left")
            self.tabs.append(b)
        tk.Frame(root, bg=LINE, height=p(1)).pack(fill="x")
        self.rail = self.canvas(root, BG, height=p(60))
        self.rail.pack(fill="x", padx=p(24))
        self.rail.bind("<Configure>", lambda e: self.draw_rail())
        footer = tk.Frame(root, bg=BG)
        footer.pack(side="bottom", fill="x", padx=p(24), pady=p(13))
        self.hint = self.label(footer, "双击编辑    ·    右键完成或删除", 12, MID)
        self.hint.pack(side="left", expand=True, fill="x")
        self.note = self.label(footer, "自动保存在本机", 12, MUTED)
        self.counter = self.label(footer, "", 12, BLUE, True)
        self.counter.pack(side="right", padx=(p(12), 0))
        self.note.pack(side="right")
        self.undo_button = tk.Button(
            footer,
            text="撤销删除",
            font=self.font(12, True),
            bd=0,
            bg=BG,
            fg=BLUE,
            cursor="hand2",
            command=self.undo,
        )
        self.head = self.canvas(root, WHITE, height=p(38))
        self.panel = tk.Frame(root, bg=BG)
        self.panel.pack(fill="both", expand=True, padx=(p(24), p(8)))
        self.scrollbar = ttk.Scrollbar(self.panel, orient="vertical", command=self.scroll)
        self.scrollbar.pack(side="right", fill="y", padx=(p(4), 0))
        self.body = self.canvas(self.panel, WHITE)
        self.body.pack(fill="both", expand=True)
        self.body.bind("<Configure>", lambda e: self.draw())
        self.body.bind("<MouseWheel>", self.wheel)
        self.menu = tk.Menu(root, tearoff=False, font=self.font(14))
        self.body.bind("<Button-3>", self.popup)
        self.body.bind("<Double-Button-1>", self.double_click)
        self.graph = Board(self)
        self.body.bind(
            "<Button-4>",
            lambda e: self.graph.zoom(e, 1) if self.board else self.scroll("scroll", -1, "units"),
        )
        self.body.bind(
            "<Button-5>",
            lambda e: self.graph.zoom(e, -1) if self.board else self.scroll("scroll", 1, "units"),
        )
        root.bind("<Control-n>", lambda e: self.edit())
        self.place()
        self.switch(0)
        root.deiconify()
        self.tick()

    def px(self, value):
        return round(value * self.scale)

    def font(self, size, bold=False):
        key = (size, bold)
        if key not in self.fonts:
            self.fonts[key] = font.Font(
                root=self.root,
                family="Microsoft YaHei UI",
                size=-self.px(size),
                weight="bold" if bold else "normal",
            )
        return self.fonts[key]

    @staticmethod
    def canvas(parent, bg, **kw):
        return tk.Canvas(parent, bg=bg, bd=0, highlightthickness=0, **kw)

    def label(self, parent, text, size=14, color=INK, bold=False):
        return tk.Label(
            parent,
            text=text,
            bg=parent["bg"],
            fg=color,
            font=self.font(size, bold),
            anchor="w",
            padx=0,
            pady=0,
            bd=0,
        )

    def button(self, parent, text, command, accent=False, small=False):
        bg, fg = (BLUE, WHITE) if accent else ("#EAF0FA", MID)
        return tk.Button(
            parent,
            text=text,
            command=command,
            font=self.font(13 if small else 14, True),
            fg=fg,
            bg=bg,
            activeforeground=fg,
            activebackground="#2549BC" if accent else "#DBE4F7",
            relief="flat",
            overrelief="flat",
            bd=0,
            highlightthickness=0,
            cursor="hand2",
            padx=self.px(14 if small else 17),
            pady=self.px(6 if small else 9),
        )

    def txt(self, c, x, y, text, size=14, color=INK, bold=False, anchor="w", **kw):
        return c.create_text(
            x, y, text=text, fill=color, font=self.font(size, bold), anchor=anchor, **kw
        )

    @staticmethod
    def logo(c, x, y, d):
        box(c, x, y, d, d, INK, d * 0.21)
        box(c, x + 0.12 * d, y + 0.12 * d, 0.36 * d, 0.36 * d, "#FF6B73", d * 0.07)
        box(c, x + 0.56 * d, y + 0.17 * d, 0.31 * d, 0.31 * d, "#AB94FF", d * 0.06)
        box(c, x + 0.18 * d, y + 0.56 * d, 0.30 * d, 0.31 * d, "#659CFF", d * 0.06)
        c.create_line(
            x + 0.57 * d,
            y + 0.70 * d,
            x + 0.68 * d,
            y + 0.81 * d,
            x + 0.87 * d,
            y + 0.59 * d,
            fill=WHITE,
            width=max(1, d * 0.066),
            capstyle="round",
            joinstyle="round",
        )

    def place(self):
        root, p = self.root, self.px
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.minsize(min(p(680), sw - p(20)), min(p(400), sh - p(100)))
        w, h = min(p(836), sw - p(38)), min(p(610), sh - p(104))
        x, y = (sw - w) // 2, max(0, (sh - h - p(50)) // 2)
        try:
            st = json.loads(self.state.read_text(encoding="utf-8"))
            a, b = int(st["x"]), int(st["y"])
            if 0 <= a <= sw - w and 0 <= b <= sh - h - p(32):
                x, y = a, b
        except (KeyError, OSError, ValueError, TypeError):
            pass
        root.geometry(f"{w}x{h}+{x}+{y}")

    def close(self):
        if self.timer:
            self.root.after_cancel(self.timer)
        try:
            self.state.write_text(
                json.dumps({"x": self.root.winfo_x(), "y": self.root.winfo_y()}), encoding="utf-8"
            )
        except OSError:
            pass
        self.root.destroy()

    def on_error(self, typ, val, tb):
        try:
            (self.state.parent / "error.log").write_text(
                "".join(traceback.format_exception(typ, val, tb)), encoding="utf-8"
            )
        except OSError:
            pass
        messagebox.showerror("七天计划", f"操作没有完成：{val}", parent=self.root)

    def tick(self):
        try:
            if (
                self.now != self.clock()
                or self.version != self.db.conn.execute("PRAGMA data_version").fetchone()
            ):
                self.refresh()
        finally:
            self.timer = self.root.after(1000, self.tick)

    def switch(self, i):
        self.board = bool(i)
        for j, b in enumerate(self.tabs):
            b.config(bg=WHITE if i == j else "#EAF0FA", fg=BLUE if i == j else MID)
        self.offset = 0
        self.head.pack_forget()
        self.graph.switch()
        if self.board:
            self.scrollbar.pack_forget()
            self.panel.config(padx=0)
            self.panel.pack_configure(padx=self.px(24))
        else:
            self.panel.pack_configure(padx=(self.px(24), self.px(8)))
            self.scrollbar.pack(before=self.body, side="right", fill="y", padx=(self.px(4), 0))
            self.head.pack(before=self.panel, fill="x", padx=self.px(24))
        self.body.config(bg=BG if self.board else WHITE)
        self.refresh()

    def refresh(self, focus=None):
        self.now = self.clock()
        if self.editor:
            self.editor.refresh_dates(self.now)
        self.version = self.db.conn.execute("PRAGMA data_version").fetchone()
        self.rows = self.db.rows()
        full = len(self.rows) >= LIMIT
        self.counter.config(text=f"{len(self.rows)} / {LIMIT}", fg=RED if full else BLUE)
        self.add_button.config(text="已满 30 项" if full else "＋ 新建任务")
        self.items = visible(self.rows, self.board)
        self.date.config(
            text=f"{self.now:%m月%d日}  周{DAYS[self.now.weekday()]}   ·   北京时间 {self.now:%H:%M}"
        )
        self.draw_rail()
        self.draw(focus)

    def draw_rail(self):
        c, p = self.rail, self.px
        c.delete("all")
        y = p(30)
        done = sum(t.done for t in self.rows)
        late = sum(t.late(self.now) for t in self.rows)
        x = 0
        for title, count, color in [
            ("待办", len(self.rows) - done, BLUE),
            ("超时", late, RED),
            ("已完成", done, GREEN),
        ]:
            self.txt(c, x, y, title, 13, MID)
            x += self.font(13).measure(title) + p(8)
            self.txt(c, x, y, str(count), 17, color, True)
            x += self.font(17, True).measure(str(count)) + p(22)
        if not self.board:
            self.txt(c, c.winfo_width() - p(2), y, "按预计完成时间排序", 12, MUTED, anchor="e")
        else:
            x = c.winfo_width() - p(234)
            self.txt(c, x, y, "临近", 12, MID)
            for i, col in enumerate(STOPS):
                box(c, x + p(34 + 18 * i), y - p(5), p(16), p(10), col, p(2))
            self.txt(c, x + p(130), y, "宽裕", 12, MID)
            box(c, x + p(181), y - p(5), p(11), p(11), GRAY, p(3))
            self.txt(c, x + p(199), y, "超时", 12, MID)

    def scroll(self, action, amount, unit=None):
        if action == "moveto":
            self.offset = round(float(amount) * self.total)
        else:
            self.offset += int(amount) * (
                self.body.winfo_height() if unit == "pages" else self.px(49)
            )
        self.draw()

    def wheel(self, event):
        if event.delta and self.board:
            self.graph.zoom(event, event.delta)
            return
        if event.delta:
            self.scroll(
                "scroll", (-1 if event.delta > 0 else 1) * max(1, abs(event.delta) // 120), "units"
            )

    def draw(self, focus=None):
        c, p = self.body, self.px
        w, h = c.winfo_width(), c.winfo_height()
        c.delete("all")
        self.head.delete("all")
        self.boxes = []
        if w < p(200) or h < 1:
            return
        if self.board:
            self.graph.draw(w, h)
            return
        step = p(61)
        self.columns = p(54), w - p(398), w - p(247), w - p(90)
        for x, title in zip(self.columns, ("任务", "预计开始", "预计完成", "用时")):
            self.txt(self.head, x, p(19), title, 12, MUTED, True)
        box(self.head, 0, p(37), w, p(1), LINE)
        self.total = max(h, len(self.items) * step)
        if focus:
            for index, t in enumerate(self.items):
                if t.id == focus:
                    self.offset = index * step
                    break
        self.offset = min(max(0, self.offset), self.total - h)
        self.scrollbar.set(self.offset / self.total, (self.offset + h) / self.total)
        if not self.items:
            self.empty(w, h)
            return
        for i in range(self.offset // step, min(len(self.items), (self.offset + h) // step + 1)):
            self.draw_row(self.items[i], i * step - self.offset, w, step)

    def draw_tile(self, t, x, y, d):
        c, p = self.body, self.px
        color = paint(t, self.now)[1]
        self.boxes.append((x, y, x + d, y + d, t))
        box(c, x, y, d, d, color, min(p(14), d * 0.10))
        m = int((t.end - self.now) / MIN)
        status = (
            "已超时"
            if m <= 0
            else ("剩 " + duration(m) if m < 1440 else f"剩 {m // 1440} 天 {m % 1440 // 60} 小时")
        )
        if d < p(46):
            # At extreme zoom-out the hover strip carries the detailed label.
            if d >= p(24):
                self.txt(
                    c,
                    x + d / 2,
                    y + d / 2,
                    clipped(t.name, self.font(10, True), d - p(4)),
                    10,
                    WHITE,
                    True,
                    "center",
                )
            return
        if d < p(97):
            size = max(9, min(12, round(d / self.scale * 0.156)))
            h, mins = divmod(t.minutes, 60)
            cost = f"{h}时{mins}分" if h and mins else f"{h}小时" if h else f"{mins}分"
            for ypos, s, bold in (
                (0.18, t.name, True),
                (0.42, t.end.strftime("%m/%d"), False),
                (0.61, t.end.strftime("%H:%M"), True),
                (0.83, cost, False),
            ):
                self.txt(
                    c,
                    x + d / 2,
                    y + ypos * d,
                    clipped(s, self.font(size, bold), d - p(5)),
                    size,
                    WHITE,
                    bold,
                    "center",
                )
            return
        width = d / self.scale
        pad = round(0.085 * d)
        left = x + pad
        usable = d - 2 * pad
        size = min(20, max(13, round(width * 0.112)))
        small = max(10, min(14, round(width * 0.086)))
        f = self.font(size, True)
        title = clipped(t.name, f, usable)
        if title != t.name and width >= 111:
            n = max(1, len(title) - 1)
            title = t.name[:n] + "\n" + clipped(t.name[n:], f, usable)
        self.txt(c, left, y + round(d * 0.42), title, size, WHITE, True)
        icon = width >= 150
        top = y + round(d * 0.135)
        if icon:
            cx = left + p(6)
            c.create_oval(cx - p(6), top - p(6), cx + p(6), top + p(6), outline=WHITE, width=p(1.2))
            c.create_line(cx, top - p(4), cx, top, cx + p(3), top + p(2), fill=WHITE, width=p(1.2))
        indent = p(19) if icon else 0
        self.txt(
            c, left + indent, top, clipped(status, self.font(small), usable - indent), small, WHITE
        )
        box(c, left, y + round(d * 0.63), usable, p(1), blend(color, WHITE, 0.30))
        due = t.end.strftime("%m/%d %H:%M") + (" 截止" if width >= 145 else "")
        self.txt(c, left, y + round(d * 0.75), due, small, WHITE, True)
        elapsed = ("用时  " if width >= 128 else "") + duration(t.minutes)
        self.txt(
            c, left, y + round(d * 0.90), clipped(elapsed, self.font(small), usable), small, WHITE
        )

    def empty(self, w, h):
        c, p = self.body, self.px
        x, y = w // 2, h // 2
        for dx, dy, d, color in (
            (-36, -28, 23, "#F77F86"),
            (-6, -36, 32, "#8170D6"),
            (33, -25, 19, "#5186ED"),
        ):
            box(c, x + p(dx - d / 2), y + p(dy - d / 2), p(d), p(d), color, p(5))
        title = "待办都完成了" if self.rows else "还没有任务"
        self.txt(c, x, y + p(11), title, 18, INK, True, "center")
        self.txt(
            c,
            x,
            y + p(44),
            "点击「新建任务」或按 Ctrl + N，安排接下来七天。",
            13,
            MUTED,
            anchor="center",
        )

    def draw_row(self, t, y, w, h):
        c, p = self.body, self.px
        cy = y + h // 2
        a, b, d, u = self.columns
        color = MUTED if t.done else INK
        self.boxes.append((0, y, w, y + h, t))
        box(c, 0, y + h - p(1), w, p(1), LINE)
        if t.done:
            c.create_oval(p(17), cy - p(10), p(37), cy + p(10), outline="", fill=GREEN)
            c.create_line(
                p(22),
                cy,
                p(26),
                cy + p(4),
                p(32),
                cy - p(4),
                fill=WHITE,
                width=p(2),
                capstyle="round",
                joinstyle="round",
                tags="check",
            )
        elif t.late(self.now):
            c.create_oval(p(16), cy - p(11), p(38), cy + p(11), outline="", fill="#FFE3E7")
            self.txt(c, p(27), cy, "!", 17, RED, True, "center")
        else:
            c.create_oval(p(18), cy - p(9), p(36), cy + p(9), outline="#BBC8DC", width=p(1.5))
        self.txt(c, a, cy, clipped(t.name, self.font(15, True), b - a - p(15)), 15, color, True)
        for x, dt in ((b, t.start), (d, t.end)):
            self.txt(
                c,
                x,
                cy,
                dt.strftime("%m/%d  %H:%M"),
                14,
                RED if t.late(self.now) and x == d else color,
                x == d,
            )
        self.txt(c, u, cy, clipped(duration(t.minutes), self.font(13), w - u - p(4)), 13, MID)

    def hit(self, event):
        for left, top, right, bottom, t in self.boxes:
            if left <= event.x < right and top <= event.y < bottom:
                return t
        return None

    def double_click(self, event):
        task = self.hit(event)
        if task:
            self.edit(task)

    def popup(self, event):
        t = self.hit(event)
        if not t:
            return
        menu = self.menu
        menu.delete(0, "end")
        menu.add_command(label="恢复待办" if t.done else "标记完成", command=lambda: self.toggle(t))
        menu.add_command(label="编辑任务", command=lambda: self.edit(t))
        menu.add_separator()
        menu.add_command(label="删除任务", command=lambda: self.delete(t))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def toggle(self, t):
        try:
            self.db.complete(t, not t.done)
        except ValueError as exc:
            self.note.config(text=str(exc))
        self.refresh()

    def delete(self, t):
        try:
            self.db.delete(t)
        except ValueError as exc:
            self.note.config(text=str(exc))
        else:
            self.last_deleted = t
            self.note.config(text="已删除 1 项")
            self.undo_button.pack(side="right", padx=self.px(12))
        self.refresh()

    def edit(self, task=None):
        if not task and len(self.rows) >= LIMIT:
            self.note.config(text=FULL)
            return
        if self.editor is None:
            self.editor = Editor(self, task)

    def undo(self):
        if self.last_deleted:
            try:
                self.db.restore(self.last_deleted)
            except ValueError as exc:
                self.note.config(text=str(exc))
                self.refresh()
                return
            self.refresh(self.last_deleted.id)
            self.last_deleted = None
            self.undo_button.pack_forget()
            self.note.config(text="自动保存在本机")


class Editor:
    def __init__(self, app, task):
        self.app, self.task = app, task
        now = app.clock()
        p = app.px
        win = self.win = tk.Toplevel(app.root, bg=WHITE)
        win.withdraw()
        win.title("编辑任务" if task else "新建任务")
        win.transient(app.root)
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", self.cancel)
        win.bind("<Escape>", lambda e: self.cancel())
        win.bind("<Return>", lambda e: self.save())
        main = tk.Frame(win, bg=WHITE, padx=p(25), pady=p(22))
        main.pack(fill="both", expand=True)
        app.label(main, win.title(), 20, INK, True).pack(fill="x")
        self.range_label = app.label(main, "", 12, MUTED)
        self.range_label.pack(fill="x", pady=(p(4), p(18)))
        app.label(main, "任务名称", 13, INK, True).pack(fill="x")
        border = tk.Frame(main, bg="#BDCADF", padx=p(1), pady=p(1))
        border.pack(fill="x", pady=(p(6), p(17)))
        pad = tk.Frame(border, bg=WHITE, padx=p(9), pady=p(8))
        pad.pack(fill="x")
        self.name = tk.Entry(pad, width=32, font=app.font(15), fg=INK, bd=0, relief="flat")
        self.name.pack(fill="x")
        start = task.start if task else now
        end = task.end if task else now + 60 * MIN
        self.default_start = None if task else start
        self.default_end = None if task else end
        if task:
            self.name.insert(0, task.name)
        times = [f"{h:02}:{m:02}" for h in range(24) for m in (0, 15, 30, 45)]

        def picker(label, dt):
            row = tk.Frame(main, bg=WHITE)
            row.pack(fill="x", pady=(0, p(13)))
            app.label(row, label, 13, INK, True).pack(side="left", padx=(0, p(18)))
            date = ttk.Combobox(row, state="readonly", width=12, height=9, font=app.font(14))
            date.pack(side="left", padx=(0, p(10)), expand=True, fill="x")
            time = ttk.Combobox(row, values=times, width=7, height=9, font=app.font(14))
            time.set(dt.strftime("%H:%M"))
            time.pack(side="left")
            for control in (date, time):
                control.bind("<MouseWheel>", lambda e: "break")
            return date, time

        self.start_day, self.start_time = picker("预计开始", start)
        self.end_day, self.end_time = picker("预计完成", end)
        self.refresh_dates(now, start.date(), end.date())
        row = tk.Frame(main, bg=WHITE)
        row.pack(fill="x")
        app.label(row, "任务用时", 13, INK, True).pack(side="left", padx=(0, p(18)))
        self.length = ttk.Combobox(
            row, values=("15", "30", "45", "60", "90", "120"), width=7, font=app.font(14)
        )
        self.length.set(str(task.minutes) if task else "60")
        self.length.pack(side="left")
        self.length.bind("<MouseWheel>", lambda e: "break")
        app.label(row, "分钟，或填 1:30", 12, MID).pack(side="left", padx=p(9))
        app.label(main, "时间可直接键入，精确到分钟。用时可以单独填写。", 12, MUTED).pack(
            fill="x", pady=(p(13), 0)
        )
        self.error = tk.StringVar(win)
        err = app.label(main, "", 12, RED)
        err.config(textvariable=self.error, wraplength=p(360), justify="left")
        err.pack(fill="x", pady=p(8))
        actions = tk.Frame(main, bg=WHITE)
        actions.pack(fill="x")
        self.save_button = app.button(actions, "保存任务", self.save, True)
        self.save_button.pack(side="right")
        app.button(actions, "取消", self.cancel).pack(side="right", padx=p(10))
        win.update_idletasks()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        root = app.root
        x = root.winfo_rootx() + (root.winfo_width() - w) // 2
        y = root.winfo_rooty() + (root.winfo_height() - h) // 2
        win.geometry(
            f"+{max(0, min(x, root.winfo_screenwidth() - w - p(12)))}+{max(0, min(y, root.winfo_screenheight() - h - p(90)))}"
        )
        win.deiconify()
        win.grab_set()
        self.name.focus_set()

    def _roll_date(self, picker, time, default, new):
        day = self.days[picker.current()]
        # Preserve explicit dates and even partially typed times without parsing them.
        if default and day == default.date() and time.get() == default.strftime("%H:%M"):
            time.set(new.strftime("%H:%M"))
            return new.date(), new
        return day, None

    def refresh_dates(self, now, start=None, end=None):
        self.range_label.config(text=f"北京时间   {now:%m/%d %H:%M}  —  {now + WEEK:%m/%d %H:%M}")
        today = now.date()
        if start is None:
            if today == self.today:
                return
            start, self.default_start = self._roll_date(
                self.start_day, self.start_time, self.default_start, now
            )
            end, self.default_end = self._roll_date(
                self.end_day, self.end_time, self.default_end, now + 60 * MIN
            )
        self.today = today
        self.days = sorted({today + timedelta(days=i) for i in range(8)} | {start, end})
        labels = {today: "今天", today + timedelta(days=1): "明天"}
        choices = [f"{d:%m/%d}   " + labels.get(d, "周" + DAYS[d.weekday()]) for d in self.days]
        for picker, day in ((self.start_day, start), (self.end_day, end)):
            picker.config(values=choices)
            picker.current(self.days.index(day))

    def cancel(self):
        self.win.grab_release()
        self.win.destroy()
        self.app.editor = None

    def save(self):
        now = self.app.clock()
        self.refresh_dates(now)
        try:
            a = clock_time(self.days[self.start_day.current()], self.start_time.get())
            b = clock_time(self.days[self.end_day.current()], self.end_time.get())
            if a == self.default_start:
                a = now
            key = self.app.db.save(self.name.get(), a, b, effort(self.length.get()), now, self.task)
        except (ValueError, sqlite3.Error) as exc:
            self.error.set(str(exc))
            return
        self.cancel()
        self.app.refresh(key)


def launch(db):
    root = create_root()
    App(root, db)
    root.mainloop()
