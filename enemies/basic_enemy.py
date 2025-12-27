import math
import pygame

from players.base_player import BasePlayer
from objects.attacks import MeleeHit


class BasicEnemy(BasePlayer):
    """Simple chaser bot that melees the nearest living player."""

    def __init__(self, x, y):
        super().__init__(x, y, base_health=900, base_damage=140, speed=2.4)
        self.is_enemy = True
        self.attack_cooldown_ms = 900
        self.last_attack_ms = 0
        self.width, self.height = 46, 62
        self.color = (180, 60, 60)

    def can_attack(self, now_ms):
        return self.alive and now_ms >= self.last_attack_ms + self.attack_cooldown_ms

    def try_attack(self, now_ms):
        if not self.can_attack(now_ms):
            return []
        self.last_attack_ms = now_ms
        return [MeleeHit(self, damage=self.damage, radius=36, duration_ms=180, offset_forward=12)]

    def update_ai(self, players, dt_ms, now_ms, collision_rects=None):
        if not self.alive:
            return []

        # Chase nearest living player
        living = [p for p in players if p and p.alive]
        if not living:
            return []
        target = min(living, key=lambda p: math.hypot(p.x - self.x, p.y - self.y))
        dx = target.x - self.x
        dy = target.y - self.y
        dist = max(1, math.hypot(dx, dy))
        step = min(self.speed, dist)

        # Basic collision avoidance: try move then revert if blocked
        proposed_x = self.x + (dx / dist) * step
        proposed_y = self.y + (dy / dist) * step
        new_rect = pygame.Rect(self.get_rect())
        new_rect.center = (proposed_x, proposed_y)
        if collision_rects and any(new_rect.colliderect(col) for col in collision_rects):
            pass  # stay put if blocked
        else:
            self.x = proposed_x
            self.y = proposed_y

        spawned = []
        if dist <= 70:
            spawned.extend(self.try_attack(now_ms))
        return spawned

    def draw(self, surface):
        if not self.alive:
            return
        pygame.draw.rect(surface, self.color, self.get_rect())
