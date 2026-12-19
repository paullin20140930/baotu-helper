"""
梦幻西游挖宝图分图辅助工具 (OCR + 最小化截图范围 + 单行绿字直接识别 + 特征字纠错)

依赖安装 (Win7 / Win10 + Python 3.8.10):
    py -m pip install "numpy<1.25" "pillow<10.5" "mss<10" pynput "onnxruntime==1.14.1" "rapidocr-onnxruntime<1.3.20"

使用说明:
    1. 以管理员身份运行终端，执行: py mhxy_baotu_helper.py
    2. 在游戏包裹中，直接把鼠标【悬停在宝图图标上】让提示框弹出（无需移开鼠标），按 `s` 键扫描。
    3. 程序只截取鼠标正下方紧贴提示框文字的最小区域，单独裁切纯绿色坐标行并直接识别，
       结合梦幻西游宝图地图库自动纠错（如 卡紫月 -> 朱紫国），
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
from PIL import Image, ImageFilter
from pynput import keyboard, mouse
from rapidocr_onnxruntime import RapidOCR

# ==================== 硬编码配置区 ====================
# 最小化截图范围（相对鼠标当前位置，单位：像素）
# 最终截图尺寸仅 340 x 175，直接跳过上方包裹图标与底部背景噪音
OFFSET_LEFT = 120
OFFSET_RIGHT = 220
OFFSET_TOP = 35
OFFSET_BOTTOM = 210

# 纯绿字保留下限（调低至 15 可保留“朱”、“2”等较暗的绿字细笔画，避免断笔）
GREEN_MIN_DIFF = 15
GREEN_MIN_VAL = 55

# 单行绿字裁切后缩放到的目标高度（RapidOCR 识别模型最佳输入高度为 48px）
TARGET_LINE_HEIGHT = 48

# 单个包裹的行列数 (4行 x 5列 = 20格)
BAG_ROWS = 4
BAG_COLS = 5

# 调试模式：确认识别稳定后可改为 False
SAVE_DEBUG_IMAGE = True
DEBUG_IMAGE_DIR = "debug_crops"

# 梦幻西游常见宝图地图名称（用于自动纠错）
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
        """仅截取鼠标下方紧贴提示框的最小区域，避开上方包裹图标与底部背景噪音。"""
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

        return raw_img, (mx, my)

    @staticmethod
    def _find_best_green_line_box(dark_mask: np.ndarray):
        """在最小化截图中找出最宽的水平绿字行（即 朱紫国(187,21)）。"""
        row_counts = dark_mask.sum(axis=1)
        active_rows = np.where(row_counts >= 2)[0]
        if len(active_rows) == 0:
            return None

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
            if band_h < 6 or band_h > 38:
                continue

            sub = dark_mask[y0 : y1 + 1, :]
            col_has = np.where(sub.sum(axis=0) > 0)[0]
            if len(col_has) == 0:
                continue

            x_clusters = []
            cx0 = int(col_has[0])
            cprev = cx0
            for x in col_has[1:]:
                x = int(x)
                if x - cprev <= 14:
                    cprev = x
                else:
                    x_clusters.append((cx0, cprev))
                    cx0 = x
                    cprev = x
            x_clusters.append((cx0, cprev))

            for x0, x1 in x_clusters:
                cw = x1 - x0 + 1
                if cw >= 35 and cw >= band_h * 2.0:
                    pixel_cnt = int(sub[:, x0 : x1 + 1].sum())
                    score = cw * 2 + pixel_cnt
                    if score > best_score:
                        best_score = score
                        best_box = (x0, y0, x1, y1)

        return best_box

    @classmethod
    def _extract_green_line_image(cls, raw_img: Image.Image):
        """
        专门裁切出单独一行【白底黑字】的绿色坐标文字（如 朱紫国(187,21)），
        缩放到 48px 高并做轻微笔画连笔加粗，防止低分辨率像素字断笔。
        """
        arr = np.array(raw_img, dtype=np.int16)
        r = arr[:, :, 0]
        g = arr[:, :, 1]
        b = arr[:, :, 2]

        green_diff = g - np.maximum(r, b)
        valid = (green_diff >= GREEN_MIN_DIFF) & (g >= GREEN_MIN_VAL)
        strength = np.where(valid, np.clip((green_diff - GREEN_MIN_DIFF + 25) * 3.2, 0, 255), 0)
        gray = (255 - strength).astype(np.uint8)

        dark_mask = gray < 210
        box = cls._find_best_green_line_box(dark_mask)
        if box is None:
            return None

        x0, y0, x1, y1 = box
        pad_x, pad_y = 6, 4
        x0 = max(0, x0 - pad_x)
        y0 = max(0, y0 - pad_y)
        x1 = min(gray.shape[1] - 1, x1 + pad_x)
        y1 = min(gray.shape[0] - 1, y1 + pad_y)

        crop = gray[y0 : y1 + 1, x0 : x1 + 1]
        line_img = Image.fromarray(crop, mode="L").convert("RGB")

        scale = TARGET_LINE_HEIGHT / max(1, line_img.height)
        new_w = max(1, int(round(line_img.width * scale)))
        line_img = line_img.resize((new_w, TARGET_LINE_HEIGHT), Image.BICUBIC)

        # 轻微加粗 1px 连接低分辨率像素字的断笔（MinFilter 在白底黑字图上等效于笔画膨胀）
        line_img = line_img.filter(ImageFilter.MinFilter(3))

        margin = 10
        padded = Image.new("RGB", (line_img.width + margin * 2, line_img.height + margin * 2), (255, 255, 255))
        padded.paste(line_img, (margin, margin))
        return padded

    @staticmethod
    def _extract_texts(res):
        """兼容 RapidOCR 的 use_det=True 和 use_det=False 两种返回格式。"""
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

    def _save_debug_views(self, raw_img: Image.Image, green_line_img, cur_pos):
        """保存最小化原图以及单行绿字裁切图。"""
        base = f"b{cur_pos[0]}_r{cur_pos[1]}_c{cur_pos[2]}"
        raw_path = os.path.abspath(os.path.join(DEBUG_IMAGE_DIR, f"{base}.png"))
        raw_img.save(raw_path)
        print(f"  [Debug 原图] {raw_path}")

        if green_line_img is not None:
            green_path = os.path.abspath(os.path.join(DEBUG_IMAGE_DIR, f"{base}_green.png"))
            green_line_img.save(green_path)
            print(f"  [Debug 单行绿字] {green_path}")

    @staticmethod
    def _normalize_map_name(raw_name: str) -> str:
        """
        结合梦幻西游宝图地图库进行智能纠错：
        1. 精确匹配直接返回；
        2. 字符位置 + 共有字打分匹配（例如“卡紫月”与“朱紫国”同为3字且第2字都是“紫”，直接纠回“朱紫国”）；
        3. 兜底用 difflib 相似度匹配。
        """
        if raw_name in KNOWN_MAPS:
            return raw_name

        # 字符重合 + 同位置加权打分
        best_map = None
        best_score = 0.0
        for cand in KNOWN_MAPS:
            shared = len(set(raw_name) & set(cand))
            if shared == 0:
                continue
            same_pos = sum(1 for a, b in zip(raw_name, cand) if a == b)
            len_penalty = abs(len(raw_name) - len(cand)) * 0.6
            score = same_pos * 3.0 + shared * 2.0 - len_penalty
            if score > best_score:
                best_score = score
                best_map = cand

        if best_map and best_score >= 2.0:
            return best_map

        matches = difflib.get_close_matches(raw_name, KNOWN_MAPS, n=1, cutoff=0.45)
        return matches[0] if matches else raw_name

    def _parse_ocr_lines(self, lines, green_only: bool = False):
        """从 OCR 文本中提取 (地图名, x, y)。"""
        full_text = " ".join(lines)

        if green_only:
            green_pattern = (
                r"([\u4e00-\u9fa5]{2,6})\s*"
                r"[（(【\[{,，:：]?\s*(\d{1,3})\s*[,，\.、\s:：;；]+\s*(\d{1,3})\s*[）)】\]}]?"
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
        """执行一次最小化截图、单行绿字直接识别与记录。"""
        with self.lock:
            cur_pos = (self.batch, self.row, self.col)
            raw_img, mouse_pos = self._capture_region()
            green_line_img = self._extract_green_line_image(raw_img)

            if SAVE_DEBUG_IMAGE:
                self._save_debug_views(raw_img, green_line_img, cur_pos)

            parsed = None
            green_texts = []

            if green_line_img is not None:
                arr_line = np.array(green_line_img)
                res_direct, _ = self.ocr(arr_line, use_det=False, use_cls=False, use_rec=True)
                green_texts = self._extract_texts(res_direct)
                parsed = self._parse_ocr_lines(green_texts, green_only=True)

                if not parsed:
                    res_det, _ = self.ocr(arr_line)
                    det_texts = self._extract_texts(res_det)
                    if det_texts:
                        green_texts.extend(det_texts)
                        parsed = self._parse_ocr_lines(det_texts, green_only=True)

            full_text = " | ".join(green_texts)

            if not parsed:
                color_img = raw_img.resize((raw_img.width * 2, raw_img.height * 2), Image.BICUBIC)
                res_color, _ = self.ocr(np.array(color_img))
                color_texts = self._extract_texts(res_color)
                parsed = self._parse_ocr_lines(color_texts, green_only=False)
                if color_texts:
                    full_text = f"绿字:[{full_text}] / 原图:[{' | '.join(color_texts)}]"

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

            print(f"[已记录] 位置 {cur_pos} -> {map_name} ({x}, {y})  [原始识别: {full_text}]")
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
            f"最小化截图范围: 左{OFFSET_LEFT} / 右{OFFSET_RIGHT} / "
            f"鼠标下方 {OFFSET_TOP}~{OFFSET_BOTTOM}px ({OFFSET_LEFT + OFFSET_RIGHT}x{OFFSET_BOTTOM - OFFSET_TOP})"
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
