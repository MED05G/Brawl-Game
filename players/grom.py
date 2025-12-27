import os

from core.animation import load_animation
from objects.attacks import Bomb
from players.directional_player import DirectionalPlayer, load_sound_if_exists
from settings import ASSETS_DIR


GROM_DIR = os.path.join(ASSETS_DIR, "Characters", "Grom")
SOUNDS_DIR = os.path.join(ASSETS_DIR, "UI", "Sounds")
GROM_SCALE = 0.028
GROM_ATTACK_CD_MS = 900
GROM_ATTACK_SFX = os.path.join(SOUNDS_DIR, "grom_attack.ogg")
GROM_ULT_SFX = os.path.join(SOUNDS_DIR, "grom_ult.ogg")


class Grom(DirectionalPlayer):
    _assets_loaded = False
    _animations_cache = None
    _attack_sound = None
    _ult_sound = None

    @classmethod
    def load_assets(cls):
        if cls._assets_loaded:
            return

        def load(folder):
            return load_animation(os.path.join(GROM_DIR, folder), scale=GROM_SCALE)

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
            "dying_up": load("Dying_up"),
            "dying_down": load("Dying_Down"),
            "dying_left": load("Dying_Left"),
            "dying_right": load("Dying_Right"),
        }
        cls._attack_sound = load_sound_if_exists(GROM_ATTACK_SFX)
        cls._ult_sound = load_sound_if_exists(GROM_ULT_SFX)
        cls._assets_loaded = True

    def __init__(self, x, y, *, controls=None):
        self.__class__.load_assets()
        animations = self.__class__._animations_cache

        super().__init__(
            x,
            y,
            animations,
            base_health=3000,
            base_damage=900,
            speed=2.5,
            frame_delay=6,
            attack_cooldown_ms=GROM_ATTACK_CD_MS,
            ult_cooldown_ms=4000,
            controls=controls,
        )
        self.attack_sound = self.__class__._attack_sound
        self.ult_sound = self.__class__._ult_sound

    def try_attack(self, now_ms):
        if not self.can_attack(now_ms):
            return []

        self.mark_attack(now_ms)
        self.set_state("attack")
        bomb = Bomb(
            self.x,
            self.y,
            self.direction,
            speed=8,
            travel_distance=130,
            damage_center=self.damage,
            damage_side=600,
            owner=self,
            explosion_radius=70,
        )
        return [bomb]

    def try_ult(self, now_ms):
        if not self.can_use_ult(now_ms):
            return []

        self.mark_ult(now_ms)
        self.set_state("ult")
        self._play_sound(self.ult_sound)
        big_bomb = Bomb(
            self.x,
            self.y,
            self.direction,
            speed=9,
            travel_distance=140,
            damage_center=1400,
            damage_side=900,
            owner=self,
            explosion_radius=120,
            color=(255, 180, 120),
            big_bomb=True,
        )
        return [big_bomb]
