from pathlib import Path

from ..ocr import create_engine
from .report import report
from .scan import scan


def images(paths):
    files = set()
    for path in map(Path, paths):
        if not path.exists():
            raise ValueError(f"路径不存在：{path}")
        for file in path.rglob("*") if path.is_dir() else [path]:
            if file.is_file() and file.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
                files.add(file.resolve())
    if not files:
        raise ValueError("未找到截图")
    return sorted(files)


def scan_files(files, kind, progress):
    engine = create_engine()
    scans = {}
    for i, path in enumerate(files, 1):
        progress(f"[{i}/{len(files)}] {path.name}")
        try:
            rows, issues = scan(path, engine, kind)
        except (OSError, ValueError, RuntimeError) as exc:
            rows, issues = [], [str(exc)]
        scans[path] = (rows, issues)
    return scans


def combine(scans):
    entries, warnings, best_buys = [], [], {}
    for path, (rows, issues) in scans.items():
        # A screenshot represents one stall. Preserve every raw row for editing.
        stall = {}
        for side, name, price in rows:
            key = (side, name)
            choose = min if side == "sell" else max
            stall[key] = choose(price, stall.get(key, price))
        for (side, name), price in stall.items():
            entries.append((side, name, price))
            if side == "buy" and (name not in best_buys or price > best_buys[name][0]):
                best_buys[name] = (price, path)
        warnings.extend((path, issue) for issue in issues)
    return entries, warnings, best_buys


def analyze(files, kind, progress):
    return combine(scan_files(files, kind, progress))


def render(result, gap=5, consider_gap=10, flat_gap=3):
    entries, warnings, best_buys = result
    lines = list(report(entries, gap, consider_gap, flat_gap))
    if best_buys:
        lines.extend(["", "最高求购来源（同价列出一张）"])
        for name, (price, path) in sorted(best_buys.items()):
            lines.append(f"{name} {price} → {path}")
    if warnings:
        lines.extend(["", "待核对（未计入统计）", *(f"{p}：{w}" for p, w in warnings)])
    return "\n".join(lines)
