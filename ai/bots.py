import math
import pygame

# Bot tuning constants (can be overridden per bot via attributes)
AI_TICK_MS = 120
RETARGET_MS = 500
DEFAULT_ATTACK_RANGE = 90
DEFAULT_OPTIMAL_MIN = 70
DEFAULT_OPTIMAL_MAX = 120
WINDUP_MS = 180
RECOVER_MS = 380
SEPARATION_RADIUS = 40
UNSTUCK_MS = 400
UNSTUCK_DURATION_MS = 300
LEASH_RADIUS = 640  # distance from screen center before leashing


class NoKeys:
    """Stub so bot.update can advance animations without player input."""

    def __getitem__(self, key):
        return False


def _init_brain(bot):
    if getattr(bot, "_ai_inited", False):
        return
    bot._ai_inited = True
    bot.ai_target = None
    bot.ai_next_retarget_ms = 0
    bot.ai_state = "CHASE"
    bot.ai_orbit_side = 1 if (getattr(bot, "ai_orbit_side", 0) or bot.x + bot.y) % 2 == 0 else -1
    bot.ai_windup_until_ms = 0
    bot.ai_recover_until_ms = 0
    bot.ai_unstuck_until_ms = 0
    bot.ai_unstuck_dir = (0.0, 0.0)
    bot.ai_stuck_since_ms = 0
    bot.ai_last_pos = (bot.x, bot.y)
    bot.ai_intent_dir = (0.0, 0.0)
    bot.ai_intent_attack = False
    bot.ai_fire_now = False
    bot.ai_aim_dir = (0.0, 0.0)


def _score_target(bot, player):
    dist = math.hypot(player.x - bot.x, player.y - bot.y)
    hp_bias = 0.001 * max(0, player.health)  # slight preference for lower HP
    return dist + hp_bias


def _choose_target(bot, players, now_ms):
    living = [p for p in players if p and p.alive]
    if not living:
        bot.ai_target = None
        return
    if bot.ai_target in living and now_ms < bot.ai_next_retarget_ms:
        return
    bot.ai_target = min(living, key=lambda p: _score_target(bot, p))
    bot.ai_next_retarget_ms = now_ms + RETARGET_MS


def _orbit_point(bot, target):
    angle = math.atan2(target.y - bot.y, target.x - bot.x)
    offset_angle = angle + (math.pi / 8) * bot.ai_orbit_side
    optimal_min = getattr(bot, "ai_optimal_min", DEFAULT_OPTIMAL_MIN)
    optimal_max = getattr(bot, "ai_optimal_max", DEFAULT_OPTIMAL_MAX)
    attack_range = getattr(bot, "ai_attack_range", DEFAULT_ATTACK_RANGE)
    radius = min(optimal_max, max(optimal_min, attack_range - 10))
    return (
        target.x + math.cos(offset_angle) * radius,
        target.y + math.sin(offset_angle) * radius,
    )


def _update_stuck(bot, now_ms):
    last_x, last_y = bot.ai_last_pos
    if math.hypot(bot.x - last_x, bot.y - last_y) < 1:
        if not bot.ai_stuck_since_ms:
            bot.ai_stuck_since_ms = now_ms
    else:
        bot.ai_stuck_since_ms = 0
    bot.ai_last_pos = (bot.x, bot.y)


def _separation_vector(bot, bots):
    sx = sy = 0.0
    for other in bots:
        if other is bot or not other.alive:
            continue
        odx = bot.x - other.x
        ody = bot.y - other.y
        odist = math.hypot(odx, ody)
        if 1 < odist < SEPARATION_RADIUS:
            push = (SEPARATION_RADIUS - odist) / SEPARATION_RADIUS
            sx += (odx / odist) * push
            sy += (ody / odist) * push
    return sx, sy


def _apply_separation(bot, bots, intent):
    sx, sy = _separation_vector(bot, bots)
    ix, iy = intent
    return (ix + sx * 0.8, iy + sy * 0.8)


def _collides(bot, dx, dy, collision_rects):
    if not collision_rects:
        return False
    rect = bot.get_rect().move(int(round(dx)), int(round(dy)))
    return any(rect.colliderect(col) for col in collision_rects)


