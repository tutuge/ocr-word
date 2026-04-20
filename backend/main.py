"""CLI: python -m backend.main --host 127.0.0.1 --port 8765"""

from __future__ import annotations

import argparse
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# 在加载应用前设置：Windows 上 Paddle 3.x 启用 MKLDNN/OneDNN 时可能报 OneDnnContext/fused_conv2d 错误
if os.environ.get("FLAGS_use_mkldnn") is None:
    os.environ["FLAGS_use_mkldnn"] = "0"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=os.environ.get("OCR_WORD_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("OCR_WORD_PORT", "8765")))
    args = parser.parse_args()

    import uvicorn

    from backend.app import app

    print(f"API_BASE=http://{args.host}:{args.port}", flush=True)

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
