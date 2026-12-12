"""
models.py
---------
Defines the data models (schemas) used throughout the application.

These models describe the shape of the documents stored in MongoDB Atlas
and provide convenient (de)serialization helpers so the rest of the
codebase never has to manually build/parse dictionaries.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional


def generate_id() -> str:
    """Generate a unique, URL-safe identifier."""
    return uuid.uuid4().hex


@dataclass
class Product:
    """Represents a scraped Flipkart product."""

    product_id: str = field(default_factory=generate_id)
    product_code: Optional[str] = None
    url: str = ""
    name: str = "Unknown Product"
    image: str = ""
    price: str = "N/A"
    rating: str = "N/A"
    total_reviews_scraped: int = 0
    positive_count: int = 0
    negative_count: int = 0
    neutral_count: int = 0
    created_at: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["created_at"] = self.created_at.isoformat()
        return data

    @staticmethod
    def from_dict(data: dict) -> "Product":
        data = dict(data)
        data.pop("_id", None)
        created_at = data.get("created_at")
        if isinstance(created_at, str):
            try:
                data["created_at"] = datetime.fromisoformat(created_at)
            except ValueError:
                data["created_at"] = datetime.utcnow()
        return Product(**data)


@dataclass
class Review:
    """Represents a single product review along with its sentiment result."""

    review_id: str = field(default_factory=generate_id)
    product_id: str = ""
    reviewer_name: str = "Anonymous"
    review_title: str = ""
    review_text: str = ""
    review_rating: str = "N/A"
    review_date: str = "N/A"
    cleaned_text: str = ""
    sentiment_label: str = "Neutral"
    sentiment_score: float = 0.0
    created_at: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["created_at"] = self.created_at.isoformat()
        return data

    @staticmethod
    def from_dict(data: dict) -> "Review":
        data = dict(data)
        data.pop("_id", None)
        created_at = data.get("created_at")
        if isinstance(created_at, str):
            try:
                data["created_at"] = datetime.fromisoformat(created_at)
            except ValueError:
                data["created_at"] = datetime.utcnow()
        return Review(**data)
