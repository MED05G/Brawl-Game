import os

from core.animation import load_animation
from objects.attacks import Pickaxe
from players.directional_player import DirectionalPlayer, load_sound_if_exists
from settings import ASSETS_DIR


CARL_DIR = os.path.join(ASSETS_DIR, "Characters", "Carl")
SOUNDS_DIR = os.path.join(ASSETS_DIR, "UI", "Sounds")
CARL_SCALE = 0.025
CARL_ATTACK_CD_MS = 0
CARL_ULT_DURATION_MS = 3000
CARL_BOOST_PERCENT = 0.40
CARL_PICKAXE_SPEED = 8  
CARL_PICKAXE_RANGE = 200
CARL_PICKAXE_SCALE = 0.12  
CARL_PICKAXE_FRAME_MS = 80
CARL_ULT_DAMAGE_MULT = 1.35
CARL_ULT_PICKAXE_OFFSETS = (-18, -6, 6, 18)
CARL_ATTACK_SFX = os.path.join(SOUNDS_DIR, "carl_attack.ogg")
CARL_ULT_SFX = os.path.join(SOUNDS_DIR, "carl_ult.ogg")


class Carl(DirectionalPlayer):
    _assets_loaded = False
    _animations_cache = None
    _pickaxe_frames_cache = None
    _attack_sound = None
    _ult_sound = None

    @classmethod
    def load_assets(cls):
        if cls._assets_loaded:
            return

        def load(folder):
            return load_animation(os.path.join(CARL_DIR, folder), scale=CARL_SCALE)

        cls._animations_cache = {
            "standing_up": load("Standing_Up"),
            "standing_down": load("Standing_Down"),
            "standing_left": load("Standing_Left"),
            "standing_right": load("Standing_Right"),
            "running_up": load("Running_Up"),
            "running_down": load("Running_Down"),
            "running_left": load("Running_Left"),
            "running_right": load("Running_Right"),
            "attack_up": load("Attack_Up"),
            "attack_down": load("Attack_Down"),
            "attack_left": load("Attack_Left"),
            "attack_right": load("Attack_Right"),
            "ult_up": load("Ult_Up"),
            "ult_down": load("Ult_down"),
            "ult_left": load("Ult_Left"),
            "ult_right": load("Ult_Right"),
            "dying_up": load("dying_up"),
            "dying_down": load("dying_Down"),
            "dying_left": load("dying_Left"),
            "dying_right": load("dying_Right"),
        }
        cls._pickaxe_frames_cache = cls._load_pickaxe_frames_static()
        cls._attack_sound = load_sound_if_exists(CARL_ATTACK_SFX)
        cls._ult_sound = load_sound_if_exists(CARL_ULT_SFX)
        cls._assets_loaded = True

    def __init__(self, x, y, *, controls=None):
        self.__class__.load_assets()
        animations = self.__class__._animations_cache

        super().__init__(
            x,
            y,
            animations,
            base_health=2800,
            base_damage=500,
            speed=3,
            frame_delay=4,
            attack_cooldown_ms=CARL_ATTACK_CD_MS,
            ult_cooldown_ms=CARL_ULT_DURATION_MS,
            controls=controls,
            hitbox_inset_ratio=0.4,
        )

        self.pickaxe_frames = self.__class__._pickaxe_frames_cache
        self.attack_sound = self.__class__._attack_sound
        self.ult_sound = self.__class__._ult_sound

    @classmethod
    def _load_pickaxe_frames_static(cls):
        weapon_dir = os.path.join(CARL_DIR, "Weapon")
        if not os.path.isdir(weapon_dir):
            return []

        pngs = [f for f in os.listdir(weapon_dir) if f.lower().endswith(".png")]
        if not pngs:
            return []

        try:
            return load_animation(weapon_dir, scale=CARL_PICKAXE_SCALE)
        except SystemExit:
            return []

    def _dir_vector(self):
        if self.direction == "right":
            return (1, 0)
        if self.direction == "left":
            return (-1, 0)
        if self.direction == "up":
            return (0, -1)
        if self.direction == "down":
            return (0, 1)
        return (0, 0)

    def _spawn_pickaxe(self, damage, speed, range_px, *, offset=0, start_delay_ms=0):
        dx, dy = self._dir_vector()
        # perpendicular offset for small spread
        perp_x, perp_y = -dy, dx
        start_x = self.x + dx * (self.width // 2 + 10) + perp_x * offset
        start_y = self.y + dy * (self.height // 2 + 10) + perp_y * offset

        return Pickaxe(
            start_x,
            start_y,
            self.direction,
            speed=speed,
            max_distance=range_px,
            damage=damage,
            owner=self,
            frames=self.pickaxe_frames,
            frame_interval_ms=CARL_PICKAXE_FRAME_MS,
            start_delay_ms=start_delay_ms,
        )

    def try_attack(self, now_ms):
        if not self.can_attack(now_ms):
            return []

        self.mark_attack(now_ms)
        self.set_state("attack")
        return []  # projectiles spawned on animation frames

    def try_ult(self, now_ms):
        if not self.can_use_ult(now_ms):
            return []

        self.mark_ult(now_ms, duration_ms=CARL_ULT_DURATION_MS)
        self.set_state("ult")
        self._play_sound(self.ult_sound)
        self.apply_speed_boost(CARL_BOOST_PERCENT, CARL_ULT_DURATION_MS, now_ms)

        damage = int(self.damage * CARL_ULT_DAMAGE_MULT)
        spawned = []
        for idx, offset in enumerate(CARL_ULT_PICKAXE_OFFSETS):
            spawned.append(
                self._spawn_pickaxe(
                    damage,
                    speed=CARL_PICKAXE_SPEED + 2,
                    range_px=CARL_PICKAXE_RANGE + 60,
                    offset=offset,
                    start_delay_ms=idx * 40,
                )
            )
        return spawned

    def spawn_from_animation(self, which: int):
        if self.state.startswith("attack"):
            return [
                self._spawn_pickaxe(
                    self.damage,
                    speed=CARL_PICKAXE_SPEED,
                    range_px=CARL_PICKAXE_RANGE,
                )
            ]
        return []
