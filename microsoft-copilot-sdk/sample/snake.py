"""Snake game with a tkinter GUI.

Controls: arrow keys / WASD to move, P to pause, R or Space to restart.
"""
import random
import tkinter as tk

CELL = 20
COLS = 30
ROWS = 20
START_DELAY = 140
MIN_DELAY = 60

DIRECTIONS = {
    "Up": (0, -1), "w": (0, -1),
    "Down": (0, 1), "s": (0, 1),
    "Left": (-1, 0), "a": (-1, 0),
    "Right": (1, 0), "d": (1, 0),
}


class SnakeGame:
    def __init__(self, root):
        self.root = root
        root.title("Snake")
        root.resizable(False, False)

        self.score_var = tk.StringVar()
        tk.Label(root, textvariable=self.score_var, font=("Consolas", 14)).pack()
        self.canvas = tk.Canvas(root, width=COLS * CELL, height=ROWS * CELL,
                                bg="#1e1e1e", highlightthickness=0)
        self.canvas.pack()

        root.bind("<Key>", self.on_key)
        self.high_score = 0
        self.after_id = None
        self.reset()

    def reset(self):
        if self.after_id:
            self.root.after_cancel(self.after_id)
        cx, cy = COLS // 2, ROWS // 2
        self.snake = [(cx, cy), (cx - 1, cy), (cx - 2, cy)]
        self.direction = (1, 0)
        self.pending = self.direction
        self.score = 0
        self.delay = START_DELAY
        self.paused = False
        self.game_over = False
        self.place_food()
        self.draw()
        self.after_id = self.root.after(self.delay, self.tick)

    def place_food(self):
        free = [(x, y) for x in range(COLS) for y in range(ROWS)
                if (x, y) not in self.snake]
        self.food = random.choice(free) if free else None

    def on_key(self, event):
        key = event.keysym if len(event.keysym) > 1 else event.keysym.lower()
        if key in DIRECTIONS:
            dx, dy = DIRECTIONS[key]
            # Disallow reversing into itself
            if (dx, dy) != (-self.direction[0], -self.direction[1]):
                self.pending = (dx, dy)
        elif key == "p" and not self.game_over:
            self.paused = not self.paused
            self.draw()
        elif key in ("r", "space"):
            if self.game_over:
                self.reset()

    def tick(self):
        if not self.paused and not self.game_over:
            self.step()
        self.draw()
        if not self.game_over:
            self.after_id = self.root.after(self.delay, self.tick)

    def step(self):
        self.direction = self.pending
        hx, hy = self.snake[0]
        head = (hx + self.direction[0], hy + self.direction[1])
        eating = head == self.food
        body = self.snake if eating else self.snake[:-1]
        if not (0 <= head[0] < COLS and 0 <= head[1] < ROWS) or head in body:
            self.game_over = True
            self.high_score = max(self.high_score, self.score)
            return
        self.snake.insert(0, head)
        if eating:
            self.score += 10
            self.delay = max(MIN_DELAY, self.delay - 3)
            self.place_food()
            if self.food is None:  # board full: win
                self.game_over = True
                self.high_score = max(self.high_score, self.score)
        else:
            self.snake.pop()

    def draw_cell(self, pos, color, inset=1):
        x, y = pos
        self.canvas.create_rectangle(
            x * CELL + inset, y * CELL + inset,
            (x + 1) * CELL - inset, (y + 1) * CELL - inset,
            fill=color, outline="")

    def draw(self):
        self.canvas.delete("all")
        self.score_var.set(f"Score: {self.score}   High: {self.high_score}")
        if self.food:
            self.draw_cell(self.food, "#e74c3c", inset=3)
        for i, seg in enumerate(self.snake):
            self.draw_cell(seg, "#2ecc71" if i == 0 else "#27ae60")
        if self.game_over:
            self.overlay("Game Over", "Press R or Space to restart")
        elif self.paused:
            self.overlay("Paused", "Press P to resume")

    def overlay(self, title, subtitle):
        w, h = COLS * CELL, ROWS * CELL
        self.canvas.create_text(w / 2, h / 2 - 15, text=title, fill="white",
                                font=("Consolas", 28, "bold"))
        self.canvas.create_text(w / 2, h / 2 + 20, text=subtitle, fill="#cccccc",
                                font=("Consolas", 14))


def main():
    root = tk.Tk()
    SnakeGame(root)
    root.mainloop()


if __name__ == "__main__":
    main()
