"""
sentiment.py
------------
NLP sentiment analysis engine built on NLTK's VADER
(Valence Aware Dictionary and sEntiment Reasoner).

VADER is well suited for short, informal text such as product reviews
because it accounts for punctuation emphasis, capitalization, degree
modifiers ("very good"), and emoticons/emoji.
"""

from __future__ import annotations

import logging
from typing import Dict

import os

import nltk
from nltk.sentiment.vader import SentimentIntensityAnalyzer

from sentiment.backend.utils import clean_text

logger = logging.getLogger(__name__)

nltk.data.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "nltk_data"))


def ensure_vader_lexicon() -> None:
    """
    Ensure the VADER lexicon is available locally, downloading it if needed.
    This is safe to call multiple times; NLTK will skip re-downloading if
    the resource already exists.
    """
    try:
        nltk.data.find("sentiment/vader_lexicon.zip")
    except LookupError:
        logger.info("Downloading NLTK VADER lexicon ...")
        nltk.download("vader_lexicon", quiet=True)


class SentimentAnalyzer:
    """Wraps NLTK's VADER SentimentIntensityAnalyzer with classification logic."""

    # Standard VADER thresholds recommended by the library authors.
    POSITIVE_THRESHOLD = 0.05
    NEGATIVE_THRESHOLD = -0.05

    def __init__(self) -> None:
        ensure_vader_lexicon()
        self._analyzer = SentimentIntensityAnalyzer()

    def analyze(self, text: str) -> Dict[str, object]:
        """
        Run sentiment analysis on a single piece of text.

        Args:
            text: Raw review text.

        Returns:
            A dict containing:
                cleaned_text     -> the cleaned text that was analyzed
                sentiment_label  -> "Positive" | "Negative" | "Neutral"
                sentiment_score  -> VADER compound score (-1.0 to 1.0)
                scores           -> full VADER score breakdown (neg/neu/pos/compound)
        """
        cleaned = clean_text(text)

        if not cleaned:
            return {
                "cleaned_text": "",
                "sentiment_label": "Neutral",
                "sentiment_score": 0.0,
                "scores": {"neg": 0.0, "neu": 1.0, "pos": 0.0, "compound": 0.0},
            }

        scores = self._analyzer.polarity_scores(cleaned)
        compound = scores["compound"]

        if compound >= self.POSITIVE_THRESHOLD:
            label = "Positive"
        elif compound <= self.NEGATIVE_THRESHOLD:
            label = "Negative"
        else:
            label = "Neutral"

        return {
            "cleaned_text": cleaned,
            "sentiment_label": label,
            "sentiment_score": round(compound, 4),
            "scores": scores,
        }

    def analyze_batch(self, texts: list) -> list:
        """Analyze a list of raw texts, returning a list of result dicts."""
        return [self.analyze(t) for t in texts]


# Module-level singleton so the (relatively expensive) lexicon load only
# happens once per process.
_analyzer_instance: SentimentAnalyzer | None = None


def get_analyzer() -> SentimentAnalyzer:
    """Return a shared SentimentAnalyzer instance (lazy singleton)."""
    global _analyzer_instance
    if _analyzer_instance is None:
        _analyzer_instance = SentimentAnalyzer()
    return _analyzer_instance
