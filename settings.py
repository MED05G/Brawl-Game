import pygame
import os
import sys

# Screen
WIDTH, HEIGHT = 1280, 720
FPS = 60
BG_COLOR = (0xF5, 0x49, 0x27)

# Key bindings (WASD)
KEY_UP = pygame.K_w
KEY_DOWN = pygame.K_s
KEY_LEFT = pygame.K_a
KEY_RIGHT = pygame.K_d
KEY_ATTACK = pygame.K_f
KEY_ULT = pygame.K_y

# Player 2 controls (arrows + right ctrl/shift)
KEY2_UP = pygame.K_UP
KEY2_DOWN = pygame.K_DOWN
KEY2_LEFT = pygame.K_LEFT
KEY2_RIGHT = pygame.K_RIGHT
KEY2_ATTACK = pygame.K_k
KEY2_ULT = pygame.K_j

SPRITE_SCALE = 0.025

# Base directory
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def find_assets_dir():
    for folder in ("Assets", "Assests", "assets"):
        candidate = os.path.join(BASE_DIR, folder)
        if os.path.isdir(candidate):
            return candidate
    print("Assets folder not found.")
    sys.exit(1)

ASSETS_DIR = find_assets_dir()
BACKGROUND_DIR = os.path.join(ASSETS_DIR, "Backgrounds")
FONT_PATH = os.path.join(ASSETS_DIR, "UI", "Lilita_One", "LilitaOne-Regular.ttf")
