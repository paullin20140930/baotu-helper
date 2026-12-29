import argparse
from pathlib import Path

from ..ocr import create_engine
from .report import report
from .scan import scan


def main():
    parser = argparse.ArgumentParser(description="统计摊位截图中的物品单价")
    parser.add_argument("paths", nargs="+", type=Path, help="截图或目录（递归）")
    parser.add_argument("--gap", type=int, default=5, help="可接受价差百分比，默认 5")
    parser.add_argument("--flat-gap", type=int, default=3, help="秒卖绝对差价（万），默认 3")
    parser.add_argument("--consider-gap", type=int, help="考虑秒卖的百分比上限，默认 10")
    parser.add_argument("--kind", choices=["auto", "sell", "buy"], default="auto",
                        help="自动判断、全部出售或全部求购")
    parser.add_argument("-o", "--output", type=Path, help="另存为文本文件")
    args = parser.parse_args()
    if not 0 <= args.gap <= 100:
        parser.error("--gap 应为 0 到 100 的整数")
    if args.consider_gap is None:
        args.consider_gap = max(10, args.gap)
    if not args.gap <= args.consider_gap <= 100 or args.flat_gap < 0:
        parser.error("--consider-gap 应在 --gap 与 100 之间，--flat-gap 不能为负")
    files = set()
    for path in args.paths:
        if not path.exists():
            parser.error(f"路径不存在：{path}")
        for file in path.rglob("*") if path.is_dir() else [path]:
            if file.is_file() and file.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
                files.add(file.resolve())
    if not files:
        parser.error("未找到截图")
    if args.output and args.output.resolve() in files:
        parser.error("不能覆盖输入截图")
    engine = create_engine()
    entries, warnings = [], []
    best_buys = {}
    for i, path in enumerate(sorted(files), 1):
        print(f"[{i}/{len(files)}] {path.name}", flush=True)
        try:
            rows, issues = scan(path, engine, args.kind)
        except (OSError, ValueError, RuntimeError) as exc:
            rows, issues = [], [str(exc)]
        entries.extend(rows)
        for kind, name, price in rows:
            if kind == "buy" and (name not in best_buys or price > best_buys[name][0]):
                best_buys[name] = (price, path)
        warnings.extend(f"{path}：{issue}" for issue in issues)
    lines = list(report(entries, args.gap, args.consider_gap, args.flat_gap))
    if best_buys:
        lines.extend(["", "最高求购来源（同价列出一张）"])
        for name, (price, path) in sorted(best_buys.items()):
            lines.append(f"{name} {price} → {path}")
    if warnings:
        lines.extend(["", "待核对（未计入统计）", *warnings])
    text = "\n".join(lines)
    print(text)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
