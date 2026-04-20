"""OCR：仅使用 PaddleOCR（PaddlePaddle）。需在 Python 3.9–3.13 安装 paddlepaddle + paddleocr<3。"""

from __future__ import annotations

import os

# 须在 import paddle/paddleocr 之前：避免 Windows CPU 上 OneDNN 与部分卷积算子不兼容
if os.environ.get("FLAGS_use_mkldnn") is None:
    os.environ["FLAGS_use_mkldnn"] = "0"

import logging
import threading
from typing import Any, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)

_engine = None
_lock = threading.Lock()


def _center_from_poly_box(box: Any) -> Tuple[int, int]:
    if box is None:
        return 0, 0
    pts = np.asarray(box, dtype=np.float64)
    if pts.size == 0:
        return 0, 0
    if pts.ndim == 1 and pts.size >= 2:
        return int(pts[0]), int(pts[1])
    cx = float(np.mean(pts[:, 0]))
    cy = float(np.mean(pts[:, 1]))
    return int(cx), int(cy)


def _aabb_from_poly(box: Any, pad: int = 3) -> Tuple[int, int, int, int]:
    """检测框多边形 → 轴对齐矩形，略外扩便于 Word 里画框。"""
    pts = np.asarray(box, dtype=np.float64)
    if pts.size < 6:
        return 0, 0, 0, 0
    x1 = int(np.floor(np.min(pts[:, 0]))) - pad
    y1 = int(np.floor(np.min(pts[:, 1]))) - pad
    x2 = int(np.ceil(np.max(pts[:, 0]))) + pad
    y2 = int(np.ceil(np.max(pts[:, 1]))) + pad
    return x1, y1, x2, y2


def _normalize_paddle_page(result: Any) -> List[Tuple[Any, str]]:
    """解析 PaddleOCR ocr() 返回的单页结果：[(box, text), ...]。"""
    out: List[Tuple[Any, str]] = []
    if result is None:
        return out
    if not isinstance(result, list) or len(result) == 0:
        return out
    page = result[0]
    if page is None:
        return out
    for line in page:
        if not line or len(line) < 2:
            continue
        box = line[0]
        rec = line[1]
        if isinstance(rec, (list, tuple)) and len(rec) >= 1:
            text = str(rec[0]) if rec[0] is not None else ""
        elif isinstance(rec, str):
            text = rec
        else:
            text = str(rec)
        text = text.strip()
        if not text:
            continue
        out.append((box, text))
    return out


def _patch_inference_disable_onednn() -> None:
    """Paddle 3.x CPU 推理默认可能仍走 OneDNN，仅 FLAGS_use_mkldnn 不够；在 create_predictor 前关闭。"""
    import paddle.inference as inference  # type: ignore

    if getattr(inference.create_predictor, "_ocr_word_patched", False):
        return
    _orig = inference.create_predictor

    def _wrapped(cfg: Any) -> Any:
        try:
            if hasattr(cfg, "disable_onednn"):
                cfg.disable_onednn()
            if hasattr(cfg, "disable_mkldnn"):
                cfg.disable_mkldnn()
        except Exception as ex:
            logger.debug("inference config disable_onednn/mkldnn: %s", ex)
        return _orig(cfg)

    setattr(_wrapped, "_ocr_word_patched", True)
    inference.create_predictor = _wrapped  # type: ignore[assignment]


