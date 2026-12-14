import unittest
from datetime import datetime

import planner as p


class Capacity(unittest.TestCase):
    def test_limit_including_checks_restore_and_edits(self):
        db = p.Store(":memory:")
        self.addCleanup(db.close)
        now = datetime(2026, 6, 6, 15, 34, tzinfo=p.BEIJING)

        def add(name):
            return db.save(name, now, now + 60 * p.MIN, 30, now)

        for i in range(30):
            add(str(i))
        with self.assertRaisesRegex(ValueError, "30"):
            add("第31项")
        row = db.rows()[0]
        db.save("换新标题", now, now + 90 * p.MIN, 45, now, row)
        self.assertEqual(len(db.rows()), 30)
        self.assertTrue(any(t.name == "换新标题" for t in db.rows()))
        db.complete(db.rows()[0], True)
        with self.assertRaisesRegex(ValueError, "30"):
            add("已完成仍计入")
        old = db.rows()[-1]
        db.delete(old)
        add("新名额")
        with self.assertRaisesRegex(ValueError, "30"):
            db.restore(old)
        db.delete(db.rows()[0])
        db.restore(old)
        self.assertEqual(len(db.rows()), 30)
        self.assertEqual(db.rows()[-1], old)
