use font8x8::{UnicodeFonts, BASIC_FONTS};
use minifb::{Key, KeyRepeat, Window, WindowOptions};
use quad_rand as rand;
use std::collections::VecDeque;
use std::error::Error;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

const COLS: i32 = 24;
const ROWS: i32 = 20;
const CELL: usize = 28;
const HUD: usize = 40;
const WIDTH: usize = COLS as usize * CELL;
const HEIGHT: usize = ROWS as usize * CELL + HUD;
const STEP: f64 = 0.12;
const TEXT_SCALE: usize = 2;
const CHAR_WIDTH: usize = 8 * TEXT_SCALE;
const WHITE: u32 = 0xffffff;
const GOLD: u32 = 0xffcb00;
const RED: u32 = 0xe62937;
const LIME: u32 = 0x009e2f;
const GREEN: u32 = 0x00e430;

#[derive(Clone, Copy, PartialEq)]
enum Dir {
    Up,
    Down,
    Left,
    Right,
}

impl Dir {
    fn delta(self) -> (i32, i32) {
        match self {
            Dir::Up => (0, -1),
            Dir::Down => (0, 1),
            Dir::Left => (-1, 0),
            Dir::Right => (1, 0),
        }
    }
    fn opposite(self, o: Dir) -> bool {
        let (a, b) = (self.delta(), o.delta());
        a.0 + b.0 == 0 && a.1 + b.1 == 0
    }
}

struct Game {
    snake: VecDeque<(i32, i32)>,
    dir: Dir,
    queue: VecDeque<Dir>,
    food: (i32, i32),
    score: u32,
    best: u32,
    over: bool,
    paused: bool,
}

impl Game {
    fn new(best: u32) -> Self {
        let mut g = Game {
            snake: VecDeque::from([
                (COLS / 2, ROWS / 2),
                (COLS / 2 - 1, ROWS / 2),
                (COLS / 2 - 2, ROWS / 2),
            ]),
            dir: Dir::Right,
            queue: VecDeque::new(),
            food: (0, 0),
            score: 0,
            best,
            over: false,
            paused: false,
        };
        g.place_food();
        g
    }

    fn place_food(&mut self) {
        let free: Vec<(i32, i32)> = (0..COLS)
            .flat_map(|x| (0..ROWS).map(move |y| (x, y)))
            .filter(|p| !self.snake.contains(p))
            .collect();
        if let Some(p) = free.get(rand::gen_range(0, free.len().max(1))) {
            self.food = *p;
        }
    }

    fn input(&mut self, keys: &[Key]) {
        let bindings = [
            (Key::Up, Dir::Up),
            (Key::W, Dir::Up),
            (Key::Down, Dir::Down),
            (Key::S, Dir::Down),
            (Key::Left, Dir::Left),
            (Key::A, Dir::Left),
            (Key::Right, Dir::Right),
            (Key::D, Dir::Right),
        ];
        for (k, d) in bindings {
            if keys.contains(&k) && self.queue.len() < 2 {
                let last = self.queue.back().copied().unwrap_or(self.dir);
                if d != last && !last.opposite(d) {
                    self.queue.push_back(d);
                }
            }
        }
    }

    fn step(&mut self) {
        if let Some(d) = self.queue.pop_front() {
            self.dir = d;
        }
        let (dx, dy) = self.dir.delta();
        let head = self.snake[0];
        let n = (head.0 + dx, head.1 + dy);
        let eating = n == self.food;
        // The tail moves away this tick unless we eat, so it's a legal target.
        let body_len = if eating {
            self.snake.len()
        } else {
            self.snake.len() - 1
        };
        if n.0 < 0
            || n.1 < 0
            || n.0 >= COLS
            || n.1 >= ROWS
            || self.snake.iter().take(body_len).any(|&p| p == n)
        {
            self.over = true;
            self.best = self.best.max(self.score);
            return;
        }
        self.snake.push_front(n);
        if eating {
            self.score += 10;
            if self.snake.len() == (COLS * ROWS) as usize {
                self.over = true;
                self.best = self.best.max(self.score);
            } else {
                self.place_food();
            }
        } else {
            self.snake.pop_back();
        }
    }

    fn draw(&self, buffer: &mut [u32]) {
        buffer.fill(0x14161e);
        draw_text(buffer, &format!("Score: {}", self.score), 10, 12, WHITE);
        let best = format!("Best: {}", self.best);
        draw_text(
            buffer,
            &best,
            WIDTH - best.len() * CHAR_WIDTH - 10,
            12,
            GOLD,
        );

        for x in 0..COLS {
            for y in 0..ROWS {
                let c = if (x + y) % 2 == 0 { 0x1e222e } else { 0x242836 };
                draw_rectangle(
                    buffer,
                    x as usize * CELL,
                    HUD + y as usize * CELL,
                    CELL,
                    CELL,
                    c,
                );
            }
        }
        draw_circle(
            buffer,
            self.food.0 as usize * CELL + CELL / 2,
            HUD + self.food.1 as usize * CELL + CELL / 2,
            CELL * 38 / 100,
            RED,
        );
        for (i, &(x, y)) in self.snake.iter().enumerate() {
            let c = if i == 0 { LIME } else { GREEN };
            draw_rectangle(
                buffer,
                x as usize * CELL + 1,
                HUD + y as usize * CELL + 1,
                CELL - 2,
                CELL - 2,
                c,
            );
        }

        if self.over || self.paused {
            let msg = if self.over {
                "Game Over - press Enter to restart"
            } else {
                "Paused - press P to resume"
            };
            for pixel in &mut buffer[HUD * WIDTH..] {
                let red = ((*pixel >> 16) & 0xff) * 105 / 255;
                let green = ((*pixel >> 8) & 0xff) * 105 / 255;
                let blue = (*pixel & 0xff) * 105 / 255;
                *pixel = (red << 16) | (green << 8) | blue;
            }
            draw_text(
                buffer,
                msg,
                (WIDTH - msg.len() * CHAR_WIDTH) / 2,
                HUD + (HEIGHT - HUD - CHAR_WIDTH) / 2,
                WHITE,
            );
        }
    }
}

