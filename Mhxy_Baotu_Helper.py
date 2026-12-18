"""
梦幻西游挖宝图分图辅助工具 (OCR + 绿字增强提取 + 鼠标悬停定位)

依赖安装 (Win7 / Win10 + Python 3.8.10):
    py -m pip install "numpy<1.25" "pillow<10.5" "mss<10" pynput "onnxruntime==1.14.1" "rapidocr-onnxruntime<1.3.20"

使用说明:
    1. 以管理员身份运行终端，执行: py mhxy_baotu_helper.py
    2. 在游戏包裹中，直接把鼠标【悬停在宝图图标上】让提示框弹出（无需移开鼠标），按 `s` 键扫描。
    3. 程序会自动提取提示框中纯绿色的坐标文字（如 朱紫国(187,21)），自动裁切并放大 4 倍识别，
       按 4行 x 5列 的顺序记录位置 (batch, row, col)，从 (1, 0, 0) 到 (1, 3, 4)，
       满 20 格后自动进入下一个 batch (2, 0, 0)。
    4. 快捷键:
       - s : 扫描当前悬停的宝图并记录
       - k : 跳过当前空格子 (不记录，格子索引+1)
       - u : 撤销上一次扫描 (格子索引回退一格)
       - n : 手动切换到下一个包裹 (batch + 1, row=0, col=0)
       - p : 随时打印当前按地图分组的统计结果
       - q : 结束扫描并输出完整分图汇总，进入地图查询模式
"""

import ctypes
import difflib
import json
import os
import re
import sys
import threading
from collections import defaultdict
from datetime import datetime

# ==================== Windows DPI 感知修正 ====================
# 必须在导入 mss / pynput 之前调用，兼容 Win10/11 多屏缩放与 Win7
if sys.platform == "win32":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-Monitor DPI Aware
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
# ==============================================================

import mss
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from pynput import keyboard, mouse
from rapidocr_onnxruntime import RapidOCR

# ==================== 硬编码配置区 ====================
# 截图区域相对鼠标当前位置的偏移量（单位：像素）
# 悬停在宝图上时，提示框会出现在鼠标下方偏左/偏右位置；
# 如扫包裹最下面一行时提示框往上弹，可把 OFFSET_UP 调大（如 260）。
OFFSET_LEFT = 220
OFFSET_RIGHT = 260
OFFSET_UP = 80
OFFSET_DOWN = 300

# 图像放大倍数（游戏窗口分辨率较低、单字仅 ~12px，放大 4 倍后 OCR 识别率大幅提升）
UPSCALE_FACTOR = 4

# 纯绿字保留下限（越低保留越多笔画边缘，建议 20 ~ 35）
GREEN_MIN_DIFF = 22

# 单个包裹的行列数 (4行 x 5列 = 20格)
BAG_ROWS = 4
BAG_COLS = 5

# 调试模式：开启后每次按 s 会在 debug_crops 保存原图和绿字提取图，确认无误后改为 False
SAVE_DEBUG_IMAGE = True
DEBUG_IMAGE_DIR = "debug_crops"

# 梦幻西游常见宝图地图名称（用于自动纠正轻微的 OCR 错别字）
KNOWN_MAPS = [
    "建邺城",
    "傲来国",
    "江南野外",
    "长寿郊外",
    "大唐国境",
    "大唐境外",
    "东海湾",
    "女儿村",
    "花果山",
    "五庄观",
    "普陀山",
    "麒麟山",
    "北俱芦洲",
    "朱紫国",
    "狮驼岭",
    "墨家村",
    "长安城",
    "宝象国",
    "西梁女国",
]
# ======================================================


