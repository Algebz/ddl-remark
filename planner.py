"""七天计划 · local Windows planner. All stored timestamps are in UTC+8."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import traceback
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = Path(__file__).resolve().parent
DATA = Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local" / "share") / "SevenDayPlan"
DB = DATA / "tasks.db"
BEIJING = timezone(timedelta(hours=8))
WEEK = timedelta(days=7)
MIN = timedelta(minutes=1)
LIMIT = 30
FULL = "已达 30 项上限，请先删除一项。"


def beijing():
    return datetime.now(BEIJING).replace(second=0, microsecond=0)


@dataclass(frozen=True)
class Task:
    id: int
    name: str
    start: datetime
    end: datetime
    minutes: int
    done: bool

    def late(self, now):
        return not self.done and now >= self.end


def visible(rows, board):
    return [t for t in rows if not t.done] if board else rows


GRAY = "#69717E"
STOPS = ("#C13242", "#B03964", "#8442A4", "#5356BE", "#225FCC")


def blend(a, b, weight):
    return "#" + "".join(
        f"{round(int(a[i : i + 2], 16) * (1 - weight) + int(b[i : i + 2], 16) * weight):02X}"
        for i in (1, 3, 5)
    )


def paint(task, now):
    if task.late(now):
        return 1.0, GRAY
    # Earlier deadlines dominate the colour; side lengths vary only slightly.
    r = min(1.0, max(0.0, (task.end - now) / WEEK)) ** 0.55
    pos = (len(STOPS) - 1) * r
    i = min(int(pos), len(STOPS) - 2)
    return 1.0 - 0.16 * r, blend(STOPS[i], STOPS[i + 1], pos - i)


class Store:
    def __init__(self, path):
        self.conn = sqlite3.connect(path, timeout=3)
        self.conn.execute("""CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
            start TEXT NOT NULL, end TEXT NOT NULL, minutes INTEGER NOT NULL,
            done INTEGER NOT NULL DEFAULT 0)""")

    def close(self):
        self.conn.close()

    def complete(self, key, value):
        self._change("UPDATE tasks SET done=?", key, (bool(value),))

    def delete(self, key):
        self._change("DELETE FROM tasks", key)

    @staticmethod
    def _values(task):
        return (
            task.id,
            task.name,
            task.start.isoformat(),
            task.end.isoformat(),
            task.minutes,
            task.done,
        )

    def _change(self, sql, key, values=()):
        # UI actions pass the snapshot they displayed. Compare and write in one statement.
        sql += " WHERE id=?"
        if isinstance(key, Task):
            sql += " AND name=? AND start=? AND end=? AND minutes=? AND done=?"
            match = self._values(key)
        else:
            match = (key,)
        with self.conn as c:
            if c.execute(sql, values + match).rowcount != 1:
                raise ValueError("此任务已被修改或删除，操作已取消，请重新查看。")

    def restore(self, task):
        self._insert(self._values(task))

    def _insert(self, values):
        # Single conditional write: two open windows cannot both claim the final slot.
        with self.conn as c:
            cur = c.execute(
                "INSERT INTO tasks (id,name,start,end,minutes,done) "
                "SELECT ?,?,?,?,?,? WHERE (SELECT COUNT(*) FROM tasks) < ?",
                (*values, LIMIT),
            )
            if cur.rowcount != 1:
                raise ValueError(FULL)
            return cur.lastrowid

    def rows(self):
        return [
            Task(i, n, datetime.fromisoformat(a), datetime.fromisoformat(b), int(m), bool(d))
            for i, n, a, b, m, d in self.conn.execute("SELECT * FROM tasks ORDER BY done, end, id")
        ]

    def save(self, name, start, end, minutes, now, old=None):
        if not name.strip():
            raise ValueError("请填写任务名称。")
        if start < now and (not old or start != old.start):
            raise ValueError("开始时间已过，请改为现在或更晚。")
        if end <= start or (end <= now and (not old or end != old.end)):
            raise ValueError("预计完成时间应晚于现在和开始时间。")
        if end > now + WEEK:
            raise ValueError(f"最晚可安排到 {now + WEEK:%m月%d日 %H:%M}。")
        if not isinstance(minutes, int) or not 0 < minutes < 2**63:
            raise ValueError("请填写有效用时，最少 1 分钟。")
        values = (name.strip(), start.isoformat(), end.isoformat(), minutes)
        if old:
            self._change("UPDATE tasks SET name=?,start=?,end=?,minutes=?", old, values)
            return old.id
        return self._insert((None, *values, False))


def clock_time(day, text):
    s = text.strip().replace("：", ":")
    if ":" not in s and len(s) in (3, 4):
        s = s[:-2] + ":" + s[-2:]
    h, _, m = s.partition(":")
    if not (
        h.isdecimal()
        and m.isdecimal()
        and len(h) <= 2
        and len(m) == 2
        and int(h) < 24
        and int(m) < 60
    ):
        raise ValueError("请用 24 小时制填写时间，例如 09:05。")
    return datetime(day.year, day.month, day.day, int(h), int(m), tzinfo=BEIJING)


def effort(text):
    s = text.strip().replace("：", ":")
    h, sep, m = s.partition(":")
    if not sep:
        h, m = "0", s
    if (
        h.isdecimal()
        and m.isdecimal()
        and len(h) < 19
        and len(m) < 19
        and (not sep or (len(m) == 2 and int(m) < 60))
    ):
        value = int(h) * 60 + int(m)
        if value:
            return value
    raise ValueError("用时请输入正整数分钟或时:分，例如 90 或 1:30。")


def duration(m):
    h, rest = divmod(m, 60)
    return (f"{h} 小时" if h else "") + (f"{rest} 分" if rest else "")


def report(db, now, as_json):
    rows = db.rows()
    if as_json:
        return json.dumps(
            {
                "beijing": now,
                "until": now + WEEK,
                "tasks": [dict(vars(t), overdue=t.late(now)) for t in rows],
            },
            default=str,
            ensure_ascii=False,
            indent=2,
        )
    lines = [
        f"七天计划 | 北京时间 {now:%Y-%m-%d %H:%M} 至 {now + WEEK:%Y-%m-%d %H:%M} | 共 {len(rows)} 项"
    ]
    for t in rows:
        state = "完成" if t.done else "超时" if t.late(now) else "待办"
        lines.append(
            f"[{state}] {t.name} | {t.start:%m-%d %H:%M} 至 {t.end:%m-%d %H:%M} | {duration(t.minutes)}"
        )
    return "\n".join(lines)


def main():
    cli = "--json" in sys.argv or "--text" in sys.argv
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        db = Store(DB)
        try:
            if cli:
                if (
                    os.name == "nt"
                    and hasattr(sys.stdout, "reconfigure")
                    and not sys.stdout.isatty()
                ):
                    sys.stdout.reconfigure(encoding="utf-8")
                print(report(db, beijing(), "--json" in sys.argv))
            else:
                from desktop import launch

                launch(db)
        finally:
            db.close()
    except Exception:  # noqa: BLE001 - last boundary for pythonw, which has no console
        if cli:
            traceback.print_exc()
        else:
            try:
                (DATA / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
            except OSError:
                pass
            from tkinter import messagebox

            messagebox.showerror("七天计划", f"启动失败，请检查数据目录和运行环境。\n{DATA}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
