import pygame
from settings import WIDTH, HEIGHT


class Bullet:
    _shoot_sound = None

    @classmethod
    def set_shoot_sound(cls, sound):
        """Register a cached pygame.mixer.Sound to play when bullets spawn."""
        cls._shoot_sound = sound

    def __init__(self, x, y, direction, speed, damage, owner, *, max_distance=None, piercing=False):
        self.x = x
        self.y = y
        self.direction = direction  # "left", "right", "up", "down"
        self.speed = speed
        self.damage = damage
        self.owner = owner
        self.max_distance = max_distance
        self.piercing = piercing

        self.distance_traveled = 0

        # Size/orientation based on direction
        if self.direction in ("up", "down"):
            self.width = 4
            self.height = 12
        else:
            self.width = 12
            self.height = 4

        self.alive = True
        self.hit_targets = set()
        if Bullet._shoot_sound:
            try:
                Bullet._shoot_sound.play()
            except Exception:
                # If mixer is unavailable mid-game, ignore the sound failure.
                pass

    # ------------------------------------
    # MOVEMENT
    # ------------------------------------
    def update(self, dt_ms=0, collision_rects=None, now_ms=None):
        if not self.alive:
            return

        dx = dy = 0
        if self.direction == "right":
            dx = self.speed
        elif self.direction == "left":
            dx = -self.speed
        elif self.direction == "up":
            dy = -self.speed
        elif self.direction == "down":
            dy = self.speed
        else:
            self.alive = False
            return

        self.x += dx
        self.y += dy
        self.distance_traveled += abs(dx) + abs(dy)

        if self.max_distance is not None and self.distance_traveled >= self.max_distance:
            self.alive = False

        # Kill bullet when outside screen bounds
        if (
            self.x < -50
            or self.x > WIDTH + 50
            or self.y < -50
            or self.y > HEIGHT + 50
        ):
            self.alive = False

    # ------------------------------------
    # HITBOX
    # ------------------------------------
    def get_rect(self):
        return pygame.Rect(
            self.x - self.width // 2,
            self.y - self.height // 2,
            self.width,
            self.height
        )

    # ------------------------------------
    # DRAW (placeholder)
    # ------------------------------------
    def draw(self, surface):
        rect = self.get_rect()
        color = (255, 255, 0) if not self.piercing else (255, 170, 0)
        pygame.draw.rect(surface, color, rect)  # yellow / orange bullet
