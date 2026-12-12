"""
database.py
-----------
MongoDB Atlas data access layer built on PyMongo.

Collections
-----------
products : one document per scraped product
reviews  : one document per review, linked to a product via `product_id`

This module centralizes all database I/O so the rest of the application
(app.py, scraper.py) never talks to PyMongo directly.
"""

from __future__ import annotations

import logging
import os
from typing import Dict, List, Optional

from pymongo import MongoClient, ASCENDING, DESCENDING
from pymongo.collection import Collection
from pymongo.errors import ConnectionFailure, PyMongoError

logger = logging.getLogger(__name__)


class Database:
    """Thin wrapper around the MongoDB Atlas client for this application."""

    def __init__(self, uri: Optional[str] = None, db_name: Optional[str] = None) -> None:
        self.uri = uri or os.environ.get("MONGO_URI", "")
        self.db_name = db_name or os.environ.get("MONGO_DB_NAME", "sentiment_dashboard")

        if not self.uri:
            raise ValueError(
                "MONGO_URI is not set. Please configure it in your .env file."
            )

        self.client: MongoClient = MongoClient(self.uri, serverSelectionTimeoutMS=8000)
        self.db = self.client[self.db_name]
        self.products: Collection = self.db["products"]
        self.reviews: Collection = self.db["reviews"]

        self._ensure_indexes()
        self._verify_connection()

    def _verify_connection(self) -> None:
        try:
            self.client.admin.command("ping")
            logger.info("Connected to MongoDB Atlas database '%s'.", self.db_name)
        except ConnectionFailure as exc:
            logger.error("Could not connect to MongoDB Atlas: %s", exc)
            raise

    def _ensure_indexes(self) -> None:
        """Create indexes used to speed up lookups and enforce uniqueness."""
        self.products.create_index([("product_id", ASCENDING)], unique=True)
        self.reviews.create_index([("review_id", ASCENDING)], unique=True)
        self.reviews.create_index([("product_id", ASCENDING)])
        self.reviews.create_index([("sentiment_label", ASCENDING)])
        self.reviews.create_index([("review_date", DESCENDING)])

    # ------------------------------------------------------------------ #
    # Product operations
    # ------------------------------------------------------------------ #
    def upsert_product(self, product_dict: Dict) -> str:
        """Insert or update a product document. Returns the product_id."""
        product_id = product_dict["product_id"]
        self.products.update_one(
            {"product_id": product_id}, {"$set": product_dict}, upsert=True
        )
        return product_id

    def get_product(self, product_id: str) -> Optional[Dict]:
        return self.products.find_one({"product_id": product_id}, {"_id": 0})

    def list_products(self, limit: int = 50) -> List[Dict]:
        cursor = self.products.find({}, {"_id": 0}).sort("created_at", DESCENDING).limit(limit)
        return list(cursor)

    def update_product_counts(
        self, product_id: str, positive: int, negative: int, neutral: int, total: int
    ) -> None:
        self.products.update_one(
            {"product_id": product_id},
            {
                "$set": {
                    "positive_count": positive,
                    "negative_count": negative,
                    "neutral_count": neutral,
                    "total_reviews_scraped": total,
                }
            },
        )

    # ------------------------------------------------------------------ #
    # Review operations
    # ------------------------------------------------------------------ #
    def insert_reviews(self, review_dicts: List[Dict]) -> int:
        """Bulk insert review documents. Returns number of inserted docs."""
        if not review_dicts:
            return 0
        try:
            result = self.reviews.insert_many(review_dicts, ordered=False)
            return len(result.inserted_ids)
        except PyMongoError as exc:
            logger.warning("Some reviews may not have inserted cleanly: %s", exc)
            return 0

    def get_reviews_for_product(self, product_id: str) -> List[Dict]:
        cursor = self.reviews.find({"product_id": product_id}, {"_id": 0}).sort(
            "created_at", DESCENDING
        )
        return list(cursor)

    def delete_product_and_reviews(self, product_id: str) -> None:
        self.reviews.delete_many({"product_id": product_id})
        self.products.delete_one({"product_id": product_id})

    def get_sentiment_counts(self, product_id: str) -> Dict[str, int]:
        pipeline = [
            {"$match": {"product_id": product_id}},
            {"$group": {"_id": "$sentiment_label", "count": {"$sum": 1}}},
        ]
        counts = {"Positive": 0, "Negative": 0, "Neutral": 0}
        for doc in self.reviews.aggregate(pipeline):
            if doc["_id"] in counts:
                counts[doc["_id"]] = doc["count"]
        return counts


# ---------------------------------------------------------------------- #
# Module-level singleton accessor
# ---------------------------------------------------------------------- #
_db_instance: Optional[Database] = None


def get_db() -> Database:
    """Return a shared Database instance (lazy singleton)."""
    global _db_instance
    if _db_instance is None:
        _db_instance = Database()
    return _db_instance
