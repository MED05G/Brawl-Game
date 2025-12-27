import os
import pygame

from core.animation import load_animation
from objects.attacks import Pickaxe, MeleeHit
from players.directional_player import DirectionalPlayer, load_sound_if_exists
from settings import ASSETS_DIR


SAM_DIR = os.path.join(ASSETS_DIR, "Characters", "Sam")
SOUNDS_DIR = os.path.join(ASSETS_DIR, "UI", "Sounds")
SAM_SCALE = 0.06
SAM_ATTACK_CD_MS = 800
SAM_SPEED_BOOST_MS = 1500
SAM_PUNCH_SCALE = 0.22
SAM_PUNCH_FRAME_MS = 300
SAM_PUNCH_SPEED = 5
SAM_PUNCH_RANGE = 150  
SAM_ULT_PUNCH_SCALE = 0.30
SAM_ULT_PUNCH_RANGE = 280  
SAM_ULT_PUNCH_DAMAGE = 1200
SAM_ATTACK_SPAWN_FRAME = 2  
SAM_ULT_SPAWN_FRAME = 5
SAM_ATTACK_SFX = os.path.join(SOUNDS_DIR, "sam_attack.ogg")
SAM_ULT_SFX = os.path.join(SOUNDS_DIR, "sam_ult.ogg")


class Sam(DirectionalPlayer):
    _assets_loaded = False
    _animations_cache = None
    _punch_frames_cache = None
    _ult_punch_frames_cache = None
    _attack_sound = None
    _ult_sound = None

    @classmethod
    def load_assets(cls):
        if cls._assets_loaded:
            return

        def load(folder):
            return load_animation(os.path.join(SAM_DIR, folder), scale=SAM_SCALE)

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
            "dying_up": load("Dying_Up"),
            "dying_down": load("Dying_Down"),
            "dying_left": load("Dying_Left"),
            "dying_right": load("Dying_Right"),
        }
        cls._punch_frames_cache = cls._load_punch_frames_static()
        cls._ult_punch_frames_cache = cls._load_ult_punch_frames_static()
        cls._attack_sound = load_sound_if_exists(SAM_ATTACK_SFX)
        cls._ult_sound = load_sound_if_exists(SAM_ULT_SFX)
        cls._assets_loaded = True

    def __init__(self, x, y, *, controls=None):
        self.__class__.load_assets()
        animations = self.__class__._animations_cache

        super().__init__(
            x,
            y,
            animations,
            base_health=5200,
            base_damage=600,
            speed=2.5,
            frame_delay=6,
            attack_cooldown_ms=SAM_ATTACK_CD_MS,
            ult_cooldown_ms=3000,
            controls=controls,
            hitbox_inset_ratio=0.44,
            
        )

        self.punch_frames = self.__class__._punch_frames_cache
        self.ult_punch_frames = self.__class__._ult_punch_frames_cache
        self.attack_sound = self.__class__._attack_sound
        self.ult_sound = self.__class__._ult_sound
        self._attack_spawned = False
        self._ult_spawned = False
        self.hitbox_offset_y = 0

    @classmethod
    def _load_punch_frames_static(cls):
        weapon_dir = os.path.join(SAM_DIR, "Weapon")
        if not os.path.isdir(weapon_dir):
            return []
        try:
            return load_animation(weapon_dir, scale=SAM_PUNCH_SCALE)
        except SystemExit:
            return []

    @classmethod
    def _load_ult_punch_frames_static(cls):
        weapon_dir = os.path.join(SAM_DIR, "Weapon")
        if not os.path.isdir(weapon_dir):
            return []
        try:
            return load_animation(weapon_dir, scale=SAM_ULT_PUNCH_SCALE)
        except SystemExit:
            return cls._punch_frames_cache

    def _punch_origin(self):
        # Raise spawn toward hands and offset slightly forward
        lift = self.height * 0.18
        forward = 16
        if self.direction == "left":
            return self.x - forward, self.y - lift
        if self.direction == "right":
            return self.x + forward, self.y - lift
        if self.direction == "up":
            return self.x, self.y - forward - lift
        if self.direction == "down":
            return self.x, self.y + forward - lift
        return self.x, self.y - lift

    def _spawn_punch(self, damage, range_px, frames, speed):
        start_x, start_y = self._punch_origin()
        return Pickaxe(
            start_x,
            start_y,
            self.direction,
            speed=speed,
            max_distance=range_px,
            damage=damage,
            owner=self,
            frames=frames,
            frame_interval_ms=SAM_PUNCH_FRAME_MS,
        )

    def try_attack(self, now_ms):
        if not self.can_attack(now_ms):
            return []

        self.mark_attack(now_ms)
        self.set_state("attack")
        self._attack_spawned = False
        return []

    def try_ult(self, now_ms):
        if not self.can_use_ult(now_ms):
            return []

        self.mark_ult(now_ms)
        self.set_state("ult")
        self._play_sound(self.ult_sound)
        self.apply_speed_boost(0.2, SAM_SPEED_BOOST_MS, pygame.time.get_ticks())
        self._ult_spawned = False
        return []

    def update(self, keys, collision_rects=None, dt_ms=0, now_ms=None):
        super().update(keys, collision_rects, dt_ms=dt_ms, now_ms=now_ms)

        if self.state.startswith("attack") and not self._attack_spawned:
            if self.frame_index >= SAM_ATTACK_SPAWN_FRAME:
                self._pending_spawns.append(
                    self._spawn_punch(
                        self.damage,
                        SAM_PUNCH_RANGE,
                        self.punch_frames,
                        SAM_PUNCH_SPEED,
                    )
                )
                self._attack_spawned = True

        if self.state.startswith("ult") and not self._ult_spawned:
            if self.frame_index >= SAM_ULT_SPAWN_FRAME:
                self._pending_spawns.append(
                    self._spawn_punch(
                        SAM_ULT_PUNCH_DAMAGE,
                        SAM_ULT_PUNCH_RANGE,
                        self.ult_punch_frames,
                        SAM_PUNCH_SPEED,
                    )
                )
                self._ult_spawned = True
