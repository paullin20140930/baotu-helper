"""
梦幻西游挖宝图分图辅助工具 (OCR + 自动学习像素形状模板双引擎 + 慢速延迟提示 + 人工修订 + 临时TXT清单 + 空格跳过)

快捷键:
  - s     : 扫描当前鼠标下方提示框并记录 (row, col, batch)
  - 空格  : 跳过当前空格子
  - e     : 人工修订上一条记录的地图名，并同步修正形状模板
  - u     : 撤销上一次扫描或跳过
  - n     : 手动切换到下一个包裹 (row=1, col=1, batch + 1)
  - p     : 随时打印分图统计
  - q/ESC : 结束扫描、输出汇总并自动打开临时 TXT 清单（关闭窗口后自动删除）
"""

import atexit
import ctypes
import difflib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from datetime import datetime

# Windows DPI 感知修正
if sys.platform == "win32":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

import mss
import numpy as np
from PIL import Image, ImageEnhance
from pynput import keyboard, mouse
from rapidocr_onnxruntime import RapidOCR

# ==================== 硬编码配置区 ====================
# 4排统一的最小化截图范围（相对鼠标当前位置，仅 340 x 175）
OFFSET_LEFT = 120
OFFSET_RIGHT = 220
OFFSET_TOP = 35
OFFSET_BOTTOM = 210

# 复刻 maze.py 的 3.5 倍对比度增强
CONTRAST_FACTOR = 3.5

# 双档纯绿字过滤参数 (g_min, diff_min)
GREEN_MASKS = [
    (180, 80),
    (130, 35),
]

# 单行直识时的目标高度
TARGET_LINE_HEIGHT = 48

# 像素形状模板匹配配置
TEMPLATE_DIR = "map_templates"
TEMPLATE_SIZE = (64, 20)
MAX_TEMPLATES_PER_MAP = 3
TEMPLATE_MATCH_THRESHOLD = 0.58

# 慢速识别提示阈值（秒）：只有识别超过 2 秒还没出结果时才打印“正在识别中”，快速识别时不刷屏
SLOW_SCAN_HINT_DELAY = 2.0

# 防连按防抖冷却时间（秒）
SCAN_SUCCESS_COOLDOWN = 0.6
SKIP_COOLDOWN = 0.3

# 单个包裹的行列数 (4行 x 5列 = 20格，索引从 1,1 到 4,5)
BAG_ROWS = 4
BAG_COLS = 5

# 调试截图设置：仅在识别失败时自动保存原图 + 绿字图到 debug_crops
SAVE_FAILED_DEBUG = True
SAVE_ALL_DEBUG = False
DEBUG_IMAGE_DIR = "debug_crops"

# 梦幻西游标准宝图地图库
GOLDEN_LOCATIONS = [
    "麒麟山",
    "女儿村",
    "傲来国",
    "花果山",
    "东海湾",
    "建邺城",
    "江南野外",
    "大唐境外",
    "五庄观",
    "长寿郊外",
    "北俱芦洲",
    "狮驼岭",
    "朱紫国",
    "墨家村",
    "普陀山",
    "大唐国境",
    "长安城",
    "宝象国",
    "西梁女国",
]

# 常见 OCR 错别字映射表
COMMON_OCR_TYPO = {
    "太": "大",
    "囤": "国",
    "注": "江",
    "宵": "南",
    "儆": "傲",
    "业": "邺",
    "那": "邺",
    "卡": "朱",
    "月": "国",
    "师": "狮",
    "具": "俱",
    "户": "芦",
    "州": "洲",
}

# 单字唯一特征兜底表
UNIQUE_CHAR_MAP = {
    "麒": "麒麟山",
    "麟": "麒麟山",
    "女": "女儿村",
    "儿": "女儿村",
    "傲": "傲来国",
    "来": "傲来国",
    "花": "花果山",
    "果": "花果山",
    "东": "东海湾",
    "海": "东海湾",
    "湾": "东海湾",
    "建": "建邺城",
    "邺": "建邺城",
    "江": "江南野外",
    "南": "江南野外",
    "野": "江南野外",
    "五": "五庄观",
    "庄": "五庄观",
    "观": "五庄观",
    "寿": "长寿郊外",
    "郊": "长寿郊外",
    "北": "北俱芦洲",
    "俱": "北俱芦洲",
    "芦": "北俱芦洲",
    "洲": "北俱芦洲",
    "狮": "狮驼岭",
    "驼": "狮驼岭",
    "岭": "狮驼岭",
    "朱": "朱紫国",
    "紫": "朱紫国",
    "墨": "墨家村",
    "家": "墨家村",
    "普": "普陀山",
    "陀": "普陀山",
    "宝": "宝象国",
    "象": "宝象国",
    "梁": "西梁女国",
}

