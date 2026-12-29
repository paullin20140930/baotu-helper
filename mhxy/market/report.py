from collections import Counter, defaultdict
from statistics import median

WAN = 10_000


def money(price):
    return f"{price / WAN:.4f}".rstrip("0").rstrip(".") + "万"


def bucket(price):
    # 不把低于一万的报价显示为零。
    return price // WAN * WAN if price >= WAN else price


def distribution(prices, reverse=False):
    counts = Counter(map(bucket, prices))
    return "、".join(f"{money(p)}×{counts[p]}" for p in sorted(counts, reverse=reverse)) or "无"


def lower_quartile(prices):
    """对已排序的报价按 (n-1) / 4 位置线性插值，取整到游戏币。"""
    i, remainder = divmod(len(prices) - 1, 4)
    return prices[i] + (prices[i + 1] - prices[i]) * remainder // 4


def advice(target, best, gap, consider_gap, flat_gap):
    delta = target - best
    if delta <= flat_gap * WAN or delta * 100 <= target * gap:
        action = "建议秒卖"
    elif delta * 100 <= target * consider_gap:
        action = "考虑秒卖"
    else:
        action = "建议摆摊"
    if delta == 0:
        return action + "（两价持平）"
    direction = "摆摊预计多赚" if delta > 0 else "秒卖多赚"
    return f"{action}（{direction}{money(abs(delta))}）"


def report(entries, gap=5, consider_gap=10, flat_gap=3):
    groups = defaultdict(lambda: {"sell": [], "buy": []})
    for kind, name, price in entries:
        groups[name][kind].append(price)
    yield (f"共 {len(entries)} 条报价，{len(groups)} 种物品 | "
           f"秒卖差价 ≤ {flat_gap}万或 ≤ {gap}% | 考虑秒卖 ≤ {consider_gap}%")
    for name, quotes in sorted(groups.items()):
        sell = sorted(map(bucket, quotes["sell"]))
        buy = quotes["buy"]
        fields = [f"摆摊 {distribution(sell)}", f"求购 {distribution(buy, True)}"]
        if buy:
            fields.append(f"最高求购 {money(max(buy))}")
        if not sell:
            action = "缺摆摊价"
        elif len(sell) < 3:
            action = "摆摊样本不足" + ("，未见求购" if not buy else "")
        else:
            target = lower_quartile(sell)
            fields.extend([f"中位数 {money(median(sell))}", f"建议摆摊价 {money(target)}"])
            action = advice(target, max(buy), gap, consider_gap, flat_gap) if buy else "未见求购"
        yield " | ".join([name, action, *fields])
