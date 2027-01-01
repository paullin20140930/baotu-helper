def create_engine(*, threads=None):
    from rapidocr_onnxruntime import RapidOCR

    if threads is not None:
        # Continuous background monitors should not monopolize game CPU cores.
        return RapidOCR(intra_op_num_threads=threads, inter_op_num_threads=threads)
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
