import pygame

SUPER_TIME_TO_FULL_SEC = 18  # passive super fill time to full if no hits
SUPER_HIT_GAIN_MULT = 1.5    # hits grant extra charge
HEAL_DELAY_MS = 2200         # wait after taking damage before self-heal
HEAL_PER_SEC = 80            # passive healing rate once delay passes


class BasePlayer:
    def __init__(self, x, y, base_health=1200, base_damage=200, speed=3):
        # Position
        self.x = x
        self.y = y
        self.hitbox_offset_y = 0
        self.hitbox_offset_x = 0

        # Base stats
        self.base_health = base_health
        self.base_damage = base_damage
        self.speed = speed

        # Dynamic stats
        self.cubes = 0
        self.max_health = base_health
        self.health = base_health
        self.damage = base_damage
        self.hitbox_padding = 0  
        self.stunned_until_ms = 0
        self.super_charge = 0
        self.super_max = max(1, base_health)
        self.super_regen_per_sec = self.super_max / SUPER_TIME_TO_FULL_SEC
        self.last_damage_ms = 0

        # Player state
        self.alive = True
        self.width, self.height = 50, 70  # temporary hitbox size (updated by animation later) 
        self.is_enemy = False  # distinguish neutral enemies from player-controlled brawlers

    # ----------------------------
    # MOVEMENT
    # ----------------------------
    def move(self, dx, dy):
        """Move player by dx, dy (Carl overrides animation handling)."""
        self.x += dx
        self.y += dy

    # ----------------------------
    # DAMAGE SYSTEM
    # ----------------------------
    def take_damage(self, amount, *, now_ms=None, stun_ms=0):
        if not self.alive:
            return 0

        dealt = min(amount, self.health)
        self.health -= dealt
        if now_ms is not None:
            self.last_damage_ms = now_ms
        if stun_ms and now_ms is not None:
            self.apply_stun(stun_ms, now_ms)

        if self.health <= 0:
            self.health = 0
            self.alive = False
            self.on_death()  # child classes implement animation
        return dealt

    def on_death(self):
        """To be overridden by brawler implementations."""
        pass

    # ----------------------------
    # POWER CUBE BUFFS
    # ----------------------------
    def apply_cube_buff(self):
        """After picking a cube, update stats based on cube count."""
        # +400 HP per cube
        self.max_health = self.base_health + (self.cubes * 400)
        prev_ratio = self.super_charge / self.super_max if self.super_max else 0
        self.super_max = max(1, self.max_health)
        self.super_charge = min(self.super_max, int(self.super_max * prev_ratio))
        self.super_regen_per_sec = self.super_max / SUPER_TIME_TO_FULL_SEC

        # Keep the same health percentage when max increases
        if self.health > 0:
            percent = self.health / (self.max_health - 400) if self.max_health > 400 else 1
        else:
            percent = 0

        self.health = int(self.max_health * percent)

        # Damage +10% per cube
        self.damage = int(self.base_damage * (1 + 0.10 * self.cubes))

    # ----------------------------
    # SUPER / ULT METER
    # ----------------------------
    def add_super_charge(self, amount):
        if amount <= 0:
            return
        self.super_charge = min(self.super_max, self.super_charge + int(amount))

    def gain_super_from_damage(self, damage_amount):
        """Fill super based on damage dealt."""
        boosted = damage_amount * SUPER_HIT_GAIN_MULT
        self.add_super_charge(boosted)

    def consume_super(self):
        self.super_charge = 0

    def super_ready(self):
        return self.super_charge >= self.super_max

    # ----------------------------
    # HEALING
    # ----------------------------
    def heal(self, amount):
        if amount <= 0 or not self.alive:
            return
        self.health = min(self.max_health, self.health + int(amount))

    # ----------------------------
    # STUN
    # ----------------------------
    def apply_stun(self, duration_ms, now_ms):
        """Extend stun timer; movement/attacks are disabled while stunned."""
        if duration_ms <= 0 or now_ms is None:
            return
        self.stunned_until_ms = max(self.stunned_until_ms, now_ms + duration_ms)

    def is_stunned(self, now_ms):
        if now_ms is None:
            return False
        return now_ms < self.stunned_until_ms

    # ----------------------------
    # HITBOX
    # ----------------------------
    def get_rect(self):
        pad = min(self.hitbox_padding, self.width // 2 - 1, self.height // 2 - 1)
        w = max(1, self.width - 2 * pad)
        h = max(1, self.height - 2 * pad)
        rect = pygame.Rect(
            self.x - self.width // 2 + pad,
            self.y - self.height // 2 + pad,
            w,
            h
        )
        offset_x = getattr(self, "hitbox_offset_x", 0)
        offset_y = getattr(self, "hitbox_offset_y", 0)
        if offset_x or offset_y:
            rect.move_ip(offset_x, offset_y)
        return rect
