import importlib.util
import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

TZ = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 31, 23, 43, tzinfo=TZ)
M = timedelta(minutes=1)


class Plans(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("planner"), "planner app not implemented")
        import planner

        self.p = planner
        d = TemporaryDirectory(dir=os.getenv("TEST_SCRATCH"))
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "tasks.db"
        self.db = planner.Store(self.path)
        self.addCleanup(self.db.close)

    def add(self, name="复习代数", start=NOW, end=NOW + 75 * M, minutes=45):
        return self.db.save(name, start, end, minutes, NOW)

    def test_saved_across_reopen(self):
        self.assertEqual(self.p.beijing().utcoffset(), timedelta(hours=8))
        self.assertEqual(self.p.beijing().second, 0)
        id1 = self.add()
        with_other = self.p.Store(self.path)
        try:
            (t,) = with_other.rows()
            self.assertEqual(
                (t.id, t.name, t.start, t.end, t.minutes, t.done),
                (id1, "复习代数", NOW, NOW + 75 * M, 45, False),
            )
        finally:
            with_other.close()

    def test_rolling_seven_days_and_bad_inputs(self):
        cut = NOW + timedelta(days=7)
        self.add(start=cut - M, end=cut, minutes=1)
        for params in (
            {"start": NOW - M},
            {"end": cut + M},
            {"end": NOW},
            {"name": "  "},
            {"minutes": 0},
        ):
            with self.subTest(params=params), self.assertRaises(ValueError):
                self.add(**params)
        self.assertEqual(len(self.db.rows()), 1)

    def test_done_delete_undo_and_reopen(self):
        first = self.add()
        other = self.add()
        self.db.complete(first, True)
        a, b = self.db.rows()
        self.assertEqual((a.id, a.done, b.id, b.done), (other, False, first, True))
        self.db.delete(b.id)
        self.assertEqual(self.db.rows(), [a])
        self.db.restore(b)
        self.db.complete(first, False)
        self.assertEqual([(t.id, t.done) for t in self.db.rows()], [(first, False), (other, False)])

    def test_stale_editor_cannot_overwrite_another_instance(self):
        self.add()
        other = self.p.Store(self.path)
        self.addCleanup(other.close)
        for change in ("name", "start", "end", "minutes", "done", "deleted"):
            with self.subTest(change=change):
                (old,) = self.db.rows()
                if change == "deleted":
                    other.delete(old.id)
                elif change == "done":
                    other.complete(old.id, True)
                else:
                    other.save(
                        "其他窗口" if change == "name" else old.name,
                        old.start + M if change == "start" else old.start,
                        old.end + M if change == "end" else old.end,
                        90 if change == "minutes" else old.minutes,
                        NOW,
                        old,
                    )
                latest = other.rows()
                with self.assertRaisesRegex(ValueError, "修改|删除"):
                    self.db.save("旧窗口", old.start, old.end, old.minutes, NOW, old)
                self.assertEqual(self.db.rows(), latest)

    def test_edit_lapsed_start_and_reschedule(self):
        key = self.add()
        self.db.save("新名称", NOW, NOW + 75 * M, 65, NOW + 100 * M, self.db.rows()[0])
        (t,) = self.db.rows()
        self.assertEqual((t.id, t.name, t.minutes), (key, "新名称", 65))
        with self.assertRaises(ValueError):
            self.db.save("调时", NOW, NOW + 80 * M, 65, NOW + 100 * M, t)
        self.db.save("调时", NOW, NOW + 180 * M, 65, NOW + 100 * M, t)
        self.assertEqual(self.db.rows()[0].end, NOW + 180 * M)

    def test_board_deadline_gradient_and_order(self):
        ends = [10080, 7200, 1440, 420, 50, 2, 1]
        for m in ends:
            self.add(end=NOW + M * m)
        self.db.complete(self.db.rows()[1].id, True)
        items = self.db.rows()
        cards = self.p.visible(items, True)
        self.assertEqual(len(cards), len(ends) - 1)
        self.assertEqual(self.p.visible(items, False), items)
        self.assertTrue(all(not t.done for t in cards))
        sizes = [self.p.paint(t, NOW)[0] for t in cards]
        colors = [self.p.paint(t, NOW)[1] for t in cards]
        self.assertEqual(sizes, sorted(sizes, reverse=True))
        self.assertTrue(1.05 < sizes[0] / sizes[-1] < 1.25)
        self.assertTrue(int(colors[0][1:3], 16) > int(colors[0][-2:], 16))
        self.assertTrue(int(colors[-1][1:3], 16) < int(colors[-1][-2:], 16))
        self.assertFalse(cards[0].late(NOW))
        self.assertTrue(cards[0].late(NOW + 2 * M))
        self.assertFalse(items[-1].late(NOW + 3 * M))
        self.assertEqual(self.p.paint(cards[0], NOW + 2 * M)[1], self.p.GRAY)

    def test_time_entry_duration_and_headless(self):
        p = self.p
        self.assertEqual(p.clock_time(NOW.date(), "9：07").strftime("%H:%M"), "09:07")
        self.assertEqual(p.clock_time(NOW.date(), "2359"), NOW + 16 * M)
        for bad in ("24:00", "12:60", "970", "-1", "9:123", ""):
            with self.assertRaises(ValueError):
                p.clock_time(NOW.date(), bad)
        self.assertEqual(p.effort("1:30"), 90)
        self.assertEqual(p.effort("90"), 90)
        self.assertEqual(p.effort("0：03"), 3)
        for bad in ("0", "1:99", "-1", ""):
            with self.assertRaises(ValueError):
                p.effort(bad)
        self.add()
        self.assertIn("复习代数", p.report(self.db, NOW, False))
        import json

        self.assertEqual(json.loads(p.report(self.db, NOW, True))["tasks"][0]["minutes"], 45)

    @unittest.skipUnless(os.name == "nt", "Windows redirected output")
    def test_redirected_cli_uses_utf8(self):
        import subprocess
        import sys

        env = dict(os.environ, LOCALAPPDATA=str(self.path.parent), PYTHONIOENCODING="cp1252")
        output = subprocess.check_output(
            [sys.executable, self.p.__file__, "--text"], env=env, encoding="utf-8", timeout=10
        )
        self.assertIn("七天计划", output)

    def test_repository_has_no_live_data(self):
        self.assertNotEqual(self.p.DB.parent.resolve(), Path(self.p.__file__).resolve().parent)


if __name__ == "__main__":
    unittest.main(verbosity=2)
