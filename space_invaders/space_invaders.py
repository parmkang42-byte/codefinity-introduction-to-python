#!/usr/bin/env python3
"""Space Invaders - a small pygame clone. Keys: arrows/A-D move, SPACE fire,
P pause, ESC quit. Uses no external image/sound files."""
import os
import random
import sys

import pygame

W, H = 800, 600
FPS = 60
HIGH_FILE = os.path.join(os.path.expanduser("~"), ".space_invaders_high")

# 11x8 pixel-art sprites, two animation frames per alien type
SPRITES = {
    0: ["00100000100", "00010001000", "00111111100", "01101110110",
        "11111111111", "10111111101", "10100000101", "00011011000"],
    1: ["00100000100", "10010001001", "10111111101", "11101110111",
        "11111111111", "01111111110", "00100000100", "01000000010"],
}
SQUID = [["00011000", "00111100", "01111110", "11011011",
          "11111111", "00100100", "01011010", "10100101"],
         ["00011000", "00111100", "01111110", "11011011",
          "11111111", "01011010", "10000001", "01000010"]]
SHIP = ["0000010000", "0000111000", "0000111000", "0111111110",
        "1111111111", "1111111111"]
UFO = ["0000111100000", "0011111111000", "0111111111100", "1101101101110",
       "1111111111111", "0011100011100", "0001000001000"]


def make_surface(rows, color, px):
    w, h = len(rows[0]), len(rows)
    s = pygame.Surface((w * px, h * px), pygame.SRCALPHA)
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c == "1":
                pygame.draw.rect(s, color, (x * px, y * px, px, px))
    return s