class BaotuScanner:
    def __init__(self):
        print("正在初始化 OCR 引擎，请稍候...")
        self.ocr = RapidOCR()
        self.mouse_controller = mouse.Controller()
        self.lock = threading.Lock()

        # 当前包裹与格子状态 (batch 从 1 开始，row: 0~3, col: 0~4)
        self.batch = 1
        self.row = 0
        self.col = 0

        # 扫描记录列表
        self.records = []
        # 历史栈，用于支持撤销 (含跳过操作)
        self.history = []

        self.running = True

        if SAVE_DEBUG_IMAGE:
            os.makedirs(DEBUG_IMAGE_DIR, exist_ok=True)

    def _advance_slot(self):
        """按从左到右、从上到下的顺序推进到下一个格子。"""
        self.col += 1
        if self.col >= BAG_COLS:
            self.col = 0
            self.row += 1
            if self.row >= BAG_ROWS:
                self.row = 0
                self.batch += 1
                print(f"\n>>> 当前包裹已满，自动切换到第 {self.batch} 个包裹 (batch={self.batch}) <<<\n")

    def _capture_region(self):
        """截取鼠标周围及下方的提示框区域。"""
        mx, my = self.mouse_controller.position
        mx, my = int(mx), int(my)

        with mss.mss() as sct:
            screen = sct.monitors[0]
            min_x = screen["left"]
            min_y = screen["top"]
            max_x = min_x + screen["width"]
            max_y = min_y + screen["height"]

            left = max(min_x, mx - OFFSET_LEFT)
            top = max(min_y, my - OFFSET_UP)
            right = min(max_x, mx + OFFSET_RIGHT)
            bottom = min(max_y, my + OFFSET_DOWN)

            monitor = {
                "left": left,
                "top": top,
                "width": max(1, right - left),
                "height": max(1, bottom - top),
            }
            sct_img = sct.grab(monitor)
            raw_img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")

        rel_mouse = (mx - left, my - top)
        return raw_img, (mx, my), rel_mouse

    @staticmethod
    def _extract_green_text_image(raw_img: Image.Image) -> Image.Image:
        """
        提取游戏提示框中的纯绿色坐标文字（如 朱紫国(187,21)）：
        1. 使用软灰度绿通道差值，保留小号字体的细笔画（避免“朱”顶横丢失）；
        2. 自动紧裁切到绿字所在区域并加白边，防止文字在整张白图中显得过小；
        3. 放大 4 倍并轻微加粗，让 OCR 引擎看得清清楚楚。
        """
        arr = np.array(raw_img, dtype=np.int16)
        r = arr[:, :, 0]
        g = arr[:, :, 1]
        b = arr[:, :, 2]

        # 软灰度提取：保留绿色明显高于红蓝的像素，按强度线性拉伸到 0~255
        green_diff = g - np.maximum(r, b)
        valid = (green_diff >= GREEN_MIN_DIFF) & (g >= 75)
        strength = np.where(valid, np.clip((green_diff - GREEN_MIN_DIFF + 20) * 3.0, 0, 255), 0)

        # 反色成白底黑字（背景 255，绿字 0~80）
        gray = (255 - strength).astype(np.uint8)

        # 自动定位绿字密集区域并做紧裁切（忽略边缘孤立小噪点）
        dark_mask = gray < 200
        row_counts = dark_mask.sum(axis=1)
        col_counts = dark_mask.sum(axis=0)
        ys = np.where(row_counts >= 3)[0]
        xs = np.where(col_counts >= 2)[0]

        if len(ys) > 0 and len(xs) > 0:
            pad = 16
            y0 = max(0, int(ys[0]) - pad)
            y1 = min(gray.shape[0], int(ys[-1]) + pad)
            x0 = max(0, int(xs[0]) - pad)
            x1 = min(gray.shape[1], int(xs[-1]) + pad)
            gray = gray[y0:y1, x0:x1]

        green_img = Image.fromarray(gray, mode="L").convert("RGB")
        if UPSCALE_FACTOR > 1:
            new_size = (green_img.width * UPSCALE_FACTOR, green_img.height * UPSCALE_FACTOR)
            green_img = green_img.resize(new_size, Image.BICUBIC)
            # 放大后轻微加深笔画（MinFilter 在白底黑字图上相当于笔画加粗 1px）
            green_img = green_img.filter(ImageFilter.MinFilter(3))

        return green_img

    @staticmethod
    def _upscale_color_image(raw_img: Image.Image) -> Image.Image:
        """放大彩色原图，作为兜底 OCR 输入。"""
        if UPSCALE_FACTOR <= 1:
            return raw_img
        new_size = (raw_img.width * UPSCALE_FACTOR, raw_img.height * UPSCALE_FACTOR)
        return raw_img.resize(new_size, Image.BICUBIC)

    def _save_debug_views(self, raw_img: Image.Image, green_img: Image.Image, rel_mouse, cur_pos):
        """保存程序视角的原图（带鼠标红十字）以及绿字增强图。"""
        debug_img = raw_img.copy()
        draw = ImageDraw.Draw(debug_img)
        rx, ry = rel_mouse
        r = 8
        draw.line((rx - r, ry, rx + r, ry), fill=(255, 0, 0), width=2)
        draw.line((rx, ry - r, rx, ry + r), fill=(255, 0, 0), width=2)

        base = f"b{cur_pos[0]}_r{cur_pos[1]}_c{cur_pos[2]}"
        raw_path = os.path.abspath(os.path.join(DEBUG_IMAGE_DIR, f"{base}.png"))
        green_path = os.path.abspath(os.path.join(DEBUG_IMAGE_DIR, f"{base}_green.png"))

        debug_img.save(raw_path)
        green_img.save(green_path)
        print(f"  [Debug 原图] {raw_path}")
        print(f"  [Debug 绿字] {green_path}")

    @staticmethod
    def _normalize_map_name(raw_name: str) -> str:
        """利用模糊匹配纠正轻微的 OCR 汉字识别误差（如 建业城 -> 建邺城，人紫国 -> 朱紫国）。"""
        if raw_name in KNOWN_MAPS:
            return raw_name
        matches = difflib.get_close_matches(raw_name, KNOWN_MAPS, n=1, cutoff=0.5)
        return matches[0] if matches else raw_name

    def _parse_ocr_lines(self, lines, green_only: bool = False):
        """
        从 OCR 文本中提取 (地图名, x, y)。
        - green_only=True 时，图像里只有绿色坐标文字（例如 朱紫国(187,21)），直接宽松匹配地图名+双数字。
        - green_only=False 时，优先锚定【坐标】关键字。
        """
        full_text = " ".join(lines)

        if green_only:
            green_pattern = (
                r"([\u4e00-\u9fa5]{2,6})\s*"
                r"[（(【\[{]?\s*(\d{1,3})\s*[,，\.、\s:：;；]+\s*(\d{1,3})\s*[）)】\]}]?"
            )
            for text in lines + [full_text]:
                match = re.search(green_pattern, text)
                if match:
                    map_name = self._normalize_map_name(match.group(1))
                    return map_name, int(match.group(2)), int(match.group(3))
            return None

        coord_pattern = (
            r"坐标\s*[】\]）):：\s]*\s*"
            r"([\u4e00-\u9fa5]{2,6})\s*"
            r"[（(【\[]?\s*(\d{1,3})\s*[,，\.、\s]+\s*(\d{1,3})\s*[）)】\]]?"
        )
        match = re.search(coord_pattern, full_text)
        if match:
            map_name = self._normalize_map_name(match.group(1))
            return map_name, int(match.group(2)), int(match.group(3))

        fallback_pattern = (
            r"([\u4e00-\u9fa5]{2,6})\s*"
            r"[（(【\[]\s*(\d{1,3})\s*[,，\.、\s]+\s*(\d{1,3})\s*[）)】\]]"
        )
        for line in lines + [full_text]:
            match = re.search(fallback_pattern, line)
            if match:
                map_name = self._normalize_map_name(match.group(1))
                return map_name, int(match.group(2)), int(match.group(3))

        return None

    def scan_once(self):
        """执行一次截图、绿字优先 OCR 识别与记录。"""
        with self.lock:
            cur_pos = (self.batch, self.row, self.col)
            raw_img, mouse_pos, rel_mouse = self._capture_region()
            green_img = self._extract_green_text_image(raw_img)

            if SAVE_DEBUG_IMAGE:
                self._save_debug_views(raw_img, green_img, rel_mouse, cur_pos)

            # 第一步：优先识别纯净的【白底黑字绿字增强图】
            green_res, _ = self.ocr(np.array(green_img))
            green_lines = [item[1] for item in green_res] if green_res else []
            parsed = self._parse_ocr_lines(green_lines, green_only=True)
            full_text = " | ".join(green_lines)

            # 第二步：若绿字图未命中，再回退到放大后的彩色原图识别
            if not parsed:
                color_img = self._upscale_color_image(raw_img)
                color_res, _ = self.ocr(np.array(color_img))
                color_lines = [item[1] for item in color_res] if color_res else []
                parsed = self._parse_ocr_lines(color_lines, green_only=False)
                if color_lines:
                    full_text = f"绿字:[{full_text}] / 原图:[{' | '.join(color_lines)}]"

            if not parsed:
                print(
                    f"[位置 {cur_pos}] 未识别到坐标，识别内容: \"{full_text}\" (鼠标: {mouse_pos})，"
                    "可查看 debug_crops 中的 *_green.png，空格请按 k 跳过。"
                )
                return

            map_name, x, y = parsed
            record = {
                "batch": self.batch,
                "row": self.row,
                "col": self.col,
                "map": map_name,
                "x": x,
                "y": y,
                "raw": full_text,
            }
            self.records.append(record)
            self.history.append(("record", cur_pos))

            print(f"[已记录] 位置 {cur_pos} -> {map_name} ({x}, {y})")
            self._advance_slot()

    def skip_slot(self):
        """跳过当前空格子。"""
        with self.lock:
            cur_pos = (self.batch, self.row, self.col)
            self.history.append(("skip", cur_pos))
            print(f"[已跳过] 位置 {cur_pos}")
            self._advance_slot()

    def undo_last(self):
        """撤销上一步（扫描或跳过）。"""
        with self.lock:
            if not self.history:
                print("[撤销] 没有可撤销的记录。")
                return

            action, prev_pos = self.history.pop()
            self.batch, self.row, self.col = prev_pos
            if action == "record" and self.records:
                removed = self.records.pop()
                print(f"[已撤销] 移除位置 {prev_pos} 的记录: {removed['map']} ({removed['x']}, {removed['y']})")
            else:
                print(f"[已撤销] 回到位置 {prev_pos}")

    def next_batch(self):
        """手动切换到下一个包裹。"""
        with self.lock:
            self.batch += 1
            self.row = 0
            self.col = 0
            print(f"\n>>> 已手动切换到第 {self.batch} 个包裹，下一个位置: ({self.batch}, 0, 0) <<<\n")

    def get_grouped_maps(self):
        """按地图名称分组统计。"""
        grouped = defaultdict(list)
        for rec in self.records:
            grouped[rec["map"]].append(rec)
        return dict(sorted(grouped.items(), key=lambda kv: (-len(kv[1]), kv[0])))

    def print_summary(self):
        """打印分图统计汇总。"""
        grouped = self.get_grouped_maps()
        print("\n" + "=" * 55)
        print(f"宝图分图统计 (共扫描 {len(self.records)} 张，涉及 {len(grouped)} 个地图)")
        print("=" * 55)

        if not grouped:
            print("暂无记录。")
            print("=" * 55 + "\n")
            return

        for map_name, items in grouped.items():
            positions = ", ".join(
                f"({it['batch']}, {it['row']}, {it['col']})[{it['x']},{it['y']}]"
                for it in items
            )
            print(f"【{map_name}】共 {len(items)} 张:")
            print(f"  位置: {positions}")

        print("=" * 55 + "\n")

    def save_results(self):
        """将结果导出为 JSON 文件，方便留存。"""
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
        print(f"分图结果已保存到: {filename}")

    def interactive_query(self):
        """扫描结束后，支持按地图名快速查询取图位置。"""
        grouped = self.get_grouped_maps()
        if not grouped:
            return

        print("进入地图查询模式（输入地图名查看位置，输入 all 查看全部，直接回车退出）：")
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

            matched_name = self._normalize_map_name(query)
            items = grouped.get(matched_name)
            if not items:
                print(f"未找到【{query}】的宝图记录。")
                continue

            print(f"\n【{matched_name}】共有 {len(items)} 张，分别在以下位置 (batch, row, col):")
            for it in items:
                print(f"  - ({it['batch']}, {it['row']}, {it['col']})  坐标: ({it['x']}, {it['y']})")
            print()

    def on_press(self, key):
        try:
            ch = key.char.lower()
        except AttributeError:
            if key == keyboard.Key.esc:
                self.running = False
                return False
            return

        if ch == "s":
            self.scan_once()
        elif ch == "k":
            self.skip_slot()
        elif ch == "u":
            self.undo_last()
        elif ch == "n":
            self.next_batch()
        elif ch == "p":
            self.print_summary()
        elif ch == "q":
            self.running = False
            return False

    def run(self):
        print("\n" + "=" * 55)
        print("梦幻西游挖宝图分图辅助已启动！")
        print(
            f"截图范围: 鼠标左{OFFSET_LEFT} / 右{OFFSET_RIGHT} / "
            f"上{OFFSET_UP} / 下{OFFSET_DOWN} (纯绿字自动裁切 + {UPSCALE_FACTOR}x 放大加粗)"
        )
        print(f"调试截图: {'已开启 -> ' + os.path.abspath(DEBUG_IMAGE_DIR) if SAVE_DEBUG_IMAGE else '已关闭'}")
        print(f"包裹规格: {BAG_ROWS} 行 x {BAG_COLS} 列 | 起始位置: (1, 0, 0)")
        print("操作键: [s]扫描  [k]跳过空格  [u]撤销  [n]下个包裹  [p]查看统计  [q/ESC]结束")
        print("=" * 55 + "\n")

        with keyboard.Listener(on_press=self.on_press) as listener:
            listener.join()

        self.print_summary()
        self.save_results()
        self.interactive_query()


if __name__ == "__main__":
    scanner = BaotuScanner()
    scanner.run()
