"""Run with a graphical desktop: python -m unittest -v test_desktop."""

import importlib.util
import os
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import planner as p


@unittest.skipUnless(os.name == "nt" or os.getenv("DISPLAY"), "GUI display required")
class Desktop(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("desktop"), "Desktop UI missing")
        import desktop

        self.ui = desktop
        self.now = datetime(2026, 12, 31, 23, 45, tzinfo=p.BEIJING)
        self.root = desktop.create_root()
        self.root.withdraw()
        # App.close cancels the Tk after() timer before disposing the interpreter.
        self.db = p.Store(":memory:")
        self.addCleanup(self.db.close)
        folder = TemporaryDirectory(dir=os.getenv("TEST_SCRATCH"))
        self.addCleanup(folder.cleanup)
        self.app = desktop.App(self.root, self.db, clock=lambda: self.now, data=Path(folder.name))
        self.addCleanup(self.app.close)
        self.root.update()
        self.errors = []
        self.root.report_callback_exception = lambda typ, val, tb: self.errors.append(str(val))

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def test_create_with_independent_duration_and_clock_rollover(self):
        app = self.app
        app.add_button.invoke()
        self.root.update()
        f = app.editor
        f.name.insert(0, "整理笔记")
        self.assertEqual(f.end_time.get(), "00:45")
        f.end_time.set("00:97")
        f.save_button.invoke()
        self.assertEqual(self.db.rows(), [])
        self.assertTrue(f.error.get())
        f.end_time.set("01:23")
        f.length.set("1:15")
        self.now += p.MIN
        f.save_button.invoke()
        self.root.update()
        (t,) = self.db.rows()
        self.assertEqual((t.start, t.end, t.minutes), (self.now, self.now + 97 * p.MIN, 75))
        self.assertIn("整理笔记", self.text())
        self.assertIn("01:23", self.text())
        self.assertIn("1 小时15 分", self.text())

    def test_open_editor_refreshes_range_at_beijing_midnight(self):
        self.db.save("跨年", self.now, self.now + 60 * p.MIN, 20, self.now)
        (old,) = self.db.rows()
        self.app.edit(old)
        f = self.app.editor
        self.now += 20 * p.MIN
        self.app.refresh()
        limit = self.now + p.WEEK
        self.assertEqual(f.days[-1], limit.date())
        self.assertIn(f"{limit:%m/%d %H:%M}", f.range_label["text"])
        self.assertEqual(f.days[f.start_day.current()], old.start.date())
        self.assertNotIn("今天", f.start_day.get())
        self.assertIn("今天", f.end_day.get())
        self.assertIn("明天", f.end_day["values"][f.end_day.current() + 1])
        f.end_day.current(f.days.index(limit.date()))
        f.end_time.set(limit.strftime("%H:%M"))
        f.save_button.invoke()
        (saved,) = self.db.rows()
        self.assertEqual((saved.start, saved.end), (old.start, limit))

    def test_new_task_rolls_only_untouched_defaults_at_midnight(self):
        self.app.edit()
        f = self.app.editor
        f.name.insert(0, "新任务")
        self.now += 20 * p.MIN
        self.app.refresh()
        self.assertEqual(f.days[0], self.now.date())
        self.assertIn("今天", f.start_day.get())
        self.assertEqual((f.start_time.get(), f.end_time.get()), ("00:05", "01:05"))
        f.end_day.current(2)
        due = f.days[2]
        f.end_time.set("09:17")
        self.now += 1440 * p.MIN
        self.app.refresh()
        self.assertEqual(f.days[f.end_day.current()], due)
        self.assertIn("明天", f.end_day.get())
        self.assertEqual(f.end_time.get(), "09:17")
        f.save_button.invoke()
        (saved,) = self.db.rows()
        self.assertEqual((saved.start, saved.end), (self.now, p.clock_time(due, "09:17")))

    def test_save_after_midnight_before_timer_tick(self):
        self.app.edit()
        f = self.app.editor
        f.name.insert(0, "草稿")
        self.now += 75 * p.MIN
        f.save_button.invoke()
        self.assertFalse(f.error.get())
        (saved,) = self.db.rows()
        self.assertEqual((saved.start, saved.end), (self.now, self.now + 60 * p.MIN))

    def text(self):
        c = self.app.body
        return " ".join(c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text")

    def test_board_square_time_and_late(self):
        for m in (10, 80, 1440, 10080):
            self.db.save(str(m) + "事项", self.now, self.now + m * p.MIN, 30, self.now)
        a = self.app
        a.tabs[1].invoke()
        self.root.update()
        self.assertTrue(a.board)
        self.assertEqual(len(a.boxes), 4)
        for x, y, r, b, t in a.boxes:
            self.assertEqual(r - x, b - y)
            self.assertIn(t.name, self.text())
            self.assertIn(t.end.strftime("%H:%M"), self.text())
        self.assertIn("30 分", self.text())
        self.now += 11 * p.MIN
        a.refresh()
        self.assertIn("已超时", self.text())
        self.assertTrue(any(a.body.itemcget(i, "fill") == p.GRAY for i in a.body.find_all()))
        a.tabs[0].invoke()
        self.root.update()
        self.assertTrue(
            any(
                a.body.itemcget(i, "text") == "!" and a.body.itemcget(i, "fill") == self.ui.RED
                for i in a.body.find_all()
                if a.body.type(i) == "text"
            )
        )

    def right_click(self, action):
        a = self.app
        x, y, r, b, t = a.boxes[0]
        self.assertTrue(a.body.bind("<Button-3>"))
        clicks = []

        def choose():
            menu = a.menu
            names = [
                menu.entrycget(i, "label") if menu.type(i) == "command" else ""
                for i in range(menu.index("end") + 1)
            ]
            # On Windows Tk delegates the modal tracking loop to the native menu.
            if os.name == "nt":
                import ctypes

                ctypes.windll.user32.EndMenu()
            else:
                menu.unpost()
            menu.invoke(names.index(action))
            clicks.append(t.id)

        self.root.after(70, choose)
        a.body.event_generate("<Button-3>", x=(x + r) // 2, y=(y + b) // 2)
        self.root.after(140, self.root.quit)
        self.root.mainloop()
        self.assertEqual(clicks, [t.id])

    def test_both_context_menus_and_edit(self):
        self.db.save("测试任务", self.now, self.now + p.MIN, 1, self.now)
        a = self.app
        a.refresh()
        self.right_click("标记完成")
        self.assertTrue(self.db.rows()[0].done)
        self.assertTrue(a.body.find_withtag("check"))
        self.right_click("恢复待办")
        self.assertFalse(self.db.rows()[0].done)
        self.right_click("编辑任务")
        a.editor.name.insert("end", "！")
        a.editor.save_button.invoke()
        self.assertIn("测试任务！", self.text())
        a.tabs[1].invoke()
        self.root.update()
        self.right_click("标记完成")
        self.assertFalse(a.boxes)
        a.tabs[0].invoke()
        self.root.update()
        self.assertTrue(a.body.find_withtag("check"))
        self.right_click("删除任务")
        self.assertFalse(self.db.rows())
        a.undo_button.invoke()
        self.right_click("恢复待办")
        a.tabs[1].invoke()
        self.root.update()
        self.right_click("删除任务")
        a.tabs[0].invoke()
        self.assertFalse(self.db.rows())
        self.assertFalse(a.boxes)

    def test_stale_menu_cannot_complete_a_changed_task(self):
        self.db.save("原任务", self.now, self.now + p.MIN, 1, self.now)
        (old,) = self.db.rows()
        self.db.save("新任务", old.start, old.end, old.minutes, self.now, old)
        self.app.toggle(old)
        self.assertFalse(self.db.rows()[0].done)
        self.assertIn("新任务", self.text())
        self.assertIn("修改", self.app.note["text"])

    def test_stale_delete_never_offers_undo(self):
        a = self.app
        for missing in (True, False):
            with self.subTest(missing=missing):
                self.db.save("原任务", self.now, self.now + p.MIN, 1, self.now)
                a.refresh()
                (old,) = a.rows
                if missing:
                    self.db.delete(old.id)
                else:
                    self.db.save("新名称", old.start, old.end, old.minutes, self.now, old)
                latest = self.db.rows()
                a.delete(old)
                self.assertEqual(self.db.rows(), latest)
                self.assertEqual(a.rows, latest)
                self.assertIsNone(a.last_deleted)
                self.assertFalse(a.undo_button.winfo_manager())
                self.assertRegex(a.note["text"], "修改|删除.*取消")
                a.undo()
                self.assertEqual(self.db.rows(), latest)

    def test_many_tasks_and_live_clock(self):
        for i in range(29):
            self.db.save(f"事项 {i}", self.now, self.now + (i + 1) * p.MIN, 12, self.now)
        a = self.app
        a.refresh()
        for mode in (0, 1):
            a.tabs[mode].invoke()
            self.root.update()
            if mode:
                self.assertEqual(len(a.boxes), 29)
                continue
            self.assertLess(len(a.boxes), 29)
            self.assertEqual(a.boxes[0][4].name, "事项 0")
            a.scroll("moveto", 1.0)
            self.assertEqual(a.boxes[-1][4].name, "事项 28")
        a.graph.fit()
        self.now += 20 * p.MIN
        self.root.after(1250, self.root.quit)
        self.root.mainloop()
        self.assertTrue(any(a.body.itemcget(i, "fill") == p.GRAY for i in a.body.find_all()))
        self.assertIn("01月01日", a.date["text"])
        a.add_button.invoke()
        f = a.editor
        self.assertEqual(f.days[0], self.now.date())
        self.assertEqual(f.days[-1], (self.now + p.WEEK).date())
        f.cancel()
