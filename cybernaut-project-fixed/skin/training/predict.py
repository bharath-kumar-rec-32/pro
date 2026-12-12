"""
predict.py

Command-line inference on a single image.

Usage:
    python predict.py --image path/to/skin_photo.jpg
    python predict.py --image path/to/skin_photo.jpg --topk 3
"""

import argparse
import json
import numpy as np
import tensorflow as tf

import config


def load_class_map():
    with open(config.CLASS_INDEX_PATH) as f:
        raw = json.load(f)
    return {int(k): v for k, v in raw.items()}


def preprocess_image(image_path: str):
    image = tf.io.read_file(image_path)
    image = tf.image.decode_image(image, channels=config.CHANNELS, expand_animations=False)
    image = tf.image.resize(image, config.IMAGE_SIZE)
    image = tf.cast(image, tf.float32) / 255.0
    return tf.expand_dims(image, axis=0)


def predict(image_path: str, model=None, class_map=None, top_k: int = 3):
    if model is None:
        model = tf.keras.models.load_model(config.BEST_MODEL_PATH)
    if class_map is None:
        class_map = load_class_map()

    x = preprocess_image(image_path)
    probs = model.predict(x, verbose=0)[0]

    top_indices = np.argsort(probs)[::-1][:top_k]
    results = [
        {
            "code": class_map[i]["code"],
            "name": class_map[i]["name"],
            "confidence": float(probs[i]),
        }
        for i in top_indices
    ]
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Predict skin condition from an image.")
    parser.add_argument("--image", required=True, help="Path to a skin lesion image")
    parser.add_argument("--topk", type=int, default=3, help="Number of top predictions to show")
    args = parser.parse_args()

    results = predict(args.image, top_k=args.topk)

    print(f"\nPredictions for: {args.image}\n" + "-" * 50)
    for r in results:
        print(f"{r['name']:45s} ({r['code']})  {r['confidence']*100:5.2f}%")

    print(
        "\nNOTE: This is a research/educational prototype, NOT a medical "
        "diagnosis. Always consult a qualified dermatologist."
    )
