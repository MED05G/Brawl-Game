import os
import sys
import math
import threading
import random
from collections import deque
import pygame
import pytmx
from pytmx.util_pygame import load_pygame

LOADING_FRAME_MS = 6000
LOADING_MIN_MS = 800
MATCH_DURATION_MS = 10 * 60 * 1000  
TRAINING_RESPAWN_MS = 5000
TRAINING_MAX_BOTS = 6
DEFAULT_TRAINING_BOT_COUNT = 2
PAUSE_OVERLAY_COLOR = (0, 0, 0, 140)
DEATH_STAY_MS = 800

from settings import (
    FPS,
    WIDTH,
    HEIGHT,
    KEY_ATTACK,
    KEY_ULT,
    KEY2_UP,
    KEY2_DOWN,
    KEY2_LEFT,
    KEY2_RIGHT,
    KEY2_ATTACK,
    KEY2_ULT,
    FONT_PATH,
    ASSETS_DIR,
)
from objects.bullet import Bullet
from objects.attacks import Boomerang, Pickaxe, MeleeHit, AoEPulse, Bomb
from players.carl import Carl
from players.frank import Frank
from players.grom import Grom
from players.sam import Sam
from ai.bots import (
    NoKeys,
    tick_bot_decision,
    execute_bot_intent,
    AI_TICK_MS,
)
DEBUG_DRAW_COLLISIONS = False
DEBUG_DRAW_HITBOXES = False
WINNER_WAIT_FOR_INPUT = True
ENEMY_SPAWN_POINTS = [
    (WIDTH // 2, 60),
    (WIDTH // 2, HEIGHT - 60),
    (60, HEIGHT // 2),
    (WIDTH - 60, HEIGHT // 2),
]
PLAYER_CLASSES = {
    "carl": Carl,
    "sam": Sam,
    "frank": Frank,
    "grom": Grom,
}
PLAYER_KEYS = {
    pygame.K_1: "carl",
    pygame.K_2: "sam",
    pygame.K_3: "frank",
    pygame.K_4: "grom",
}
PLAYER_NAMES = {
    "carl": "Carl",
    "sam": "Sam",
    "frank": "Frank",
    "grom": "Grom",
    "random": "Random",
}

PLAYER_ORDER = list(PLAYER_CLASSES.keys())


def player_display_name(player):
    for key, cls in PLAYER_CLASSES.items():
        if isinstance(player, cls):
            return PLAYER_NAMES.get(key, key)
    return player.__class__.__name__


def _lerp(a, b, t):
    return int(a + (b - a) * max(0, min(1, t)))


def _health_gradient(t):
    """Green -> Yellow -> Red based on t (0-1)."""
    t = max(0, min(1, t))
    if t > 0.5:
        # Green to Yellow
        local = (t - 0.5) * 2
        return (
            _lerp(220, 255, local),
            _lerp(90, 210, local),
            _lerp(90, 80, local),
        )
    else:
        # Yellow to Red
        local = t * 2
        return (
            _lerp(255, 240, local),
            _lerp(210, 70, local),
            _lerp(80, 70, local),
        )


def _register_hit(actor, target):
    hit_set = getattr(actor, "hit_targets", None)
    if hit_set is None:
        actor.hit_targets = set()
        hit_set = actor.hit_targets
    if target in hit_set:
        return False
    hit_set.add(target)
    return True


def _apply_damage(actor, target, damage, now_ms, *, stun_ms=0):
    dealt = target.take_damage(damage, now_ms=now_ms, stun_ms=stun_ms)
    owner = getattr(actor, "owner", None)
    if owner and owner is not target and dealt:
        owner.gain_super_from_damage(dealt)
    return dealt


def create_bot(key, idx):
    bot = PLAYER_CLASSES[key](*ENEMY_SPAWN_POINTS[idx % len(ENEMY_SPAWN_POINTS)])
    bot.is_enemy = True
    # soften bots so they are pressure, not hard kills
    bot.speed *= 0.9
    bot.base_speed = bot.speed
    bot.max_health = int(bot.max_health * 0.85)
    bot.health = bot.max_health
    bot.damage = int(bot.damage * 0.8)
    bot.ai_key = key
    ranges = {
        "frank": (70, 90, 110),   
        "sam": (170, 210, 260),   
        "carl": (200, 240, 300),   
        "grom": (100, 120, 150),  
    }
    amin, aopt, amax = ranges.get(key, (90, 120, 150))
    bot.ai_optimal_min = amin
    bot.ai_optimal_max = amax
    bot.ai_attack_range = aopt
    return bot


def handle_combat(players, actors, now_ms):
    for actor in actors:
        if not getattr(actor, "alive", False):
            continue

        # AoE pulses tick on schedule
        if isinstance(actor, AoEPulse):
            if not actor.pending_tick:
                continue
            center = (actor.owner.x, actor.owner.y) if actor.follow_owner and actor.owner else (0, 0)
            for target in players:
                if not target or not target.alive or target is actor.owner:
                    continue
                dist = math.hypot(target.x - center[0], target.y - center[1])
                if dist <= actor.radius and _register_hit(actor, target):
                    _apply_damage(actor, target, actor.damage, now_ms, stun_ms=actor.stun_duration_ms)
            actor.pending_tick = False
            continue

        # Bomb explosions
        if isinstance(actor, Bomb):
            if actor.state != "exploding":
                continue
            radius = actor.explosion_radius if not actor.big_bomb else int(actor.explosion_radius * 1.2)
            for target in players:
                if not target or not target.alive or target is actor.owner:
                    continue
                dist = math.hypot(target.x - actor.x, target.y - actor.y)
                if dist <= radius and _register_hit(actor, target):
                    damage = actor.damage_center if dist <= radius * 0.6 else actor.damage_side
                    _apply_damage(actor, target, damage, now_ms)
            continue

        for target in players:
            owner = getattr(actor, "owner", None)
            if not target or not target.alive or target is owner:
                continue
            if getattr(owner, "is_enemy", False) and getattr(target, "is_enemy", False):
                continue

            if isinstance(actor, Bullet):
                if actor.get_rect().colliderect(target.get_rect()) and _register_hit(actor, target):
                    _apply_damage(actor, target, actor.damage, now_ms)
                    if not actor.piercing:
                        actor.alive = False
                        break

            elif isinstance(actor, Pickaxe):
                if actor.get_rect().colliderect(target.get_rect()) and _register_hit(actor, target):
                    _apply_damage(actor, target, actor.damage, now_ms)
                    actor.alive = False
                    break

            elif isinstance(actor, Boomerang):
                if actor.get_rect().colliderect(target.get_rect()) and _register_hit(actor, target):
                    _apply_damage(actor, target, actor.damage, now_ms)

            elif isinstance(actor, MeleeHit):
                if not actor.active:
                    continue
                cx, cy = actor.center()
                dist = math.hypot(target.x - cx, target.y - cy)
                if dist <= actor.radius and _register_hit(actor, target):
                    _apply_damage(actor, target, actor.damage, now_ms)


def load_collision_rects(tmx_data, tmx_path="level1.tmx"):
    """Collect collision rectangles from TMX with fallbacks."""
    rects = []

    # Named object layer "collision"
    for layer in getattr(tmx_data, "layers", []):
        if getattr(layer, "name", "").lower() == "collision":
            for obj in layer:
                rects.append(pygame.Rect(obj.x, obj.y, obj.width, obj.height))

    # Any objects as fallback
    if not rects:
        for obj in getattr(tmx_data, "objects", []):
            rects.append(pygame.Rect(obj.x, obj.y, obj.width, obj.height))

    # XML fallback (covers invisible object layers)
    if not rects:
        import xml.etree.ElementTree as ET

        try:
            root = ET.parse(tmx_path).getroot()
            for obj in root.findall(".//object"):
                x = float(obj.get("x", 0))
                y = float(obj.get("y", 0))
                w = float(obj.get("width", 0))
                h = float(obj.get("height", 0))
                rects.append(pygame.Rect(x, y, w, h))
        except Exception as exc:
            print(f"Failed to parse {tmx_path} for collisions: {exc}")

    print(f"[Collision] loaded {len(rects)} rectangles")
    return rects


def load_font(size):
    try:
        return pygame.font.Font(FONT_PATH, size)
    except Exception:
        return pygame.font.SysFont(None, size)




def cycle_choice(current_key, delta):
    if current_key not in PLAYER_ORDER:
        return PLAYER_ORDER[0]
    idx = PLAYER_ORDER.index(current_key)
    idx = (idx + delta) % len(PLAYER_ORDER)
    return PLAYER_ORDER[idx]


def training_cycle_choice(current_key, delta, exclude=None):
    options = ["random"] + [k for k in PLAYER_ORDER if k != exclude] if exclude else ["random"] + PLAYER_ORDER[:]
    if current_key not in options:
        return options[0]
    idx = options.index(current_key)
    idx = (idx + delta) % len(options)
    return options[idx]


def draw_selection_ui(
    screen,
    bg_img,
    arrow_left_idle,
    arrow_left_hover,
    arrow_right_idle,
    arrow_right_hover,
    font_title,
    font_body,
    sel1,
    sel2,
    portraits,
    sound_on,
    sound_off,
    play_idle,
    play_hover,
    muted,
    mouse_pos,
    *,
    training=False,
    bot_count=None,
):
    layout = {}
    screen.blit(bg_img, (0, 0))

    # Frame positions
    frame_w = int(WIDTH * 0.28)
    frame_h = int(HEIGHT * 0.44)
    left_frame = pygame.Rect(int(WIDTH * 0.08), int(HEIGHT * 0.26), frame_w, frame_h)
    right_frame = pygame.Rect(int(WIDTH * 0.64), int(HEIGHT * 0.26), frame_w, frame_h)
    layout["left_frame"] = left_frame
    layout["right_frame"] = right_frame

    # Frames outline (if background art lacks a frame stroke)
    pygame.draw.rect(screen, (0, 0, 0), left_frame, width=4, border_radius=10)
    pygame.draw.rect(screen, (0, 0, 0), right_frame, width=4, border_radius=10)

    # Character name labels inside frames
    def draw_name(rect, name):
        surf = font_title.render(name, True, (255, 255, 255))
        shadow = font_title.render(name, True, (0, 0, 0))
        s_rect = surf.get_rect(center=(rect.centerx, rect.top - 28))
        sh_rect = shadow.get_rect(center=s_rect.center)
        sh_rect.move_ip(2, 2)
        screen.blit(shadow, sh_rect)
        screen.blit(surf, s_rect)

    draw_name(left_frame, PLAYER_NAMES.get(sel1, sel1))
    draw_name(right_frame, PLAYER_NAMES.get(sel2, sel2))

    # Portraits (scaled to fit inside frames with padding)
    pad = 18
    def blit_portrait(key, rect):
        surf = portraits.get(key)
        if not surf:
            return
        max_w = rect.width - pad * 2
        max_h = rect.height - pad * 2
        w, h = surf.get_size()
        scale = min(max_w / w, max_h / h, 1.0)
        size = (int(w * scale), int(h * scale))
        img = pygame.transform.smoothscale(surf, size) if scale != 1.0 else surf
        dest = img.get_rect(center=rect.center)
        screen.blit(img, dest)

    blit_portrait(sel1, left_frame)
    blit_portrait(sel2, right_frame)

    # Arrows beneath each frame
    arrow_gap = 90
    arrow_y = left_frame.bottom + 50
    left_prev = arrow_left_idle.get_rect(center=(left_frame.centerx - arrow_gap // 2, arrow_y))
    left_next = arrow_right_idle.get_rect(center=(left_frame.centerx + arrow_gap // 2, arrow_y))
    right_prev = arrow_left_idle.get_rect(center=(right_frame.centerx - arrow_gap // 2, arrow_y))
    right_next = arrow_right_idle.get_rect(center=(right_frame.centerx + arrow_gap // 2, arrow_y))

    l_prev_hover = left_prev.collidepoint(mouse_pos)
    l_next_hover = left_next.collidepoint(mouse_pos)
    r_prev_hover = right_prev.collidepoint(mouse_pos)
    r_next_hover = right_next.collidepoint(mouse_pos)
    screen.blit(arrow_left_hover if l_prev_hover else arrow_left_idle, left_prev)
    screen.blit(arrow_right_hover if l_next_hover else arrow_right_idle, left_next)
    screen.blit(arrow_left_hover if r_prev_hover else arrow_left_idle, right_prev)
    screen.blit(arrow_right_hover if r_next_hover else arrow_right_idle, right_next)

    layout["left_prev"] = left_prev
    layout["left_next"] = left_next
    layout["right_prev"] = right_prev
    layout["right_next"] = right_next

    # Sound icon (top-right)
    sound_img = sound_off if muted else sound_on
    sound_rect = sound_img.get_rect(topright=(WIDTH - 20, 20))
    screen.blit(sound_img, sound_rect)
    layout["sound_icon"] = sound_rect

    # Play button (bottom, offset right to pair with Main Menu)
    play_rect = play_idle.get_rect(center=(WIDTH // 2 + 170, int(HEIGHT * 0.9)))
    is_hover = play_rect.collidepoint(mouse_pos)
    screen.blit(play_hover if is_hover else play_idle, play_rect)
    layout["play_button"] = play_rect

    if training and font_body:
        # Bot count controls anchored under the right arrows
        control_y = arrow_y + 60
        count_text = font_body.render(str(bot_count or 1), True, (255, 255, 255))
        count_rect = count_text.get_rect(center=(right_frame.centerx, control_y))
        screen.blit(count_text, count_rect)
        box_w, box_h = 40, 32
        gap = 60
        minus_rect = pygame.Rect(0, 0, box_w, box_h)
        minus_rect.center = (right_frame.centerx - gap, control_y)
        plus_rect = pygame.Rect(0, 0, box_w, box_h)
        plus_rect.center = (right_frame.centerx + gap, control_y)
        pygame.draw.rect(screen, (30, 30, 30), minus_rect, border_radius=6)
        pygame.draw.rect(screen, (30, 30, 30), plus_rect, border_radius=6)
        pygame.draw.rect(screen, (255, 255, 255), minus_rect, width=2, border_radius=6)
        pygame.draw.rect(screen, (255, 255, 255), plus_rect, width=2, border_radius=6)
        minus = font_body.render("-", True, (255, 255, 255))
        plus = font_body.render("+", True, (255, 255, 255))
        screen.blit(minus, minus.get_rect(center=minus_rect.center))
        screen.blit(plus, plus.get_rect(center=plus_rect.center))
        layout["bot_minus"] = minus_rect
        layout["bot_plus"] = plus_rect


    return layout


def draw_mode_select(
    screen,
    bg_img,
    font_title,
    font_body,
    selected_mode,
    arrow_left_idle,
    arrow_left_hover,
    arrow_right_idle,
    arrow_right_hover,
    btn_idle,
    btn_hover,
    mouse_pos,
    sound_on,
    sound_off,
    muted,
):
    screen.blit(bg_img, (0, 0))

    layout = {}

    # Mode label
    mode_label_map = {
        "standard": "MULTIPLAYER MODE",
        "training": "TRAINING MODE",
        "single": "SINGLE PLAYER",
    }
    mode_label = mode_label_map.get(selected_mode, selected_mode.upper())
    mode_text = font_title.render(mode_label, True, (255, 255, 255))
    mode_shadow = font_title.render(mode_label, True, (0, 0, 0))
    m_rect = mode_text.get_rect(center=(WIDTH // 2, HEIGHT // 2))
    ms_rect = mode_shadow.get_rect(center=m_rect.center)
    ms_rect.move_ip(3, 3)
    screen.blit(mode_shadow, ms_rect)
    screen.blit(mode_text, m_rect)

    # Arrows
    arrow_y = HEIGHT // 2
    left_rect = arrow_left_idle.get_rect(center=(int(WIDTH * 0.18), arrow_y))
    right_rect = arrow_right_idle.get_rect(center=(int(WIDTH * 0.82), arrow_y))
    left_hovered = left_rect.collidepoint(mouse_pos)
    right_hovered = right_rect.collidepoint(mouse_pos)
    screen.blit(arrow_left_hover if left_hovered and arrow_left_hover else arrow_left_idle, left_rect)
    screen.blit(arrow_right_hover if right_hovered and arrow_right_hover else arrow_right_idle, right_rect)
    layout["left_arrow"] = left_rect
    layout["right_arrow"] = right_rect

    # Continue button (paired with main menu placement)
    btn_rect = btn_idle.get_rect(center=(WIDTH // 2 + 170, int(HEIGHT * 0.9)))
    btn_hovered = btn_rect.collidepoint(mouse_pos)
    screen.blit(btn_hover if btn_hovered and btn_hover else btn_idle, btn_rect)
    layout["continue"] = btn_rect

    # Sound icon
    sound_img = sound_off if muted else sound_on
    sound_rect = sound_img.get_rect(topright=(WIDTH - 20, 20))
    screen.blit(sound_img, sound_rect)
    layout["sound_icon"] = sound_rect

    return layout


def draw_training_info(screen, font, mode, bot_key, bot_count):
    if not font:
        return
    lines = [
        f"Mode: {'Training' if mode == 'training' else 'Standard'}",
        f"Training bots: {bot_count} x {PLAYER_NAMES.get(bot_key, bot_key or 'choose')}",
        "Controls: Tab toggle mode | [ ] bot count | , / . bot type | Enter to start",
    ]
    x = 20
    y = 20
    for line in lines:
        surf = font.render(line, True, (255, 255, 255))
        shadow = font.render(line, True, (0, 0, 0))
        rect = surf.get_rect(topleft=(x, y))
        shadow_rect = shadow.get_rect(center=rect.center)
        shadow_rect.move_ip(2, 2)
        screen.blit(shadow, shadow_rect)
        screen.blit(surf, rect)
        y += surf.get_height() + 4


def draw_menu(screen, background, btn_idle, btn_hover, btn_rect, hint_font, hovered):
    screen.blit(background, (0, 0))
    button_surface = btn_hover if hovered else btn_idle
    screen.blit(button_surface, btn_rect)

    if hint_font:
        hint = hint_font.render("Click Start or press Enter", True, (255, 255, 255))
        hint_rect = hint.get_rect(center=(WIDTH // 2, btn_rect.centery + btn_rect.height))
        screen.blit(hint, hint_rect)


def draw_selection_screen(screen, tmx_data, font_title, font_body, phase, sel1, sel2):
    pass  # replaced by draw_selection_ui


def draw_loading(screen, loading_frames, start_ms, now_ms):
    if loading_frames:
        elapsed = now_ms - start_ms
        frame_count = len(loading_frames)
        idx = int((elapsed // LOADING_FRAME_MS) % frame_count)
        screen.blit(loading_frames[idx], (0, 0))
    pygame.display.flip()


def draw_corner_hud(screen, players, font):
    if not font:
        return

    bar_w = 240
    hp_h = 14
    super_h = 12
    super_w = int(bar_w * 0.7)
    margin = 18
    gap = 6

    for idx, player in enumerate(players):
        if not player:
            continue
        left_side = idx == 0
        x = margin if left_side else WIDTH - bar_w - margin
        y = margin

        # Name
        name = player_display_name(player)
        name_color = (245, 245, 245)
        name_surf = font.render(name, True, name_color)
        name_shadow = font.render(name, True, (0, 0, 0))
        name_rect = name_surf.get_rect(midleft=(x, y)) if left_side else name_surf.get_rect(midright=(x + bar_w, y))
        name_shadow_rect = name_shadow.get_rect(center=name_rect.center)
        name_shadow_rect.move_ip(2, 2)
        screen.blit(name_shadow, name_shadow_rect)
        screen.blit(name_surf, name_rect)

        # Health bar
        hp_rect = pygame.Rect(x, y + 12, bar_w, hp_h)
        hp_pct = 0 if player.max_health <= 0 else max(0, min(1, player.health / player.max_health))
        hp_fill_w = int((bar_w - 4) * hp_pct)
        shadow_rect = hp_rect.move(2, 2)
        pygame.draw.rect(screen, (0, 0, 0, 120), shadow_rect, border_radius=6)
        pygame.draw.rect(screen, (22, 24, 30), hp_rect, border_radius=6)
        if hp_fill_w > 0:
            fill_surface = pygame.Surface((hp_fill_w, hp_h - 4), pygame.SRCALPHA)
            for ix in range(fill_surface.get_width()):
                t = ix / max(1, fill_surface.get_width() - 1)
                color = _health_gradient(hp_pct * (1 - t * 0.1))
                fill_surface.fill(color, pygame.Rect(ix, 0, 1, fill_surface.get_height()))
            screen.blit(fill_surface, (hp_rect.left + 2, hp_rect.top + 2))
        pygame.draw.rect(screen, (240, 240, 255), hp_rect, width=1, border_radius=6)

        # HP number
        hp_text = f"{max(0, player.health)}/{player.max_health}"
        hp_surf = font.render(hp_text, True, (255, 255, 255))
        hp_shadow = font.render(hp_text, True, (0, 0, 0))
        hp_rect_txt = hp_surf.get_rect(midleft=(hp_rect.left + 6, hp_rect.centery)) if left_side else hp_surf.get_rect(midright=(hp_rect.right - 6, hp_rect.centery))
        hp_shadow_rect = hp_shadow.get_rect(center=hp_rect_txt.center)
        hp_shadow_rect.move_ip(1, 1)
        screen.blit(hp_shadow, hp_shadow_rect)
        screen.blit(hp_surf, hp_rect_txt)

        # Super bar
        super_x = x if left_side else x + (bar_w - super_w)
        super_rect = pygame.Rect(super_x, hp_rect.bottom + gap, super_w, super_h)
        super_pct = 0 if player.super_max <= 0 else max(0, min(1, player.super_charge / player.super_max))
        super_fill_w = int((super_w - 4) * super_pct)
        pygame.draw.rect(screen, (0, 0, 0, 100), super_rect.move(2, 2), border_radius=5)
        pygame.draw.rect(screen, (18, 18, 28), super_rect, border_radius=5)
        if super_fill_w > 0:
            grad = pygame.Surface((super_fill_w, super_h - 4), pygame.SRCALPHA)
            for ix in range(grad.get_width()):
                t = ix / max(1, grad.get_width() - 1)
                color = (
                    _lerp(90, 150, t),
                    _lerp(140, 120, t),
                    _lerp(255, 255, t),
                )
                grad.fill(color, pygame.Rect(ix, 0, 1, grad.get_height()))
            screen.blit(grad, (super_rect.left + 2, super_rect.top + 2))
        pygame.draw.rect(screen, (210, 210, 230), super_rect, width=1, border_radius=5)

        # Segment dividers (thirds)
        for seg in (1 / 3, 2 / 3):
            px = super_rect.left + int(super_w * seg)
            pygame.draw.line(screen, (200, 200, 220), (px, super_rect.top + 1), (px, super_rect.bottom - 1), width=2)


def draw_player_bars(screen, player, font):
    if not player or not font:
        return

    # Legacy: no longer used (corner HUD replaced this function)
    return


def draw_timer(screen, timer_bg, remaining_ms, font):
    if remaining_ms is None or not font:
        return
    total_ms = max(0, int(remaining_ms))
    mins = total_ms // 60000
    secs = (total_ms // 1000) % 60
    text = f"{mins:02d}:{secs:02d}"

    txt_surf = font.render(text, True, (255, 255, 255))
    shadow = font.render(text, True, (0, 0, 0))
    txt_rect = txt_surf.get_rect(midtop=(WIDTH // 2, 12))
    shadow_rect = shadow.get_rect(center=txt_rect.center)
    shadow_rect.move_ip(2, 2)
    screen.blit(shadow, shadow_rect)
    screen.blit(txt_surf, txt_rect)

def draw_mode_banner(screen, font, mode, training_info=None):
    if not font:
        return
    label = "Standard Mode"
    detail = ""
    if mode == "training":
        bot_key = training_info.get("bot_key") if training_info else None
        bot_count = training_info.get("bot_count") if training_info else None
        label = "Training Mode"
        name = PLAYER_NAMES.get(bot_key, bot_key or "Bot")
        detail = f"{bot_count or '?'} x {name}"
    surf = font.render(label, True, (255, 255, 255))
    rect = surf.get_rect(topleft=(16, 16))
    shadow = font.render(label, True, (0, 0, 0))
    sh_rect = shadow.get_rect(center=rect.center)
    sh_rect.move_ip(2, 2)
    screen.blit(shadow, sh_rect)
    screen.blit(surf, rect)
    if detail:
        dsurf = font.render(detail, True, (220, 220, 240))
        drect = dsurf.get_rect(topleft=(16, rect.bottom + 6))
        dshadow = font.render(detail, True, (0, 0, 0))
        ds_rect = dshadow.get_rect(center=drect.center)
        ds_rect.move_ip(2, 2)
        screen.blit(dshadow, ds_rect)
        screen.blit(dsurf, drect)

def draw_pause_overlay(screen, font):
    overlay = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
    overlay.fill(PAUSE_OVERLAY_COLOR)
    screen.blit(overlay, (0, 0))
    if font:
        text = font.render("Paused (Press P to resume)", True, (255, 255, 255))
        rect = text.get_rect(center=(WIDTH // 2, HEIGHT // 2))
        shadow = font.render("Paused (Press P to resume)", True, (0, 0, 0))
        sh_rect = shadow.get_rect(center=rect.center)
        sh_rect.move_ip(2, 2)
        screen.blit(shadow, sh_rect)
        screen.blit(text, rect)




def draw(screen, tmx_data, players, actors, enemies, collision_rects, hud_font=None, timer_bg=None, remaining_ms=None, timer_font=None, show_hitboxes=False, game_mode="standard", training_info=None, paused=False):
    for layer in tmx_data.visible_layers:
        if isinstance(layer, pytmx.TiledImageLayer):
            screen.blit(layer.image, (0, 0))

    for p in players:
        p.draw(screen)
    for enemy in enemies:
        enemy.draw(screen)
    for actor in actors:
        actor.draw(screen)

    if show_hitboxes:
        for p in players:
            hb = p.get_rect()
            pygame.draw.rect(screen, (255, 0, 0), hb, 2)
        for enemy in enemies:
            hb = enemy.get_rect()
            pygame.draw.rect(screen, (255, 165, 0), hb, 2)
        for actor in actors:
            if hasattr(actor, "get_rect"):
                hb = actor.get_rect()
                pygame.draw.rect(screen, (255, 0, 0), hb, 1)

    if DEBUG_DRAW_COLLISIONS:
        for rect in collision_rects:
            pygame.draw.rect(screen, (255, 0, 0), rect, 1)

    draw_corner_hud(screen, players, hud_font)
    draw_mode_banner(screen, hud_font, game_mode, training_info)
    draw_timer(screen, timer_bg, remaining_ms, timer_font or hud_font)
    if paused:
        draw_pause_overlay(screen, hud_font)

    pygame.display.flip()


def main():
    pygame.init()  # must be before loading TMX
    try:
        pygame.mixer.init()
    except Exception:
        pass
    pygame.display.set_caption("Brawl Game Prototype")
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    clock = pygame.time.Clock()

    font_title = load_font(48)
    font_body = load_font(28)
    debug_hitboxes = DEBUG_DRAW_HITBOXES

    ui_dir = os.path.join(ASSETS_DIR, "UI")
    menu_background = pygame.image.load(os.path.join(ui_dir, "menu_background.png")).convert()
    menu_background = pygame.transform.scale(menu_background, (WIDTH, HEIGHT))
    # Load start button with fallback names (case/duplicate .png)
    start_idle_paths = [
        "start_button_idle.png",
        "Start_button_idle.png",
        "start_button_idle.png.png",
        "Start_button_idle.png.png",
    ]
    start_hover_paths = [
        "start_button_hover.png",
        "Start_button_hover.png",
        "start_button_hover.png.png",
        "Start_button_hover.png.png",
    ]
    start_button_idle = None
    start_button_hover = None
    for name in start_idle_paths:
        path = os.path.join(ui_dir, name)
        if os.path.isfile(path):
            start_button_idle = pygame.image.load(path).convert_alpha()
            break
    for name in start_hover_paths:
        path = os.path.join(ui_dir, name)
        if os.path.isfile(path):
            start_button_hover = pygame.image.load(path).convert_alpha()
            break
    if not start_button_idle:
        raise FileNotFoundError("Start button asset not found in assets/UI/")

    start_button_rect = start_button_idle.get_rect(center=(WIDTH // 2, int(HEIGHT * 0.8)))  # bottom-center
    menu_players_bg = pygame.image.load(os.path.join(ui_dir, "menu_Players.png")).convert()
    menu_players_bg = pygame.transform.scale(menu_players_bg, (WIDTH, HEIGHT))
    timer_bg_img = None
    winner_bg = None
    winner_bg_path = os.path.join(ui_dir, "Winner_Player.png")
    if os.path.isfile(winner_bg_path):
        try:
            winner_bg = pygame.image.load(winner_bg_path).convert_alpha()
            winner_bg = pygame.transform.scale(winner_bg, (WIDTH, HEIGHT))
        except Exception:
            winner_bg = None
    continue_btn_idle = None
    continue_btn_hover = None
    continue_rect = None
    try:
        idle_path = os.path.join(ui_dir, "Continue_button_idle.png")
        hover_path = os.path.join(ui_dir, "Continue_button_hover.png")
        if os.path.isfile(idle_path):
            continue_btn_idle = pygame.image.load(idle_path).convert_alpha()
            continue_btn_idle = pygame.transform.smoothscale(continue_btn_idle, (200, 80))
        if os.path.isfile(hover_path):
            continue_btn_hover = pygame.image.load(hover_path).convert_alpha()
            continue_btn_hover = pygame.transform.smoothscale(continue_btn_hover, (200, 80))
        if continue_btn_idle:
            continue_rect = continue_btn_idle.get_rect(center=(WIDTH // 2, int(HEIGHT * 0.75)))
    except Exception:
        continue_btn_idle = None
        continue_btn_hover = None
        continue_rect = None
    continue_btn = None
    continue_rect = None
    for fname in ("Continue_button_idle.png.png", "Continue_button_idle.png (2).png"):
        path = os.path.join(ui_dir, fname)
        if os.path.isfile(path):
            try:
                continue_btn = pygame.image.load(path).convert_alpha()
                continue_btn = pygame.transform.smoothscale(continue_btn, (200, 80))
                continue_rect = continue_btn.get_rect(center=(WIDTH // 2, int(HEIGHT * 0.75)))
                break
            except Exception:
                continue_btn = None

    # Main menu button
    main_menu_idle = None
    main_menu_hover = None
    main_menu_rect = None
    for name in ("MainMenu_button_idle.png", "MainMenu_button_idle.png.png"):
        path = os.path.join(ui_dir, name)
        if os.path.isfile(path):
            main_menu_idle = pygame.image.load(path).convert_alpha()
            main_menu_idle = pygame.transform.smoothscale(main_menu_idle, (200, 80))
            break
    for name in ("MainMenu_button_hover.png", "MainMenu_button_hover.png.png"):
        path = os.path.join(ui_dir, name)
        if os.path.isfile(path):
            main_menu_hover = pygame.image.load(path).convert_alpha()
            main_menu_hover = pygame.transform.smoothscale(main_menu_hover, (200, 80))
            break
    if main_menu_idle:
        # Position main menu button near the play button (bottom center, offset left)
        main_menu_rect = main_menu_idle.get_rect(center=(WIDTH // 2 - 170, int(HEIGHT * 0.9)))

    icons_dir = os.path.join(ui_dir, "Icons")

    def load_first(names, *, scale=None, convert_alpha=True):
        for name in names:
            path = os.path.join(icons_dir, name)
            if os.path.isfile(path):
                img = pygame.image.load(path)
                img = img.convert_alpha() if convert_alpha else img.convert()
                if scale:
                    img = pygame.transform.smoothscale(img, scale)
                return img
        return None

    arrow_size = (70, 70)
    arrow_left_img = load_first(["Arrow_Left.png", "Arrow_left_idle.png", "Arrow_left.png"], scale=arrow_size)
    arrow_right_img = load_first(["arrow_right.png", "Arrow_right_idle.png", "Arrow_right.png"], scale=arrow_size)
    sound_on_img = pygame.image.load(os.path.join(icons_dir, "icon_sound_on.png")).convert_alpha()
    sound_off_img = pygame.image.load(os.path.join(icons_dir, "icon_sound_off.png")).convert_alpha()
    sound_size = (48, 48)
    sound_on_img = pygame.transform.smoothscale(sound_on_img, sound_size)
    sound_off_img = pygame.transform.smoothscale(sound_off_img, sound_size)

    # Mode selection assets
    mode_bg = menu_players_bg
    mode_bg_path = os.path.join(ui_dir, "mode_background.png")
    if os.path.isfile(mode_bg_path):
        mode_bg = pygame.image.load(mode_bg_path).convert()
        mode_bg = pygame.transform.scale(mode_bg, (WIDTH, HEIGHT))
    mode_arrow_size = (96, 64)
    arrow_left_idle_mode = load_first(
        ["Arrow_left_idle.png", "Arrow_Left.png", "arrow_left.png"], scale=mode_arrow_size
    )
    arrow_left_hover_mode = load_first(
        ["Arrow_left_hover.png", "Arrow_Left.png", "arrow_left.png"], scale=mode_arrow_size
    )
    arrow_right_idle_mode = load_first(
        ["Arrow_right_idle.png", "Arrow_right.png", "arrow_right.png"], scale=mode_arrow_size
    )
    arrow_right_hover_mode = load_first(
        ["Arrow_right_hover.png", "Arrow_right.png", "arrow_right.png"], scale=mode_arrow_size
    )

    # Fallbacks for small arrows using mode assets
    if arrow_left_img is None and arrow_left_idle_mode:
        arrow_left_img = pygame.transform.smoothscale(arrow_left_idle_mode, arrow_size)
    if arrow_right_img is None and arrow_right_idle_mode:
        arrow_right_img = pygame.transform.smoothscale(arrow_right_idle_mode, arrow_size)
    arrow_left_hover_small = (
        pygame.transform.smoothscale(arrow_left_hover_mode, arrow_size)
        if arrow_left_hover_mode
        else arrow_left_img
    )
    arrow_right_hover_small = (
        pygame.transform.smoothscale(arrow_right_hover_mode, arrow_size)
        if arrow_right_hover_mode
        else arrow_right_img
    )

    portrait_paths = {
        "carl": os.path.join(ui_dir, "Carl.png"),
        "sam": os.path.join(ui_dir, "Sam.png"),
        "frank": os.path.join(ui_dir, "Frank.png"),
        "grom": os.path.join(ui_dir, "Grom.png"),
        "random": os.path.join(ui_dir, "all.png"),
    }
    portraits = {}
    for key, path in portrait_paths.items():
        if os.path.isfile(path):
            portraits[key] = pygame.image.load(path).convert_alpha()

    loading_frames = []
    for name in ("Loading_1.png", "Loading_2.png", "Loading_3.png"):
        path = os.path.join(ui_dir, name)
        if os.path.isfile(path):
            img = pygame.image.load(path).convert()
            img = pygame.transform.scale(img, (WIDTH, HEIGHT))
            loading_frames.append(img)

    # Music
    menu_music_path = os.path.join(ui_dir, "Sounds", "LoadingGame.ogg")
    ingame_music_path = os.path.join(ui_dir, "Sounds", "InGame.mp3")
    winner_music_path = os.path.join(ui_dir, "Sounds", "winner.ogg")
    current_music = None
    # Attack sounds are disabled by request.

    tmx_data = load_pygame("level1.tmx")
    collision_rects = load_collision_rects(tmx_data, "level1.tmx")

    selection_phase = "menu"
    sel1 = "carl"
    sel2 = "sam"
    MODE_ORDER = ["standard", "single", "training"]
    game_mode = "standard"  # "standard", "single", or "training"
    training_bot_count = DEFAULT_TRAINING_BOT_COUNT
    training_bot_key = "random"
    player1 = player2 = None
    actors = []
    selection_layout = {}
    muted = False
    loading_start_ms = 0
    loading_ready = False
    loading_error = None
    loading_thread = None
    pending_players = None
    mode_layout = {}
    game_over_until_ms = None
    winner_key = None
    winner_ready = False
    end_stage = None  # "game_over" -> "winner"
    winner_ready = False
    paused = False
    enemies = []
    next_ai_tick_ms = 0
    spawn_keys = []
    spawn_queue = deque()
    spawn_counter = 0
    MAX_ENEMIES = 2
    ENEMY_RESPAWN_MS = 5000
    max_enemies = MAX_ENEMIES
    respawn_delay_ms = ENEMY_RESPAWN_MS
    training_pool = []
    locked_training_key = None

    def resolve_spawn_key(key):
        if key == "random":
            pool = training_pool or PLAYER_ORDER
            return random.choice(pool)
        return key

    def apply_mute_state():
        if muted:
            try:
                pygame.mixer.music.pause()
                pygame.mixer.pause()
            except Exception:
                pass
        else:
            try:
                pygame.mixer.music.unpause()
                pygame.mixer.unpause()
            except Exception:
                pass

    def play_music(path, tag):
        nonlocal current_music
        if muted:
            return
        if current_music == tag:
            return
        if os.path.isfile(path):
            try:
                pygame.mixer.music.load(path)
                pygame.mixer.music.play(-1)
                current_music = tag
            except Exception:
                current_music = None

    def stop_music():
        nonlocal current_music
        if current_music:
            try:
                pygame.mixer.music.stop()
            except Exception:
                pass
            current_music = None

    def ensure_menu_music():
        play_music(menu_music_path, "menu")

    def play_ingame_music():
        play_music(ingame_music_path, "ingame")

    def play_winner_music():
        play_music(winner_music_path, "winner")

    def preload_character_assets():
        for cls in PLAYER_CLASSES.values():
            loader = getattr(cls, "load_assets", None)
            if callable(loader):
                try:
                    loader()
                except Exception as exc:
                    print(f"[Warn] Failed to preload assets for {cls.__name__}: {exc}")

    preload_character_assets()

    def go_to_selection():
        nonlocal selection_phase, paused, player1, player2, actors, enemies
        nonlocal match_start_ms, game_over_until_ms, winner_key, end_stage
        selection_phase = "selecting"
        paused = False
        player1 = player2 = None
        actors = []
        enemies = []
        match_start_ms = None
        game_over_until_ms = None
        winner_key = None
        end_stage = None
        ensure_menu_music()

    def find_clear_position(actor, x, y):
        """Nudge spawn away from collisions so freshly spawned units can move."""
        offsets = [
            (0, 0),
            (30, 0),
            (-30, 0),
            (0, 30),
            (0, -30),
            (30, 30),
            (-30, 30),
            (30, -30),
            (-30, -30),
            (60, 0),
            (-60, 0),
            (0, 60),
            (0, -60),
        ]
        for ox, oy in offsets:
            actor.x = x + ox
            actor.y = y + oy
            rect = actor.get_rect()
            if not any(rect.colliderect(col) for col in collision_rects):
                return True
        return False

    def begin_loading(now_ms):
        nonlocal loading_start_ms, loading_ready, loading_error, loading_thread, pending_players, training_bot_key, training_pool
        if loading_thread and loading_thread.is_alive():
            return
        loading_start_ms = now_ms
        loading_ready = False
        loading_error = None
        pending_players = None
        nonlocal match_start_ms, winner_ready, game_over_until_ms, winner_key, end_stage
        match_start_ms = None
        winner_ready = False
        game_over_until_ms = None
        winner_key = None
        end_stage = None

        if training_bot_key is None:
            training_bot_key = "random"

        def worker(chosen1, chosen2):
            nonlocal pending_players, loading_ready, loading_error
            try:
                p1_controls = None
                p2_controls = {
                    "up": KEY2_UP,
                    "down": KEY2_DOWN,
                    "left": KEY2_LEFT,
                    "right": KEY2_RIGHT,
                }
                p1 = PLAYER_CLASSES[chosen1](WIDTH // 3, HEIGHT // 2, controls=p1_controls)
                p2 = None
                if game_mode == "standard" and chosen2:
                    p2 = PLAYER_CLASSES[chosen2](WIDTH * 2 // 3, HEIGHT // 2, controls=p2_controls)
                find_clear_position(p1, p1.x, p1.y)
                if p2:
                    find_clear_position(p2, p2.x, p2.y)
                pending_players = (p1, p2)
                loading_ready = True
            except Exception as exc:
                loading_error = exc

        loading_thread = threading.Thread(target=worker, args=(sel1, sel2), daemon=True)
        loading_thread.start()
    loading_error = None
    loading_thread = None
    pending_players = None

    running = True
    match_start_ms = None
    while running:
        dt_ms = clock.tick(FPS)
        now_ms = pygame.time.get_ticks()
        mouse_pos = pygame.mouse.get_pos()
        hovering_start = start_button_rect.collidepoint(mouse_pos)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif selection_phase == "menu":
                ensure_menu_music()
                if event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN:
                    selection_phase = "mode_select"
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if start_button_rect.collidepoint(event.pos):
                        selection_phase = "mode_select"
            elif event.type == pygame.KEYDOWN:
                if selection_phase == "mode_select":
                    ensure_menu_music()
                    if event.key in (pygame.K_LEFT, pygame.K_a):
                        idx = MODE_ORDER.index(game_mode)
                        game_mode = MODE_ORDER[(idx - 1) % len(MODE_ORDER)]
                    elif event.key in (pygame.K_RIGHT, pygame.K_d):
                        idx = MODE_ORDER.index(game_mode)
                        game_mode = MODE_ORDER[(idx + 1) % len(MODE_ORDER)]
                    elif event.key == pygame.K_RETURN:
                        selection_phase = "selecting"
                    continue
                if selection_phase == "selecting":
                    if event.key in PLAYER_KEYS:
                        chosen = PLAYER_KEYS[event.key]
                        if game_mode == "training":
                            if event.mod & pygame.KMOD_SHIFT:
                                training_bot_key = chosen
                            else:
                                sel1 = chosen
                                if training_bot_key == sel1:
                                    training_bot_key = "random"
                        else:
                            if event.mod & pygame.KMOD_SHIFT:
                                sel2 = chosen
                            else:
                                sel1 = chosen
                    elif event.key == pygame.K_TAB:
                        game_mode = "training" if game_mode == "standard" else "standard"
                        if game_mode == "training" and training_bot_key is None:
                            training_bot_key = "random"
                    elif event.key in (pygame.K_MINUS, pygame.K_KP_MINUS, pygame.K_LEFTBRACKET):
                        training_bot_count = max(1, training_bot_count - 1)
                    elif event.key in (pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS, pygame.K_RIGHTBRACKET):
                        training_bot_count = min(TRAINING_MAX_BOTS, training_bot_count + 1)
                    elif event.key == pygame.K_COMMA:
                        training_bot_key = training_cycle_choice(training_bot_key or "random", -1, exclude=sel1)
                    elif event.key == pygame.K_PERIOD:
                        training_bot_key = training_cycle_choice(training_bot_key or "random", 1, exclude=sel1)
                    elif event.key in (pygame.K_LEFT, pygame.K_a):
                        sel1 = cycle_choice(sel1, -1)
                    elif event.key in (pygame.K_RIGHT, pygame.K_d):
                        sel1 = cycle_choice(sel1, 1)
                    elif event.key in (pygame.K_KP4, pygame.K_j):
                        if game_mode == "training":
                            training_bot_key = training_cycle_choice(training_bot_key or "random", -1, exclude=sel1)
                        else:
                            sel2 = cycle_choice(sel2, -1)
                    elif event.key in (pygame.K_KP6, pygame.K_l):
                        if game_mode == "training":
                            training_bot_key = training_cycle_choice(training_bot_key or "random", 1, exclude=sel1)
                        else:
                            sel2 = cycle_choice(sel2, 1)
                    elif event.key == pygame.K_RETURN:
                        if sel1 and (sel2 or game_mode == "training"):
                            selection_phase = "loading"
                            paused = False
                            begin_loading(now_ms)
                else:
                    # Playing phase controls
                    if event.key == pygame.K_p:
                        paused = not paused
                    elif paused:
                        continue
                    elif event.key == KEY_ATTACK:
                        spawned = player1.try_attack(now_ms)
                        if spawned:
                            actors.extend(spawned)
                            player1.set_state("attack")
                    elif event.key == KEY_ULT:
                        spawned = player1.try_ult(now_ms)
                        if spawned:
                            actors.extend(spawned)
                            player1.set_state("ult")
                    elif event.key == KEY2_ATTACK and player2:
                        spawned = player2.try_attack(now_ms)
                        if spawned:
                            actors.extend(spawned)
                            player2.set_state("attack")
                    elif event.key == KEY2_ULT and player2:
                        spawned = player2.try_ult(now_ms)
                        if spawned:
                            actors.extend(spawned)
                            player2.set_state("ult")
            elif event.type == pygame.KEYDOWN and selection_phase == "ended":
                if event.key == pygame.K_h:
                    debug_hitboxes = not debug_hitboxes
                elif event.key == pygame.K_RETURN:
                    if end_stage == "game_over":
                        end_stage = "winner"
                        play_winner_music()
                    elif end_stage == "winner":
                        go_to_selection()
            elif event.type == pygame.MOUSEBUTTONDOWN and selection_phase == "mode_select":
                if event.button == 1 and mode_layout:
                    if mode_layout.get("left_arrow", pygame.Rect(0, 0, 0, 0)).collidepoint(event.pos):
                        idx = MODE_ORDER.index(game_mode)
                        game_mode = MODE_ORDER[(idx - 1) % len(MODE_ORDER)]
                    elif mode_layout.get("right_arrow", pygame.Rect(0, 0, 0, 0)).collidepoint(event.pos):
                        idx = MODE_ORDER.index(game_mode)
                        game_mode = MODE_ORDER[(idx + 1) % len(MODE_ORDER)]
                    elif mode_layout.get("continue", pygame.Rect(0, 0, 0, 0)).collidepoint(event.pos):
                        selection_phase = "selecting"
                    elif mode_layout.get("sound_icon", pygame.Rect(0, 0, 0, 0)).collidepoint(event.pos):
                        muted = not muted
                        apply_mute_state()
                if main_menu_rect and main_menu_rect.collidepoint(event.pos):
                    selection_phase = "menu"
            elif event.type == pygame.MOUSEBUTTONDOWN and selection_phase == "ended":
                if event.button == 1:
                    if end_stage == "game_over":
                        end_stage = "winner"
                        play_winner_music()
                    elif end_stage == "winner":
                        if continue_rect and continue_rect.collidepoint(event.pos):
                            go_to_selection()
                        elif main_menu_rect and main_menu_rect.collidepoint(event.pos):
                            go_to_selection()
            elif event.type == pygame.MOUSEBUTTONDOWN and selection_phase == "selecting":
                if event.button == 1 and selection_layout:
                    if selection_layout.get("left_prev", pygame.Rect(0, 0, 0, 0)).collidepoint(event.pos):
                        sel1 = cycle_choice(sel1, -1)
                    elif selection_layout.get("left_next", pygame.Rect(0, 0, 0, 0)).collidepoint(event.pos):
                        sel1 = cycle_choice(sel1, 1)
                    elif selection_layout.get("right_prev", pygame.Rect(0, 0, 0, 0)).collidepoint(event.pos):
                        if game_mode == "training":
                            training_bot_key = training_cycle_choice(training_bot_key or "random", -1, exclude=sel1)
                        else:
                            sel2 = cycle_choice(sel2, -1)
                    elif selection_layout.get("right_next", pygame.Rect(0, 0, 0, 0)).collidepoint(event.pos):
                        if game_mode == "training":
                            training_bot_key = training_cycle_choice(training_bot_key or "random", 1, exclude=sel1)
                        else:
                            sel2 = cycle_choice(sel2, 1)
                    elif selection_layout.get("bot_minus") and selection_layout["bot_minus"].collidepoint(event.pos):
                        training_bot_count = max(1, training_bot_count - 1)
                    elif selection_layout.get("bot_plus") and selection_layout["bot_plus"].collidepoint(event.pos):
                        training_bot_count = min(TRAINING_MAX_BOTS, training_bot_count + 1)
                    elif selection_layout.get("sound_icon", pygame.Rect(0, 0, 0, 0)).collidepoint(event.pos):
                        muted = not muted
                        apply_mute_state()
                    elif selection_layout.get("play_button", pygame.Rect(0, 0, 0, 0)).collidepoint(event.pos):
                        if sel1 and (sel2 or game_mode == "training"):
                            selection_phase = "loading"
                            begin_loading(now_ms)
                if main_menu_rect and main_menu_rect.collidepoint(event.pos):
                    selection_phase = "menu"

        if selection_phase == "menu":
            ensure_menu_music()
            draw_menu(
                screen,
                menu_background,
                start_button_idle,
                start_button_hover,
                start_button_rect,
                font_body,
                hovering_start,
            )
            pygame.display.flip()
            continue

        if selection_phase == "mode_select":
            ensure_menu_music()
            if main_menu_rect and main_menu_idle:
                main_menu_rect.center = (WIDTH // 2 - 170, int(HEIGHT * 0.9))
            mode_layout = draw_mode_select(
                screen,
                mode_bg,
                font_title,
                font_body,
                game_mode,
                arrow_left_idle_mode,
                arrow_left_hover_mode,
                arrow_right_idle_mode,
                arrow_right_hover_mode,
                continue_btn_idle or start_button_idle,
                continue_btn_hover or start_button_hover,
                mouse_pos,
                sound_on_img,
                sound_off_img,
                muted,
            )
            if main_menu_rect and main_menu_idle:
                main_menu_rect.center = (WIDTH // 2 - 170, int(HEIGHT * 0.9))
                mm_hover = main_menu_rect.collidepoint(mouse_pos)
                screen.blit(main_menu_hover if mm_hover and main_menu_hover else main_menu_idle, main_menu_rect)
            pygame.display.flip()
            continue

        if selection_phase == "selecting":
            ensure_menu_music()
            display_sel2 = training_bot_key if game_mode == "training" else sel2
            selection_layout = draw_selection_ui(
                screen,
                menu_players_bg,
                arrow_left_img,
                arrow_left_hover_small,
                arrow_right_img,
                arrow_right_hover_small,
                font_title,
                font_body,
                sel1,
                display_sel2,
                portraits,
                sound_on_img,
                sound_off_img,
                start_button_idle,
                start_button_hover,
                muted,
                mouse_pos,
                training=game_mode == "training",
                bot_count=training_bot_count,
            )
            if main_menu_rect and main_menu_idle:
                main_menu_rect.center = (WIDTH // 2 - 170, int(HEIGHT * 0.9))
                mm_hover = main_menu_rect.collidepoint(mouse_pos)
                screen.blit(main_menu_hover if mm_hover and main_menu_hover else main_menu_idle, main_menu_rect)
            if game_mode == "training":
                draw_training_info(
                    screen,
                    font_body,
                    game_mode,
                    training_bot_key or sel2 or sel1,
                    training_bot_count,
                )
            pygame.display.flip()
            continue
        elif selection_phase == "loading":
            draw_loading(screen, loading_frames, loading_start_ms, now_ms)
            if loading_ready and now_ms - loading_start_ms >= LOADING_MIN_MS:
                selection_phase = "playing"
                play_ingame_music()
                if pending_players:
                    player1, player2 = pending_players
                actors.clear()
                enemies.clear()
                spawn_queue.clear()
                spawn_counter = 0
                if game_mode == "training":
                    training_pool = [k for k in PLAYER_ORDER if k != sel1] or PLAYER_ORDER[:]
                    locked_training_key = training_bot_key
                    if locked_training_key == "random":
                        locked_training_key = random.choice(training_pool or PLAYER_ORDER)
                    spawn_keys = [resolve_spawn_key(locked_training_key or training_pool[0])]
                    max_enemies = max(1, min(TRAINING_MAX_BOTS, training_bot_count))
                    respawn_delay_ms = TRAINING_RESPAWN_MS
                elif game_mode == "single":
                    training_pool = [k for k in PLAYER_ORDER if k != sel1] or PLAYER_ORDER[:]
                    opponent_key = resolve_spawn_key(random.choice(training_pool))
                    spawn_keys = [opponent_key]
                    max_enemies = 1
                    respawn_delay_ms = None
                    spawn_queue.clear()
                    locked_training_key = None
                else:
                    training_pool = []
                    spawn_keys = [k for k in PLAYER_ORDER if k not in (sel1, sel2)] or PLAYER_ORDER[:]
                    max_enemies = MAX_ENEMIES
                    respawn_delay_ms = ENEMY_RESPAWN_MS
                    locked_training_key = None

                # Queue initial spawns up to MAX_ENEMIES
                initial = max_enemies if game_mode == "training" else min(max_enemies, max(1, len(spawn_keys)) * 2)
                for i in range(initial):
                    if not spawn_keys:
                        break
                    idx = (spawn_counter + i) % len(spawn_keys)
                    key = resolve_spawn_key(spawn_keys[idx])
                    spawn_queue.append((key, now_ms))
                next_ai_tick_ms = now_ms
                match_start_ms = now_ms
            continue

        if not player1 or (game_mode == "standard" and not player2):
            continue

        remaining_ms = None
        if game_mode != "training" and selection_phase in ("playing", "ended") and match_start_ms is not None:
            elapsed = now_ms - match_start_ms
            remaining_ms = max(0, MATCH_DURATION_MS - elapsed)

        players = [p for p in (player1, player2) if p]

        if selection_phase == "playing":
            if paused:
                draw(
                    screen,
                    tmx_data,
                    players,
                    actors,
                    enemies,
                    collision_rects,
                    hud_font=font_body,
                    timer_bg=timer_bg_img,
                    remaining_ms=remaining_ms,
                    show_hitboxes=debug_hitboxes,
                    game_mode=game_mode,
                    training_info={"bot_key": locked_training_key or training_bot_key, "bot_count": training_bot_count},
                    paused=True,
                )
                continue

            keys = pygame.key.get_pressed()
            player1.update(keys, collision_rects, dt_ms=dt_ms, now_ms=now_ms)
            if player2:
                player2.update(keys, collision_rects, dt_ms=dt_ms, now_ms=now_ms)

            for p in players:
                actors.extend(p.consume_spawned())

            for actor in actors:
                actor.update(dt_ms=dt_ms, now_ms=now_ms, collision_rects=collision_rects)

            # Handle respawn scheduling for defeated bots
            if spawn_keys:
                queue_cap = max(1, max_enemies * 2)

                def pick_spawn_key(offset=0):
                    if not spawn_keys:
                        return None
                    idx = (spawn_counter + offset) % len(spawn_keys)
                    return resolve_spawn_key(spawn_keys[idx])

                if game_mode == "training":
                    respawn_delay_ms = TRAINING_RESPAWN_MS
                elif game_mode == "single":
                    respawn_delay_ms = None  # no respawns
                else:
                    respawn_delay_ms = ENEMY_RESPAWN_MS

                for bot in enemies:
                    if bot.alive:
                        continue
                    if not hasattr(bot, "death_time_ms"):
                        bot.death_time_ms = now_ms
                    if respawn_delay_ms is None:
                        continue
                    if getattr(bot, "respawn_scheduled", False):
                        continue
                    if len(spawn_queue) >= queue_cap:
                        continue
                    spawn_key = pick_spawn_key(len(spawn_queue))
                    if spawn_key:
                        spawn_queue.append((spawn_key, now_ms + respawn_delay_ms))
                        bot.respawn_scheduled = True

                enemies = [
                    e
                    for e in enemies
                    if e.alive or (now_ms - getattr(e, "death_time_ms", now_ms)) < DEATH_STAY_MS
                ]

                # Spawn queued bots up to cap (disabled for single-player when respawn_delay_ms is None)
                alive_enemies = [e for e in enemies if e.alive]
                while (
                    spawn_queue
                    and spawn_queue[0][1] <= now_ms
                    and len(alive_enemies) < max_enemies
                ):
                    key, _ready = spawn_queue.popleft()
                    if not key:
                        continue
                    bot = create_bot(key, spawn_counter)
                    find_clear_position(bot, bot.x, bot.y)
                    enemies.append(bot)
                    alive_enemies.append(bot)
                    spawn_counter += 1

                # If somehow empty (e.g., training bot count increased mid-match), queue more up to cap
                while (
                    respawn_delay_ms is not None
                    and len(spawn_queue) < queue_cap
                    and len([e for e in enemies if e.alive]) < max_enemies
                    and spawn_keys
                ):
                    spawn_key = pick_spawn_key(len(spawn_queue))
                    if not spawn_key:
                        break
                    spawn_queue.append((spawn_key, now_ms + respawn_delay_ms))

            # AI decision tick (slower)
            if now_ms >= next_ai_tick_ms:
                arena_center = (WIDTH // 2, HEIGHT // 2)
                for bot in [b for b in enemies if b.alive]:
                    tick_bot_decision(bot, [player1, player2], enemies, dt_ms, now_ms, collision_rects, arena_center)
                next_ai_tick_ms = now_ms + AI_TICK_MS

            # Execute intents every frame and animate
            for bot in [b for b in enemies if b.alive]:
                execute_bot_intent(bot, dt_ms, now_ms, collision_rects, actors)
                bot.update(NoKeys(), collision_rects, dt_ms=dt_ms, now_ms=now_ms)
                actors.extend(bot.consume_spawned())

            all_targets = players + enemies
            handle_combat(all_targets, actors, now_ms)
            actors = [a for a in actors if getattr(a, "alive", False)]
            enemies = [
                e
                for e in enemies
                if e.alive or (now_ms - getattr(e, "death_time_ms", now_ms)) < DEATH_STAY_MS
            ]

            if game_mode != "training":
                player1_dead = not player1.alive
                player2_dead = game_mode == "standard" and player2 and not player2.alive
                single_victory = (
                    game_mode == "single"
                    and not any(e.alive for e in enemies)
                    and not spawn_queue
                )

                if player1_dead or player2_dead or single_victory:
                    selection_phase = "ended"
                    game_over_until_ms = now_ms + 5000
                    if single_victory:
                        winner_key = sel1
                    elif player1_dead:
                        if game_mode == "standard" and player2:
                            winner_key = sel2
                        elif game_mode == "single" and spawn_keys:
                            winner_key = spawn_keys[0]
                        else:
                            winner_key = sel1
                    elif player2_dead:
                        winner_key = sel1
                    end_stage = "game_over"
            else:
                if not player1.alive and selection_phase == "playing":
                    selection_phase = "ended"
                    end_stage = "game_over"
                    game_over_until_ms = now_ms + 3000
                    winner_key = sel1

        if selection_phase == "ended":
            if end_stage == "winner":
                play_winner_music()
            if end_stage == "game_over" and game_over_until_ms:
                # Show game over text only until time elapses
                surf = (font_title or font_body).render("GAME OVER", True, (255, 255, 255))
                rect = surf.get_rect(center=(WIDTH // 2, HEIGHT // 2))
                screen.blit(surf, rect)
                if continue_rect:
                    btn = continue_btn_hover if (continue_btn_hover and continue_rect.collidepoint(mouse_pos)) else continue_btn_idle
                    if btn:
                        screen.blit(btn, continue_rect)
                pygame.display.flip()
                if now_ms >= game_over_until_ms:
                    if game_mode == "training":
                        go_to_selection()
                        continue
                    end_stage = "winner"
                    play_winner_music()
                continue

            # Winner screen until user continues
            screen.fill((0, 0, 0))
            if winner_bg:
                screen.blit(winner_bg, (0, 0))
            winner_portrait = portraits.get(winner_key)
            winner_name = PLAYER_NAMES.get(winner_key, "")
            if winner_portrait:
                max_w = WIDTH * 0.3
                max_h = HEIGHT * 0.5
                w, h = winner_portrait.get_size()
                scale = min(max_w / w, max_h / h, 1.0)
                size = (int(w * scale), int(h * scale))
                img = pygame.transform.smoothscale(winner_portrait, size) if scale != 1.0 else winner_portrait
                rect = img.get_rect(center=(WIDTH // 2, HEIGHT // 2))
                screen.blit(img, rect)
            if winner_name and font_title:
                surf = font_title.render(winner_name, True, (255, 255, 255))
                rect = surf.get_rect(center=(WIDTH // 2, int(HEIGHT * 0.8)))
                screen.blit(surf, rect)
            # Buttons on winner screen
            if continue_rect:
                continue_rect.center = (WIDTH // 2 + 140, int(HEIGHT * 0.75))
                btn = continue_btn_hover if (continue_btn_hover and continue_rect.collidepoint(mouse_pos)) else continue_btn_idle
                if btn:
                    screen.blit(btn, continue_rect)
            if main_menu_rect and main_menu_idle:
                main_menu_rect.center = (WIDTH - 140, int(HEIGHT * 0.9))
                mm_hover = main_menu_rect.collidepoint(mouse_pos)
                screen.blit(main_menu_hover if (mm_hover and main_menu_hover) else main_menu_idle, main_menu_rect)
            pygame.display.flip()
            continue

        draw(
            screen,
            tmx_data,
            players,
            actors,
            enemies,
            collision_rects,
            hud_font=font_body,
            timer_bg=timer_bg_img,
            remaining_ms=remaining_ms,
            show_hitboxes=debug_hitboxes,
            game_mode=game_mode,
            training_info={"bot_key": locked_training_key or training_bot_key, "bot_count": training_bot_count} if game_mode == "training" else None,
            paused=False,
        )

    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()
