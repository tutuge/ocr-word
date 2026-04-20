"""Generate .docx (OOXML zip) from graph dict — ported from Go internal/docx."""

from __future__ import annotations

import io
import zipfile
import xml.sax.saxutils as xml
from typing import Any, Dict, List, Tuple

A4_LANDSCAPE_W = 9144000
A4_LANDSCAPE_H = 5943600
MARGIN_EMU = 457200


def _compute_layout(graph: Dict[str, Any]) -> Tuple[List[dict], List[dict], List[dict]]:
    img = graph.get("img_size") or {}
    iw = int(img.get("x", 0))
    ih = int(img.get("y", 0))
    if iw <= 0 or ih <= 0:
        return [], [], []

    scale_x = A4_LANDSCAPE_W / float(iw)
    scale_y = A4_LANDSCAPE_H / float(ih)
    scale = min(scale_x, scale_y)

    def to_emu(px: int, py: int) -> Tuple[int, int]:
        return (
            int(px * scale) + MARGIN_EMU,
            int(py * scale) + MARGIN_EMU,
        )

    boxes: List[dict] = []
    for node in graph.get("nodes", []):
        r = node.get("rect") or {}
        mn = r.get("Min") or {}
        mx = r.get("Max") or {}
        x1, y1 = to_emu(int(mn.get("x", 0)), int(mn.get("y", 0)))
        x2, y2 = to_emu(int(mx.get("x", 0)), int(mx.get("y", 0)))
        boxes.append(
            {
                "x": x1,
                "y": y1,
                "w": x2 - x1,
                "h": y2 - y1,
                "text": str(node.get("text", "")),
            }
        )

    lines: List[dict] = []
    labels: List[dict] = []
    # 边标签小文本框宽度（EMU），需容纳「61.2245%」等
    _LBL_CX = 1000000
    _LBL_CY = 240000
    for edge in graph.get("edges", []):
        ln = edge.get("line") or {}
        st = ln.get("start") or {}
        en = ln.get("end") or {}
        sx, sy = int(st.get("x", 0)), int(st.get("y", 0))
        ex, ey = int(en.get("x", 0)), int(en.get("y", 0))
        x1, y1 = to_emu(sx, sy)
        x2, y2 = to_emu(ex, ey)
        lines.append(
            {
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2,
                "label": str(edge.get("label", "")),
                "arrow": int(edge.get("arrow", 0)),
            }
        )
        lbl = str(edge.get("label", "")).strip()
        if lbl:
            mx, my = (sx + ex) // 2, (sy + ey) // 2
            lx, ly = to_emu(mx, my)
            labels.append(
                {
                    "x": lx - _LBL_CX // 2,
                    "y": ly - _LBL_CY // 2,
                    "w": _LBL_CX,
                    "h": _LBL_CY,
                    "text": lbl,
                }
            )

    return boxes, lines, labels


