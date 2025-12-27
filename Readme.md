# Brawl Game

A small Pygame prototype that recreates Brawl Stars characters with directional animations, attacks, and projectiles.

## Project Layout
- `main.py` — entry point; sets up Pygame, handles input, drives updates/drawing, spawns AI enemies, and keeps spawns off collision tiles.
- `settings.py` — screen constants, key bindings, sprite scale, and asset path resolution.
- `core/animation.py` — utility to load and scale frame sequences from an animation folder.
- `players/` — player classes (`BasePlayer`, shared `DirectionalPlayer` state machine, and character-specific files like `carl.py`, `sam.py`, `frank.py`, `grom.py`).
- `objects/` — game objects (`bullet.py`, `attacks.py` for melee/pickaxe/bombs/AoE).
- `ai/bots.py` — bot brain (targeting, spacing/orbiting, windup/firing, collision avoidance, unstuck handling).
- `assets/` — game art; `Backgrounds/` for maps, `Characters/` for brawler animations.
- `systems/` — reserved for future systems such as collisions or AI (empty right now).
- `__pycache__/` — Python bytecode caches; safe to ignore.

## Running the Demo
1) Install Python 3 and `pygame` (e.g., `pip install pygame`).
2) Ensure the assets folder name matches what `settings.find_assets_dir` expects (`Assets`/`assets` on most systems).
3) Run `python main.py` from the project root to start the demo window.
4) Two-player flow: on launch, pick Player 1 (numbers 1-4), press Enter, pick Player 2 (numbers 1-4), press Enter to start. P1 controls: WASD + `F` attack, `Y` ult. P2 controls: Arrows + `K` attack, `J` ult. Manual die/respawn shortcuts have been removed for fair play.

Character notes: attacks/ults are prototyped with boomerangs (Carl/Sam), melee/AoE (Frank), and bombs (Grom).

Neutral bots: any brawler not picked by the two players spawns as an AI-controlled enemy. They orbit/strafe into range, wind up, fire basic attacks, and avoid getting stuck on walls; Grom bots have shorter range for the small map. Both players can fight them for extra chaos.

Belle assets are currently present but not wired up to a player class yet.

## Training Mode
- Toggle Training on the selection screen with `Tab`. Training uses one human player (P1) and bots only.
- Set bot count with `[` / `]` (or +/-); cycle bot brawler type with `,` / `.`.
- Press Enter to start even without selecting a second player. Bots respawn every 5s to maintain the chosen count. No match timer or win/lose state.
- Pause/resume in-match with `P`; a banner shows the current mode and bot info.