IGNORED_WORDS = {"藏宝图", "宝图", "地图", "坐标", "类型", "使用", "挖掘", "线索"}
# ======================================================


class BaotuScanner:
    def __init__(self):
        print("正在初始化 OCR 引擎，请稍候...", flush=True)
        self.ocr = RapidOCR()
        self.mouse_controller = mouse.Controller()
        self.lock = threading.Lock()
        self.is_editing = False

        self.batch = 1
        self.row = 1
        self.col = 1

        self.last_success_time = 0.0
        self.last_skip_time = 0.0

        self.records = []
        self.history = []

        # 记录最近一次扫描的像素块和自动学习的模板路径，供 e 键人工修订时同步修正模板
        self.last_scan_patch = None
        self.last_learned_template = None  # (map_name, save_path)

        # 临时 TXT 清单路径（关闭脚本/窗口时自动删除）
        self.temp_txt_path = None
        self._win_ctrl_handler = None
        self._register_cleanup_hooks()

        # templates[map_name] = [(save_path, arr), ...]
        self.templates = defaultdict(list)
        os.makedirs(TEMPLATE_DIR, exist_ok=True)
        self._load_templates()

        if SAVE_FAILED_DEBUG or SAVE_ALL_DEBUG:
            os.makedirs(DEBUG_IMAGE_DIR, exist_ok=True)

    def _register_cleanup_hooks(self):
        atexit.register(self._cleanup_temp_txt)
        if sys.platform == "win32":
            try:
                handler_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_uint)

                def _ctrl_handler(ctrl_type):
                    # CTRL_C_EVENT(0), CTRL_BREAK_EVENT(1), CTRL_CLOSE_EVENT(2), CTRL_LOGOFF_EVENT(5), CTRL_SHUTDOWN_EVENT(6)
                    if ctrl_type in (0, 1, 2, 5, 6):
                        self._cleanup_temp_txt()
                    return False

                self._win_ctrl_handler = handler_type(_ctrl_handler)
                ctypes.windll.kernel32.SetConsoleCtrlHandler(self._win_ctrl_handler, True)
            except Exception:
                pass

    def _cleanup_temp_txt(self):
        path = self.temp_txt_path
        if not path:
            return
        self.temp_txt_path = None
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass

    def _load_templates(self):
        loaded = 0
        for fname in sorted(os.listdir(TEMPLATE_DIR)):
            if not fname.endswith(".png"):
                continue
            map_name = fname.rsplit("_", 1)[0]
            if map_name not in GOLDEN_LOCATIONS:
                continue
            path = os.path.join(TEMPLATE_DIR, fname)
            try:
                img = Image.open(path).convert("L").resize(TEMPLATE_SIZE, Image.BICUBIC)
                arr = np.array(img, dtype=np.float32) / 255.0
                self.templates[map_name].append((path, arr))
                loaded += 1
            except Exception:
                pass
        if loaded:
            print(f"已加载 {loaded} 张历史地图形状模板（覆盖 {len(self.templates)} 个地图）。", flush=True)

    def _learn_template(self, map_name: str, patch: np.ndarray, force: bool = False):
        if patch is None or map_name not in GOLDEN_LOCATIONS:
            return None
        existing = self.templates[map_name]
        if not force and len(existing) >= MAX_TEMPLATES_PER_MAP:
            return None
        for _, old_arr in existing:
            if self._cosine_sim_with_shift(patch, old_arr, max_shift=1) >= 0.90:
                return None

        if len(existing) >= MAX_TEMPLATES_PER_MAP:
            # 人工强制修订且该地图模板已满时，替换最早的一张
            old_path, _ = existing.pop(0)
            save_path = old_path
        else:
            used_paths = {p for p, _ in existing}
            idx = 1
            while True:
                candidate = os.path.join(TEMPLATE_DIR, f"{map_name}_{idx}.png")
                if candidate not in used_paths:
                    save_path = candidate
                    break
                idx += 1

        img = Image.fromarray(np.clip(patch * 255.0, 0, 255).astype(np.uint8), mode="L")
        img.save(save_path)
        existing.append((save_path, patch))
        return save_path

    def _remove_template(self, map_name: str, save_path: str):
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

    def _match_by_template(self, patch: np.ndarray):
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

        if best_map and best_sim >= TEMPLATE_MATCH_THRESHOLD:
            return best_map, best_sim
        return None, best_sim

    def _advance_slot(self):
        self.col += 1
        if self.col > BAG_COLS:
            self.col = 1
            self.row += 1
            if self.row > BAG_ROWS:
                self.row = 1
                self.batch += 1
                print(f"\n>>> 当前包裹已满，自动切换到第 {self.batch} 个包裹 (batch={self.batch}) <<<\n", flush=True)

    def _capture_region(self):
        mx, my = self.mouse_controller.position
        mx, my = int(mx), int(my)

        with mss.mss() as sct:
            screen = sct.monitors[0]
            min_x = screen["left"]
            min_y = screen["top"]
            max_x = min_x + screen["width"]
            max_y = min_y + screen["height"]

            left = max(min_x, mx - OFFSET_LEFT)
            top = max(min_y, my + OFFSET_TOP)
            right = min(max_x, mx + OFFSET_RIGHT)
            bottom = min(max_y, my + OFFSET_BOTTOM)

            monitor = {
                "left": left,
                "top": top,
                "width": max(1, right - left),
                "height": max(1, bottom - top),
            }
            sct_img = sct.grab(monitor)
            raw_img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")

        enhanced = ImageEnhance.Contrast(raw_img).enhance(CONTRAST_FACTOR)
        return raw_img, enhanced

    @staticmethod
    def _keep_only_green(img: Image.Image, g_min: int, diff_min: int) -> Image.Image:
        arr = np.array(img)
        r = arr[:, :, 0].astype(np.int16)
        g = arr[:, :, 1].astype(np.int16)
        b = arr[:, :, 2].astype(np.int16)

        mask_green = (g >= g_min) & ((g - r) >= diff_min) & ((g - b) >= diff_min)

        out = np.zeros_like(arr)
        out[mask_green] = arr[mask_green]
        return Image.fromarray(out)

    @staticmethod
    def _find_green_line_box(green_img: Image.Image):
        g_chan = np.array(green_img)[:, :, 1]
        mask = g_chan > 0

        row_counts = mask.sum(axis=1)
        active_rows = np.where(row_counts >= 2)[0]
        if len(active_rows) == 0:
            return None, g_chan

        bands = []
        start = int(active_rows[0])
        prev = start
        for y in active_rows[1:]:
            y = int(y)
            if y - prev <= 2:
                prev = y
            else:
                bands.append((start, prev))
                start = y
                prev = y
        bands.append((start, prev))

        best_box = None
        best_score = -1
        for y0, y1 in bands:
            band_h = y1 - y0 + 1
            if band_h < 6 or band_h > 40:
                continue
            sub = mask[y0 : y1 + 1, :]
            col_has = np.where(sub.sum(axis=0) > 0)[0]
            if len(col_has) == 0:
                continue

            x_clusters = []
            cx0 = int(col_has[0])
            cprev = cx0
            for x in col_has[1:]:
                x = int(x)
                if x - cprev <= 16:
                    cprev = x
                else:
                    x_clusters.append((cx0, cprev))
                    cx0 = x
                    cprev = x
            x_clusters.append((cx0, cprev))

            for x0, x1 in x_clusters:
                cw = x1 - x0 + 1
                if cw >= 30 and cw >= band_h * 1.8:
                    pixel_cnt = int(sub[:, x0 : x1 + 1].sum())
                    score = cw * 2 + pixel_cnt
                    if score > best_score:
                        best_score = score
                        best_box = (x0, y0, x1, y1)

        return best_box, g_chan

    @classmethod
    def _extract_map_name_patch(cls, green_img: Image.Image):
        box, g_chan = cls._find_green_line_box(green_img)
        if box is None:
            return None
        x0, y0, x1, y1 = box
        name_w = max(20, int((x1 - x0 + 1) * 0.46))
        crop = g_chan[y0 : y1 + 1, x0 : min(g_chan.shape[1], x0 + name_w)]
        if crop.size == 0 or crop.max() == 0:
            return None

        img = Image.fromarray(crop, mode="L").resize(TEMPLATE_SIZE, Image.BICUBIC)
        return np.array(img, dtype=np.float32) / 255.0

    @classmethod
    def _crop_tight_green_line(cls, green_img: Image.Image):
        box, g_chan = cls._find_green_line_box(green_img)
        if box is None:
            return None

        x0, y0, x1, y1 = box
        x0 = max(0, x0 - 6)
        y0 = max(0, y0 - 4)
        x1 = min(g_chan.shape[1] - 1, x1 + 6)
        y1 = min(g_chan.shape[0] - 1, y1 + 4)

        crop_g = g_chan[y0 : y1 + 1, x0 : x1 + 1]
        white_bg_black_text = (255 - crop_g).astype(np.uint8)

        line_img = Image.fromarray(white_bg_black_text, mode="L").convert("RGB")
        scale = TARGET_LINE_HEIGHT / max(1, line_img.height)
        new_w = max(1, int(round(line_img.width * scale)))
        line_img = line_img.resize((new_w, TARGET_LINE_HEIGHT), Image.BICUBIC)

        margin = 10
        padded = Image.new("RGB", (line_img.width + margin * 2, line_img.height + margin * 2), (255, 255, 255))
        padded.paste(line_img, (margin, margin))
        return padded

    @staticmethod
    def _extract_texts(res):
        if not res:
            return []
        texts = []
        for item in res:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                if isinstance(item[0], str):
                    texts.append(item[0])
                elif isinstance(item[1], str):
                    texts.append(item[1])
        return texts

    @staticmethod
    def _extract_chinese_candidates(raw_texts):
        pattern = re.compile(r"[\u4e00-\u9fff]+")
        candidates = []
        for text in raw_texts:
            for match in pattern.findall(text):
                if len(match) >= 2 and match not in IGNORED_WORDS:
                    candidates.append(match)
        candidates.sort(key=lambda s: (0 if 3 <= len(s) <= 4 else 1, -len(s)))
        return candidates

    @staticmethod
    def _match_to_location(raw_word: str):
        fixed = "".join(COMMON_OCR_TYPO.get(ch, ch) for ch in raw_word)
        if fixed in GOLDEN_LOCATIONS:
            return fixed

        closest = difflib.get_close_matches(fixed, GOLDEN_LOCATIONS, n=1, cutoff=0.5)
        if closest:
            return closest[0]

        best_map = None
        best_score = 0.0
        for cand in GOLDEN_LOCATIONS:
            shared = len(set(fixed) & set(cand))
            if shared == 0:
                continue
            same_pos = sum(1 for a, b in zip(fixed, cand) if a == b)
            len_penalty = abs(len(fixed) - len(cand)) * 0.6
            score = same_pos * 3.0 + shared * 2.0 - len_penalty
            if score > best_score:
                best_score = score
                best_map = cand

        return best_map if best_map and best_score >= 2.0 else None

    @classmethod
    def _match_single_char_fallback(cls, raw_texts):
        combined = " ".join(raw_texts)
        fixed = "".join(COMMON_OCR_TYPO.get(ch, ch) for ch in combined)
        for ch in fixed:
            if ch in UNIQUE_CHAR_MAP:
                return UNIQUE_CHAR_MAP[ch]
        if "村" in fixed and ("墨" not in fixed and "家" not in fixed):
            return "女儿村"
        return None

    def _match_from_texts(self, texts):
        for word in self._extract_chinese_candidates(texts):
            matched = self._match_to_location(word)
            if matched:
                return matched
        return self._match_single_char_fallback(texts)

    def _ocr_green_image(self, green_img: Image.Image):
        collected = []

        up_img = green_img.resize((green_img.width * 2, green_img.height * 2), Image.BICUBIC)
        res1, _ = self.ocr(np.array(up_img))
        texts1 = self._extract_texts(res1)
        collected.extend(texts1)
        matched = self._match_from_texts(texts1)
        if matched:
            return matched, texts1

        line_img = self._crop_tight_green_line(green_img)
        if line_img is not None:
            arr_line = np.array(line_img)
            res2, _ = self.ocr(arr_line, use_det=False, use_cls=False, use_rec=True)
            texts2 = self._extract_texts(res2)
            collected.extend(texts2)
            matched = self._match_from_texts(texts2)
            if matched:
                return matched, texts2

            res3, _ = self.ocr(arr_line)
            texts3 = self._extract_texts(res3)
            collected.extend(texts3)
            matched = self._match_from_texts(texts3)
            if matched:
                return matched, texts3

        return None, collected

    def _save_debug_pair(self, raw_img: Image.Image, green_img: Image.Image, cur_pos, prefix: str):
        os.makedirs(DEBUG_IMAGE_DIR, exist_ok=True)
        tag = f"{prefix}_r{cur_pos[0]}_c{cur_pos[1]}_b{cur_pos[2]}"
        raw_path = os.path.abspath(os.path.join(DEBUG_IMAGE_DIR, f"{tag}_raw.png"))
        green_path = os.path.abspath(os.path.join(DEBUG_IMAGE_DIR, f"{tag}_green.png"))
        raw_img.save(raw_path)
        if green_img is not None:
            green_img.save(green_path)
        return raw_path, green_path

    def scan_once(self):
        if not self.lock.acquire(blocking=False):
            return

        # 只有识别超过 SLOW_SCAN_HINT_DELAY (2.0s) 还没结束时，才打印“正在深度识别”，快速识别时不刷屏
        def _show_slow_hint(pos):
            print(f"[正在深度识别 {pos}，请稍候...]", flush=True)

        timer = None
        try:
            now = time.time()
            if now - self.last_success_time < SCAN_SUCCESS_COOLDOWN:
                return

            cur_pos = (self.row, self.col, self.batch)
            timer = threading.Timer(SLOW_SCAN_HINT_DELAY, _show_slow_hint, args=(cur_pos,))
            timer.daemon = True
            timer.start()

            raw_img, enhanced_img = self._capture_region()

            matched_map = None
            match_source = ""
            all_texts = []
            last_green_img = None
            best_patch = None
            used_patch = None
            learned_path = None

            attempts = [
                (enhanced_img, GREEN_MASKS[0][0], GREEN_MASKS[0][1]),
                (enhanced_img, GREEN_MASKS[1][0], GREEN_MASKS[1][1]),
                (raw_img, 120, 30),
            ]
            for src_img, g_min, diff_min in attempts:
                green_img = self._keep_only_green(src_img, g_min, diff_min)
                last_green_img = green_img
                patch = self._extract_map_name_patch(green_img)
                if best_patch is None and patch is not None:
                    best_patch = patch

                matched_map, texts = self._ocr_green_image(green_img)
                if texts:
                    all_texts.extend(texts)
                if matched_map:
                    match_source = f"OCR: {' | '.join(texts)}"
                    used_patch = patch if patch is not None else best_patch
                    learned_path = self._learn_template(matched_map, used_patch)
                    break

            if not matched_map and best_patch is not None:
                tpl_map, sim = self._match_by_template(best_patch)
                if tpl_map:
                    matched_map = tpl_map
                    used_patch = best_patch
                    match_source = f"形状模板命中 相似度 {sim:.2f}"

            timer.cancel()

            if not matched_map:
                debug_hint = ""
                if SAVE_FAILED_DEBUG or SAVE_ALL_DEBUG:
                    raw_path, green_path = self._save_debug_pair(raw_img, last_green_img, cur_pos, "fail")
                    debug_hint = f"\n  [已保存失败截图] 原图: {raw_path}\n                   绿字: {green_path}"
                print(
                    f"[未识别 - 位置未动，仍在 {cur_pos}] 原始: {all_texts} "
                    f"-> 请微调鼠标重按 s，或按 [空格] 跳过{debug_hint}",
                    flush=True,
                )
                return

            if SAVE_ALL_DEBUG:
                self._save_debug_pair(raw_img, last_green_img, cur_pos, "ok")

            record = {
                "row": self.row,
                "col": self.col,
                "batch": self.batch,
                "map": matched_map,
                "raw": match_source,
            }
            self.records.append(record)
            self.history.append(("record", cur_pos))
            self.last_scan_patch = used_patch
            self.last_learned_template = (matched_map, learned_path) if learned_path else None
            self.last_success_time = time.time()

            self._advance_slot()
            next_pos = (self.row, self.col, self.batch)
            print(f"[已记录] {cur_pos} -> {matched_map} ({match_source}) | 下一个: {next_pos}", flush=True)
        finally:
            if timer is not None:
                timer.cancel()
            self.lock.release()

    def edit_last(self):
        if not self.lock.acquire(blocking=False):
            return
        self.is_editing = True
        try:
            if not self.records:
                print("[修订] 暂无可修订的记录。", flush=True)
                return

            last_rec = self.records[-1]
            pos = (last_rec["row"], last_rec["col"], last_rec["batch"])
            old_map = last_rec["map"]

            print("\n" + "-" * 55)
            print(f"[人工修订] 上一条记录: {pos} -> 【{old_map}】")
            for i in range(0, len(GOLDEN_LOCATIONS), 5):
                row_items = [
                    f"{i + j + 1:2d}.{name}"
                    for j, name in enumerate(GOLDEN_LOCATIONS[i : i + 5])
                ]
                print("  " + "  ".join(row_items))
            print("-" * 55, flush=True)

            try:
                user_in = input("请输入正确地图编号(1-19)或地图名（直接回车取消）> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("[修订] 已取消。", flush=True)
                return

            if not user_in:
                print("[修订] 已取消。", flush=True)
                return

            new_map = None
            if user_in.isdigit():
                idx = int(user_in)
                if 1 <= idx <= len(GOLDEN_LOCATIONS):
                    new_map = GOLDEN_LOCATIONS[idx - 1]
            else:
                new_map = self._match_to_location(user_in)
                if not new_map:
                    for loc in GOLDEN_LOCATIONS:
                        if user_in in loc:
                            new_map = loc
                            break

            if not new_map:
                print(f"[修订失败] 未识别的地图输入: {user_in}，保持原记录【{old_map}】。", flush=True)
                return

            if new_map == old_map:
                print(f"[修订] 地图名未变化，仍为【{old_map}】。", flush=True)
                return

            last_rec["map"] = new_map
            last_rec["raw"] = f"{last_rec['raw']} -> 人工修订为 {new_map}"

            tpl_msg = ""
            if self.last_learned_template and self.last_learned_template[0] == old_map:
                self._remove_template(self.last_learned_template[0], self.last_learned_template[1])
                self.last_learned_template = None
                tpl_msg = "，已移除错误模板"

            if self.last_scan_patch is not None:
                saved = self._learn_template(new_map, self.last_scan_patch, force=True)
                if saved:
                    self.last_learned_template = (new_map, saved)
                    tpl_msg += f"，已学习【{new_map}】形状模板"

            print(f"[已修订] {pos}: 【{old_map}】 -> 【{new_map}】{tpl_msg}\n", flush=True)
        finally:
            self.is_editing = False
            self.lock.release()

    def skip_slot(self):
        if not self.lock.acquire(blocking=False):
            return
        try:
            now = time.time()
            if now - self.last_skip_time < SKIP_COOLDOWN:
                return
            self.last_skip_time = now

            cur_pos = (self.row, self.col, self.batch)
            self.history.append(("skip", cur_pos))
            self._advance_slot()
            next_pos = (self.row, self.col, self.batch)
            print(f"[已跳过] {cur_pos}  | 下一个: {next_pos}", flush=True)
        finally:
            self.lock.release()

    def undo_last(self):
        with self.lock:
            if not self.history:
                print("[撤销] 没有可撤销的记录。", flush=True)
                return
            action, prev_pos = self.history.pop()
            self.row, self.col, self.batch = prev_pos
            if action == "record" and self.records:
                removed = self.records.pop()
                self.last_scan_patch = None
                self.last_learned_template = None
                print(f"[已撤销] 移除 {prev_pos} 的记录: {removed['map']}  | 当前回到: {prev_pos}", flush=True)
            else:
                print(f"[已撤销] 当前回到: {prev_pos}", flush=True)

    def next_batch(self):
        with self.lock:
            self.batch += 1
            self.row = 1
            self.col = 1
            print(f"\n>>> 已手动切换到第 {self.batch} 个包裹 (batch={self.batch})，下一个位置: (1, 1, {self.batch}) <<<\n", flush=True)

    def get_grouped_maps(self):
        grouped = defaultdict(list)
        for rec in self.records:
            grouped[rec["map"]].append(rec)
        return dict(sorted(grouped.items(), key=lambda kv: (-len(kv[1]), kv[0])))

    def print_summary(self):
        grouped = self.get_grouped_maps()
        print("\n" + "=" * 55)
        print(f"宝图分图统计 (共扫描 {len(self.records)} 张，涉及 {len(grouped)} 个地图)")
        print("=" * 55)
        if not grouped:
            print("暂无记录。")
            print("=" * 55 + "\n")
            return
        for map_name, items in grouped.items():
            positions = ", ".join(f"({it['row']}, {it['col']}, {it['batch']})" for it in items)
            print(f"【{map_name}】共 {len(items)} 张:")
            print(f"  位置: {positions}")
        print("=" * 55 + "\n", flush=True)

    def save_results(self):
        if not self.records:
            return
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"baotu_result_{timestamp}.json"
        output = {
            "total": len(self.records),
            "grouped": self.get_grouped_maps(),
        }
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(output, f, ensure_ascii=False, indent=2)
        print(f"分图结果已保存到: {filename}", flush=True)

    def export_and_open_txt(self):
        if not self.records:
            return
        grouped = self.get_grouped_maps()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        txt_path = os.path.join(tempfile.gettempdir(), f"baotu_todo_{timestamp}.txt")

        lines = [
            f"梦幻西游挖宝图清单 (共 {len(self.records)} 张，涉及 {len(grouped)} 个地图)",
            "提示：挖完哪张直接删掉对应行即可；关闭脚本窗口后本临时文件会自动删除。",
            "=" * 55,
            "",
        ]
        for map_name, items in grouped.items():
            lines.append(f"【{map_name}】共 {len(items)} 张:")
            for it in items:
                lines.append(f"  ({it['row']}, {it['col']}, {it['batch']})")
            lines.append("")

        with open(txt_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

        self.temp_txt_path = txt_path
        print(f"已生成并打开临时宝图清单（关闭本窗口后自动删除）: {txt_path}", flush=True)

        try:
            if sys.platform == "win32":
                os.startfile(txt_path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", txt_path])
            else:
                subprocess.Popen(["xdg-open", txt_path])
        except Exception as exc:
            print(f"[提示] 自动打开 TXT 失败，请手动打开上述路径 ({exc})", flush=True)

    def interactive_query(self):
        grouped = self.get_grouped_maps()
        if not grouped:
            return
        print("进入地图查询模式（输入地图名查看位置，输入 all 查看全部，直接回车或关闭窗口结束并删除临时 TXT）：")
        while True:
            try:
                query = input("查询地图 > ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not query:
                break
            if query.lower() == "all":
                self.print_summary()
                continue
            matched = self._match_to_location(query) or query
            items = grouped.get(matched)
            if not items:
                print(f"未找到【{query}】的宝图记录。")
                continue
            print(f"\n【{matched}】共有 {len(items)} 张，分别在以下位置 (row, col, batch):")
            for it in items:
                print(f"  - ({it['row']}, {it['col']}, {it['batch']})")
            print()

    def on_press(self, key):
        if self.is_editing:
            return
        if key == keyboard.Key.space:
            self.skip_slot()
            return
        if key == keyboard.Key.esc:
            return False

        try:
            ch = key.char.lower()
        except AttributeError:
            return

        if ch == "s":
            self.scan_once()
        elif ch == "e":
            threading.Thread(target=self.edit_last, daemon=True).start()
        elif ch == "u":
            self.undo_last()
        elif ch == "n":
            self.next_batch()
        elif ch == "p":
            self.print_summary()
        elif ch == "q":
            return False

    def run(self):
        print("\n" + "=" * 55)
        print("梦幻西游挖宝图分图辅助已启动！(慢速提示 2s + 人工修订 + 临时TXT + OCR/模板双引擎)")
        print(f"包裹规格: {BAG_ROWS} 行 x {BAG_COLS} 列 | 起始位置 (row, col, batch): (1, 1, 1)")
        print("操作键: [s]扫描  [空格]跳过  [e]修订上条  [u]撤销  [n]下个包裹  [p]查看统计  [q/ESC]结束")
        print("=" * 55 + "\n", flush=True)

        try:
            with keyboard.Listener(on_press=self.on_press) as listener:
                listener.join()

            self.print_summary()
            self.save_results()
            self.export_and_open_txt()
            self.interactive_query()
        finally:
            self._cleanup_temp_txt()


if __name__ == "__main__":
    scanner = BaotuScanner()
    scanner.run()
