import os

from core.animation import load_animation
from objects.attacks import AoEPulse, MeleeHit
from players.directional_player import DirectionalPlayer, load_sound_if_exists
from settings import ASSETS_DIR


FRANK_DIR = os.path.join(ASSETS_DIR, "Characters", "Frank")
SOUNDS_DIR = os.path.join(ASSETS_DIR, "UI", "Sounds")
FRANK_SCALE = 0.085
FRANK_ATTACK_CD_MS = 1000
FRANK_WINDUP_MS = 600
FRANK_ATTACK_SFX = os.path.join(SOUNDS_DIR, "frank_attack.ogg")
FRANK_ULT_SFX = os.path.join(SOUNDS_DIR, "frank_ult.ogg")


class Frank(DirectionalPlayer):
    _assets_loaded = False
    _animations_cache = None
    _attack_sound = None
    _ult_sound = None

    @classmethod
    def load_assets(cls):
        if cls._assets_loaded:
            return

        def load(folder):
            return load_animation(os.path.join(FRANK_DIR, folder), scale=FRANK_SCALE)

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
            "ult_down": load("Ult_Down"),
            "ult_left": load("Ult_Left"),
            "ult_right": load("Ult_Right"),
            "dying_up": load("Dying_up"),
            "dying_down": load("Dying_Down"),
            "dying_left": load("Dying_Left"),
            "dying_right": load("Dying_Right"),
        }
        cls._attack_sound = load_sound_if_exists(FRANK_ATTACK_SFX)
        cls._ult_sound = load_sound_if_exists(FRANK_ULT_SFX)
        cls._assets_loaded = True

    def __init__(self, x, y, *, controls=None):
        self.__class__.load_assets()
        animations = self.__class__._animations_cache

        super().__init__(
            x,
            y,
            animations,
            base_health=7000,
            base_damage=1100,
            speed=1.8,
            frame_delay=14,
            attack_cooldown_ms=FRANK_ATTACK_CD_MS,
            ult_cooldown_ms=6000,
            controls=controls,
            hitbox_inset_ratio=0.45,
        )
        self.hitbox_offset_y = -10
        self.attack_sound = self.__class__._attack_sound
        self.ult_sound = self.__class__._ult_sound

    def try_attack(self, now_ms):
        if not self.can_attack(now_ms):
            return []

        self.mark_attack(now_ms)
        self.set_state("attack")
        slam = MeleeHit(
            owner=self,
            damage=self.damage,
            radius=60,
            delay_ms=FRANK_WINDUP_MS,
            offset_forward=35,
            color=None,
        )
        slam.start(now_ms)
        return [slam]

    def try_ult(self, now_ms):
        if not self.can_use_ult(now_ms):
            return []

        self.mark_ult(now_ms)
        self.set_state("ult")
        self._play_sound(self.ult_sound)
        smash = AoEPulse(
            owner=self,
            radius=100,
            damage=1200,
            duration_ms=400,
            interval_ms=200,
            color=None,
            stun_duration_ms=1200,
        )
        smash.start(now_ms)
        return [smash]
