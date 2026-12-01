"""Tetris using tkinter (standard library only).

Controls: Left/Right move, Up rotate, Down soft drop, Space hard drop,
P pause, R restart.
"""
import random
import tkinter as tk

COLS, ROWS, CELL = 10, 20, 30
SHAPES = {
    "I": [(0, 1), (1, 1), (2, 1), (3, 1)],
    "O": [(1, 0), (2, 0), (1, 1), (2, 1)],
    "T": [(1, 0), (0, 1), (1, 1), (2, 1)],
    "S": [(1, 0), (2, 0), (0, 1), (1, 1)],
    "Z": [(0, 0), (1, 0), (1, 1), (2, 1)],
    "J": [(0, 0), (0, 1), (1, 1), (2, 1)],
    "L": [(2, 0), (0, 1), (1, 1), (2, 1)],
}
COLORS = {
    "I": "#00f0f0", "O": "#f0f000", "T": "#a000f0", "S": "#00f000",
    "Z": "#f00000", "J": "#0000f0", "L": "#f0a000",
}
LINE_SCORES = {1: 100, 2: 300, 3: 500, 4: 800}


def rotate(cells, kind):
    """Rotate cells 90 degrees clockwise within the piece's bounding box."""
    if kind == "O":
        return cells
    size = 4 if kind == "I" else 3
    return [(size - 1 - y, x) for x, y in cells]


class Game:
    def __init__(self):
        self.reset()

    def reset(self):
        self.board = [[None] * COLS for _ in range(ROWS)]
        self.score = 0
        self.lines = 0
        self.level = 1
        self.over = False
        self.bag = []
        self.next_kind = self._draw()
        self.spawn()

    def _draw(self):
        if not self.bag:
            self.bag = list(SHAPES)
            random.shuffle(self.bag)
        return self.bag.pop()

    def spawn(self):
        self.kind = self.next_kind
        self.next_kind = self._draw()
        self.cells = list(SHAPES[self.kind])
        self.x, self.y = (COLS - 4) // 2, 0
        if not self.fits(self.cells, self.x, self.y):
            self.over = True

    def fits(self, cells, ox, oy):
        for cx, cy in cells:
            x, y = cx + ox, cy + oy
            if x < 0 or x >= COLS or y >= ROWS:
                return False
            if y >= 0 and self.board[y][x]:
                return False
        return True

    def move(self, dx):
        if self.fits(self.cells, self.x + dx, self.y):
            self.x += dx
            return True
        return False

    def rotate(self):
        new = rotate(self.cells, self.kind)
        for kick in (0, -1, 1, -2, 2):  # simple wall kicks
            if self.fits(new, self.x + kick, self.y):
                self.cells, self.x = new, self.x + kick
                return

    def step(self):
        """Move down one row; lock the piece if it can't. Returns True if locked."""
        if self.fits(self.cells, self.x, self.y + 1):
            self.y += 1
            return False
        self.lock()
        return True

    def hard_drop(self):
        dropped = 0
        while self.fits(self.cells, self.x, self.y + 1):
            self.y += 1
            dropped += 1
        self.score += 2 * dropped
        self.lock()

    def lock(self):
        for cx, cy in self.cells:
            if 0 <= cy + self.y < ROWS:
                self.board[cy + self.y][cx + self.x] = self.kind
        self.clear_lines()
        self.spawn()

    def clear_lines(self):
        kept = [row for row in self.board if not all(row)]
        cleared = ROWS - len(kept)
        self.board = [[None] * COLS for _ in range(cleared)] + kept
        if cleared:
            self.score += LINE_SCORES[cleared] * self.level
            self.lines += cleared
            self.level = self.lines // 10 + 1

    def ghost_y(self):
        y = self.y
        while self.fits(self.cells, self.x, y + 1):
            y += 1
        return y

    def delay(self):
        return max(80, 500 - (self.level - 1) * 40)


class App:
    SIDE = 150

    def __init__(self, root):
        self.root = root
        root.title("Tetris")
        root.resizable(False, False)
        self.canvas = tk.Canvas(
            root, width=COLS * CELL + self.SIDE, height=ROWS * CELL, bg="#111"
        )
        self.canvas.pack()
        self.game = Game()
        self.paused = False
        self.job = None
        for key, fn in {
            "<Left>": lambda: self.act(lambda: self.game.move(-1)),
            "<Right>": lambda: self.act(lambda: self.game.move(1)),
            "<Up>": lambda: self.act(self.game.rotate),
            "<Down>": lambda: self.act(self.soft_drop),
            "<space>": lambda: self.act(self.game.hard_drop),
            "<p>": self.toggle_pause,
            "<r>": self.restart,
        }.items():
            root.bind(key, lambda e, f=fn: f())
        self.tick()
        self.draw()

    def soft_drop(self):
        if not self.game.step():
            self.game.score += 1

    def act(self, fn):
        if self.paused or self.game.over:
            return
        fn()
        self.draw()

    def toggle_pause(self):
        if self.game.over:
            return
        self.paused = not self.paused
        self.draw()

    def restart(self):
        self.game.reset()
        self.paused = False
        self.draw()

    def tick(self):
        if not self.paused and not self.game.over:
            self.game.step()
            self.draw()
        self.job = self.root.after(self.game.delay(), self.tick)

    def cell(self, x, y, kind, ox=0, oy=0, outline_only=False):
        x0, y0 = ox + x * CELL, oy + y * CELL
        if outline_only:
            self.canvas.create_rectangle(
                x0 + 1, y0 + 1, x0 + CELL - 1, y0 + CELL - 1, outline=COLORS[kind]
            )
        else:
            self.canvas.create_rectangle(
                x0, y0, x0 + CELL, y0 + CELL, fill=COLORS[kind], outline="#222"
            )

    def draw(self):
        g, c = self.game, self.canvas
        c.delete("all")
        for y, row in enumerate(g.board):
            for x, kind in enumerate(row):
                if kind:
                    self.cell(x, y, kind)
        if not g.over:
            gy = g.ghost_y()
            for cx, cy in g.cells:
                self.cell(cx + g.x, cy + gy, g.kind, outline_only=True)
            for cx, cy in g.cells:
                if cy + g.y >= 0:
                    self.cell(cx + g.x, cy + g.y, g.kind)

        sx = COLS * CELL
        c.create_line(sx, 0, sx, ROWS * CELL, fill="#555")
        c.create_text(sx + 15, 15, anchor="nw", fill="white", text="NEXT")
        for cx, cy in SHAPES[g.next_kind]:
            self.cell(cx, cy, g.next_kind, ox=sx + 15, oy=40)
        c.create_text(
            sx + 15, 190, anchor="nw", fill="white", font=("Consolas", 12),
            text=f"Score\n{g.score}\n\nLines\n{g.lines}\n\nLevel\n{g.level}",
        )
        c.create_text(
            sx + 15, 400, anchor="nw", fill="#aaa", font=("Consolas", 9),
            text="←/→ move\n↑ rotate\n↓ soft drop\nSpace drop\nP pause\nR restart",
        )
        if g.over or self.paused:
            msg = "GAME OVER\nPress R" if g.over else "PAUSED"
            c.create_text(
                COLS * CELL / 2, ROWS * CELL / 2, text=msg, fill="white",
                font=("Consolas", 22, "bold"), justify="center",
            )


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
