"""OpenCV-based preprocessing, box detection, line detection."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np

logger = logging.getLogger(__name__)

MIN_BOX_AREA = 300  # 从 400 降低到 300，适度放宽
MAX_BOX_AREA = 500_000
EPSILON_RATE = 0.02
# 竖排长条框：用 min/max 比，避免 w/h 过小而整框被过滤
MIN_ASPECT_RATIO = 0.05  # 从 0.06 降低到 0.05，允许更窄的框


@dataclass
class RawLine:
    start: Tuple[int, int]
    end: Tuple[int, int]


def preprocess_bgr(img_bgr: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    binary = cv2.adaptiveThreshold(
        gray,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        15,
        10,
    )
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    cleaned = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)
    # 闭合断线边框，减轻「空心框 fill 过低」导致检不出矩形
    k2 = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_CLOSE, k2, iterations=1)
    return cleaned


def detect_boxes(binary: np.ndarray) -> List[Tuple[int, int, int, int]]:
    """
    检测图像中的矩形框（文本框）。
    使用多种策略确保捕获不同样式的边框。
    """
    contours, hierarchy = cv2.findContours(binary, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    candidates: List[Tuple[int, int, int, int]] = []

    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < MIN_BOX_AREA or area > MAX_BOX_AREA:
            continue

        peri = cv2.arcLength(cnt, True)
        # 使用更宽松的 epsilon 允许更多变形
        approx = cv2.approxPolyDP(cnt, 0.025 * peri, True)
        n_ap = len(approx)

        # 允许略不规则四边形
        if n_ap < 4 or n_ap > 12:
            continue

        x, y, w, h = cv2.boundingRect(cnt)
        if w < 8 or h < 8:
            continue

        aspect = min(w, h) / float(max(w, h))
        if aspect < MIN_ASPECT_RATIO:
            continue

        rect_area = w * h
        fill_ratio = area / float(rect_area) if rect_area else 0

        # 对于空心边框，填充率很低
        # 降低阈值以捕获更多框
        if fill_ratio < 0.08:  # 从 0.12 降低到 0.08
            continue

        candidates.append((x, y, x + w, y + h))

    # 使用增强的嵌套合并函数
    merged = _merge_nested(candidates)
    merged.sort(key=lambda r: (r[1] // 20, r[0]))
    return merged


def _merge_nested(rects: List[Tuple[int, int, int, int]]) -> List[Tuple[int, int, int, int]]:
    """
    合并嵌套或高度重叠的矩形框。
    优先保留较大的框，过滤掉被包含的小框。
    """
    if not rects:
        return []
    rects = sorted(rects, key=lambda r: (r[2] - r[0]) * (r[3] - r[1]), reverse=True)
    used = [False] * len(rects)
    out: List[Tuple[int, int, int, int]] = []

    for i, ri in enumerate(rects):
        if used[i]:
            continue
        x1, y1, x2, y2 = ri

        for j in range(i + 1, len(rects)):
            if used[j]:
                continue
            x1i, y1i, x2i, y2i = rects[j]

            # 检查是否嵌套（小框完全在大框内）
            if _contains(x1, y1, x2, y2, x1i, y1i, x2i, y2i):
                inter = _inter_area(ri, rects[j])
                small = (x2i - x1i) * (y2i - y1i)
                if small and inter / float(small) > 0.85:
                    used[j] = True
                    continue

            # 检查高度重叠但未嵌套的情况（可能是重复检测）
            inter = _inter_area(ri, rects[j])
            area_i = (x2 - x1) * (y2 - y1)
            area_j = (x2i - x1i) * (y2i - y1i)
            min_area = min(area_i, area_j)

            # 如果重叠面积超过较小框的 90%，认为是重复检测，保留较大的
            if min_area > 0 and inter / float(min_area) > 0.90:
                used[j] = True

        out.append(ri)
    return out


def _contains(ax1, ay1, ax2, ay2, bx1, by1, bx2, by2) -> bool:
    return ax1 <= bx1 and ay1 <= by1 and ax2 >= bx2 and ay2 >= by2


def _inter_area(
    a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]
) -> int:
    x1 = max(a[0], b[0])
    y1 = max(a[1], b[1])
    x2 = min(a[2], b[2])
    y2 = min(a[3], b[3])
    if x2 <= x1 or y2 <= y1:
        return 0
    return (x2 - x1) * (y2 - y1)


def detect_lines(binary: np.ndarray, boxes: List[Tuple[int, int, int, int]]) -> List[RawLine]:
    mask = binary.copy()
    for x1, y1, x2, y2 in boxes:
        px1 = max(0, x1 - 2)
        py1 = max(0, y1 - 2)
        px2 = min(mask.shape[1], x2 + 2)
        py2 = min(mask.shape[0], y2 + 2)
        mask[py1:py2, px1:px2] = 0

    # 使用保守的霍夫变换参数检测直线
    lines = cv2.HoughLinesP(
        mask,
        1,
        np.pi / 180,
        threshold=40,  # 适度降低，从 45 到 40
        minLineLength=30,  # 适度降低，从 45 到 30
        maxLineGap=30,  # 略微增加，从 28 到 30
    )
    raw: List[RawLine] = []
    if lines is not None:
        for line in lines:
            x1, y1, x2, y2 = line[0]
            raw.append(RawLine((x1, y1), (x2, y2)))
    merged = _merge_lines(raw)
    return merge_axis_aligned_lines(merged)


def merge_axis_aligned_lines(lines: List[RawLine]) -> List[RawLine]:
    """
    Word 组织结构图多为横平竖直的折线。将霍夫碎段按同一水平线/竖直线合并为长段，
    减少导出时「一节一节」的短线条。
    """
    if not lines:
        return []
    horiz: List[RawLine] = []
    vert: List[RawLine] = []
    other: List[RawLine] = []
    for ln in lines:
        x1, y1 = ln.start
        x2, y2 = ln.end
        dx, dy = abs(x2 - x1), abs(y2 - y1)
        if dx <= 3 and dy >= 6:
            vert.append(ln)
        elif dy <= 3 and dx >= 6:
            horiz.append(ln)
        elif dx >= 4 or dy >= 4:
            other.append(ln)

    gap_merge = 35

    def merge_horiz(hlist: List[RawLine]) -> List[RawLine]:
        if not hlist:
            return []
        items: List[Tuple[float, int, int]] = []
        for ln in hlist:
            ym = (ln.start[1] + ln.end[1]) / 2.0
            x_lo = min(ln.start[0], ln.end[0])
            x_hi = max(ln.start[0], ln.end[0])
            items.append((ym, x_lo, x_hi))
        items.sort(key=lambda t: (t[0], t[1]))
        clusters: List[Dict[str, Any]] = []
        for ym, x_lo, x_hi in items:
            if not clusters:
                clusters.append({"y_sum": ym, "n": 1, "intervals": [(x_lo, x_hi)]})
            else:
                c = clusters[-1]
                avg_y = c["y_sum"] / c["n"]
                if abs(ym - avg_y) <= 7.0:
                    c["y_sum"] += ym
                    c["n"] += 1
                    c["intervals"].append((x_lo, x_hi))
                else:
                    clusters.append({"y_sum": ym, "n": 1, "intervals": [(x_lo, x_hi)]})
        out: List[RawLine] = []
        for c in clusters:
            y_avg = int(round(c["y_sum"] / c["n"]))
            ints = sorted(c["intervals"])
            merged_i: List[List[int]] = []
            for x_lo, x_hi in ints:
                if not merged_i:
                    merged_i.append([x_lo, x_hi])
                else:
                    last = merged_i[-1]
                    if x_lo <= last[1] + gap_merge:
                        last[1] = max(last[1], x_hi)
                    else:
                        merged_i.append([x_lo, x_hi])
            for x_lo, x_hi in merged_i:
                out.append(RawLine((x_lo, y_avg), (x_hi, y_avg)))
        return out

    def merge_vert(vlist: List[RawLine]) -> List[RawLine]:
        if not vlist:
            return []
        items: List[Tuple[float, int, int]] = []
        for ln in vlist:
            xm = (ln.start[0] + ln.end[0]) / 2.0
            y_lo = min(ln.start[1], ln.end[1])
            y_hi = max(ln.start[1], ln.end[1])
            items.append((xm, y_lo, y_hi))
        items.sort(key=lambda t: (t[0], t[1]))
        clusters: List[Dict[str, Any]] = []
        for xm, y_lo, y_hi in items:
            if not clusters:
                clusters.append({"x_sum": xm, "n": 1, "intervals": [(y_lo, y_hi)]})
            else:
                c = clusters[-1]
                avg_x = c["x_sum"] / c["n"]
                if abs(xm - avg_x) <= 7.0:
                    c["x_sum"] += xm
                    c["n"] += 1
                    c["intervals"].append((y_lo, y_hi))
                else:
                    clusters.append({"x_sum": xm, "n": 1, "intervals": [(y_lo, y_hi)]})
        out: List[RawLine] = []
        for c in clusters:
            x_avg = int(round(c["x_sum"] / c["n"]))
            ints = sorted(c["intervals"])
            merged_i: List[List[int]] = []
            for y_lo, y_hi in ints:
                if not merged_i:
                    merged_i.append([y_lo, y_hi])
                else:
                    last = merged_i[-1]
                    if y_lo <= last[1] + gap_merge:
                        last[1] = max(last[1], y_hi)
                    else:
                        merged_i.append([y_lo, y_hi])
            for y_lo, y_hi in merged_i:
                out.append(RawLine((x_avg, y_lo), (x_avg, y_hi)))
        return out

    # 组织结构图连线应为横/竖直线；丢弃斜向霍夫段，避免整张图上的误检斜线
    return merge_horiz(horiz) + merge_vert(vert)


def _merge_lines(lines: List[RawLine]) -> List[RawLine]:
    if not lines:
        return []
    used = [False] * len(lines)
    merged: List[RawLine] = []
    merge_angle_deg = 8.0
    merge_dist_px = 48.0

    for i, ln in enumerate(lines):
        if used[i]:
            continue
        current = ln
        used[i] = True
        changed = True
        while changed:
            changed = False
            for j, other in enumerate(lines):
                if used[j]:
                    continue
                if _can_merge(current, other, merge_angle_deg, merge_dist_px):
                    current = _do_merge(current, other)
                    used[j] = True
                    changed = True
        merged.append(current)
    return merged


def _can_merge(a: RawLine, b: RawLine, angle_tol: float, dist_tol: float) -> bool:
    ang_a = _line_angle(a)
    ang_b = _line_angle(b)
    diff = abs(ang_a - ang_b)
    if diff > 180:
        diff = 360 - diff
    if diff > angle_tol and abs(diff - 180) > angle_tol:
        return False
    d1 = _pt_dist(a.end, b.start)
    d2 = _pt_dist(a.start, b.end)
    d3 = _pt_dist(a.end, b.end)
    d4 = _pt_dist(a.start, b.start)
    return min(d1, d2, d3, d4) < dist_tol


def _do_merge(a: RawLine, b: RawLine) -> RawLine:
    pts = [a.start, a.end, b.start, b.end]
    best = (RawLine(pts[0], pts[1]), 0.0)
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            d = _pt_dist(pts[i], pts[j])
            if d > best[1]:
                best = (RawLine(pts[i], pts[j]), d)
    return best[0]


def _line_angle(l: RawLine) -> float:
    dx = l.end[0] - l.start[0]
    dy = l.end[1] - l.start[1]
    return math.degrees(math.atan2(dy, dx))


def _pt_dist(a: Tuple[int, int], b: Tuple[int, int]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def detect_arrow(binary: np.ndarray, line: RawLine) -> int:
    """Return 0 none, 1 forward, 2 backward, 3 both."""
    sa = _check_arrow_at(binary, line.start)
    ea = _check_arrow_at(binary, line.end)
    if sa and ea:
        return 3
    if ea:
        return 1
    if sa:
        return 2
    return 0


def _check_arrow_at(binary: np.ndarray, pt: Tuple[int, int]) -> bool:
    h, w = binary.shape[:2]
    half = 25  # 适度增加，从 20 到 25
    x1, y1 = max(0, pt[0] - half), max(0, pt[1] - half)
    x2, y2 = min(w, pt[0] + half), min(h, pt[1] + half)
    if x2 - x1 < 10 or y2 - y1 < 10:
        return False
    roi = binary[y1:y2, x1:x2]
    contours, _ = cv2.findContours(roi, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for cnt in contours:
        area = cv2.contourArea(cnt)
        # 适度降低面积阈值，从 50 到 40
        if area < 40:
            continue
        peri = cv2.arcLength(cnt, True)
        approx = cv2.approxPolyDP(cnt, 0.04 * peri, True)
        if len(approx) == 3:
            return True
    return False


def nearest_box_id(
    boxes: List[Tuple[str, Tuple[int, int, int, int]]], pt: Tuple[int, int]
) -> str:
    best = ""
    best_d = float("inf")
    for bid, (x1, y1, x2, y2) in boxes:
        for edge_pt in (
            ((x1 + x2) // 2, y1),
            ((x1 + x2) // 2, y2),
            (x1, (y1 + y2) // 2),
            (x2, (y1 + y2) // 2),
        ):
            d = _pt_dist(pt, edge_pt)
            if d < best_d:
                best_d = d
                best = bid
    return best


def nearest_label_text(
    items: List[Tuple[Tuple[int, int], str]], pt: Tuple[int, int], max_dist: float
) -> str:
    best = ""
    best_d = float("inf")
    for center, text in items:
        d = _pt_dist(pt, center)
        if d < best_d and d < max_dist:
            best_d = d
            best = text
    return best