class OCREngine:
    def __init__(self) -> None:
        self._paddle = None
        self._backend: Optional[str] = None

        try:
            try:
                import paddle  # type: ignore

                if hasattr(paddle, "set_flags"):
                    paddle.set_flags({"FLAGS_use_mkldnn": False})
            except Exception:
                pass

            _patch_inference_disable_onednn()

            from paddleocr import PaddleOCR  # type: ignore

            # enable_mkldnn=False：推理配置关闭 MKLDNN；配合 paddle<3.3 避免 OneDNN/PIR 崩溃
            _kw = {
                "use_angle_cls": True,
                "lang": "ch",
                "enable_mkldnn": False,
            }
            try:
                self._paddle = PaddleOCR(**_kw, show_log=False)
            except TypeError:
                try:
                    self._paddle = PaddleOCR(**_kw)
                except TypeError:
                    self._paddle = PaddleOCR(use_angle_cls=True, lang="ch")
            self._backend = "paddle"
            logger.info("OCR backend: PaddleOCR (enable_mkldnn=False)")
        except Exception as e:
            logger.error("PaddleOCR 初始化失败（请安装 paddlepaddle + paddleocr<3）: %s", e)

    @property
    def ready(self) -> bool:
        return self._backend == "paddle" and self._paddle is not None

    def full_ocr_detections(self, img_bgr: np.ndarray) -> List[Tuple[Tuple[int, int], str]]:
        """整图检测+识别，返回 [(文字中心, 文本), ...]，供与 OpenCV 框对齐。"""
        if not self.ready or img_bgr.size == 0:
            return []
        try:
            result = self._paddle.ocr(img_bgr, cls=True)
            pairs: List[Tuple[Tuple[int, int], str]] = []
            for box, text in _normalize_paddle_page(result):
                cx, cy = _center_from_poly_box(box)
                pairs.append(((cx, cy), text))
            return pairs
        except Exception as e:
            logger.exception("Paddle full OCR failed: %s", e)
        return []

    def full_ocr_boxes_with_text(
        self, img_bgr: np.ndarray
    ) -> List[Tuple[Tuple[int, int, int, int], str]]:
        """每个检测行 → (轴对齐矩形, 文本)。用于构图节点，避免仅依赖 OpenCV 大外框导致无箭头。"""
        if not self.ready or img_bgr.size == 0:
            return []
        try:
            result = self._paddle.ocr(img_bgr, cls=True)
            out: List[Tuple[Tuple[int, int, int, int], str]] = []
            for box, text in _normalize_paddle_page(result):
                r = _aabb_from_poly(box, pad=3)
                out.append((r, text))
            return out
        except Exception as e:
            logger.exception("Paddle full_ocr_boxes_with_text failed: %s", e)
        return []

    def recognize_region(self, img_bgr: np.ndarray) -> str:
        """单区域识别（兜底）。仍走整行解析逻辑。"""
        if not self.ready or img_bgr.size == 0:
            return ""
        try:
            result = self._paddle.ocr(img_bgr, cls=True)
            parts: List[str] = []
            for _, text in _normalize_paddle_page(result):
                parts.append(text)
            return "".join(parts)
        except Exception as e:
            logger.exception("OCR region failed: %s", e)
        return ""

    def list_text_centers(
        self,
        img_bgr: np.ndarray,
        mask_boxes: Optional[List[Tuple[int, int, int, int]]] = None,
    ) -> List[Tuple[Tuple[int, int], str]]:
        """涂白 mask 区域后，对剩余图像做 OCR（用于连线上的游离文字/百分比）。"""
        if not self.ready or img_bgr.size == 0:
            return []
        work = img_bgr.copy()
        if mask_boxes:
            for x1, y1, x2, y2 in mask_boxes:
                work[y1:y2, x1:x2] = (255, 255, 255)
        try:
            result = self._paddle.ocr(work, cls=True)
            out: List[Tuple[Tuple[int, int], str]] = []
            for box, text in _normalize_paddle_page(result):
                cx, cy = _center_from_poly_box(box)
                out.append(((cx, cy), text))
            return out
        except Exception as e:
            logger.exception("OCR list_text_centers failed: %s", e)
        return []

    def recognize_full(
        self, img_bgr: np.ndarray, mask_boxes: List[Tuple[int, int, int, int]]
    ) -> List[Tuple[Tuple[int, int], str]]:
        return self.list_text_centers(img_bgr, mask_boxes)


def get_engine() -> OCREngine:
    global _engine
    with _lock:
        if _engine is None:
            _engine = OCREngine()
        return _engine
