"""
evaluate.py

Loads the trained model and the held-out test split, then computes:
  - Overall accuracy
  - Per-class precision, recall, F1-score (classification report)
  - Confusion matrix (plotted + saved)

Usage:
    python evaluate.py
"""

import json
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns
import tensorflow as tf
from sklearn.metrics import (
    classification_report, confusion_matrix, accuracy_score,
    precision_recall_fscore_support,
)

import config
from data_preprocessing import make_dataset


def load_test_split() -> pd.DataFrame:
    path = f"{config.PROCESSED_DIR}/test_split.csv"
    try:
        return pd.read_csv(path)
    except FileNotFoundError:
        raise FileNotFoundError(
            "No saved test split found. Run train.py first so the exact "
            "same held-out test set is used for evaluation."
        )


def main():
    print("Loading model...")
    model = tf.keras.models.load_model(config.BEST_MODEL_PATH)

    test_df = load_test_split()
    test_ds = make_dataset(test_df, training=False)

    print("Running predictions on test set...")
    y_true = test_df["label"].values
    y_pred_probs = model.predict(test_ds, verbose=1)
    y_pred = np.argmax(y_pred_probs, axis=1)

    acc = accuracy_score(y_true, y_pred)
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="weighted", zero_division=0
    )

    print(f"\nOverall Accuracy:  {acc:.4f}")
    print(f"Weighted Precision: {precision:.4f}")
    print(f"Weighted Recall:    {recall:.4f}")
    print(f"Weighted F1-score:  {f1:.4f}")

    report = classification_report(
        y_true, y_pred, target_names=config.CLASS_LIST, zero_division=0
    )
    print("\nPer-class report:\n", report)

    with open(config.CLASSIFICATION_REPORT_PATH, "w") as f:
        f.write(f"Overall Accuracy: {acc:.4f}\n")
        f.write(f"Weighted Precision: {precision:.4f}\n")
        f.write(f"Weighted Recall: {recall:.4f}\n")
        f.write(f"Weighted F1-score: {f1:.4f}\n\n")
        f.write(report)
    print(f"\nFull report saved to {config.CLASSIFICATION_REPORT_PATH}")

    # Confusion matrix
    cm = confusion_matrix(y_true, y_pred)
    plt.figure(figsize=(9, 7))
    sns.heatmap(
        cm, annot=True, fmt="d", cmap="Blues",
        xticklabels=config.CLASS_LIST, yticklabels=config.CLASS_LIST,
    )
    plt.xlabel("Predicted")
    plt.ylabel("True")
    plt.title("Confusion Matrix - Skin Disease Classification")
    plt.tight_layout()
    plt.savefig(config.CONFUSION_MATRIX_PLOT, dpi=150)
    print(f"Confusion matrix saved to {config.CONFUSION_MATRIX_PLOT}")

    metrics_summary = {
        "accuracy": acc, "precision_weighted": precision,
        "recall_weighted": recall, "f1_weighted": f1,
    }
    with open(f"{config.OUTPUT_DIR}/eval_metrics.json", "w") as f:
        json.dump(metrics_summary, f, indent=2)


if __name__ == "__main__":
    main()
