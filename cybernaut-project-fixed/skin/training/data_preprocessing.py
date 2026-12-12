"""
data_preprocessing.py

Handles:
  - Reading HAM10000_metadata.csv
  - Resolving image file paths (images are split across two folders in
    the Kaggle download)
  - Stratified train / validation / test split
  - Building tf.data pipelines with augmentation for training

Run directly to sanity-check your dataset paths and see class balance:
    python data_preprocessing.py
"""

import os
import json
import numpy as np
import pandas as pd
import tensorflow as tf
from sklearn.model_selection import train_test_split

import config


def _resolve_image_path(image_id: str) -> str:
    """HAM10000 images are split across two folders; find whichever has it."""
    fname = f"{image_id}.jpg"
    p1 = os.path.join(config.IMAGES_PART1_DIR, fname)
    p2 = os.path.join(config.IMAGES_PART2_DIR, fname)
    if os.path.exists(p1):
        return p1
    if os.path.exists(p2):
        return p2
    return ""  # missing image, filtered out later


def load_metadata() -> pd.DataFrame:
    """Load metadata CSV, attach resolved image paths and integer labels."""
    if not os.path.exists(config.METADATA_CSV):
        raise FileNotFoundError(
            f"Could not find metadata CSV at {config.METADATA_CSV}.\n"
            f"Set the HAM10000_ROOT environment variable or edit "
            f"DATASET_ROOT in config.py to point at your extracted "
            f"Kaggle download."
        )

    df = pd.read_csv(config.METADATA_CSV)

    # Some HAM10000 metadata versions use 'dx' as the diagnosis column
    if "dx" not in df.columns:
        raise ValueError("Expected a 'dx' column in the metadata CSV.")

    df["image_path"] = df["image_id"].apply(_resolve_image_path)
    before = len(df)
    df = df[df["image_path"] != ""].reset_index(drop=True)
    missing = before - len(df)
    if missing > 0:
        print(f"[warn] {missing} rows skipped: image file not found on disk.")

    # Drop any diagnosis not in our known class list (defensive)
    df = df[df["dx"].isin(config.CLASS_LIST)].reset_index(drop=True)

    df["label"] = df["dx"].apply(lambda x: config.CLASS_LIST.index(x))
    return df


def split_dataset(df: pd.DataFrame):
    """Stratified split into train / val / test, grouped isn't enforced
    (some lesions have multiple images) but stratification keeps class
    balance consistent across splits."""
    train_val, test = train_test_split(
        df,
        test_size=config.TEST_SPLIT,
        stratify=df["label"],
        random_state=config.RANDOM_SEED,
    )
    val_ratio_of_remaining = config.VALIDATION_SPLIT / (1 - config.TEST_SPLIT)
    train, val = train_test_split(
        train_val,
        test_size=val_ratio_of_remaining,
        stratify=train_val["label"],
        random_state=config.RANDOM_SEED,
    )
    return (
        train.reset_index(drop=True),
        val.reset_index(drop=True),
        test.reset_index(drop=True),
    )


def _decode_and_resize(path, label):
    image = tf.io.read_file(path)
    image = tf.image.decode_jpeg(image, channels=config.CHANNELS)
    image = tf.image.resize(image, config.IMAGE_SIZE)
    image = tf.cast(image, tf.float32) / 255.0
    label = tf.one_hot(label, depth=config.NUM_CLASSES)
    return image, label


def _augment(image, label):
    image = tf.image.random_flip_left_right(image)
    image = tf.image.random_flip_up_down(image)
    image = tf.image.random_brightness(image, max_delta=0.1)
    image = tf.image.random_contrast(image, lower=0.9, upper=1.1)
    image = tf.clip_by_value(image, 0.0, 1.0)
    return image, label


def make_dataset(df: pd.DataFrame, training: bool = False) -> tf.data.Dataset:
    paths = df["image_path"].values
    labels = df["label"].values
    ds = tf.data.Dataset.from_tensor_slices((paths, labels))
    if training:
        ds = ds.shuffle(buffer_size=len(df), seed=config.RANDOM_SEED)
    ds = ds.map(_decode_and_resize, num_parallel_calls=tf.data.AUTOTUNE)
    if training:
        ds = ds.map(_augment, num_parallel_calls=tf.data.AUTOTUNE)
    ds = ds.batch(config.BATCH_SIZE)
    ds = ds.prefetch(tf.data.AUTOTUNE)
    return ds


def compute_class_weights(df: pd.DataFrame) -> dict:
    """HAM10000 is heavily imbalanced (nv dominates) -- class weights help
    the model not just predict the majority class every time."""
    counts = df["label"].value_counts().sort_index()
    total = counts.sum()
    n_classes = len(counts)
    weights = {i: total / (n_classes * c) for i, c in counts.items()}
    return weights


def save_class_index_map():
    with open(config.CLASS_INDEX_PATH, "w") as f:
        json.dump(
            {i: {"code": c, "name": config.CLASS_NAMES[c]}
             for i, c in enumerate(config.CLASS_LIST)},
            f,
            indent=2,
        )


if __name__ == "__main__":
    df = load_metadata()
    print(f"Total usable images: {len(df)}")
    print("\nClass distribution:")
    print(df["dx"].value_counts())

    train, val, test = split_dataset(df)
    print(f"\nTrain: {len(train)}  Val: {len(val)}  Test: {len(test)}")

    weights = compute_class_weights(train)
    print("\nComputed class weights (for imbalance handling):")
    for i, w in weights.items():
        print(f"  {config.CLASS_LIST[i]}: {w:.3f}")

    save_class_index_map()
    print(f"\nClass index map saved to {config.CLASS_INDEX_PATH}")
