"""
app.py
------
Flask application entry point for the Product Sentiment Analyzer and
Review Dashboard.

Exposes a small REST API plus two server-rendered pages:
    GET  /                          -> URL submission page
    GET  /dashboard/<product_id>    -> Dashboard page for a scraped product

    POST /api/scrape                -> Scrape a new Flipkart product URL
    GET  /api/product/<product_id>  -> Fetch product + reviews + counts (JSON)
    GET  /api/export/csv/<product_id>  -> Download reviews as CSV
    GET  /api/export/pdf/<product_id>  -> Download reviews as PDF report
"""

from __future__ import annotations

import logging
import os

from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify, send_file, abort

from throttle import flask_limit
from sentiment.backend.database import get_db
from sentiment.backend.models import Product, Review
from sentiment.backend.scraper import scrape_flipkart_product, ScraperError
from sentiment.backend.sentiment import get_analyzer
from sentiment.backend.utils import (
    is_valid_flipkart_url,
    export_reviews_to_csv,
    export_reviews_to_pdf,
)

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = Flask(__name__, template_folder="templates", static_folder="static")
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")
app.config["JSON_SORT_KEYS"] = False


# -------------------------------------------------------------------------- #
# Page routes
# -------------------------------------------------------------------------- #
@app.route("/")
def index():
    """Landing page with the Flipkart URL submission form."""
    return render_template("index.html")


@app.route("/dashboard/<product_id>")
def dashboard(product_id: str):
    """Dashboard page that renders charts and the review table for a product."""
    return render_template("dashboard.html", product_id=product_id)


# -------------------------------------------------------------------------- #
# API routes
# -------------------------------------------------------------------------- #
@app.route("/api/scrape", methods=["POST"])
@flask_limit("scrape", 5, 600)          # expensive: 5 per 10 min per IP
def api_scrape():
    """
    Accept a Flipkart product URL, scrape product + review data, run
    sentiment analysis on every review, persist everything to MongoDB
    Atlas, and return the resulting product_id.
    """
    payload = request.get_json(silent=True) or {}
    url = (payload.get("url") or "").strip()

    if not url:
        return jsonify({"success": False, "error": "Please provide a product URL."}), 400
    if not is_valid_flipkart_url(url):
        return (
            jsonify(
                {
                    "success": False,
                    "error": "That does not look like a valid Flipkart product URL.",
                }
            ),
            400,
        )

    try:
        scraped = scrape_flipkart_product(url)
    except ScraperError as exc:
        logger.error("Scraper error: %s", exc)
        return jsonify({"success": False, "error": str(exc)}), 502
    except Exception as exc:  # noqa: BLE001 - convert any unexpected error to a safe response
        logger.exception("Unexpected scraping failure")
        return (
            jsonify(
                {
                    "success": False,
                    "error": "An unexpected error occurred while scraping. Please try again.",
                }
            ),
            500,
        )

    product_data = scraped.get("product", {})
    raw_reviews = scraped.get("reviews", [])

    if not raw_reviews:
        logger.warning("No reviews were scraped for URL: %s", url)
        return (
            jsonify(
                {
                    "success": False,
                    "error": "No written reviews could be extracted for this product. "
                    "The product may have only star ratings, or Flipkart blocked/changed "
                    "the page. A snapshot was saved in the debug_dumps folder.",
                }
            ),
            422,
        )

    product = Product(
        product_code=product_data.get("product_code", ""),
        url=url,
        name=product_data.get("name", "Unknown Product"),
        image=product_data.get("image", ""),
        price=product_data.get("price", "N/A"),
        rating=product_data.get("rating", "N/A"),
    )

    analyzer = get_analyzer()

    positive = negative = neutral = 0
    review_docs = []

    for raw in raw_reviews:
        result = analyzer.analyze(raw.get("review_text", ""))
        label = result["sentiment_label"]

        if label == "Positive":
            positive += 1
        elif label == "Negative":
            negative += 1
        else:
            neutral += 1

        review = Review(
            product_id=product.product_id,
            reviewer_name=raw.get("reviewer_name", "Anonymous"),
            review_title=raw.get("review_title", ""),
            review_text=raw.get("review_text", ""),
            review_rating=raw.get("review_rating", "N/A"),
            review_date=raw.get("review_date", "N/A"),
            cleaned_text=result["cleaned_text"],
            sentiment_label=label,
            sentiment_score=result["sentiment_score"],
        )
        review_docs.append(review.to_dict())

    product.total_reviews_scraped = len(review_docs)
    product.positive_count = positive
    product.negative_count = negative
    product.neutral_count = neutral

    try:
        db = get_db()
        db.upsert_product(product.to_dict())
        db.insert_reviews(review_docs)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Database error while saving scrape results")
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Failed to save results to the database. Check your "
                    "MongoDB Atlas connection settings.",
                }
            ),
            500,
        )

    return jsonify(
        {
            "success": True,
            "product_id": product.product_id,
            "total_reviews": product.total_reviews_scraped,
        }
    )


@app.route("/api/product/<product_id>", methods=["GET"])
@flask_limit("product", 60, 60)
def api_get_product(product_id: str):
    """Return the product document, its reviews, and sentiment counts."""
    try:
        db = get_db()
        product = db.get_product(product_id)
        if not product:
            return jsonify({"success": False, "error": "Product not found."}), 404

        reviews = db.get_reviews_for_product(product_id)
        counts = db.get_sentiment_counts(product_id)
    except Exception:  # noqa: BLE001
        logger.exception("Database error while fetching product")
        return jsonify({"success": False, "error": "Database error."}), 500

    return jsonify(
        {
            "success": True,
            "product": product,
            "reviews": reviews,
            "counts": counts,
        }
    )


@app.route("/api/export/csv/<product_id>", methods=["GET"])
@flask_limit("export", 20, 60)
def api_export_csv(product_id: str):
    """Download all reviews for a product as a CSV file."""
    try:
        db = get_db()
        product = db.get_product(product_id)
        if not product:
            abort(404, description="Product not found.")
        reviews = db.get_reviews_for_product(product_id)
    except Exception:  # noqa: BLE001
        logger.exception("Database error while exporting CSV")
        abort(500, description="Database error.")

    buffer = export_reviews_to_csv(reviews)
    filename = f"reviews_{product_id}.csv"
    return send_file(
        buffer,
        mimetype="text/csv",
        as_attachment=True,
        download_name=filename,
    )


@app.route("/api/export/pdf/<product_id>", methods=["GET"])
@flask_limit("export", 20, 60)
def api_export_pdf(product_id: str):
    """Download a PDF sentiment analysis report for a product."""
    try:
        db = get_db()
        product = db.get_product(product_id)
        if not product:
            abort(404, description="Product not found.")
        reviews = db.get_reviews_for_product(product_id)
    except Exception:  # noqa: BLE001
        logger.exception("Database error while exporting PDF")
        abort(500, description="Database error.")

    buffer = export_reviews_to_pdf(product, reviews)
    filename = f"report_{product_id}.pdf"
    return send_file(
        buffer,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )


# -------------------------------------------------------------------------- #
# Error handlers
# -------------------------------------------------------------------------- #
@app.errorhandler(404)
def handle_404(error):
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "Resource not found."}), 404
    return render_template("index.html"), 404


@app.errorhandler(500)
def handle_500(error):
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "Internal server error."}), 500
    return render_template("index.html"), 500
