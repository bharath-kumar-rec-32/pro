"""Convert trained Keras model -> ONNX for Vercel.
Run locally (needs: pip install tensorflow tf2onnx):
    python tools/convert_to_onnx.py path/to/skin_disease_model.keras
"""
import subprocess
import sys

import tensorflow as tf

src = sys.argv[1] if len(sys.argv) > 1 else "skin/training/models/skin_disease_model.keras"
model = tf.keras.models.load_model(src)
model.export("tmp_saved_model")
subprocess.check_call([
    sys.executable, "-m", "tf2onnx.convert", "--saved-model", "tmp_saved_model",
    "--opset", "13", "--output", "skin/models/skin_disease_model.onnx",
])
print("Saved skin/models/skin_disease_model.onnx")
