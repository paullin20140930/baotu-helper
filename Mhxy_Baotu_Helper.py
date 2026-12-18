"""
梦幻西游挖宝图分图辅助工具 (OCR + 鼠标定位)

依赖安装:
    pip install mss pillow numpy pynput rapidocr-onnxruntime

使用说明:
    1. 运行本脚本: python mhxy_baotu_helper.py
    2. 将鼠标移动到宝图坐标提示文字的【左下角】位置，按 `s` 键进行扫描识别。
    3. 程序会自动按 4行 x 5列 的顺序记录位置 (batch, row, col)，从 (1, 0, 0) 到 (1, 3, 4)，
       满 20 格后自动进入下一个 batch (2, 0, 0)。
    4. 快捷键:
       - s : 扫描当前鼠标左下角对应的区域并记录
       - k : 跳过当前空格子 (不记录，格子索引+1)
       - u : 撤销上一次扫描 (格子索引回退一格)
       - n : 手动切换到下一个包裹 (batch + 1, row=0, col=0)
       - p : 随时打印当前按地图分组的统计结果
       - q : 结束扫描并输出完整分图汇总，进入地图查询模式
"""

import difflib
import json
import os
import re
import threading
from collections import defaultdict
from datetime import datetime

import mss
import numpy as np
from PIL import Image
from pynput import keyboard, mouse
from rapidocr_onnxruntime import RapidOCR

# ==================== 硬编码配置区 ====================
# 截图区域大小（以鼠标当前位置为左下角）
# 如果你的游戏分辨率下提示框偏窄或偏高，可直接修改这里的宽高
REGION_WIDTH = 200
REGION_HEIGHT = 100

# 单个包裹的行列数 (4行 x 5列 = 20格)
BAG_ROWS = 4
BAG_COLS = 5

# 是否保存调试截图（如果识别不准，可改为 True 查看截取到的图片是否正确）
SAVE_DEBUG_IMAGE = False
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

        # 扫描记录列表，每项为 dict:
        # {"batch": int, "row": int, "col": int, "map": str, "x": int, "y": int, "raw": str}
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
        """截取以鼠标当前位置为左下角的 REGION_WIDTH x REGION_HEIGHT 区域。"""
        mx, my = self.mouse_controller.position
        mx, my = int(mx), int(my)

        left = max(0, mx)
        top = max(0, my - REGION_HEIGHT)

        monitor = {
            "left": left,
            "top": top,
            "width": REGION_WIDTH,
            "height": REGION_HEIGHT,
        }

        with mss.mss() as sct:
            sct_img = sct.grab(monitor)
            img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")

        return img, (mx, my)

    @staticmethod
    def _normalize_map_name(raw_name: str) -> str:
        """利用模糊匹配纠正轻微的 OCR 汉字识别误差（如 建业城 -> 建邺城）。"""
        if raw_name in KNOWN_MAPS:
            return raw_name
        matches = difflib.get_close_matches(raw_name, KNOWN_MAPS, n=1, cutoff=0.6)
        return matches[0] if matches else raw_name

    def _parse_ocr_text(self, text: str):
        """
        从 OCR 文本中提取 (地图名, x, y)。
        支持格式如:
          - 建邺城 119， 20
          - 傲来国 200, 51
          - 江南野外 (111, 10)
        """
        cleaned = text.strip()
        # 匹配：中文字符 + 可选分隔符/括号 + 数字 + 逗号/空格 + 数字
        pattern = r"([\u4e00-\u9fa5]{2,6})\s*[（(【\[]?\s*(\d{1,3})\s*[,，\.、\s]+\s*(\d{1,3})"
        match = re.search(pattern, cleaned)
        if not match:
            return None

        raw_map = match.group(1)
        x = int(match.group(2))
        y = int(match.group(3))
        map_name = self._normalize_map_name(raw_map)
        return map_name, x, y

    def scan_once(self):
        """执行一次截图、OCR 识别与记录。"""
        with self.lock:
            cur_pos = (self.batch, self.row, self.col)
            img, mouse_pos = self._capture_region()

            if SAVE_DEBUG_IMAGE:
                filename = f"b{self.batch}_r{self.row}_c{self.col}.png"
                img.save(os.path.join(DEBUG_IMAGE_DIR, filename))

            img_np = np.array(img)
            result, _ = self.ocr(img_np)

            if not result:
                print(f"[位置 {cur_pos}] 未识别到文字 (鼠标: {mouse_pos})，请微调鼠标后重按 s，或按 k 跳过。")
                return

            full_text = " ".join(item[1] for item in result)
            parsed = self._parse_ocr_text(full_text)

            if not parsed:
                print(
                    f"[位置 {cur_pos}] 识别到文本但无法解析坐标: \"{full_text}\"，"
                    "请调整位置重按 s，或按 k 跳过。"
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
        # 按数量从多到少排序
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
        print(f"截图区域: 鼠标左下角起 宽 {REGION_WIDTH} x 高 {REGION_HEIGHT}")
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
