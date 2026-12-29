import difflib
import re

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


def _extract_chinese_candidates(raw_texts):
    pattern = re.compile(r"[\u4e00-\u9fff]+")
    candidates = []
    for text in raw_texts:
        for match in pattern.findall(text):
            if len(match) >= 2 and match not in IGNORED_WORDS:
                candidates.append(match)
    candidates.sort(key=lambda s: (0 if 3 <= len(s) <= 4 else 1, -len(s)))
    return candidates


def match_to_location(raw_word: str):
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


def _match_single_char_fallback(raw_texts):
    combined = " ".join(raw_texts)
    fixed = "".join(COMMON_OCR_TYPO.get(ch, ch) for ch in combined)
    for ch in fixed:
        if ch in UNIQUE_CHAR_MAP:
            return UNIQUE_CHAR_MAP[ch]
    if "村" in fixed and ("墨" not in fixed and "家" not in fixed):
        return "女儿村"
    return None


def match_from_texts(texts):
    for word in _extract_chinese_candidates(texts):
        matched = match_to_location(word)
        if matched:
            return matched
    return _match_single_char_fallback(texts)
