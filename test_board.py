import os
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import planner as p


@unittest.skipUnless(os.name == "nt" or os.getenv("DISPLAY"), "GUI display required")
class GraphUI(unittest.TestCase):
    def setUp(self):
        import desktop

        self.root = desktop.create_root()
        self.db = db = p.Store(":memory:")
        self.addCleanup(db.close)
        folder = TemporaryDirectory(dir=os.getenv("TEST_SCRATCH"))
        self.addCleanup(folder.cleanup)
        self.now = datetime(2026, 5, 19, 13, 5, tzinfo=p.BEIJING)
        self.a = desktop.App(self.root, db, clock=lambda: self.now, data=Path(folder.name))
        self.addCleanup(self.a.close)
        self.errors = []
        self.root.report_callback_exception = lambda t, val, tb: self.errors.append(str(val))
        self.root.update()

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def test_graph_interaction_at_capacity(self):
        a = self.a
        for i in range(30):
            self.db.save(f"任务{i}", self.now, self.now + (16 + i * 328) * p.MIN, 15, self.now)
        a.tabs[1].invoke()
        self.root.update()
        self.assertTrue(hasattr(a, "graph"))
        self.assertEqual(len(a.boxes), 30)
        self.assertIn("30 / 30", a.counter["text"])
        a.add_button.invoke()
        self.assertIsNone(a.editor)
        c = a.body
        x, y, r, b, t = a.boxes[0]
        cx, cy = (x + r) // 2, (y + b) // 2
        c.event_generate("<Motion>", x=cx, y=cy)
        self.assertIn(t.name, a.hint["text"])
        c.event_generate("<ButtonPress-1>", x=cx, y=cy)
        c.event_generate("<B1-Motion>", x=cx + 25, y=cy - 22)
        c.event_generate("<ButtonRelease-1>", x=cx + 25, y=cy - 22)
        self.assertAlmostEqual(a.boxes[0][0], x + 25, delta=1)
        c.event_generate("<MouseWheel>", x=cx, y=cy, delta=120)
        self.assertGreater(a.boxes[0][2] - a.boxes[0][0], r - x)
        a.graph.fit()
        for x, y, r, b, t in a.boxes:
            self.assertGreaterEqual(min(x, y, c.winfo_width() - r, c.winfo_height() - b), 0)
        first = a.boxes[0]
        c.event_generate("<ButtonPress-1>", x=1, y=1)
        c.event_generate("<B1-Motion>", x=42, y=11)
        c.event_generate("<ButtonRelease-1>", x=42, y=11)
        self.assertAlmostEqual(a.boxes[0][0], first[0] + 41, delta=1)
        a.graph.relayout()
        a.delete(a.boxes[0][4])
        self.assertEqual(len(a.boxes), 29)
        self.assertIn("29 / 30", a.counter["text"])
        a.add_button.invoke()
        self.assertIsNotNone(a.editor)
        a.editor.cancel()
