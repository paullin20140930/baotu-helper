import os
from collections import defaultdict

import numpy as np
from PIL import Image

from . import config
from .locations import GOLDEN_LOCATIONS


class TemplateStore:
    def __init__(self):
        # templates[map_name] = [(save_path, arr), ...]
        self.templates = defaultdict(list)
        os.makedirs(config.TEMPLATE_DIR, exist_ok=True)
        self._load_templates()

    def _load_templates(self):
        loaded = 0
        for fname in sorted(os.listdir(config.TEMPLATE_DIR)):
            if not fname.endswith(".png"):
                continue
            map_name = fname.rsplit("_", 1)[0]
            if map_name not in GOLDEN_LOCATIONS:
                continue
            path = os.path.join(config.TEMPLATE_DIR, fname)
            try:
                img = Image.open(path).convert("L").resize(config.TEMPLATE_SIZE, Image.BICUBIC)
                arr = np.array(img, dtype=np.float32) / 255.0
                self.templates[map_name].append((path, arr))
                loaded += 1
            except Exception:
                pass
        if loaded:
            print(f"已加载 {loaded} 张历史地图形状模板（覆盖 {len(self.templates)} 个地图）。", flush=True)

    def learn_template(self, map_name: str, patch: np.ndarray, force: bool = False):
        if patch is None or map_name not in GOLDEN_LOCATIONS:
            return None
        existing = self.templates[map_name]
        if not force and len(existing) >= config.MAX_TEMPLATES_PER_MAP:
            return None
        for _, old_arr in existing:
            if self._cosine_sim_with_shift(patch, old_arr, max_shift=1) >= 0.90:
                return None

        if len(existing) >= config.MAX_TEMPLATES_PER_MAP:
            # 人工强制修订且该地图模板已满时，替换最早的一张
            old_path, _ = existing.pop(0)
            save_path = old_path
        else:
            used_paths = {p for p, _ in existing}
            idx = 1
            while True:
                candidate = os.path.join(config.TEMPLATE_DIR, f"{map_name}_{idx}.png")
                if candidate not in used_paths:
                    save_path = candidate
                    break
                idx += 1

        img = Image.fromarray(np.clip(patch * 255.0, 0, 255).astype(np.uint8))
        img.save(save_path)
        existing.append((save_path, patch))
        return save_path

    def remove_template(self, map_name: str, save_path: str):
        if not map_name or not save_path:
            return
        self.templates[map_name] = [
            (p, arr) for p, arr in self.templates[map_name] if p != save_path
        ]
        try:
            if os.path.exists(save_path):
                os.remove(save_path)
        except Exception:
            pass

    @staticmethod
    def _cosine_sim_with_shift(a: np.ndarray, b: np.ndarray, max_shift: int = 2) -> float:
        h, w = a.shape
        best = 0.0
        for dy in range(-max_shift, max_shift + 1):
            for dx in range(-max_shift, max_shift + 1):
                ay0 = max(0, dy)
                ay1 = min(h, h + dy)
                by0 = max(0, -dy)
                by1 = min(h, h - dy)

                ax0 = max(0, dx)
                ax1 = min(w, w + dx)
                bx0 = max(0, -dx)
                bx1 = min(w, w - dx)

                sub_a = a[ay0:ay1, ax0:ax1]
                sub_b = b[by0:by1, bx0:bx1]
                denom = float(np.linalg.norm(sub_a) * np.linalg.norm(sub_b))
                if denom < 1e-6:
                    continue
                sim = float(np.sum(sub_a * sub_b)) / denom
                if sim > best:
                    best = sim
        return best

    def match_by_template(self, patch: np.ndarray):
        if patch is None or not self.templates:
            return None, 0.0

        best_map = None
        best_sim = 0.0
        for map_name, tpl_list in self.templates.items():
            for _, tpl in tpl_list:
                sim = self._cosine_sim_with_shift(patch, tpl, max_shift=2)
                if sim > best_sim:
                    best_sim = sim
                    best_map = map_name

        if best_map and best_sim >= config.TEMPLATE_MATCH_THRESHOLD:
            return best_map, best_sim
        return None, best_sim
