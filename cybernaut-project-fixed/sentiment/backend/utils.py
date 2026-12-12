"""
utils.py
--------
Shared helper utilities used across the application:
    - Flipkart URL validation
    - Review text cleaning (for NLP)
    - CSV export
    - PDF export (report style, using reportlab)
"""

from __future__ import annotations

import io
import re
import logging
from typing import List, Dict
from urllib.parse import urlparse

import csv
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    SimpleDocTemplate,
    Table,
    TableStyle,
    Paragraph,
    Spacer,
    Image as RLImage,
)

logger = logging.getLogger(__name__)

# A reasonably permissive pattern that matches most Flipkart product/review
# URLs (flipkart.com). Flipkart product pages look like:
#   https://www.flipkart.com/<slug>/p/itm<hash>?pid=<PID>&lid=<LID>
# and review pages look like:
#   https://www.flipkart.com/<slug>/product-reviews/itm<hash>?pid=<PID>
FLIPKART_URL_PATTERN = re.compile(
    r"^https?://(www\.)?flipkart\.com/.*"
    r"(/p/|/product-reviews/|pid=)?.*$",
    re.IGNORECASE,
)

# Flipkart product IDs (PID) are 16-character alphanumeric tokens passed as a
# query parameter, e.g. ?pid=MOBFWBHHXXXXXXXX
PID_PATTERN = re.compile(r"[?&]pid=([A-Z0-9]{16})", re.IGNORECASE)

# Fallback: the "itm<hash>" identifier embedded in the URL path, used when a
# pid query parameter isn't present.
ITEM_ID_PATTERN = re.compile(r"/(itm[a-z0-9]+)", re.IGNORECASE)


def is_valid_flipkart_url(url: str) -> bool:
    """
    Validate that the supplied string is a syntactically correct URL that
    points to a Flipkart domain.

    Args:
        url: The URL string submitted by the user.

    Returns:
        True if the URL looks like a valid Flipkart product URL, else False.
    """
    if not url or not isinstance(url, str):
        return False

    url = url.strip()
    try:
        parsed = urlparse(url)
    except ValueError:
        return False

    if parsed.scheme not in ("http", "https"):
        return False

    if not parsed.netloc:
        return False

    if "flipkart." not in parsed.netloc.lower():
        return False

    return True


def extract_product_id(url: str) -> str:
    """
    Extract the Flipkart product identifier from a product URL.

    Tries the `pid` query parameter first (the canonical Flipkart product
    ID), and falls back to the `itm<hash>` path segment if no `pid` is
    present.

    Args:
        url: Flipkart product URL.

    Returns:
        The product identifier if found, otherwise an empty string.
    """
    match = PID_PATTERN.search(url)
    if match:
        return match.group(1)

    match = ITEM_ID_PATTERN.search(url)
    if match:
        return match.group(1)

    return ""


def clean_text(text: str) -> str:
    """
    Clean raw review text before feeding it to the sentiment analyzer.

    Steps performed:
        - Strip leading/trailing whitespace
        - Collapse multiple whitespace/newlines into a single space
        - Remove non-printable / control characters
        - Remove "The media could not be loaded" and other UI placeholders
        - Normalize unicode quotes

    Args:
        text: Raw review text scraped from the page.

    Returns:
        A cleaned string ready for NLP processing.
    """
    if not text:
        return ""

    text = text.replace("\u2018", "'").replace("\u2019", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')

    # Remove control / non-printable characters
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", text)

    # Collapse whitespace
    text = re.sub(r"\s+", " ", text)

    # Remove common Flipkart UI noise strings that sometimes leak into review text
    noise_patterns = [
        r"The media could not be loaded\.?",
        r"READ MORE\s*$",
        r"Certified Buyer.*$",
        r"^\d+\s+people found this helpful",
    ]
    for pattern in noise_patterns:
        text = re.sub(pattern, "", text, flags=re.IGNORECASE)

    return text.strip()


CSV_COLUMNS = [
    "reviewer_name", "review_title", "review_text", "review_rating",
    "review_date", "sentiment_label", "sentiment_score",
]


def export_reviews_to_csv(reviews: List[Dict]) -> io.BytesIO:
    """Export review dicts to an in-memory CSV (UTF-8)."""
    text = io.StringIO()
    writer = csv.DictWriter(text, fieldnames=CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(reviews)
    buffer = io.BytesIO(text.getvalue().encode("utf-8"))
    buffer.seek(0)
    return buffer


def export_reviews_to_pdf(product: Dict, reviews: List[Dict]) -> io.BytesIO:
    """
    Generate a PDF report summarizing the product and its analyzed reviews.

    Args:
        product: Dictionary containing product metadata and sentiment counts.
        reviews: List of review dictionaries.

    Returns:
        A BytesIO buffer containing the PDF bytes, positioned at offset 0.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TitleStyle", parent=styles["Title"], fontSize=18, spaceAfter=10
    )
    heading_style = styles["Heading2"]
    normal_style = ParagraphStyle(
        "NormalWrap", parent=styles["Normal"], fontSize=9, leading=12
    )

    elements = []

    elements.append(Paragraph("Product Sentiment Analysis Report", title_style))
    elements.append(Spacer(1, 0.3 * cm))

    elements.append(Paragraph(f"Product: {product.get('name', 'N/A')}", heading_style))
    meta_table_data = [
        ["Price", product.get("price", "N/A")],
        ["Rating", product.get("rating", "N/A")],
        ["Reviews Analyzed", str(product.get("total_reviews_scraped", 0))],
        ["Positive", str(product.get("positive_count", 0))],
        ["Negative", str(product.get("negative_count", 0))],
        ["Neutral", str(product.get("neutral_count", 0))],
    ]
    meta_table = Table(meta_table_data, colWidths=[5 * cm, 10 * cm])
    meta_table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f0f0f0")),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    elements.append(meta_table)
    elements.append(Spacer(1, 0.5 * cm))

    elements.append(Paragraph("Reviews", heading_style))
    table_data = [["Reviewer", "Title", "Rating", "Sentiment", "Date"]]
    for r in reviews:
        table_data.append(
            [
                Paragraph(str(r.get("reviewer_name", ""))[:30], normal_style),
                Paragraph(str(r.get("review_title", ""))[:40], normal_style),
                str(r.get("review_rating", "")),
                str(r.get("sentiment_label", "")),
                str(r.get("review_date", "")),
            ]
        )

    review_table = Table(
        table_data, colWidths=[3.5 * cm, 5.5 * cm, 2 * cm, 2.5 * cm, 3.5 * cm], repeatRows=1
    )
    review_table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2874F0")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f7f7f7")]),
            ]
        )
    )
    elements.append(review_table)

    doc.build(elements)
    buffer.seek(0)
    return buffer
