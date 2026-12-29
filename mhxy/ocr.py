def create_engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def extract_texts(res):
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
