"""A small force-directed layout in logical coordinates, independent of Tk."""

from dataclasses import dataclass
from itertools import combinations
from math import cos, sin, sqrt


@dataclass
class Node:
    x: float
    y: float
    size: float


class Field:
    def __init__(self):
        self.nodes = {}
        self.zoom = 1.0
        self.tx = self.ty = 0.0
        self.gap = 38

    def arrange(self, sizes):
        # Place urgent tasks near the centre; seed with a golden-angle spiral.
        self.nodes = {}
        for i, (key, side) in enumerate(sizes.items()):
            theta = i * 2.399963 + 0.47
            radius = 124 * sqrt(i)
            self.nodes[key] = Node(radius * 1.38 * cos(theta), radius * 0.76 * sin(theta), side)
        self.relax(42)

    def relax(self, steps):
        # A weak centring force holds the cluster together without aligning rows.
        for _ in range(steps):
            for n in self.nodes.values():
                n.x *= 0.991
                n.y *= 0.970
            for a, b in combinations(self.nodes.values(), 2):
                dx, dy = a.x - b.x, a.y - b.y
                r2 = max(dx * dx + dy * dy, 1.0)
                push = min(0.18, (self.gap + 12) * 8 / r2 * min(1.0, 240**2 / r2))
                a.x += dx * push
                b.x -= dx * push
                a.y += dy * push
                b.y -= dy * push
            self.separate(3)
        self.separate(60)

    def drag(self, key, dx, dy):
        node = self.nodes[key]
        node.x += dx / self.zoom
        node.y += dy / self.zoom
        self.separate(34, fixed=node)

    def separate(self, steps, fixed=None):
        # Square (not circle) exclusion prevents diagonal corner collisions.
        for _ in range(steps):
            largest = 0.0
            for a, b in combinations(self.nodes.values(), 2):
                dx, dy = a.x - b.x, a.y - b.y
                dist = max(abs(dx), abs(dy))
                need = (a.size + b.size) * 0.5 + self.gap - dist
                if need <= 0:
                    continue
                largest = max(largest, need)
                if dist < 1e-6:
                    dx, dy, dist = 1.0, 0.0, 1.0
                move = (need + 0.01) / dist
                if a is not fixed and b is not fixed:
                    move *= 0.5
                if a is not fixed:
                    a.x += dx * move
                    a.y += dy * move
                if b is not fixed:
                    b.x -= dx * move
                    b.y -= dy * move
            if largest < 0.04:
                break

    def fit(self, w, h):
        if not self.nodes:
            return
        nodes = self.nodes.values()
        x1 = min(n.x - n.size / 2 for n in nodes)
        x2 = max(n.x + n.size / 2 for n in nodes)
        y1 = min(n.y - n.size / 2 for n in nodes)
        y2 = max(n.y + n.size / 2 for n in nodes)
        self.zoom = min(1.10, max(1, w - 24) / (x2 - x1), max(1, h - 24) / (y2 - y1))
        self.tx = (w - (x1 + x2) * self.zoom) / 2
        self.ty = (h - (y1 + y2) * self.zoom) / 2

    def zoom_at(self, x, y, factor):
        new = max(0.12, min(2.5, self.zoom * factor))
        self.tx = x + (self.tx - x) * new / self.zoom
        self.ty = y + (self.ty - y) * new / self.zoom
        self.zoom = new

    def pan(self, dx, dy):
        self.tx += dx
        self.ty += dy

    def rects(self):
        return {
            key: (
                self.tx + (n.x - n.size / 2) * self.zoom,
                self.ty + (n.y - n.size / 2) * self.zoom,
                n.size * self.zoom,
            )
            for key, n in self.nodes.items()
        }
