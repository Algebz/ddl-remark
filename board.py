"""Pan, zoom and manipulate a local force-directed task map."""

import tkinter as tk

from force_layout import Field
from planner import duration, paint


class Board:
    def __init__(self, app):
        self.app = app
        self.field = Field()
        self.extent = None
        self.dragging = None
        self.known = ()
        self.power = 1
        self.controls = tk.Frame(app.rail, bg=app.rail["bg"])
        self.repulsion = app.button(self.controls, "斥力 · 中", self.change_gap, small=True)
        for b in (
            self.repulsion,
            app.button(self.controls, "全图", self.fit, small=True),
            app.button(self.controls, "重排", self.relayout, small=True),
        ):
            b.config(
                padx=app.px(8), pady=app.px(4), font=app.font(12, True), bg="#E3E9F8", fg="#35559F"
            )
            b.pack(side="left", padx=app.px(2))
        c = app.body
        c.bind("<ButtonPress-1>", self.press)
        c.bind("<B1-Motion>", self.motion)
        c.bind("<ButtonRelease-1>", self.release)
        c.bind("<Motion>", self.hover)
        c.bind("<Leave>", lambda e: self.help())
        app.root.bind("<Key-0>", lambda e: self.fit() if app.board and app.editor is None else None)

    def switch(self):
        self.dragging = None
        self.app.body.config(cursor="")
        if self.app.board:
            self.show_controls()
            self.help()
        else:
            self.controls.place_forget()
            self.app.hint.config(text="双击编辑    ·    右键完成或删除")

    def show_controls(self):
        # Keep clear of the counts and colour legend at narrow window sizes.
        if self.app.rail.winfo_width() < self.app.px(705):
            self.repulsion.pack_forget()
        elif not self.repulsion.winfo_manager():
            self.repulsion.pack(
                side="left", before=self.controls.winfo_children()[1], padx=self.app.px(2)
            )
        self.controls.place(relx=0.52, rely=0.5, anchor="center")

    def change_gap(self):
        self.power = (self.power + 1) % 3
        self.field.gap = (22, 38, 68)[self.power]
        self.repulsion.config(text="斥力 · " + "弱中强"[self.power])
        self.relayout()

    def help(self):
        if self.app.board:
            self.app.hint.config(text="拖动方块让它们散开  ·  拖空白平移  ·  滚轮缩放  ·  右键操作")

    def hover(self, event):
        a = self.app
        if not a.board:
            return
        t = a.hit(event)
        a.body.config(cursor="hand2" if t else "")
        if t:
            text = t.name if len(t.name) <= 14 else t.name[:13] + "…"
            status = "已超时" if t.late(a.now) else "截止"
            a.hint.config(
                text=f"{text}   ·   {t.end:%m/%d %H:%M} {status}   ·   用时 {duration(t.minutes)}"
            )
        else:
            self.help()

    def press(self, event):
        if self.app.board:
            task = self.app.hit(event)
            self.dragging = (task.id if task else None, event.x, event.y)

    def motion(self, event):
        if not self.dragging or not self.app.board:
            return
        key, x, y = self.dragging
        dx, dy = (event.x - x) / self.app.scale, (event.y - y) / self.app.scale
        if key is None:
            self.field.pan(dx, dy)
        elif key in self.field.nodes:
            self.field.drag(key, dx, dy)
        self.dragging = key, event.x, event.y
        self.app.draw()

    def release(self, event):
        self.dragging = None
        self.hover(event)

    def zoom(self, event, direction):
        s = self.app.scale
        self.field.zoom_at(event.x / s, event.y / s, 1.18 if direction > 0 else 1 / 1.18)
        self.app.draw()
        self.hover(event)

    def fit(self):
        self.extent = None
        self.app.draw()
        self.help()

    def relayout(self):
        self.known = ()
        self.fit()

    def draw(self, w, h):
        a = self.app
        self.show_controls()
        tasks = a.items
        sizes = {t.id: round(185 * paint(t, a.now)[0]) for t in tasks}
        ids = tuple(sizes)
        if ids != self.known:
            self.field.arrange(sizes)
            self.known = ids
            self.extent = None
            self.dragging = None
            self.help()
        if not tasks:
            a.empty(w, h)
            return
        if any(self.field.nodes[k].size != v for k, v in sizes.items()):
            for key, size in sizes.items():
                self.field.nodes[key].size = size
            self.field.separate(36)
        if (w, h) != self.extent:
            self.extent = w, h
            self.field.fit(w / a.scale, h / a.scale)
        rects = self.field.rects()
        for task in tasks:
            x, y, d = rects[task.id]
            a.draw_tile(task, a.px(x), a.px(y), max(1, a.px(d)))
