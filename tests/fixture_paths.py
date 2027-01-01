"""Shared paths for OCR screenshots. Only market/ is distributed with the app."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "fixtures"
GAME_LOGIN = ROOT / "game_login"
GEAR = ROOT / "gear"
MARKET = ROOT / "market"
MARKET_REGRESSION = ROOT / "market_regression"
NOTICES = ROOT / "notices"
SCENES = ROOT / "scenes"
STALL = ROOT / "stall"
STARS = ROOT / "stars"
TIANDI = ROOT / "tiandi"
YACHA = ROOT / "yacha"
WAREHOUSE = ROOT / "warehouse"


def load_rgb(path):
    import numpy as np
    from PIL import Image
    with Image.open(path) as image:
        return np.array(image.convert("RGB"))
