from contextlib import asynccontextmanager
import threading
from ai import archive, events, vision, onvif, access, ops, policy, storage
from pathlib import Path
import cv2
import numpy as np
import onnxruntime as ort
from fastapi import FastAPI, Body, HTTPException
from fastapi.staticfiles import StaticFiles

root = Path(__file__).resolve().parents[1]
model = root / "ai" / "model.onnx"
labels = root / "ai" / "labels.txt"

@asynccontextmanager
async def lifespan(app):
    access.init()
    ops.init()
    policy.init()
    archive.init()
    archive.halt.clear()
    cleaner = threading.Thread(target=archive.maintenance, daemon=True)
    cleaner.start()
    analyzer = threading.Thread(target=events.worker,args=(archive.halt,archive.clip_path,events.detector()),daemon=True)
    analyzer.start()
    archive.resume()
    try:
        yield
    finally:
        archive.halt.set()
        with archive.guard:
            running = list(archive.jobs.values())
            for job in running:
                job["stop"].set()
        for job in running:
            job["thread"].join(8)
        cleaner.join(2)
        analyzer.join(5)

app = FastAPI(lifespan=lifespan)
app.middleware("http")(access.gate)
app.include_router(access.router)
app.include_router(storage.router)
app.include_router(policy.router)
app.include_router(ops.router)
app.include_router(archive.router)
app.include_router(onvif.router)
session = None
if model.exists() and labels.exists():
    names = labels.read_text(encoding="utf-8-sig").splitlines()
    session = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
    if not names or {i.name for i in session.get_inputs()} != {"image", "scale_factor"}:
        raise ValueError("Expected PP-YOLOE+ image and scale_factor inputs and class labels")


@app.get("/health")
def health():
    return {"ready": session is not None or vision.session is not None, "live":vision.session is not None}


@app.post("/detect")
def detect(frame: bytes = Body(media_type="image/jpeg")):
    if session is None and vision.session is None:
        raise HTTPException(503, "Model unavailable")
    if not frame or len(frame) > 2_000_000:
        raise HTTPException(400, "Invalid frame size")
    image = cv2.imdecode(np.frombuffer(frame, np.uint8), cv2.IMREAD_COLOR)
    if image is None or image.shape[:2] != (640, 640):
        raise HTTPException(400, "Expected 640x640 frame")
    if session is None:
        return vision.detect(image)
    rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    rows = session.run(None, {
        "image": np.ascontiguousarray(rgb.transpose(2, 0, 1)[None]),
        "scale_factor": np.ones((1, 2), dtype=np.float32)
    })[0]
    if rows.ndim != 2 or rows.shape[1] != 6:
        raise HTTPException(500, "Expected post-NMS output [N,6]")
    return [{"label": names[int(cls)], "score": float(score), "box": coords}
            for cls, score, *coords in rows.tolist()
            if score >= 0.5 and 0 <= cls < len(names)]


from ai.live import router
from starlette.middleware.trustedhost import TrustedHostMiddleware
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1","localhost"])
from ai import profiles
app.include_router(profiles.router)
app.include_router(router)
app.mount("/", StaticFiles(directory=str(root / "web"), html=True))

