# 修改记录 (Changelog)

## 2026-04-20 - 文本框检测策略重构

### 问题
1. **文本框嵌套问题**：一个文本被识别成两个嵌套的框
2. **文字方向识别错误**：横排文字被错误识别为竖排
3. **文本框位置不准确**：PaddleOCR 检测的框位置不准确

### 修改的文件

#### backend/pipeline/process.py
- **行 345-373**: **重构检测策略**
  - 旧策略：依赖 PaddleOCR 的框检测 → 合并 → OCR识别
  - 新策略：OpenCV 检测矩形框 → 对每个框进行 OCR 识别
  - 说明：使用 OpenCV 的 `detect_boxes()` 直接检测矩形边框，然后用 OCR 识别框内文字

#### backend/pipeline/opencv_core.py
- **行 46-74**: 优化 `detect_boxes()` 函数
  - **行 54**: 多边形近似 epsilon 从 `0.02 * peri` 改为 `0.025 * peri`（允许更多变形）
  - **行 68**: 填充率阈值从 `0.12` 降低到 `0.08`（捕获更多空心边框）
  - 添加更详细的注释说明

- **行 12**: `MIN_BOX_AREA` 从 400 改为 300
- **行 16**: `MIN_ASPECT_RATIO` 从 0.06 改为 0.05
- **行 77-105**: 增强 `_merge_nested` 函数
  - 添加高度重叠检测：当两个框重叠面积超过较小框 90% 时，过滤掉较小的框
  - 解决重复检测同一区域导致嵌套框的问题
- **行 130-132**: HoughLinesP 参数调整
  - `threshold`: 45 → 40
  - `minLineLength`: 45 → 30
  - `maxLineGap`: 28 → 30
- **行 330**: 箭头检测 `half` 从 20 改为 25
- **行 340**: 箭头检测 `area` 阈值从 50 改为 40

### 原始参数（备份）

```python
# opencv_core.py
MIN_BOX_AREA = 400
MIN_ASPECT_RATIO = 0.06
fill_ratio < 0.12  # 填充率阈值

# detect_boxes 多边形近似
approx = cv2.approxPolyDP(cnt, EPSILON_RATE * peri, True)  # EPSILON_RATE = 0.02

# _merge_nested 原始逻辑（只处理嵌套，不处理高度重叠）
if _contains(x1, y1, x2, y2, x1i, y1i, x2i, y2i):
    inter = _inter_area(ri, rects[j])
    small = (x2i - x1i) * (y2i - y1i)
    if small and inter / float(small) > 0.85:
        used[j] = True

# HoughLinesP
threshold = 45
minLineLength = 45
maxLineGap = 28

# Arrow detection
half = 20
area = 50
```

```python
# process.py - 旧策略（已废弃）
paddle_items = _merge_paddle_items_into_cells(raw_items, w, h)  # 合并导致位置不准确
```

### 修改说明

#### 新检测策略的优势

1. **更准确的框位置**：使用 OpenCV 直接检测矩形边框，而不是依赖 PaddleOCR 的文本检测框
2. **避免合并错误**：不再需要对 PaddleOCR 结果进行复杂的合并操作
3. **更简单的流程**：检测框 → OCR 识别，两步完成

#### 参数调整说明

| 参数 | 原始值 | 当前值 | 说明 |
|------|--------|--------|------|
| MIN_BOX_AREA | 400 | 300 | 检测更小的框 |
| MIN_ASPECT_RATIO | 0.06 | 0.05 | 允许更窄的框 |
| fill_ratio | 0.12 | 0.08 | 捕获空心边框 |
| epsilon | 0.02 | 0.025 | 允许更多变形 |

### 待测试
- [ ] 验证文本框位置准确
- [ ] 验证不再有嵌套框
- [ ] 验证文字内容正确识别
- [ ] 验证连接线和箭头检测

### Bug 修复
- **2026-04-20 14:30**: 修复 `NameError: name 'lines' is not defined` 错误
  - 在 `process_image_bgr` 函数中添加了缺失的 `lines = detect_lines(binary, box_rects)` 调用
  - 位置：process.py:391-392
