import pygame
import os
import re
from settings import SPRITE_SCALE

def load_animation(folder_path, scale=None):
    if not os.path.isdir(folder_path):
        print(f"Folder not found: {folder_path}")
        raise SystemExit

    files = [f for f in os.listdir(folder_path) if f.lower().endswith(".png")]
    if not files:
        print(f"No PNG files found in {folder_path}")
        raise SystemExit

    def extract_number(name):
        match = re.search(r"(\d+)", name)
        return int(match.group(1)) if match else 0

    files.sort(key=extract_number)
    frames = []

    scale = SPRITE_SCALE if scale is None else scale

    for file in files:
        full = os.path.join(folder_path, file)
        img = pygame.image.load(full).convert_alpha()
        if scale != 1.0:
            w, h = img.get_size()
            img = pygame.transform.smoothscale(img, (int(w * scale), int(h * scale)))
        frames.append(img)

    return frames
