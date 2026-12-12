"""
train.py

Full training pipeline:
  1. Load + split HAM10000 data
  2. Build transfer-learning model
  3. Phase 1: train classification head only (base frozen)
  4. Phase 2: unfreeze top layers of base model, fine-tune at low LR
  5. Save best model + plot training curves

Usage:
    python train.py
"""

import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import tensorflow as tf

import config
from data_preprocessing import (
    load_metadata, split_dataset, make_dataset,
    compute_class_weights, save_class_index_map,
)
from model import build_model, compile_head, unfreeze_for_fine_tuning


def plot_history(history_head, history_fine, save_path):
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    acc = history_head.history["accuracy"] + history_fine.history["accuracy"]
    val_acc = history_head.history["val_accuracy"] + history_fine.history["val_accuracy"]
    loss = history_head.history["loss"] + history_fine.history["loss"]
    val_loss = history_head.history["val_loss"] + history_fine.history["val_loss"]
    switch_epoch = len(history_head.history["accuracy"])

    axes[0].plot(acc, label="Train Accuracy")
    axes[0].plot(val_acc, label="Val Accuracy")
    axes[0].axvline(switch_epoch, color="gray", linestyle="--", label="Fine-tune start")
    axes[0].set_title("Accuracy")
    axes[0].set_xlabel("Epoch")
    axes[0].legend()

    axes[1].plot(loss, label="Train Loss")
    axes[1].plot(val_loss, label="Val Loss")
    axes[1].axvline(switch_epoch, color="gray", linestyle="--", label="Fine-tune start")
    axes[1].set_title("Loss")
    axes[1].set_xlabel("Epoch")
    axes[1].legend()

    plt.tight_layout()
    plt.savefig(save_path, dpi=150)
    print(f"Training history plot saved to {save_path}")


def main():
    print("Loading metadata...")
    df = load_metadata()
    train_df, val_df, test_df = split_dataset(df)
    print(f"Train: {len(train_df)}  Val: {len(val_df)}  Test: {len(test_df)}")

    save_class_index_map()
    # Also persist the split so evaluate.py uses the exact same test set
    test_df.to_csv(f"{config.PROCESSED_DIR}/test_split.csv", index=False)
    train_df.to_csv(f"{config.PROCESSED_DIR}/train_split.csv", index=False)
    val_df.to_csv(f"{config.PROCESSED_DIR}/val_split.csv", index=False)

    class_weights = compute_class_weights(train_df)
    print("Class weights:", class_weights)

    train_ds = make_dataset(train_df, training=True)
    val_ds = make_dataset(val_df, training=False)

    print(f"Building model ({config.BASE_MODEL_NAME})...")
    model = build_model()
    compile_head(model)

    callbacks = [
        tf.keras.callbacks.ModelCheckpoint(
            config.BEST_MODEL_PATH, monitor="val_accuracy",
            save_best_only=True, verbose=1,
        ),
        tf.keras.callbacks.EarlyStopping(
            monitor="val_accuracy", patience=5, restore_best_weights=True,
        ),
        tf.keras.callbacks.ReduceLROnPlateau(
            monitor="val_loss", factor=0.5, patience=3, min_lr=1e-7,
        ),
    ]

    print("\n=== Phase 1: training classification head ===")
    history_head = model.fit(
        train_ds,
        validation_data=val_ds,
        epochs=config.EPOCHS_HEAD,
        class_weight=class_weights,
        callbacks=callbacks,
    )

    print("\n=== Phase 2: fine-tuning top layers of base model ===")
    unfreeze_for_fine_tuning(model)
    history_fine = model.fit(
        train_ds,
        validation_data=val_ds,
        epochs=config.EPOCHS_FINE_TUNE,
        class_weight=class_weights,
        callbacks=callbacks,
    )

    model.save(config.BEST_MODEL_PATH)
    print(f"\nFinal model saved to {config.BEST_MODEL_PATH}")

    plot_history(history_head, history_fine, config.TRAINING_HISTORY_PLOT)

    # Save a small run summary
    summary = {
        "base_model": config.BASE_MODEL_NAME,
        "final_train_accuracy": float(history_fine.history["accuracy"][-1]),
        "final_val_accuracy": float(history_fine.history["val_accuracy"][-1]),
        "epochs_head": config.EPOCHS_HEAD,
        "epochs_fine_tune": config.EPOCHS_FINE_TUNE,
    }
    with open(f"{config.OUTPUT_DIR}/training_summary.json", "w") as f:
        json.dump(summary, f, indent=2)
    print("Run summary:", summary)


if __name__ == "__main__":
    main()
