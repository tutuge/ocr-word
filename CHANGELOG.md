# 修改记录 (Changelog)

## 2026-04-20 - 文本框嵌套与文字方向修复

### 问题
1. **文本框嵌套问题**：一个文本被识别成两个嵌套的框
2. **文字方向识别错误**：横排文字被错误识别为竖排

### 修改的文件

#### backend/pipeline/process.py
- **行 84**: `min_size` 参数从 4 改为 3（适度放宽小文本检测）
- **行 209, 286**: 文字方向判断阈值从 `1.12` 提高到 `1.3`
- **行 210, 287**: 修复竖排文字排序逻辑
  - 旧版：`sorted(idxs, key=lambda k: (rects[k][1] + rects[k][3], rects[k][0]))`
  - 新版：`sorted(idxs, key=lambda k: (rects[k][0], rects[k][1]))`
  - 说明：竖排文字应先按列（x位置）排序，再按行（y位置）排序
- **行 388**: 添加调试日志

#### backend/pipeline/opencv_core.py
- **行 12**: `MIN_BOX_AREA` 从 400 改为 300
- **行 16**: `MIN_ASPECT_RATIO` 从 0.06 改为 0.05
- **行 77-97**: 增强 `_merge_nested` 函数
  - 添加高度重叠检测：当两个框重叠面积超过较小框 90% 时，过滤掉较小的框
  - 解决 PaddleOCR 重复检测同一文本导致嵌套框的问题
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

# process.py
min_size = 4
竖排阈值: 1.12
竖排排序: sorted(idxs, key=lambda k: (rects[k][1] + rects[k][3], rects[k][0]))
```

### 修改说明

1. **文本框嵌套修复**：在 `_merge_nested` 函数中添加了对高度重叠框的处理，当两个框重叠超过 90% 时，保留较大的框。

2. **文字方向修复**：
   - 提高竖排判断阈值从 1.12 到 1.3，避免误判
   - 修正竖排文字的排序逻辑，先按列（x）再按行（y）排序

### 待测试
- [ ] 验证文本框不再嵌套
- [ ] 验证文字方向正确识别
- [ ] 验证连接线和箭头检测
