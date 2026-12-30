import atexit
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from datetime import datetime

from PIL import Image, ImageEnhance

from ..scan_key import TypingGuard, is_scan_key
from ..capture import capture_region, enable_dpi_awareness
from ..ocr import create_engine
from . import config
from .locations import GOLDEN_LOCATIONS, match_to_location
from .recognition import extract_map_name_patch, keep_only_green, ocr_green_image
from .templates import TemplateStore


class BaotuScanner:
    def __init__(self):
        self.typing_guard = TypingGuard()
        print("正在初始化 OCR 引擎，请稍候...", flush=True)
        enable_dpi_awareness()
        from pynput import keyboard, mouse

        self.keyboard = keyboard
        self.ocr = create_engine()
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

        self.templates = TemplateStore()

        if config.SAVE_FAILED_DEBUG or config.SAVE_ALL_DEBUG:
            os.makedirs(config.DEBUG_IMAGE_DIR, exist_ok=True)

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

    def _advance_slot(self):
        self.col += 1
        if self.col > config.BAG_COLS:
            self.col = 1
            self.row += 1
            if self.row > config.BAG_ROWS:
                self.row = 1
                self.batch += 1
                print(f"\n>>> 当前包裹已满，自动切换到第 {self.batch} 个包裹 (batch={self.batch}) <<<\n", flush=True)

    def _capture_region(self):
        mx, my = self.mouse_controller.position
        mx, my = int(mx), int(my)

        raw_img = capture_region(mx - config.OFFSET_LEFT, my + config.OFFSET_TOP,
                                 mx + config.OFFSET_RIGHT, my + config.OFFSET_BOTTOM)
        enhanced = ImageEnhance.Contrast(raw_img).enhance(config.CONTRAST_FACTOR)
        return raw_img, enhanced

    def _save_debug_pair(self, raw_img: Image.Image, green_img: Image.Image, cur_pos, prefix: str):
        os.makedirs(config.DEBUG_IMAGE_DIR, exist_ok=True)
        tag = f"{prefix}_r{cur_pos[0]}_c{cur_pos[1]}_b{cur_pos[2]}"
        raw_path = os.path.abspath(os.path.join(config.DEBUG_IMAGE_DIR, f"{tag}_raw.png"))
        green_path = os.path.abspath(os.path.join(config.DEBUG_IMAGE_DIR, f"{tag}_green.png"))
        raw_img.save(raw_path)
        if green_img is not None:
            green_img.save(green_path)
        return raw_path, green_path

    def scan_once(self):
        if not self.lock.acquire(blocking=False):
            return

        # 只有识别超过 config.SLOW_SCAN_HINT_DELAY (2.0s) 还没结束时，才打印“正在深度识别”，快速识别时不刷屏
        def _show_slow_hint(pos):
            print(f"[正在深度识别 {pos}，请稍候...]", flush=True)

        timer = None
        try:
            now = time.time()
            if now - self.last_success_time < config.SCAN_SUCCESS_COOLDOWN:
                return

            cur_pos = (self.row, self.col, self.batch)
            timer = threading.Timer(config.SLOW_SCAN_HINT_DELAY, _show_slow_hint, args=(cur_pos,))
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
                (enhanced_img, config.GREEN_MASKS[0][0], config.GREEN_MASKS[0][1]),
                (enhanced_img, config.GREEN_MASKS[1][0], config.GREEN_MASKS[1][1]),
                (raw_img, 120, 30),
            ]
            for src_img, g_min, diff_min in attempts:
                green_img = keep_only_green(src_img, g_min, diff_min)
                last_green_img = green_img
                patch = extract_map_name_patch(green_img)
                if best_patch is None and patch is not None:
                    best_patch = patch

                matched_map, texts = ocr_green_image(self.ocr, green_img)
                if texts:
                    all_texts.extend(texts)
                if matched_map:
                    match_source = f"OCR: {' | '.join(texts)}"
                    used_patch = patch if patch is not None else best_patch
                    learned_path = self.templates.learn_template(matched_map, used_patch)
                    break

            if not matched_map and best_patch is not None:
                tpl_map, sim = self.templates.match_by_template(best_patch)
                if tpl_map:
                    matched_map = tpl_map
                    used_patch = best_patch
                    match_source = f"形状模板命中 相似度 {sim:.2f}"

            timer.cancel()

            if not matched_map:
                debug_hint = ""
                if config.SAVE_FAILED_DEBUG or config.SAVE_ALL_DEBUG:
                    raw_path, green_path = self._save_debug_pair(raw_img, last_green_img, cur_pos, "fail")
                    debug_hint = f"\n  [已保存失败截图] 原图: {raw_path}\n                   绿字: {green_path}"
                print(
                    f"[未识别 - 位置未动，仍在 {cur_pos}] 原始: {all_texts} "
                    f"-> 请微调鼠标在大写锁定时重按 S，或按 [空格] 跳过{debug_hint}",
                    flush=True,
                )
                return

            if config.SAVE_ALL_DEBUG:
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

    def edit_last(self, selection=None):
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
                user_in = selection if selection is not None else input("请输入正确地图编号(1-19)或地图名（直接回车取消）> ").strip()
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
                new_map = match_to_location(user_in)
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
                self.templates.remove_template(self.last_learned_template[0], self.last_learned_template[1])
                self.last_learned_template = None
                tpl_msg = "，已移除错误模板"

            if self.last_scan_patch is not None:
                saved = self.templates.learn_template(new_map, self.last_scan_patch, force=True)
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
            if now - self.last_skip_time < config.SKIP_COOLDOWN:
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
            matched = match_to_location(query) or query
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
        char = (getattr(key, "char", None) or "").lower()
        command = is_scan_key(key) or char in set("eunpq") or key == self.keyboard.Key.space
        if self.typing_guard.press(key, self.keyboard, command):
            return
        if key == self.keyboard.Key.space:
            self.skip_slot()
            return
        if key == self.keyboard.Key.esc:
            return False

        try:
            ch = key.char.lower()
        except AttributeError:
            return

        if is_scan_key(key):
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
        print(f"包裹规格: {config.BAG_ROWS} 行 x {config.BAG_COLS} 列 | 起始位置 (row, col, batch): (1, 1, 1)")
        print("操作键: [开启 Caps Lock 后单按 S]扫描  [空格]跳过  [e]修订上条  [u]撤销  [n]下个包裹  [p]查看统计  [q/ESC]结束")
        print("=" * 55 + "\n", flush=True)

        try:
            with self.keyboard.Listener(on_press=self.on_press) as listener:
                listener.join()

            self.print_summary()
            self.save_results()
            self.export_and_open_txt()
            self.interactive_query()
        finally:
            self._cleanup_temp_txt()
