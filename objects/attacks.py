import math
import pygame


def _dir_vector(direction: str):
    if direction == "right":
        return (1, 0)
    if direction == "left":
        return (-1, 0)
    if direction == "up":
        return (0, -1)
    if direction == "down":
        return (0, 1)
    return (0, 0)


class Boomerang:
    def __init__(self, x, y, direction, speed, max_distance, damage, owner, *, color=(200, 200, 50), on_return=None):
        self.x = x
        self.y = y
        self.owner = owner
        self.damage = damage
        self.direction = direction
        self.speed = speed
        self.max_distance = max_distance
        self.color = color
        self.on_return = on_return
        self.hit_targets = set()

        self.travelled = 0
        self.returning = False
        self.alive = True

        self.width = 14
        self.height = 6

    def update(self, dt_ms=0, now_ms=None, collision_rects=None):
        if not self.alive:
            return

        if not self.returning:
            dx, dy = _dir_vector(self.direction)
            self.travelled += abs(dx * self.speed) + abs(dy * self.speed)
            if self.travelled >= self.max_distance:
                self.returning = True
        else:
            # Head toward owner when returning
            dx = self.owner.x - self.x
            dy = self.owner.y - self.y
            dist = max(1, math.hypot(dx, dy))
            dx /= dist
            dy /= dist
            if dist <= self.speed * 1.2:
                self.alive = False
                if self.on_return:
                    self.on_return()
                return

        self.x += dx * self.speed
        self.y += dy * self.speed

    def get_rect(self):
        return pygame.Rect(self.x - self.width // 2, self.y - self.height // 2, self.width, self.height)

    def draw(self, surface):
        pygame.draw.rect(surface, self.color, self.get_rect())


class Pickaxe:
    """Forward-only projectile that can optionally animate spin frames."""

    def __init__(
        self,
        x,
        y,
        direction,
        speed,
        max_distance,
        damage,
        owner,
        *,
        frames=None,
        frame_interval_ms=60,
        start_delay_ms=0,
        color=(220, 220, 80),
    ):
        self.x = x
        self.y = y
        self.direction = direction
        self.speed = speed
        self.max_distance = max_distance
        self.damage = damage
        self.owner = owner
        self.color = color

        self.frames = frames or []
        self.spin_frame = None
        self.rotated_frame = None
        self.angle = 0
        self.rotation_step_deg = 60  # adjust for faster/slower spin
        self.frame_interval_ms = frame_interval_ms
        self.next_frame_ms = 0
        self.frame_index = 0

        self.start_delay_ms = start_delay_ms
        self.travelled = 0
        self.alive = True
        self.hit_targets = set()

        if len(self.frames) == 1:
            self.spin_frame = self.frames[0]
            self.frames = []  # switch to rotation mode
            self.rotated_frame = self.spin_frame

        if self.frames:
            self.width, self.height = self.frames[0].get_size()
        elif self.spin_frame:
            self.width, self.height = self.spin_frame.get_size()
        else:
            self.width = 20
            self.height = 12

    def update(self, dt_ms=0, now_ms=None, collision_rects=None):
        if not self.alive:
            return

        if self.start_delay_ms > 0:
            self.start_delay_ms -= dt_ms
            return

        dx, dy = _dir_vector(self.direction)
        self.x += dx * self.speed
        self.y += dy * self.speed
        self.travelled += abs(dx * self.speed) + abs(dy * self.speed)

        if self.max_distance and self.travelled >= self.max_distance:
            self.alive = False
            return

        if collision_rects:
            if any(self.get_rect().colliderect(col) for col in collision_rects):
                self.alive = False
                return

        # Optional spin frames
        if self.frames and now_ms is not None:
            if now_ms >= self.next_frame_ms:
                self.next_frame_ms = now_ms + self.frame_interval_ms
                self.frame_index = (self.frame_index + 1) % len(self.frames)

        # Single-frame auto-rotation
        if self.spin_frame is not None and now_ms is not None:
            if now_ms >= self.next_frame_ms:
                self.next_frame_ms = now_ms + self.frame_interval_ms
                self.angle = (self.angle + self.rotation_step_deg) % 360
                self.rotated_frame = pygame.transform.rotate(self.spin_frame, self.angle)
                self.width, self.height = self.rotated_frame.get_size()

    def get_rect(self):
        return pygame.Rect(
            self.x - self.width // 2,
            self.y - self.height // 2,
            self.width,
            self.height,
        )

    def draw(self, surface):
        if not self.alive:
            return

        if self.frames:
            frame = self.frames[self.frame_index]
            rect = frame.get_rect(center=(self.x, self.y))
            surface.blit(frame, rect)
        elif self.spin_frame is not None and self.rotated_frame is not None:
            rect = self.rotated_frame.get_rect(center=(self.x, self.y))
            surface.blit(self.rotated_frame, rect)
        else:
            pygame.draw.rect(surface, self.color, self.get_rect())


class AoEPulse:
    def __init__(self, owner, radius, damage, duration_ms, interval_ms=400, *, follow_owner=True, color=(255, 120, 120), stun_duration_ms=0):
        self.owner = owner
        self.radius = radius
        self.damage = damage
        self.duration_ms = duration_ms
        self.interval_ms = interval_ms
        self.follow_owner = follow_owner
        self.color = color
        self.stun_duration_ms = stun_duration_ms

        self.started_ms = 0
        self.next_tick_ms = 0
        self.alive = True
        self.pending_tick = False
        self.tick_id = 0
        self.hit_targets = set()

    def start(self, now_ms):
        self.started_ms = now_ms
        self.next_tick_ms = now_ms
        self.pending_tick = False
        self.tick_id = 0
        self.hit_targets = set()

    def update(self, dt_ms=0, now_ms=None, collision_rects=None):
        if not self.alive or now_ms is None:
            return

        if now_ms >= self.started_ms + self.duration_ms:
            self.alive = False
            return

        if now_ms >= self.next_tick_ms:
            self.next_tick_ms = now_ms + self.interval_ms
            self.pending_tick = True
            self.tick_id += 1
            self.hit_targets = set()

    def draw(self, surface):
        if not self.color:
            return
        pos = (int(self.owner.x), int(self.owner.y)) if self.follow_owner else (0, 0)
        alpha = 80
        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        pygame.draw.circle(overlay, (*self.color, alpha), pos, self.radius, width=2)
        surface.blit(overlay, (0, 0))


class MeleeHit:
    def __init__(self, owner, damage, radius, duration_ms=150, delay_ms=0, *, offset_forward=0, color=(200, 80, 80)):
        self.owner = owner
        self.damage = damage
        self.radius = radius
        self.duration_ms = duration_ms
        self.delay_ms = delay_ms
        self.offset_forward = offset_forward
        self.color = color

        self.created_ms = 0
        self.alive = True
        self.active = False
        self.hit_targets = set()

    def start(self, now_ms):
        self.created_ms = now_ms

    def _center(self):
        dx, dy = _dir_vector(self.owner.direction)
        return (
            self.owner.x + dx * self.offset_forward,
            self.owner.y + dy * self.offset_forward,
        )

    def center(self):
        return self._center()

    def update(self, dt_ms=0, now_ms=None, collision_rects=None):
        if not self.alive or now_ms is None:
            return

        if not self.active:
            if now_ms >= self.created_ms + self.delay_ms:
                self.active = True
                self.active_until = now_ms + self.duration_ms
            else:
                return

        if now_ms >= self.active_until:
            self.alive = False

    def draw(self, surface):
        if not self.active or not self.color:
            return
        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        center = (int(self._center()[0]), int(self._center()[1]))
        pygame.draw.circle(overlay, (*self.color, 120), center, self.radius)
        surface.blit(overlay, (0, 0))


class Bomb:
    def __init__(self, x, y, direction, speed, travel_distance, damage_center, damage_side, owner, *, explosion_radius=70, color=(120, 200, 255), big_bomb=False):
        self.x = x
        self.y = y
        self.start_y = y
        self.owner = owner
        self.direction = direction
        self.speed = speed
        self.travel_distance = travel_distance
        self.damage_center = damage_center
        self.damage_side = damage_side
        self.explosion_radius = explosion_radius
        self.color = color
        self.big_bomb = big_bomb

        self.distance = 0
        self.state = "flying"  # or "exploding"
        self.explosion_timer_ms = 0
        self.explosion_duration_ms = 250
        self.alive = True
        self.hit_targets = set()

    def update(self, dt_ms=0, now_ms=None, collision_rects=None):
        if not self.alive:
            return

        if self.state == "flying":
            dx, dy = _dir_vector(self.direction)
            self.x += dx * self.speed
            self.y += dy * self.speed
            self.distance += abs(dx * self.speed) + abs(dy * self.speed)

            if self.distance >= self.travel_distance:
                self.state = "exploding"
                self.explosion_timer_ms = now_ms or 0
        else:
            if now_ms is not None and now_ms >= self.explosion_timer_ms + self.explosion_duration_ms:
                self.alive = False

    def draw(self, surface):
        if self.state == "flying":
            # Simple arc visual by offsetting y with a sine curve based on distance
            progress = min(1.0, self.distance / max(1, self.travel_distance))
            height_offset = math.sin(math.pi * progress) * 35
            pos = (int(self.x), int(self.start_y - height_offset))
            pygame.draw.circle(surface, self.color, pos, 8)
        else:
            overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
            cx, cy = int(self.x), int(self.y)
            radius = self.explosion_radius if not self.big_bomb else int(self.explosion_radius * 1.2)
            pygame.draw.circle(overlay, (255, 200, 80, 120), (cx, cy), radius, width=4)

            # Cross shape arms
            arm = radius + 20
            pygame.draw.line(overlay, (255, 150, 80, 150), (cx - arm, cy), (cx + arm, cy), width=6)
            pygame.draw.line(overlay, (255, 150, 80, 150), (cx, cy - arm), (cx, cy + arm), width=6)
            surface.blit(overlay, (0, 0))
