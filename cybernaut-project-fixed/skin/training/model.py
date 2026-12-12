"""
model.py

Defines the CNN architecture. Uses transfer learning (EfficientNetB0 or
MobileNetV2 pretrained on ImageNet) with a custom classification head --
this gives far better accuracy than training a CNN from scratch on a
dataset of HAM10000's size (~10,000 images).
"""

import tensorflow as tf
from tensorflow.keras import layers, models

import config


def build_model(num_classes: int = config.NUM_CLASSES,
                 base_model_name: str = config.BASE_MODEL_NAME,
                 input_shape=(*config.IMAGE_SIZE, config.CHANNELS)):
    """Build a transfer-learning CNN. Base is frozen initially; call
    unfreeze_for_fine_tuning() before the second training stage."""

    if base_model_name == "EfficientNetB0":
        base_model = tf.keras.applications.EfficientNetB0(
            include_top=False, weights="imagenet", input_shape=input_shape
        )
        preprocess = tf.keras.applications.efficientnet.preprocess_input
    elif base_model_name == "MobileNetV2":
        base_model = tf.keras.applications.MobileNetV2(
            include_top=False, weights="imagenet", input_shape=input_shape
        )
        preprocess = tf.keras.applications.mobilenet_v2.preprocess_input
    else:
        raise ValueError(f"Unknown base_model_name: {base_model_name}")

    base_model.trainable = False  # freeze for initial head-only training

    inputs = layers.Input(shape=input_shape)
    # Note: our data pipeline already scales to [0,1]; rescale to what the
    # pretrained backbone expects.
    x = layers.Rescaling(255.0)(inputs)
    x = preprocess(x)
    x = base_model(x, training=False)
    x = layers.GlobalAveragePooling2D()(x)
    x = layers.BatchNormalization()(x)
    x = layers.Dense(256, activation="relu")(x)
    x = layers.Dropout(0.4)(x)
    x = layers.Dense(128, activation="relu")(x)
    x = layers.Dropout(0.3)(x)
    outputs = layers.Dense(num_classes, activation="softmax")(x)

    model = models.Model(inputs, outputs, name=f"skin_disease_{base_model_name}")
    model.base_model = base_model  # keep a handle for fine-tuning later
    return model


def compile_head(model, learning_rate=config.LEARNING_RATE_HEAD):
    model.compile(
        optimizer=tf.keras.optimizers.Adam(learning_rate=learning_rate),
        loss="categorical_crossentropy",
        metrics=["accuracy", tf.keras.metrics.AUC(name="auc")],
    )
    return model


def unfreeze_for_fine_tuning(model, num_layers_to_unfreeze=40,
                              learning_rate=config.LEARNING_RATE_FINE_TUNE):
    """Unfreeze the top N layers of the base model and recompile with a
    much smaller learning rate for careful fine-tuning."""
    base_model = model.base_model
    base_model.trainable = True
    for layer in base_model.layers[:-num_layers_to_unfreeze]:
        layer.trainable = False

    model.compile(
        optimizer=tf.keras.optimizers.Adam(learning_rate=learning_rate),
        loss="categorical_crossentropy",
        metrics=["accuracy", tf.keras.metrics.AUC(name="auc")],
    )
    return model


if __name__ == "__main__":
    m = build_model()
    compile_head(m)
    m.summary()