def _shape_rect(idx: int, box: dict) -> str:
    text = xml.escape(str(box["text"]))
    return f"""    <w:r>
      <w:drawing>
        <wp:anchor distT="0" distB="0" distL="0" distR="0"
                   simplePos="0" relativeHeight="{idx}" behindDoc="0"
                   locked="0" layoutInCell="1" allowOverlap="1">
          <wp:simplePos x="0" y="0"/>
          <wp:positionH relativeFrom="page">
            <wp:posOffset>{box["x"]}</wp:posOffset>
          </wp:positionH>
          <wp:positionV relativeFrom="page">
            <wp:posOffset>{box["y"]}</wp:posOffset>
          </wp:positionV>
          <wp:extent cx="{box["w"]}" cy="{box["h"]}"/>
          <wp:wrapNone/>
          <a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
            <a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">
              <wps:wsp>
                <wps:cNvSpPr/>
                <wps:spPr>
                  <a:xfrm>
                    <a:off x="0" y="0"/>
                    <a:ext cx="{box["w"]}" cy="{box["h"]}"/>
                  </a:xfrm>
                  <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
                  <a:noFill/>
                  <a:ln w="12700">
                    <a:solidFill><a:srgbClr val="000000"/></a:solidFill>
                  </a:ln>
                </wps:spPr>
                <wps:txbx>
                  <w:txbxContent>
                    <w:p>
                      <w:pPr><w:jc w:val="center"/></w:pPr>
                      <w:r>
                        <w:rPr>
                          <w:rFonts w:ascii="微软雅黑" w:hAnsi="微软雅黑" w:eastAsia="微软雅黑"/>
                          <w:sz w:val="16"/>
                        </w:rPr>
                        <w:t>{text}</w:t>
                      </w:r>
                    </w:p>
                  </w:txbxContent>
                </wps:txbx>
                <wps:bodyPr anchor="ctr" anchorCtr="0" lIns="36000" tIns="18000" rIns="36000" bIns="18000">
                  <a:noAutofit/>
                </wps:bodyPr>
              </wps:wsp>
            </a:graphicData>
          </a:graphic>
        </wp:anchor>
      </w:drawing>
    </w:r>
"""


def _shape_line(idx: int, line: dict) -> str:
    x1, y1, x2, y2 = line["x1"], line["y1"], line["x2"], line["y2"]
    min_x = min(x1, x2)
    min_y = min(y1, y2)
    w = abs(x2 - x1) + 1
    h = abs(y2 - y1) + 1
    flip_h = ' flipH="1"' if x2 < x1 else ""
    flip_v = ' flipV="1"' if y2 < y1 else ""
    arrow = line["arrow"]
    tail_end = ""
    head_end = ""
    if arrow in (1, 3):
        tail_end = '<a:tailEnd type="triangle" w="med" len="med"/>'
    if arrow in (2, 3):
        head_end = '<a:headEnd type="triangle" w="med" len="med"/>'

    return f"""    <w:r>
      <w:drawing>
        <wp:anchor distT="0" distB="0" distL="0" distR="0"
                   simplePos="0" relativeHeight="{idx}" behindDoc="0"
                   locked="0" layoutInCell="1" allowOverlap="1">
          <wp:simplePos x="0" y="0"/>
          <wp:positionH relativeFrom="page">
            <wp:posOffset>{min_x}</wp:posOffset>
          </wp:positionH>
          <wp:positionV relativeFrom="page">
            <wp:posOffset>{min_y}</wp:posOffset>
          </wp:positionV>
          <wp:extent cx="{w}" cy="{h}"/>
          <wp:wrapNone/>
          <a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
            <a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">
              <wps:wsp>
                <wps:cNvCnPr/>
                <wps:spPr>
                  <a:xfrm{flip_h}{flip_v}>
                    <a:off x="0" y="0"/>
                    <a:ext cx="{w}" cy="{h}"/>
                  </a:xfrm>
                  <a:prstGeom prst="line"><a:avLst/></a:prstGeom>
                  <a:ln w="12700">
                    <a:solidFill><a:srgbClr val="000000"/></a:solidFill>
                    {head_end}
                    {tail_end}
                  </a:ln>
                </wps:spPr>
                <wps:bodyPr/>
              </wps:wsp>
            </a:graphicData>
          </a:graphic>
        </wp:anchor>
      </w:drawing>
    </w:r>
"""


