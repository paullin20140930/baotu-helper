import argparse
from pathlib import Path

from .batch import analyze, images, render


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
    try:
        files = images(args.paths)
    except ValueError as exc:
        parser.error(str(exc))
    if args.output and args.output.resolve() in files:
        parser.error("不能覆盖输入截图")
    result = analyze(files, args.kind, lambda msg: print(msg, flush=True))
    text = render(result, args.gap, args.consider_gap, args.flat_gap)
    print(text)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
