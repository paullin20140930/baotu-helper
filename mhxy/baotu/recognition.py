import numpy as np
from PIL import Image

from ..ocr import extract_texts
from . import config
from .locations import match_from_texts


def keep_only_green(img: Image.Image, g_min: int, diff_min: int) -> Image.Image:
    arr = np.array(img)
    r = arr[:, :, 0].astype(np.int16)
    g = arr[:, :, 1].astype(np.int16)
    b = arr[:, :, 2].astype(np.int16)

    mask_green = (g >= g_min) & ((g - r) >= diff_min) & ((g - b) >= diff_min)

    out = np.zeros_like(arr)
    out[mask_green] = arr[mask_green]
    return Image.fromarray(out)


def _find_green_line_box(green_img: Image.Image):
    g_chan = np.array(green_img)[:, :, 1]
    mask = g_chan > 0

    row_counts = mask.sum(axis=1)
    active_rows = np.where(row_counts >= 2)[0]
    if len(active_rows) == 0:
        return None, g_chan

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
        if band_h < 6 or band_h > 40:
            continue
        sub = mask[y0 : y1 + 1, :]
        col_has = np.where(sub.sum(axis=0) > 0)[0]
        if len(col_has) == 0:
            continue

        x_clusters = []
        cx0 = int(col_has[0])
        cprev = cx0
        for x in col_has[1:]:
            x = int(x)
            if x - cprev <= 16:
                cprev = x
            else:
                x_clusters.append((cx0, cprev))
                cx0 = x
                cprev = x
        x_clusters.append((cx0, cprev))

        for x0, x1 in x_clusters:
            cw = x1 - x0 + 1
            if cw >= 30 and cw >= band_h * 1.8:
                pixel_cnt = int(sub[:, x0 : x1 + 1].sum())
                score = cw * 2 + pixel_cnt
                if score > best_score:
                    best_score = score
                    best_box = (x0, y0, x1, y1)

    return best_box, g_chan


def extract_map_name_patch(green_img: Image.Image):
    box, g_chan = _find_green_line_box(green_img)
    if box is None:
        return None
    x0, y0, x1, y1 = box
    name_w = max(20, int((x1 - x0 + 1) * 0.46))
    crop = g_chan[y0 : y1 + 1, x0 : min(g_chan.shape[1], x0 + name_w)]
    if crop.size == 0 or crop.max() == 0:
        return None

    img = Image.fromarray(crop).resize(config.TEMPLATE_SIZE, Image.BICUBIC)
    return np.array(img, dtype=np.float32) / 255.0


def _crop_tight_green_line(green_img: Image.Image):
    box, g_chan = _find_green_line_box(green_img)
    if box is None:
        return None

    x0, y0, x1, y1 = box
    x0 = max(0, x0 - 6)
    y0 = max(0, y0 - 4)
    x1 = min(g_chan.shape[1] - 1, x1 + 6)
    y1 = min(g_chan.shape[0] - 1, y1 + 4)

    crop_g = g_chan[y0 : y1 + 1, x0 : x1 + 1]
    white_bg_black_text = (255 - crop_g).astype(np.uint8)

    line_img = Image.fromarray(white_bg_black_text).convert("RGB")
    scale = config.TARGET_LINE_HEIGHT / max(1, line_img.height)
    new_w = max(1, int(round(line_img.width * scale)))
    line_img = line_img.resize((new_w, config.TARGET_LINE_HEIGHT), Image.BICUBIC)

    margin = 10
    padded = Image.new("RGB", (line_img.width + margin * 2, line_img.height + margin * 2), (255, 255, 255))
    padded.paste(line_img, (margin, margin))
    return padded


def ocr_green_image(ocr, green_img: Image.Image):
    collected = []

    up_img = green_img.resize((green_img.width * 2, green_img.height * 2), Image.BICUBIC)
    res1, _ = ocr(np.array(up_img))
    texts1 = extract_texts(res1)
    collected.extend(texts1)
    matched = match_from_texts(texts1)
    if matched:
        return matched, texts1

    line_img = _crop_tight_green_line(green_img)
    if line_img is not None:
        arr_line = np.array(line_img)
        res2, _ = ocr(arr_line, use_det=False, use_cls=False, use_rec=True)
        texts2 = extract_texts(res2)
        collected.extend(texts2)
        matched = match_from_texts(texts2)
        if matched:
            return matched, texts2

        res3, _ = ocr(arr_line)
        texts3 = extract_texts(res3)
        collected.extend(texts3)
        matched = match_from_texts(texts3)
        if matched:
            return matched, texts3

    return None, collected
