"""End-to-end image -> graph dict (JSON-friendly)."""

from __future__ import annotations

import base64
import logging
import re
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np

from backend.ocr.engine import get_engine
# 全图 OCR 中匹配「百分比」片段（含小数），用于优先关联到连线中点
_PERCENT_RE = re.compile(r"\d+(?:\.\d+)?\s*%")

logger = logging.getLogger(__name__)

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


def _clamp_rect(
    r: Tuple[int, int, int, int], w: int, h: int
) -> Tuple[int, int, int, int]:
    x1, y1, x2, y2 = r
    x1 = max(0, min(int(x1), w - 1))
    y1 = max(0, min(int(y1), h - 1))
    x2 = max(0, min(int(x2), w - 1))
    y2 = max(0, min(int(y2), h - 1))
    if x2 <= x1:
        x2 = min(w, x1 + 1)
    if y2 <= y1:
        y2 = min(h, y1 + 1)
    return x1, y1, x2, y2


def _rect_area(r: Tuple[int, int, int, int]) -> int:
    return max(0, r[2] - r[0]) * max(0, r[3] - r[1])


def _is_huge_rect(
    r: Tuple[int, int, int, int], iw: int, ih: int, cover_frac: float = 0.55
) -> bool:
    """整图外框等大矩形：若当作唯一节点会遮掉全部连线像素。"""
    return _rect_area(r) > cover_frac * iw * ih


def _prepare_paddle_boxes(
    items: List[Tuple[Tuple[int, int, int, int], str]], iw: int, ih: int
) -> List[Tuple[Tuple[int, int, int, int], str]]:
    out: List[Tuple[Tuple[int, int, int, int], str]] = []
    for r, txt in items:
        r2 = _clamp_rect(r, iw, ih)
        # 适度降低最小尺寸阈值，从 4 到 3
        min_size = 3
        if (r2[2] - r2[0]) < min_size or (r2[3] - r2[1]) < min_size:
            continue
        if _is_huge_rect(r2, iw, ih):
            continue
        t = (txt or "").strip()
        if not t:
            continue
        out.append((r2, t))
    return out


def _y_overlap_ratio(
    a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]
) -> float:
    ya1, ya2 = a[1], a[3]
    yb1, yb2 = b[1], b[3]
    inter = max(0, min(ya2, yb2) - max(ya1, yb1))
    h = min(ya2 - ya1, yb2 - yb1)
    return inter / float(h) if h > 0 else 0.0


def _x_overlap_ratio(
    a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]
) -> float:
    xa1, xa2 = a[0], a[2]
    xb1, xb2 = b[0], b[2]
    inter = max(0, min(xa2, xb2) - max(xa1, xb1))
    w = min(xa2 - xa1, xb2 - xb1)
    return inter / float(w) if w > 0 else 0.0


def _h_gap(
    a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]
) -> int:
    """左右相邻时的水平间隙（像素），有 x 重叠则为 0。"""
    xa1, xa2 = a[0], a[2]
    xb1, xb2 = b[0], b[2]
    if xa2 <= xb1:
        return xb1 - xa2
    if xb2 <= xa1:
        return xa1 - xb2
    return 0


def _v_gap(
    a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]
) -> int:
    if a[3] <= b[1]:
        return b[1] - a[3]
    if b[3] <= a[1]:
        return a[1] - b[3]
    return 0