def _avoid_collisions(bot, intent, collision_rects, target=None):
    """If intended step hits a wall, try multi-step/perpendicular options to keep moving."""
    if not collision_rects:
        return intent
    ix, iy = intent
    if not ix and not iy:
        return intent

    mag = math.hypot(ix, iy)
    if mag == 0:
        return intent

    step = max(1.0, bot.speed)
    forward = (ix / mag * step, iy / mag * step)

    def clear(vec, origin=None):
        ox = oy = 0
        if origin is not None:
            ox, oy = origin
        return not _collides(bot, ox + vec[0], oy + vec[1], collision_rects)

    # If forward step is clear, keep it
    if clear(forward):
        return intent

    # Try perpendiculars, backwards, and smaller forward steps
    perp1 = (-forward[1], forward[0])
    perp2 = (forward[1], -forward[0])
    back = (-forward[0], -forward[1])
    half = (forward[0] * 0.6, forward[1] * 0.6)
    candidates = [perp1, perp2, half, back]

    viable = []
    for vx, vy in candidates:
        if clear((vx, vy)):
            viable.append((vx, vy))

    # Two-step escape for L-shapes: try a perpendicular then the forward
    if not viable:
        seq_candidates = [perp1, perp2, back]
        for first in seq_candidates:
            if clear(first):
                if clear(forward, origin=first):
                    return first

    if not viable:
        return intent  # stuck; let unstuck logic handle

    if target:
        viable.sort(key=lambda v: math.hypot(target.x - (bot.x + v[0]), target.y - (bot.y + v[1])))

    vx, vy = viable[0]
    return (vx, vy)


def _finalize_intent(bot, intent, bots, collision_rects, target=None):
    intent = _apply_separation(bot, bots, intent)
    intent = _avoid_collisions(bot, intent, collision_rects, target)
    return intent


def tick_bot_decision(bot, players, bots, dt_ms, now_ms, collision_rects, arena_center):
    """Runs every AI_TICK_MS to update intent/state."""
    if not bot.alive:
        return

    _init_brain(bot)
    _update_stuck(bot, now_ms)
    _choose_target(bot, players, now_ms)

    bot.ai_intent_dir = (0.0, 0.0)
    bot.ai_intent_attack = False

    target = bot.ai_target
    if not target or not target.alive:
        return

    dx = target.x - bot.x
    dy = target.y - bot.y
    dist = max(1, math.hypot(dx, dy))
    optimal_min = getattr(bot, "ai_optimal_min", DEFAULT_OPTIMAL_MIN)
    optimal_max = getattr(bot, "ai_optimal_max", DEFAULT_OPTIMAL_MAX)
    attack_range = getattr(bot, "ai_attack_range", DEFAULT_ATTACK_RANGE)

    # leash back toward center if too far
    to_center = math.hypot(bot.x - arena_center[0], bot.y - arena_center[1])
    if to_center > LEASH_RADIUS:
        bot.ai_state = "LEASH"
    elif bot.ai_stuck_since_ms and now_ms - bot.ai_stuck_since_ms >= UNSTUCK_MS:
        bot.ai_state = "UNSTUCK"
        bot.ai_unstuck_until_ms = now_ms + UNSTUCK_DURATION_MS
        # bias unstuck move toward target with a perpendicular lean to navigate around walls
        main = (dx / dist, dy / dist)
        perp = (-dy / dist, dx / dist) if bot.ai_orbit_side >= 0 else (dy / dist, -dx / dist)
        bot.ai_unstuck_dir = (
            main[0] * 0.35 + perp[0] * 0.9,
            main[1] * 0.35 + perp[1] * 0.9,
        )

    # state machine
    if bot.ai_state == "UNSTUCK":
        if now_ms >= bot.ai_unstuck_until_ms:
            # If still stuck after one unstuck window, flip orbit side and try again
            if bot.ai_stuck_since_ms and now_ms - bot.ai_stuck_since_ms >= UNSTUCK_MS * 2:
                bot.ai_orbit_side *= -1
                bot.ai_unstuck_until_ms = now_ms + UNSTUCK_DURATION_MS
                main = (dx / dist, dy / dist)
                perp = (-dy / dist, dx / dist) if bot.ai_orbit_side >= 0 else (dy / dist, -dx / dist)
                bot.ai_unstuck_dir = (
                    main[0] * 0.35 + perp[0] * 0.9,
                    main[1] * 0.35 + perp[1] * 0.9,
                )
            else:
                bot.ai_stuck_since_ms = 0
                bot.ai_state = "CHASE"
        else:
            bot.ai_intent_dir = _finalize_intent(bot, bot.ai_unstuck_dir, bots, collision_rects, target)
            return

    if bot.ai_state == "LEASH":
        if to_center <= LEASH_RADIUS * 0.8:
            bot.ai_state = "CHASE"
        else:
            lx = arena_center[0] - bot.x
            ly = arena_center[1] - bot.y
            ldist = max(1, math.hypot(lx, ly))
            bot.ai_intent_dir = _finalize_intent(bot, (lx / ldist, ly / ldist), bots, collision_rects, target)
            return

    # Preserve windup/recover across ticks so shots actually fire
    if bot.ai_state == "WINDUP":
        bot.ai_intent_dir = (0.0, 0.0)
        if now_ms >= bot.ai_windup_until_ms:
            bot.ai_fire_now = True
            bot.ai_state = "RECOVER"
        bot.ai_intent_dir = _finalize_intent(bot, bot.ai_intent_dir, bots, collision_rects, target)
        return

    if bot.ai_state == "RECOVER":
        bot.ai_intent_dir = (0.0, 0.0)
        if now_ms >= bot.ai_recover_until_ms:
            bot.ai_state = "CHASE"
        bot.ai_intent_dir = _finalize_intent(bot, bot.ai_intent_dir, bots, collision_rects, target)
        return

    # compute orbit point for approach/strafe
    ox, oy = _orbit_point(bot, target)
    odx = ox - bot.x
    ody = oy - bot.y
    odist = max(1, math.hypot(odx, ody))

    # range band logic
    if dist > optimal_max:
        bot.ai_state = "CHASE"
        bot.ai_intent_dir = (odx / odist, ody / odist)
    elif dist < optimal_min * 0.8:
        bot.ai_state = "STRAFE"
        # back off slightly and strafe
        bot.ai_intent_dir = (-dx / dist * 0.4 + (-dy / dist) * 0.6 * bot.ai_orbit_side,
                             -dy / dist * 0.4 + (dx / dist) * 0.6 * bot.ai_orbit_side)
    else:
        bot.ai_state = "STRAFE"
        bot.ai_intent_dir = (-dy / dist * bot.ai_orbit_side, dx / dist * bot.ai_orbit_side)

    # attack gating
    if bot.ai_state in ("STRAFE", "CHASE") and dist <= attack_range:
        if now_ms >= bot.ai_recover_until_ms and bot.can_attack(now_ms):
            bot.ai_state = "WINDUP"
            bot.ai_windup_until_ms = now_ms + WINDUP_MS
            # Snapshot aim direction at commitment
            bot.ai_aim_dir = (dx / dist, dy / dist)

    if bot.ai_state == "WINDUP":
            bot.ai_intent_dir = (0.0, 0.0)  # pause to telegraph
            if now_ms >= bot.ai_windup_until_ms:
                bot.ai_fire_now = True
                bot.ai_state = "RECOVER"

    if bot.ai_state == "RECOVER":
        bot.ai_intent_dir = (0.0, 0.0)
        if now_ms >= bot.ai_recover_until_ms:
            bot.ai_state = "CHASE"

    bot.ai_intent_dir = _finalize_intent(bot, bot.ai_intent_dir, bots, collision_rects, target)


