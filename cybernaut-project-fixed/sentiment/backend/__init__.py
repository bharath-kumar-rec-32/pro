"""
Backend package for Product Sentiment Analyzer and Review Dashboard.

Contains the modular components of the application:
    - scraper.py    : Selenium-based Flipkart product/review scraper
    - sentiment.py  : NLTK VADER based sentiment analysis engine
    - database.py   : MongoDB Atlas (PyMongo) data access layer
    - models.py     : Data models / schemas for Product and Review
    - utils.py      : Shared helper utilities (validation, cleaning, export)
"""

__all__ = ["scraper", "sentiment", "database", "models", "utils"]
