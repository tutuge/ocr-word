"""FastAPI application."""

from __future__ import annotations

import logging
from typing import Any, Dict

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from backend.docx_export import generate_docx
from backend.pipeline.process import process_image_bytes

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="ocr-word", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/ping")
def ping() -> Dict[str, str]:
    return {"message": "pong"}


@app.post("/api/recognize")
async def recognize(image: UploadFile = File(...)) -> JSONResponse:
    try:
        data = await image.read()
        graph, preview_b64 = process_image_bytes(data)
        body: Dict[str, Any] = {
            "code": 0,
            "message": "ok",
            "data": {"graph": graph, "preview_b64": preview_b64},
        }
        return JSONResponse(content=body)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.exception("recognize failed")
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.post("/api/export")
async def export_docx_endpoint(payload: Dict[str, Any]) -> Response:
    try:
        graph = payload.get("graph")
        if not graph:
            raise HTTPException(status_code=400, detail="graph required")
        doc_bytes = generate_docx(graph)
        return Response(
            content=doc_bytes,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": 'attachment; filename="output.docx"'},
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("export failed")
        raise HTTPException(status_code=500, detail=str(e)) from e
