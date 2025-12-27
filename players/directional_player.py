import os
from typing import Dict, List

from settings import WIDTH, HEIGHT, KEY_UP, KEY_DOWN, KEY_LEFT, KEY_RIGHT
from players.base_player import BasePlayer, SUPER_TIME_TO_FULL_SEC, HEAL_DELAY_MS, HEAL_PER_SEC


AnimationMap = Dict[str, List]


class DirectionalPlayer(BasePlayer):
    """Shared movement/state machine for characters with directional animations."""

    def __init__(
        self,
        x: int,
        y: int,
        animations: AnimationMap,
        *,
        base_health: int = 1200,
        base_damage: int = 300,
        speed: float = 3,
        frame_delay: int = 6,
        default_direction: str = "down",
        hitbox_inset_ratio: float = 0.35,
        attack_cooldown_ms: int = 800,
        ult_cooldown_ms: int = 5000,
        controls: dict | None = None,
    ):
        if not animations:
            raise ValueError("DirectionalPlayer needs at least one animation.")

        super().__init__(x, y, base_health=base_health, base_damage=base_damage, speed=speed)

        self.animations = animations
        self.direction = default_direction
        self.state = self._pick_default_state(default_direction)

        # Controls
        controls = controls or {}
        self.key_up = controls.get("up", KEY_UP)
        self.key_down = controls.get("down", KEY_DOWN)
        self.key_left = controls.get("left", KEY_LEFT)
        self.key_right = controls.get("right", KEY_RIGHT)

        # Animation control
        self.frame_index = 0
        self.frame_counter = 0
        self.frame_delay = frame_delay

        # Attack timing
        self.attack_cooldown_ms = attack_cooldown_ms
        self.ult_cooldown_ms = ult_cooldown_ms
        self._next_attack_ms = 0
        self._next_ult_ms = 0
        self.spawn_bullet = 0
        self._fired_first = False
        self._fired_second = False
        self._pending_spawns = []

        # Speed boosts
        self.base_speed = speed
        self._speed_boost_factor = 1.0
        self._speed_boost_until = 0

        frame = self.animations[self.state][0]
        self.width = frame.get_width()
        self.height = frame.get_height()
        self.hitbox_padding = max(0, int(self.width * hitbox_inset_ratio))

    # ----------------------------
    # STATE HELPERS
    # ----------------------------
    def _pick_default_state(self, default_direction: str) -> str:
        preferred = f"standing_{default_direction}"
        if preferred in self.animations:
            return preferred

        for fallback in (
            "standing_down",
            "standing_up",
            "standing_left",
            "standing_right",
        ):
            if fallback in self.animations:
                return fallback

        # Last resort: first available animation key
        return next(iter(self.animations.keys()))

    def set_state(self, new_state: str, force: bool = False):
        """Map generic states to the current direction and switch animations."""
        if self.state.startswith("dying") and not force:
            return  # cannot interrupt dying animation unless forced (respawn)

        if new_state in ("standing", "running", "attack", "ult", "dying"):
            new_state = f"{new_state}_{self.direction}"

        if new_state not in self.animations:
            action = new_state.split("_", 1)[0]
            for dir_option in ("down", "up", "left", "right"):
                fallback = f"{action}_{dir_option}"
                if fallback in self.animations:
                    new_state = fallback
                    break
            else:
                return

        if new_state.startswith("attack"):
            self._fired_first = False
            self._fired_second = False
            self.spawn_bullet = 0

        if new_state != self.state:
            self.state = new_state
            self.frame_index = 0
            self.frame_counter = 0

    # ----------------------------
    # TIMERS / COOLDOWNS
    # ----------------------------
    def can_attack(self, now_ms):
        return now_ms >= self._next_attack_ms and self.alive and not self.is_stunned(now_ms)

    def mark_attack(self, now_ms):
        self._next_attack_ms = now_ms + self.attack_cooldown_ms

    def can_use_ult(self, now_ms):
        return (
            self.super_ready()
            and now_ms >= self._next_ult_ms
            and self.alive
            and not self.is_stunned(now_ms)
        )

    def mark_ult(self, now_ms, duration_ms=0):
        self._next_ult_ms = now_ms + self.ult_cooldown_ms + duration_ms
        self.consume_super()

    def apply_speed_boost(self, percent_increase: float, duration_ms: int, now_ms: int):
        self._speed_boost_factor = 1 + percent_increase
        self._speed_boost_until = now_ms + duration_ms
        self._refresh_speed()

    def _refresh_speed(self):
        self.speed = self.base_speed * self._speed_boost_factor

    # ----------------------------
    # UPDATE LOOP
    # ----------------------------
    def update(self, keys, collision_rects=None, dt_ms=0, now_ms=None):
        stunned = self.is_stunned(now_ms)

        if now_ms is not None and self._speed_boost_until and now_ms >= self._speed_boost_until:
            self._speed_boost_until = 0
            self._speed_boost_factor = 1.0
            self._refresh_speed()

        self.spawn_bullet = 0
        moving = False
        dx = dy = 0

        # Passive super regen (time-based fill)
        if dt_ms:
            self.add_super_charge(self.super_regen_per_sec * (dt_ms / 1000))
            # Passive heal after a short delay since last damage
            if (
                self.alive
                and self.health < self.max_health
                and now_ms is not None
                and now_ms - self.last_damage_ms >= HEAL_DELAY_MS
            ):
                self.heal(HEAL_PER_SEC * (dt_ms / 1000))

        if self.alive and not stunned:
            if keys[self.key_up]:
                self.direction = "up"
                dy = -self.speed
                moving = True
            elif keys[self.key_down]:
                self.direction = "down"
                dy = self.speed
                moving = True
            elif keys[self.key_left]:
                self.direction = "left"
                dx = -self.speed
                moving = True
            elif keys[self.key_right]:
                self.direction = "right"
                dx = self.speed
                moving = True

        # Allow AI-driven movement to keep run animations active
        moving = moving or getattr(self, "ai_moving", False)

        # Apply movement with collision checks
        self._move_with_collisions(dx, dy, collision_rects)

        # Clamp position so the sprite stays fully on screen
        pad = self.hitbox_padding
        effective_w = max(1, self.width - 2 * pad)
        effective_h = max(1, self.height - 2 * pad)
        half_w = effective_w // 2
        half_h = effective_h // 2
        self.x = max(half_w, min(self.x, WIDTH - half_w))
        self.y = max(half_h, min(self.y, HEIGHT - half_h))

        # Cancel attack if player starts moving
        if self.state.startswith("attack") and moving:
            self.set_state("running")

        # Choose idle/run when not in special actions
        if not (
            self.state.startswith("attack")
            or self.state.startswith("ult")
            or self.state.startswith("dying")
        ):
            if stunned:
                self.set_state("standing")
            elif moving:
                self.set_state("running")
            else:
                self.set_state("standing")

        # Animation progression
        frames = self.animations[self.state]
        self.frame_counter += 1

        if self.frame_counter >= self.frame_delay:
            self.frame_counter = 0
            self.frame_index += 1

            # Attack: trigger bullets based on animation thirds
            if self.state.startswith("attack"):
                total = len(frames)
                first_trigger = max(0, total // 3)
                second_trigger = max(first_trigger + 1, (2 * total) // 3)

                if self.frame_index == first_trigger and not self._fired_first:
                    self.spawn_bullet = 1
                    self._fired_first = True
                    self._pending_spawns.extend(self.spawn_from_animation(self.spawn_bullet))

                if self.frame_index == second_trigger and not self._fired_second:
                    self.spawn_bullet = 2
                    self._fired_second = True
                    self._pending_spawns.extend(self.spawn_from_animation(self.spawn_bullet))

                if self.frame_index >= total:
                    self.set_state("standing")
                    return

            # Ult: return to standing after finishing
            elif self.state.startswith("ult"):
                if self.frame_index >= len(frames):
                    self.set_state("standing")
                    return

            # Dying: freeze on last frame
            elif self.state.startswith("dying"):
                if self.frame_index >= len(frames):
                    self.frame_index = len(frames) - 1
                    return

            # Idle/run: loop
            else:
                if self.frame_index >= len(frames):
                    self.frame_index = 0

        # Reset AI movement flag (set by bot intent) after using it for animation/state
        if hasattr(self, "ai_moving"):
            self.ai_moving = False

    def _move_with_collisions(self, dx, dy, collision_rects):
        if not dx and not dy:
            return

        if not collision_rects:
            self.move(dx, dy)
            return

        dx_int = int(round(dx))
        dy_int = int(round(dy))

        new_x, new_y = self.x, self.y
        base_rect = self.get_rect()

        # Horizontal movement
        if dx_int:
            rect_x = base_rect.move(dx_int, 0)
            if not any(rect_x.colliderect(col) for col in collision_rects):
                new_x += dx

        # Vertical movement (respect any accepted horizontal shift)
        rect_after_x = base_rect.move(int(round(new_x - self.x)), 0)
        if dy_int:
            rect_y = rect_after_x.move(0, dy_int)
            if not any(rect_y.colliderect(col) for col in collision_rects):
                new_y += dy

        self.x, self.y = new_x, new_y

    # ----------------------------
    # DRAW AND STATE RESET
    # ----------------------------
    def draw(self, surface):
        frames = self.animations[self.state]
        frame = frames[self.frame_index]
        rect = frame.get_rect(center=(self.x, self.y))
        surface.blit(frame, rect)

    def on_death(self):
        self.set_state("dying")

    def respawn(self):
        """Restore health and reset animation state."""
        self.health = self.max_health
        self.alive = True
        self.direction = "down"
        self.stunned_until_ms = 0
        self.super_charge = 0
        self.super_regen_per_sec = self.super_max / SUPER_TIME_TO_FULL_SEC
        self.set_state("standing", force=True)
        self.frame_index = 0
        self.frame_counter = 0

    def _play_sound(self, sound):
        if not sound:
            return
        try:
            sound.play()
        except Exception:
            pass

    # ----------------------------
    # ATTACK/ULT PLACEHOLDERS (override in subclasses)
    # ----------------------------
    def try_attack(self, now_ms):
        if not self.can_attack(now_ms):
            return []
        self.mark_attack(now_ms)
        return []

    def try_ult(self, now_ms):
        if not self.can_use_ult(now_ms):
            return []
        self.mark_ult(now_ms)
        return []

    # ----------------------------
    # SPAWN HELPERS
    # ----------------------------
    def spawn_from_animation(self, which: int):
        """Override in subclasses to spawn projectiles on animation frames."""
        return []

    def consume_spawned(self):
        """Fetch projectiles queued during animation-driven attacks."""
        spawned, self._pending_spawns = self._pending_spawns, []
        return spawned


def load_if_exists(path: str, scale=None):
    """Load animation frames if the folder exists; otherwise return None."""
    if os.path.isdir(path):
        from core.animation import load_animation

        return load_animation(path, scale=scale)
    return None


def load_sound_if_exists(path: str):
    if not os.path.isfile(path):
        return None
    try:
        import pygame
        return pygame.mixer.Sound(path)
    except Exception:
        return None