def _merge_paddle_items_into_cells(
    items: List[Tuple[Tuple[int, int, int, int], str]], iw: int, ih: int
) -> List[Tuple[Tuple[int, int, int, int], str]]:
    """
    将 Paddle 细粒度框合并为「一行一块 / 一列一块」的 Word 式文本框。
    同一行：竖直方向重叠大且水平间隙小于版式阈值则合并；同一列同理。
    """
    if len(items) <= 1:
        return items

    rects = [it[0] for it in items]
    texts = [it[1] for it in items]
    widths = [max(1, r[2] - r[0]) for r in rects]
    heights = [max(1, r[3] - r[1]) for r in rects]
    med_w = float(np.median(np.asarray(widths, dtype=np.float64)))
    med_h = float(np.median(np.asarray(heights, dtype=np.float64)))
    # 单元格内字距远小于格间距；竖排常被拆成多段，竖向间隙阈值要明显大于「字间」
    max_gap_h = max(16.0, min(med_w * 0.9, 0.042 * min(iw, ih)))
    max_gap_v = max(24.0, min(med_h * 1.32, 0.05 * min(iw, ih)))
    min_row_ov = 0.20
    min_col_ov = 0.12

    n = len(items)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        pi, pj = find(i), find(j)
        if pi != pj:
            parent[pi] = pj

    def _cx(r: Tuple[int, int, int, int]) -> float:
        return (r[0] + r[2]) / 2.0

    col_center_tol = max(9.0, med_w * 0.58)

    for i in range(n):
        for j in range(i + 1, n):
            ri, rj = rects[i], rects[j]
            if _y_overlap_ratio(ri, rj) >= min_row_ov:
                g = _h_gap(ri, rj)
                if g <= max_gap_h:
                    union(i, j)
            elif _v_gap(ri, rj) <= max_gap_v and (
                _x_overlap_ratio(ri, rj) >= min_col_ov
                or abs(_cx(ri) - _cx(rj)) <= col_center_tol
            ):
                # 竖排字：相邻框可能无 y 重叠，但列中心对齐且竖向间隙小
                union(i, j)

    groups: Dict[int, List[int]] = {}
    for i in range(n):
        root = find(i)
        groups.setdefault(root, []).append(i)

    merged: List[Tuple[Tuple[int, int, int, int], str]] = []
    for _root, idxs in groups.items():
        rs = [rects[i] for i in idxs]
        x1 = min(r[0] for r in rs)
        y1 = min(r[1] for r in rs)
        x2 = max(r[2] for r in rs)
        y2 = max(r[3] for r in rs)
        bbox = _clamp_rect((x1, y1, x2, y2), iw, ih)
        mw = bbox[2] - bbox[0]
        mh = bbox[3] - bbox[1]

        # 判断文字方向：竖排还是横排
        if mh > mw * 1.3:  # 提高阈值，从 1.12 到 1.3，更准确判断竖排
            # 竖排文字：先按列（x位置）排序，再按行（y位置）排序
            order = sorted(idxs, key=lambda k: (rects[k][0], rects[k][1]))
            sep = "\n"
        else:
            # 横排文字：先按行（y位置）排序，再按列（x位置）排序
            order = sorted(
                idxs, key=lambda k: (rects[k][1] + rects[k][3], rects[k][0] + rects[k][2])
            )
            sep = ""
        parts = [texts[k] for k in order]
        text = sep.join(parts)
        merged.append((bbox, text))

    merged.sort(key=lambda it: (it[0][1] // 40, it[0][0]))
    return _merge_cells_second_pass(merged, iw, ih)


def _merge_cells_second_pass(
    items: List[Tuple[Tuple[int, int, int, int], str]], iw: int, ih: int
) -> List[Tuple[Tuple[int, int, int, int], str]]:
    """
    对首轮合并后的「单元格」再合并：处理竖排仍被拆成上下两块（中间有分隔或 OCR 缝）。
    仅当列中心几乎重合且竖向间隙仍小于版式阈值时才合并，降低误并相邻两格。
    """
    if len(items) <= 1:
        return items

    rects = [it[0] for it in items]
    texts = [it[1] for it in items]
    mws = [max(1, r[2] - r[0]) for r in rects]
    mhs = [max(1, r[3] - r[1]) for r in rects]
    med_wm = float(np.median(np.asarray(mws, dtype=np.float64)))
    med_hm = float(np.median(np.asarray(mhs, dtype=np.float64)))
    max_gap_v2 = max(28.0, min(med_hm * 0.55, 0.045 * min(iw, ih)))
    # 第二轮只并「同一窄列」的上下块，列中心容差要严，避免并掉相邻两格
    col_tol2 = max(5.0, min(med_wm * 0.20, 20.0, 0.014 * min(iw, ih)))

    n = len(items)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        pi, pj = find(i), find(j)
        if pi != pj:
            parent[pi] = pj

    def _cx2(r: Tuple[int, int, int, int]) -> float:
        return (r[0] + r[2]) / 2.0

    for i in range(n):
        for j in range(i + 1, n):
            ri, rj = rects[i], rects[j]
            if _v_gap(ri, rj) > max_gap_v2:
                continue
            if abs(_cx2(ri) - _cx2(rj)) > col_tol2:
                continue
            if _x_overlap_ratio(ri, rj) < 0.18:
                continue
            union(i, j)

    groups: Dict[int, List[int]] = {}
    for i in range(n):
        root = find(i)
        groups.setdefault(root, []).append(i)

    merged: List[Tuple[Tuple[int, int, int, int], str]] = []
    for _root, idxs in groups.items():
        rs = [rects[i] for i in idxs]
        x1 = min(r[0] for r in rs)
        y1 = min(r[1] for r in rs)
        x2 = max(r[2] for r in rs)
        y2 = max(r[3] for r in rs)
        bbox = _clamp_rect((x1, y1, x2, y2), iw, ih)
        mw = bbox[2] - bbox[0]
        mh = bbox[3] - bbox[1]

        # 判断文字方向：竖排还是横排
        if mh > mw * 1.3:  # 提高阈值，从 1.12 到 1.3，更准确判断竖排
            # 竖排文字：先按列（x位置）排序，再按行（y位置）排序
            order = sorted(idxs, key=lambda k: (rects[k][0], rects[k][1]))
            sep = "\n"
        else:
            # 横排文字：先按行（y位置）排序，再按列（x位置）排序
            order = sorted(
                idxs, key=lambda k: (rects[k][1] + rects[k][3], rects[k][0] + rects[k][2])
            )
            sep = ""
        parts = [texts[k] for k in order]
        text = sep.join(parts)
        merged.append((bbox, text))

    merged.sort(key=lambda it: (it[0][1] // 40, it[0][0]))
    return merged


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
    engine = get_engine()

    paddle_items: List[Tuple[Tuple[int, int, int, int], str]] = []
    if engine.ready:
        raw_items = _prepare_paddle_boxes(
            engine.full_ocr_boxes_with_text(img_bgr), w, h
        )
        logger.info(f"PaddleOCR detected {len(raw_items)} raw text boxes")
        paddle_items = _merge_paddle_items_into_cells(raw_items, w, h)
        logger.info(f"After merging: {len(paddle_items)} text boxes")

    boxes: List[Tuple[str, Tuple[int, int, int, int], str]] = []
    lines: List[RawLine] = []
    full_det: List[Tuple[Tuple[int, int], str]] = []

    if paddle_items:
        # 用 Paddle 检测框作节点与连线遮罩，避免 OpenCV 只检出整图外框导致字挤一团、无线段
        rects_for_lines = [r for r, _ in paddle_items]
        lines = detect_lines(binary, rects_for_lines)
        sorted_items = sorted(
            paddle_items, key=lambda it: (it[0][1] // 30, it[0][0])
        )
        boxes = [
            (f"box_{i}", r, t) for i, (r, t) in enumerate(sorted_items)
        ]
    else:
        rects = detect_boxes(binary)
        rects = [r for r in rects if not _is_huge_rect(r, w, h)]
        lines = detect_lines(binary, rects)
        full_det = (
            engine.full_ocr_detections(img_bgr) if engine.ready else []
        )
        for i, r in enumerate(rects):
            x1, y1, x2, y2 = r
            pad = 3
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
        # 全图再跑一遍（不遮罩），专门捞线上小号「xx%」
        unmasked = engine.list_text_centers(img_bgr, None)
        pct_items = [(c, t) for c, t in unmasked if _PERCENT_RE.search(t)]
        # 同时从遮罩后的结果中提取百分比，避免遗漏
        pct_items.extend([(c, t) for c, t in free_items if _PERCENT_RE.search(t)])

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

    # 添加调试日志
    logger.info(f"Detected {len(boxes)} text boxes, {len(lines)} lines, {len(edges)} edges")
    logger.info(f"Found {len(pct_items)} percentage labels")
    for bid, r, t in boxes:
        logger.debug(f"Box {bid}: {r} -> '{t}'")
    for i, e in enumerate(edges):
        logger.debug(f"Edge {i}: {e['from']} -> {e['to']}, label='{e['label']}', arrow={e['arrow']}")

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
