"""Skin classifier (Flask, ONNX Runtime). Mounted at /skin."""
import base64
import io
import json
import os

import numpy as np
from flask import Flask, render_template, request
from PIL import Image

from throttle import check, client_ip

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, "models", "skin_disease_model.onnx")
CLASS_PATH = os.path.join(HERE, "models", "class_indices.json")
IMAGE_SIZE = (224, 224)

app = Flask(__name__, template_folder="templates")
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024  # Vercel body limit is 4.5 MB

_session = None
_classes = None


def _load():
    global _session, _classes
    if _classes is None:
        with open(CLASS_PATH, encoding="utf-8") as f:
            _classes = {int(k): v for k, v in json.load(f).items()}
    if _session is None:
        import onnxruntime as ort
        _session = ort.InferenceSession(MODEL_PATH, providers=["CPUExecutionProvider"])
    return _session, _classes


@app.route("/", methods=["GET", "POST"])
def index():
    prediction, image_url, error = None, None, None
    if request.method == "POST":
        ok, retry = check("skin", client_ip(request.headers, request.remote_addr), 10, 60)
        if not ok:
            resp = app.make_response(render_template(
                "index.html", prediction=None, image_url=None,
                error=f"Too many requests. Try again in {retry}s."))
            resp.status_code = 429
            resp.headers["Retry-After"] = str(retry)
            return resp
        file = request.files.get("image")
        if file and file.filename:
            try:
                raw = file.read()
                img = Image.open(io.BytesIO(raw)).convert("RGB")
                preview = img.copy()
                preview.thumbnail((480, 480))
                buf = io.BytesIO()
                preview.save(buf, "JPEG", quality=85)
                image_url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

                x = np.asarray(img.resize(IMAGE_SIZE, Image.BILINEAR), dtype=np.float32) / 255.0
                x = x[None, ...]
                session, classes = _load()
                probs = session.run(None, {session.get_inputs()[0].name: x})[0][0]
                order = np.argsort(probs)[::-1]
                prediction = [
                    {"name": classes[int(i)]["name"], "code": classes[int(i)]["code"],
                     "pct": float(probs[i]) * 100, "confidence": f"{probs[i] * 100:.2f}%"}
                    for i in order
                ]
            except FileNotFoundError:
                error = "Model file missing: skin/models/skin_disease_model.onnx (see README, step 'Skin model')."
            except Exception as exc:  # noqa: BLE001
                error = f"Could not process image: {exc}"
    return render_template("index.html", prediction=prediction, image_url=image_url, error=error)


@app.errorhandler(413)
def too_large(_):
    return render_template("index.html", prediction=None, image_url=None,
                           error="Image too large (max 4 MB)."), 413