def _shape_edge_label(idx: int, box: dict) -> str:
    """连线中点附近的百分比/标签（无边框透明底）。"""
    text = xml.escape(str(box["text"]))
    return f"""    <w:r>
      <w:drawing>
        <wp:anchor distT="0" distB="0" distL="0" distR="0"
                   simplePos="0" relativeHeight="{idx}" behindDoc="0"
                   locked="0" layoutInCell="1" allowOverlap="1">
          <wp:simplePos x="0" y="0"/>
          <wp:positionH relativeFrom="page">
            <wp:posOffset>{box["x"]}</wp:posOffset>
          </wp:positionH>
          <wp:positionV relativeFrom="page">
            <wp:posOffset>{box["y"]}</wp:posOffset>
          </wp:positionV>
          <wp:extent cx="{box["w"]}" cy="{box["h"]}"/>
          <wp:wrapNone/>
          <a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
            <a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">
              <wps:wsp>
                <wps:cNvSpPr/>
                <wps:spPr>
                  <a:xfrm>
                    <a:off x="0" y="0"/>
                    <a:ext cx="{box["w"]}" cy="{box["h"]}"/>
                  </a:xfrm>
                  <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
                  <a:noFill/>
                </wps:spPr>
                <wps:txbx>
                  <w:txbxContent>
                    <w:p>
                      <w:pPr><w:jc w:val="center"/></w:pPr>
                      <w:r>
                        <w:rPr>
                          <w:rFonts w:ascii="微软雅黑" w:hAnsi="微软雅黑" w:eastAsia="微软雅黑"/>
                          <w:sz w:val="14"/>
                          <w:color w:val="000000"/>
                        </w:rPr>
                        <w:t>{text}</w:t>
                      </w:r>
                    </w:p>
                  </w:txbxContent>
                </wps:txbx>
                <wps:bodyPr anchor="ctr" anchorCtr="0" lIns="18000" tIns="9000" rIns="18000" bIns="9000">
                  <a:noAutofit/>
                </wps:bodyPr>
              </wps:wsp>
            </a:graphicData>
          </a:graphic>
        </wp:anchor>
      </w:drawing>
    </w:r>
"""


# Word 浮动图形叠放：relativeHeight 越大越靠前。连线必须在下、文本框在上，否则看起来像「线框一体」。
_Z_LINE = 0
_Z_BOX = 100_000
_Z_LABEL = 200_000


def _document_xml(boxes: List[dict], lines: List[dict], labels: List[dict]) -> str:
    parts: List[str] = [
        """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
            xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
            xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
            xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
            xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"
            xmlns:wp14="http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing"
            mc:Ignorable="wp14">
<w:body>
  <w:sectPr>
    <w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>
    <w:pgMar w:top="720" w:right="720" w:bottom="720" w:left="720"/>
  </w:sectPr>
  <w:p>
""",
    ]
    for i, ln in enumerate(lines):
        parts.append(_shape_line(_Z_LINE + i, ln))
    for i, b in enumerate(boxes):
        parts.append(_shape_rect(_Z_BOX + i, b))
    for i, lb in enumerate(labels):
        parts.append(_shape_edge_label(_Z_LABEL + i, lb))
    parts.append(
        """  </w:p>
</w:body>
</w:document>"""
    )
    return "".join(parts)


_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>
</Types>"""

_RELS_ROOT = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""

_RELS_DOC = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>
</Relationships>"""

_SETTINGS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:settings xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:compat>
    <w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/>
  </w:compat>
</w:settings>"""

_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
    <w:rPr>
      <w:rFonts w:ascii="微软雅黑" w:hAnsi="微软雅黑" w:eastAsia="微软雅黑"/>
      <w:sz w:val="18"/>
    </w:rPr>
  </w:style>
</w:styles>"""


def generate_docx(graph: Dict[str, Any]) -> bytes:
    boxes, lines, labels = _compute_layout(graph)
    doc_xml = _document_xml(boxes, lines, labels)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _CONTENT_TYPES)
        zf.writestr("_rels/.rels", _RELS_ROOT)
        zf.writestr("word/_rels/document.xml.rels", _RELS_DOC)
        zf.writestr("word/document.xml", doc_xml.encode("utf-8"))
        zf.writestr("word/styles.xml", _STYLES)
        zf.writestr("word/settings.xml", _SETTINGS)
    return buf.getvalue()
