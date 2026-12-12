"""
config.py
Central configuration for the Skin Disease Classification project.
Edit the paths in DATASET section to match where you extracted the
Kaggle HAM10000 dataset on your machine.
"""

import os

# ----------------------------------------------------------------------
# DATASET PATHS  -- EDIT THESE to point to your downloaded Kaggle dataset
# ----------------------------------------------------------------------
# Expected Kaggle dataset: kmader/skin-cancer-mnist-ham10000
# After unzipping, you should have something like:
#   HAM10000_metadata.csv
#   HAM10000_images_part_1/*.jpg
#   HAM10000_images_part_2/*.jpg
#
# If your images are already merged into one folder, set both
# IMAGES_PART1_DIR and IMAGES_PART2_DIR to the SAME folder.

DATASET_ROOT = os.environ.get("HAM10000_ROOT", "./data/raw")

METADATA_CSV = os.path.join(DATASET_ROOT, "HAM10000_metadata.csv")
IMAGES_PART1_DIR = os.path.join(DATASET_ROOT, "HAM10000_images_part_1")
IMAGES_PART2_DIR = os.path.join(DATASET_ROOT, "HAM10000_images_part_2")

# Where processed/merged data references get cached
PROCESSED_DIR = "./data/processed"
os.makedirs(PROCESSED_DIR, exist_ok=True)

# ----------------------------------------------------------------------
# CLASS LABELS
# ----------------------------------------------------------------------
# HAM10000 diagnostic categories ('dx' column) and human-readable names
CLASS_NAMES = {
    "akiec": "Actinic keratoses / intraepithelial carcinoma",
    "bcc":   "Basal cell carcinoma",
    "bkl":   "Benign keratosis-like lesions",
    "df":    "Dermatofibroma",
    "mel":   "Melanoma",
    "nv":    "Melanocytic nevi",
    "vasc":  "Vascular lesions",
}
CLASS_LIST = list(CLASS_NAMES.keys())          # canonical order used everywhere
NUM_CLASSES = len(CLASS_LIST)

# ----------------------------------------------------------------------
# IMAGE / MODEL SETTINGS
# ----------------------------------------------------------------------
IMAGE_SIZE = (224, 224)      # matches EfficientNetB0 / MobileNetV2 input
CHANNELS = 3
BATCH_SIZE = 32
EPOCHS_HEAD = 10             # epochs training only the classification head
EPOCHS_FINE_TUNE = 15        # epochs fine-tuning the base model
LEARNING_RATE_HEAD = 1e-3
LEARNING_RATE_FINE_TUNE = 1e-5
VALIDATION_SPLIT = 0.15
TEST_SPLIT = 0.15
RANDOM_SEED = 42

BASE_MODEL_NAME = "EfficientNetB0"   # options: EfficientNetB0, MobileNetV2

# ----------------------------------------------------------------------
# OUTPUT PATHS
# ----------------------------------------------------------------------
MODEL_DIR = "./models"
os.makedirs(MODEL_DIR, exist_ok=True)
BEST_MODEL_PATH = os.path.join(MODEL_DIR, "skin_disease_model.keras")
CLASS_INDEX_PATH = os.path.join(MODEL_DIR, "class_indices.json")

OUTPUT_DIR = "./outputs"
os.makedirs(OUTPUT_DIR, exist_ok=True)
TRAINING_HISTORY_PLOT = os.path.join(OUTPUT_DIR, "training_history.png")
CONFUSION_MATRIX_PLOT = os.path.join(OUTPUT_DIR, "confusion_matrix.png")
CLASSIFICATION_REPORT_PATH = os.path.join(OUTPUT_DIR, "classification_report.txt")