fn draw_rectangle(buffer: &mut [u32], x: usize, y: usize, width: usize, height: usize, color: u32) {
    for row in buffer[y * WIDTH..(y + height) * WIDTH]
        .as_chunks_mut::<WIDTH>()
        .0
    {
        row[x..x + width].fill(color);
    }
}

fn draw_circle(buffer: &mut [u32], x: usize, y: usize, radius: usize, color: u32) {
    let radius = radius as i32;
    for dy in -radius..=radius {
        for dx in -radius..=radius {
            if dx * dx + dy * dy <= radius * radius {
                let px = (x as i32 + dx) as usize;
                let py = (y as i32 + dy) as usize;
                buffer[py * WIDTH + px] = color;
            }
        }
    }
}

fn draw_text(buffer: &mut [u32], text: &str, x: usize, y: usize, color: u32) {
    for (index, character) in text.chars().enumerate() {
        let glyph = BASIC_FONTS
            .get(character)
            .expect("game text only contains Basic Latin characters");
        for (row, bits) in glyph.into_iter().enumerate() {
            for col in 0..8 {
                if bits & (1 << col) != 0 {
                    draw_rectangle(
                        buffer,
                        x + index * CHAR_WIDTH + col * TEXT_SCALE,
                        y + row * TEXT_SCALE,
                        TEXT_SCALE,
                        TEXT_SCALE,
                        color,
                    );
                }
            }
        }
    }
}

fn main() -> Result<(), Box<dyn Error>> {
    let seed = SystemTime::now().duration_since(UNIX_EPOCH)?;
    rand::srand(seed.as_secs() ^ u64::from(seed.subsec_nanos()));
    let mut window = Window::new(
        "Snake",
        WIDTH,
        HEIGHT,
        WindowOptions {
            resize: false,
            ..WindowOptions::default()
        },
    )?;
    window.set_target_fps(60);
    let mut buffer = vec![0; WIDTH * HEIGHT];
    let mut game = Game::new(0);
    let mut acc = 0.0;
    let mut previous_frame = Instant::now();
    while window.is_open() && !window.is_key_down(Key::Escape) {
        let now = Instant::now();
        let frame_time = now.duration_since(previous_frame).as_secs_f64();
        previous_frame = now;
        let keys = window.get_keys_pressed(KeyRepeat::No);
        if game.over {
            if keys.contains(&Key::Enter) || keys.contains(&Key::Space) {
                game = Game::new(game.best);
                acc = 0.0;
            }
        } else {
            if keys.contains(&Key::P) {
                game.paused = !game.paused;
            }
            if !game.paused {
                game.input(&keys);
                acc += frame_time;
                while acc >= STEP && !game.over {
                    acc -= STEP;
                    game.step();
                }
            }
        }
        game.draw(&mut buffer);
        window.update_with_buffer(&buffer, WIDTH, HEIGHT)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn render(game: &Game) -> Vec<u32> {
        let mut buffer = vec![0; WIDTH * HEIGHT];
        game.draw(&mut buffer);
        buffer
    }

    #[test]
    fn renders_edge_cells_and_hud_without_a_graphics_context() {
        let mut game = Game::new(0);
        game.snake = VecDeque::from([(0, 0), (1, 0), (2, 0)]);
        game.food = (COLS - 1, ROWS - 1);
        game.score = ((COLS * ROWS - 3) * 10) as u32;
        game.best = game.score;

        let buffer = render(&game);

        assert_eq!(buffer[(HUD + CELL / 2) * WIDTH + CELL / 2], LIME);
        assert_eq!(buffer[(HEIGHT - CELL / 2) * WIDTH + WIDTH - CELL / 2], RED);
        assert!(buffer[..HUD * WIDTH].contains(&WHITE));
        assert!(buffer[..HUD * WIDTH].contains(&GOLD));
    }

    #[test]
    fn pause_and_game_over_overlays_dim_only_the_board_and_show_text() {
        let mut game = Game::new(0);
        let normal = render(&game);
        assert!(!normal[HUD * WIDTH..].contains(&WHITE));

        for over in [false, true] {
            game.paused = !over;
            game.over = over;
            let overlay = render(&game);

            assert_eq!(&overlay[..HUD * WIDTH], &normal[..HUD * WIDTH]);
            assert!(overlay[HUD * WIDTH] < normal[HUD * WIDTH]);
            assert!(overlay[HUD * WIDTH..].contains(&WHITE));
        }
    }

    #[test]
    fn arrow_and_wasd_keys_preserve_the_bounded_turn_queue() {
        for (up, left) in [(Key::Up, Key::Left), (Key::W, Key::A)] {
            let mut game = Game::new(0);
            game.food = (0, 0);
            game.input(&[Key::Left, Key::D]);
            assert!(game.queue.is_empty());

            game.input(&[up]);
            game.input(&[left]);
            game.input(&[Key::Down]);
            assert_eq!(game.queue.len(), 2);

            game.step();
            assert!(matches!(game.dir, Dir::Up));
            game.step();
            assert!(matches!(game.dir, Dir::Left));
            assert_eq!(game.snake[0], (COLS / 2 - 1, ROWS / 2 - 1));
        }
    }
}