def execute_bot_intent(bot, dt_ms, now_ms, collision_rects, actors):
    """Runs every frame to act on the intent computed by tick_bot_decision."""
    if not bot.alive:
        return
    _init_brain(bot)

    ix, iy = bot.ai_intent_dir
    if ix or iy:
        mag = math.hypot(ix, iy)
        if mag:
            ix /= mag
            iy /= mag
        bot._move_with_collisions(ix * bot.speed, iy * bot.speed, collision_rects)
        bot.set_state("running")
        bot.ai_moving = True
    else:
        if not bot.state.startswith("attack"):
            bot.set_state("standing")

    # Face movement if not attacking this frame
    if (ix or iy) and not bot.ai_fire_now:
        if abs(ix) > abs(iy):
            bot.direction = "right" if ix > 0 else "left"
        else:
            bot.direction = "down" if iy > 0 else "up"

    target = getattr(bot, "ai_target", None)
    aim_dx, aim_dy = bot.ai_aim_dir

    if bot.ai_fire_now:
        if bot.can_attack(now_ms):
            # Face aim snapshot to avoid retarget jitter mid-windup
            if abs(aim_dx) > abs(aim_dy):
                bot.direction = "right" if aim_dx > 0 else "left"
            else:
                bot.direction = "down" if aim_dy > 0 else "up"

            spawned = bot.try_attack(now_ms)
            if spawned:
                actors.extend(spawned)
                bot.set_state("attack")
            bot.ai_recover_until_ms = now_ms + RECOVER_MS
        bot.ai_fire_now = False
