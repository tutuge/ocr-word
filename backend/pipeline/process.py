"""End-to-end image -> graph dict (JSON-friendly)."""

from __future__ import annotations

import base64
import re
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np

from backend.ocr.engine import get_engine
# 全图 OCR 中匹配「百分比」片段（含小数），用于优先关联到连线中点
_PERCENT_RE = re.compile(r"\d+(?:\.\d+)?\s*%")

from backend.pipeline.opencv_core import (
    RawLine,
    detect_arrow,
    detect_boxes,
    detect_lines,
    nearest_box_id,
    nearest_label_text,
    preprocess_bgr,
)


def _text_for_rect(
    rect: Tuple[int, int, int, int],
    detections: List[Tuple[Tuple[int, int], str]],
) -> str:
    """将整图 OCR 得到的行按中心点落入矩形框聚合（比裁 ROI 更稳，避免框偏移导致空字）。"""
    x1, y1, x2, y2 = rect
    hits: List[Tuple[int, int, str]] = []
    for (cx, cy), txt in detections:
        if x1 <= cx <= x2 and y1 <= cy <= y2:
            hits.append((cy, cx, txt))
    if not hits:
        return ""
    hits.sort(key=lambda t: (t[0], t[1]))
    return "\n".join(h[2] for h in hits)


def _i(v: Any) -> int:
    """OpenCV/NumPy 坐标多为 numpy.int32/intc，标准库 json 无法序列化，须转为 Python int。"""
    return int(v)


def _box_to_dict(bid: str, rect: Tuple[int, int, int, int], text: str) -> Dict[str, Any]:
    x1, y1, x2, y2 = rect
    return {
        "id": bid,
        "rect": {
            "Min": {"x": _i(x1), "y": _i(y1)},
            "Max": {"x": _i(x2), "y": _i(y2)},
        },
        "text": text,
    }


def _edge_to_dict(
    from_id: str,
    to_id: str,
    label: str,
    arrow: int,
    line: RawLine,
) -> Dict[str, Any]:
    return {
        "from": from_id,
        "to": to_id,
        "label": label,
        "arrow": _i(arrow),
        "line": {
            "start": {"x": _i(line.start[0]), "y": _i(line.start[1])},
            "end": {"x": _i(line.end[0]), "y": _i(line.end[1])},
        },
    }


def process_image_bytes(data: bytes) -> Tuple[Dict[str, Any], str]:
    arr = np.asarray(bytearray(data), dtype=np.uint8)
    img_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img_bgr is None:
        raise ValueError("failed to decode image")
    return process_image_bgr(img_bgr)


def process_image_bgr(img_bgr: np.ndarray) -> Tuple[Dict[str, Any], str]:
    h, w = int(img_bgr.shape[0]), int(img_bgr.shape[1])
    binary = preprocess_bgr(img_bgr)
    rects = detect_boxes(binary)
    lines = detect_lines(binary, rects)

    engine = get_engine()
    full_det: List[Tuple[Tuple[int, int], str]] = (
        engine.full_ocr_detections(img_bgr) if engine.ready else []
    )

    boxes: List[Tuple[str, Tuple[int, int, int, int], str]] = []
    for i, r in enumerate(rects):
        x1, y1, x2, y2 = r
        pad = 2
        rx1 = max(0, x1 - pad)
        ry1 = max(0, y1 - pad)
        rx2 = min(w, x2 + pad)
        ry2 = min(h, y2 + pad)
        roi = img_bgr[ry1:ry2, rx1:rx2]
        text = _text_for_rect(r, full_det)
        if not text.strip():
            text = engine.recognize_region(roi) if engine.ready else ""
        bid = f"box_{i}"
        boxes.append((bid, r, text))

    box_rects = [b[1] for b in boxes]
    free_items: List[Tuple[Tuple[int, int], str]] = []
    pct_items: List[Tuple[Tuple[int, int], str]] = []
    if engine.ready:
        free_items = engine.recognize_full(img_bgr, box_rects)
        # 全图再跑一遍（不遮罩），用略低阈值，专门捞线上小号「xx%」
        unmasked = engine.list_text_centers(img_bgr, None)
        pct_items = [(c, t) for c, t in unmasked if _PERCENT_RE.search(t)]

    # 大图上线条长，中点距百分比往往超过固定 60px，按图像尺寸放宽
    max_dist = max(120.0, 0.08 * float(max(w, h)))

    id_rects = [(bid, r) for bid, r, _ in boxes]
    edges: List[Dict[str, Any]] = []
    for ln in lines:
        arr = detect_arrow(binary, ln)
        fid = nearest_box_id(id_rects, ln.start) if id_rects else ""
        tid = nearest_box_id(id_rects, ln.end) if id_rects else ""
        mid = ((ln.start[0] + ln.end[0]) // 2, (ln.start[1] + ln.end[1]) // 2)
        label = nearest_label_text(pct_items, mid, max_dist)
        if not label:
            label = nearest_label_text(free_items, mid, max_dist)
        edges.append(_edge_to_dict(fid, tid, label, arr, ln))

    graph: Dict[str, Any] = {
        "nodes": [_box_to_dict(bid, r, t) for bid, r, t in boxes],
        "edges": edges,
        "img_size": {"x": _i(w), "y": _i(h)},
    }

    preview = img_bgr.copy()
    for _, r, _ in boxes:
        x1, y1, x2, y2 = r
        cv2.rectangle(preview, (x1, y1), (x2, y2), (0, 200, 0), 2)
    for e in edges:
        p1 = (e["line"]["start"]["x"], e["line"]["start"]["y"])
        p2 = (e["line"]["end"]["x"], e["line"]["end"]["y"])
        cv2.line(preview, p1, p2, (0, 0, 255), 2)

    ok, buf = cv2.imencode(".png", preview)
    b64 = ""
    if ok:
        b64 = base64.b64encode(buf.tobytes()).decode("ascii")

    return graph, b64