class Game:
    def __init__(self):
        pygame.init()
        self.screen = pygame.display.set_mode((W, H))
        pygame.display.set_caption("Space Invaders")
        self.clock = pygame.time.Clock()
        self.font = pygame.font.Font(None, 32)
        self.big = pygame.font.Font(None, 72)
        self.alien_imgs = [
            [make_surface(SPRITES[0], (255, 80, 80), 3), make_surface(SPRITES[1], (255, 80, 80), 3)],
            [make_surface(SPRITES[0], (255, 200, 60), 3), make_surface(SPRITES[1], (255, 200, 60), 3)],
            [make_surface(SQUID[0], (90, 220, 255), 3), make_surface(SQUID[1], (90, 220, 255), 3)],
        ]
        self.ship_img = make_surface(SHIP, (80, 255, 120), 4)
        self.ufo_img = make_surface(UFO, (255, 60, 220), 3)
        self.high = self.load_high()
        self.state = "title"
        self.reset()

    # ---------- persistence ----------
    def load_high(self):
        try:
            with open(HIGH_FILE) as f:
                return int(f.read().strip())
        except (OSError, ValueError):
            return 0

    def save_high(self):
        try:
            with open(HIGH_FILE, "w") as f:
                f.write(str(self.high))
        except OSError:
            pass

    # ---------- setup ----------
    def reset(self):
        self.score, self.lives, self.level = 0, 3, 1
        self.new_level()

    def new_level(self):
        self.player = self.ship_img.get_rect(midbottom=(W // 2, H - 30))
        self.pbullet = None
        self.bombs = []
        self.ufo = None
        self.ufo_timer = random.randint(10 * FPS, 20 * FPS)
        self.aliens = []  # [rect, type]
        rows = [0, 1, 1, 2, 2]
        for r, t in enumerate(rows):
            for c in range(11):
                img = self.alien_imgs[t][0]
                rect = img.get_rect(topleft=(100 + c * 56, 80 + r * 46 + min(self.level - 1, 5) * 12))
                self.aliens.append([rect, t])
        self.dir, self.frame, self.step_timer = 1, 0, 0
        self.shields = []
        for i in range(4):
            bx = 110 + i * 170
            for y in range(4):
                for x in range(8):
                    if not (y == 3 and 2 <= x <= 5):
                        self.shields.append(pygame.Rect(bx + x * 10, H - 150 + y * 10, 10, 10))

    # ---------- update ----------
    def alien_delay(self):
        n = max(len(self.aliens), 1)
        return max(3, int(n * 0.9) - (self.level - 1) * 3)

    def update(self, keys):
        speed = 6
        if keys[pygame.K_LEFT] or keys[pygame.K_a]:
            self.player.x -= speed
        if keys[pygame.K_RIGHT] or keys[pygame.K_d]:
            self.player.x += speed
        self.player.clamp_ip(self.screen.get_rect())

        if self.pbullet:
            self.pbullet.y -= 12
            if self.pbullet.bottom < 0:
                self.pbullet = None

        # alien march
        self.step_timer += 1
        if self.step_timer >= self.alien_delay():
            self.step_timer = 0
            self.frame ^= 1
            edge = any((a[0].right >= W - 15 and self.dir > 0) or (a[0].left <= 15 and self.dir < 0)
                       for a in self.aliens)
            if edge:
                self.dir *= -1
                for a in self.aliens:
                    a[0].y += 20
            else:
                for a in self.aliens:
                    a[0].x += 12 * self.dir

        # alien fire: bottom alien of a random column
        if self.aliens and random.random() < 0.012 + 0.003 * self.level and len(self.bombs) < 3 + self.level:
            cols = {}
            for a in self.aliens:
                cols.setdefault(a[0].centerx // 56, []).append(a[0])
            shooter = max(random.choice(list(cols.values())), key=lambda r: r.y)
            self.bombs.append(pygame.Rect(shooter.centerx - 2, shooter.bottom, 5, 14))

        for b in self.bombs:
            b.y += 5 + self.level // 2
        self.bombs = [b for b in self.bombs if b.top < H]

        # ufo
        if self.ufo:
            self.ufo.x += 3 * self.ufo_dir
            if self.ufo.right < -10 or self.ufo.left > W + 10:
                self.ufo = None
        else:
            self.ufo_timer -= 1
            if self.ufo_timer <= 0:
                self.ufo_dir = random.choice([-1, 1])
                r = self.ufo_img.get_rect(y=40)
                r.x = -r.w if self.ufo_dir > 0 else W
                self.ufo = r
                self.ufo_timer = random.randint(15 * FPS, 25 * FPS)

        self.collisions()

    def collisions(self):
        if self.pbullet:
            hit = self.pbullet.collidelist([a[0] for a in self.aliens])
            if hit >= 0:
                self.score += [10, 20, 30][self.aliens[hit][1]]
                del self.aliens[hit]
                self.pbullet = None
            elif self.ufo and self.pbullet.colliderect(self.ufo):
                self.score += random.choice([50, 100, 150, 300])
                self.ufo = None
                self.pbullet = None
        # shields absorb shots from both sides
        for shot_list in ([self.pbullet] if self.pbullet else [], self.bombs):
            for shot in list(shot_list):
                i = shot.collidelist(self.shields)
                if i >= 0:
                    del self.shields[i]
                    if shot is self.pbullet:
                        self.pbullet = None
                    else:
                        self.bombs.remove(shot)
        for a in self.aliens:  # aliens eat shields
            self.shields = [s for s in self.shields if not s.colliderect(a[0])]
        for b in list(self.bombs):
            if b.colliderect(self.player):
                self.bombs.remove(b)
                self.lives -= 1
                self.bombs.clear()
                self.pbullet = None
                if self.lives <= 0:
                    self.game_over()
                return
        if any(a[0].bottom >= self.player.top for a in self.aliens):
            self.lives = 0
            self.game_over()
            return
        if not self.aliens:
            self.level += 1
            self.new_level()

    def game_over(self):
        self.high = max(self.high, self.score)
        self.save_high()
        self.state = "over"

    # ---------- drawing ----------
    def text(self, s, font, color, **pos):
        img = font.render(s, True, color)
        self.screen.blit(img, img.get_rect(**pos))

    def draw(self):
        self.screen.fill((0, 0, 0))
        if self.state == "title":
            self.text("SPACE INVADERS", self.big, (80, 255, 120), center=(W // 2, 200))
            self.text("Arrows / A-D move    SPACE fire    P pause    ESC quit", self.font, (200, 200, 200), center=(W // 2, 300))
            self.text(f"High score: {self.high}", self.font, (255, 200, 60), center=(W // 2, 360))
            self.text("Press SPACE to start", self.font, (255, 255, 255), center=(W // 2, 440))
        else:
            for a in self.aliens:
                self.screen.blit(self.alien_imgs[a[1]][self.frame], a[0])
            for s in self.shields:
                pygame.draw.rect(self.screen, (60, 200, 60), s)
            if self.ufo:
                self.screen.blit(self.ufo_img, self.ufo)
            self.screen.blit(self.ship_img, self.player)
            if self.pbullet:
                pygame.draw.rect(self.screen, (255, 255, 255), self.pbullet)
            for b in self.bombs:
                pygame.draw.rect(self.screen, (255, 120, 120), b)
            pygame.draw.line(self.screen, (60, 200, 60), (0, H - 20), (W, H - 20), 2)
            self.text(f"SCORE {self.score}", self.font, (255, 255, 255), topleft=(15, 10))
            self.text(f"HI {max(self.high, self.score)}", self.font, (255, 200, 60), midtop=(W // 2, 10))
            self.text(f"LEVEL {self.level}", self.font, (200, 200, 200), topright=(W - 15, 10))
            for i in range(max(self.lives - 1, 0)):
                self.screen.blit(pygame.transform.scale(self.ship_img, (30, 18)), (15 + i * 38, H - 18))
            if self.state == "over":
                self.text("GAME OVER", self.big, (255, 80, 80), center=(W // 2, 260))
                self.text("Press ENTER to play again", self.font, (255, 255, 255), center=(W // 2, 330))
            elif self.state == "paused":
                self.text("PAUSED", self.big, (255, 255, 255), center=(W // 2, 280))
        pygame.display.flip()

    # ---------- main loop ----------
    def run(self):
        while True:
            for e in pygame.event.get():
                if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                    return
                if e.type == pygame.KEYDOWN:
                    if self.state == "title" and e.key == pygame.K_SPACE:
                        self.reset()
                        self.state = "play"
                    elif self.state == "play":
                        if e.key == pygame.K_SPACE and not self.pbullet:
                            self.pbullet = pygame.Rect(self.player.centerx - 2, self.player.top - 14, 4, 14)
                        elif e.key == pygame.K_p:
                            self.state = "paused"
                    elif self.state == "paused" and e.key == pygame.K_p:
                        self.state = "play"
                    elif self.state == "over" and e.key in (pygame.K_RETURN, pygame.K_SPACE):
                        self.reset()
                        self.state = "play"
            if self.state == "play":
                self.update(pygame.key.get_pressed())
            self.draw()
            self.clock.tick(FPS)


def main():
    try:
        Game().run()
    finally:
        pygame.quit()
    sys.exit(0)


if __name__ == "__main__":
    main()
