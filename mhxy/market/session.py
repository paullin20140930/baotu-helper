"""Editable, in-memory desktop session."""
from hashlib import sha256

from .batch import images, scan_files


def additions(paths, kind, known, progress):
    seen = set(known.values())
    fresh = {}
    files = images(paths)
    for path in files:
        digest = sha256(path.read_bytes()).digest()
        if path in known and known[path] != digest:
            raise ValueError(f"{path.name} 已被替换，请另存新文件或清空后重新扫描。")
        if digest not in seen:
            fresh[path] = digest
            seen.add(digest)
    scans = scan_files(list(fresh), kind, progress) if fresh else {}
    return fresh, scans, len(files) - len(fresh)


def thresholds(values):
    try:
        gap, consider, flat = map(int, values)
    except ValueError:
        raise ValueError("三个阈值均需填写整数。") from None
    if not 0 <= gap <= consider <= 100 or flat < 0:
        raise ValueError("百分比应满足 0 ≤ 秒卖 ≤ 考虑秒卖 ≤ 100，绝对差价不能为负。")
    return gap, consider, flat


def correct(scans, path, index, pending, kind, name, price):
    name = name.strip()
    if kind not in ("buy", "sell") or not name or "|" in name:
        raise ValueError("请选择摊位类型并填写物品名，名称不能包含 |。")
    if not price.isdecimal() or not 0 < int(price) <= 999999999:
        raise ValueError("请填写 1 到 999999999 之间的完整单价，例如 850000。")
    rows, issues = scans[path]
    quote = (kind, name, int(price))
    if pending:
        issues.pop(index)
        rows.append(quote)
    else:
        rows[index] = quote
