from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

from selenium import webdriver
from selenium.common.exceptions import (
    NoSuchElementException,
    TimeoutException,
    WebDriverException,
    StaleElementReferenceException,
)
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from sentiment.backend.utils import extract_product_id

logger = logging.getLogger(__name__)

MAX_REVIEWS = 100
REVIEWS_PER_PAGE = 10
PAGE_LOAD_TIMEOUT = 20
ELEMENT_WAIT_TIMEOUT = 30

# Small, bounded pause between paginated review requests only (politeness,
# not used for waiting on rendering). Kept deliberately short.
PAGE_TRANSITION_DELAY = 1.5

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# When product/review scraping comes up empty, we dump the page's HTML and a
# screenshot here so it's easy to see what Selenium actually loaded (e.g. a
# bot-check interstitial vs. the real product page) without needing to
# reproduce the issue live.
DEBUG_DUMP_DIR = "/tmp/debug_dumps" if os.environ.get("VERCEL") else "debug_dumps"  # Vercel is read-only except /tmp
REVIEW_MARKERS = ["Verified Purchase", "Certified Buyer", "Helpful for"]


def _dump_debug_snapshot(driver, label: str) -> None:
    """Save the current page's HTML + a screenshot for troubleshooting."""
    try:
        os.makedirs(DEBUG_DUMP_DIR, exist_ok=True)
        html_path = os.path.join(DEBUG_DUMP_DIR, f"{label}.html")
        png_path = os.path.join(DEBUG_DUMP_DIR, f"{label}.png")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(driver.page_source)
        driver.save_screenshot(png_path)
        logger.info("Saved debug snapshot: %s / %s", html_path, png_path)
    except Exception as exc:  # noqa: BLE001 - debug helper must never crash the scrape
        logger.warning("Could not save debug snapshot for %s: %s", label, exc)


class ScraperError(Exception):
    """Raised when the scraper cannot complete a scrape for a known reason."""


class FlipkartScraper:
    """Encapsulates a headless-Chrome Selenium session for scraping Flipkart.

    Note: Flipkart's page markup and CSS class names change fairly often
    (the class names are largely auto-generated/obfuscated), so the
    selectors below are kept in prioritized fallback lists. If scraping
    stops working, the first thing to check is whether Flipkart has
    changed the class names for the elements referenced here.
    """

    def __init__(self, headless: bool = True) -> None:
        self.headless = headless
        self.driver: Any = None  # selenium WebDriver (Chrome or Remote)

    # ------------------------------------------------------------------ #
    # Driver lifecycle
    # ------------------------------------------------------------------ #
    def _build_driver(self) -> Any:
        options = Options()
        if self.headless:
            options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--window-size=1920,1080")
        options.add_argument(f"user-agent={USER_AGENT}")
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option("useAutomationExtension", False)

        remote_url = os.environ.get("SELENIUM_REMOTE_URL", "").strip()
        try:
            if remote_url:
                # Hosted/serverless deployments (e.g. Vercel) cannot run Chrome,
                # so connect to a remote Selenium hub instead.
                driver = webdriver.Remote(command_executor=remote_url, options=options)
            else:
                from webdriver_manager.chrome import ChromeDriverManager
                service = Service(ChromeDriverManager().install())
                driver = webdriver.Chrome(service=service, options=options)
        except WebDriverException as exc:
            logger.error("Failed to start Chrome WebDriver: %s", exc)
            raise ScraperError(
                "Could not start the Chrome browser driver. Install Google "
                "Chrome locally, or set SELENIUM_REMOTE_URL to a Selenium hub."
            ) from exc

        driver.set_page_load_timeout(PAGE_LOAD_TIMEOUT)
        # Reduce navigator.webdriver fingerprint
        try:
            if not hasattr(driver, "execute_cdp_cmd"):
                raise WebDriverException("CDP not available on remote driver")
            driver.execute_cdp_cmd(
                "Page.addScriptToEvaluateOnNewDocument",
                {
                    "source": """
                        Object.defineProperty(navigator, 'webdriver', {get: () => undefined})
                    """
                },
            )
        except WebDriverException:
            pass  # Non-fatal; continue without the fingerprint patch.

        return driver

    def __enter__(self) -> "FlipkartScraper":
        self.driver = self._build_driver()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def close(self) -> None:
        if self.driver is not None:
            try:
                self.driver.quit()
            except WebDriverException:
                pass
            finally:
                self.driver = None

    def scrape_product(self, url: str) -> Dict:
        if self.driver is None:
            self.driver = self._build_driver()
        url = self._clean_url(url)

        product_info = self._scrape_product_details(url)
        reviews = self._scrape_reviews(url, product_info)

        return {"product": product_info, "reviews": reviews}

    def _wait_for_body(self) -> None:
        WebDriverWait(self.driver, ELEMENT_WAIT_TIMEOUT).until(
            EC.presence_of_element_located((By.TAG_NAME, "body"))
        )

    def _dismiss_login_popup(self) -> None:
        """Flipkart shows a login modal on most page loads; close it if present."""
        try:
            close_btn = WebDriverWait(self.driver, 5).until(
                EC.presence_of_element_located(
                    (By.CSS_SELECTOR, "button._2KpZ6l._2doB4z")
                )
            )
            close_btn.click()
        except (TimeoutException, NoSuchElementException, WebDriverException):
            pass  # Popup not shown this time; nothing to do.

    def _extract_from_json_ld(self) -> Dict:
        """
        Try to pull product info from a JSON-LD <script type="application/
        ld+json"> block. E-commerce sites embed this structured data for
        Google Shopping/search, so it tends to be far more stable than
        CSS class names, which are auto-generated and change often.
        """
        result: Dict = {}
        try:
            scripts = self.driver.find_elements(
                By.CSS_SELECTOR, "script[type='application/ld+json']"
            )
        except WebDriverException:
            return result

        for script in scripts:
            raw = script.get_attribute("innerHTML") or ""
            if not raw.strip():
                continue
            try:
                data = json.loads(raw)
            except (json.JSONDecodeError, ValueError):
                continue

            candidates = data if isinstance(data, list) else [data]
            for entry in candidates:
                if not isinstance(entry, dict):
                    continue
                entry_type = entry.get("@type", "")
                if entry_type != "Product":
                    continue

                if entry.get("name"):
                    result["name"] = entry["name"]

                image = entry.get("image")
                if isinstance(image, list) and image:
                    result["image"] = image[0]
                elif isinstance(image, str) and image:
                    result["image"] = image

                offers = entry.get("offers")
                if isinstance(offers, list) and offers:
                    offers = offers[0]
                if isinstance(offers, dict) and offers.get("price"):
                    result["price"] = str(offers["price"])

                agg_rating = entry.get("aggregateRating")
                if isinstance(agg_rating, dict) and agg_rating.get("ratingValue"):
                    result["rating"] = str(agg_rating["ratingValue"])

                if result:
                    return result

        return result

    def _extract_from_meta_tags(self) -> Dict:
        """Fall back to Open Graph / meta tags, which are also SEO-stable."""
        result: Dict = {}
        meta_map = {
            "name": ["meta[property='og:title']", "meta[name='title']"],
            "image": ["meta[property='og:image']"],
            "price": [
                "meta[property='product:price:amount']",
                "meta[itemprop='price']",
            ],
        }
        for field_name, selectors in meta_map.items():
            for selector in selectors:
                try:
                    el = self.driver.find_element(By.CSS_SELECTOR, selector)
                    content = el.get_attribute("content")
                    if content:
                        result[field_name] = content.strip()
                        break
                except NoSuchElementException:
                    continue
        return result

    def _scrape_product_details(self, url: str) -> Dict:
        info = {
            "product_code": extract_product_id(url),
            "url": url,
            "name": "Unknown Product",
            "image": "",
            "price": "N/A",
            "rating": "N/A",
        }

        try:
            self.driver.get(url)
            self._wait_for_body()
        except TimeoutException as exc:
            raise ScraperError(
                "The product page took too long to load. Please try again."
            ) from exc
        except WebDriverException as exc:
            raise ScraperError(f"Failed to open the product page: {exc}") from exc

        self._check_for_blocking()
        self._dismiss_login_popup()

        # Preferred path: structured data (JSON-LD), which is stable across
        # Flipkart's frequent CSS class churn.
        structured = self._extract_from_json_ld()
        if not structured.get("name"):
            structured.update(
                {k: v for k, v in self._extract_from_meta_tags().items() if k not in structured}
            )

        for key in ("name", "image", "price", "rating"):
            if structured.get(key):
                info[key] = structured[key]

        # Last-resort fallback: guess at CSS selectors directly. These are
        # the most likely to break when Flipkart changes their markup, so
        # only used if structured data didn't have the field.
        if info["name"] == "Unknown Product":
            title_selectors = [
                "span.VU-ZEz",
                "span.B_NuCI",
                "h1.yhB1nd span.B_NuCI",
                "h1 span",
            ]
            for selector in title_selectors:
                try:
                    title_el = WebDriverWait(self.driver, 10).until(
                        EC.presence_of_element_located((By.CSS_SELECTOR, selector))
                    )
                    text = title_el.text.strip()
                    if text:
                        info["name"] = text
                        break
                except (TimeoutException, NoSuchElementException):
                    continue
            else:
                logger.warning("Could not locate product title for %s", url)
                _dump_debug_snapshot(self.driver, "product_page")

        if not info["image"]:
            image_selectors = [
                "img.DByuf4",
                "img._396cs4",
                "img._2r_T1I",
                "div._3nMexc img",
            ]
            for selector in image_selectors:
                try:
                    img_el = self.driver.find_element(By.CSS_SELECTOR, selector)
                    src = img_el.get_attribute("src") or ""
                    if src:
                        info["image"] = src
                        break
                except NoSuchElementException:
                    continue

        if info["price"] == "N/A":
            price_selectors = [
                "div.Nx9bqj.CxhGGd",
                "div._30jeq3._16Jk6d",
                "div._30jeq3",
            ]
            for selector in price_selectors:
                try:
                    price_el = self.driver.find_element(By.CSS_SELECTOR, selector)
                    text = price_el.text.strip()
                    if text:
                        info["price"] = text
                        break
                except NoSuchElementException:
                    continue

        if info["rating"] == "N/A":
            rating_selectors = [
                "div.XQDdHH",
                "div._3LWZlK",
                "div._3ZmMDF span",
            ]
            for selector in rating_selectors:
                try:
                    rating_el = self.driver.find_element(By.CSS_SELECTOR, selector)
                    text = rating_el.text.strip()
                    match = re.search(r"[\d.]+", text)
                    if match:
                        info["rating"] = match.group(0)
                        break
                except NoSuchElementException:
                    continue

        return info

    def _check_for_blocking(self) -> None:
        """Detect common Flipkart bot-check / block pages and raise a clear error."""
        try:
            page_source = self.driver.page_source.lower()
        except WebDriverException:
            return

        blocking_markers = [
            "access denied",
            "are you a human",
            "unusual traffic",
            "captcha",
        ]
        if any(marker in page_source for marker in blocking_markers):
            raise ScraperError(
                "Flipkart presented a bot-verification page and blocked "
                "automated access. Please try again later, use a different "
                "network, or reduce request frequency."
            )

    def _build_review_page_url(
        self, product_url: str, product_info: Dict, page_number: int
    ) -> str:
        """
        Build a Flipkart review-listing URL for the given page number.

        Flipkart review pages replace the "/p/" segment of the product URL
        with "/product-reviews/" and keep the same pid, e.g.:
            https://www.flipkart.com/<slug>/p/itmXXXX?pid=YYYY
            -> https://www.flipkart.com/<slug>/product-reviews/itmXXXX?pid=YYYY&page=2
        """
        base_url = product_url.split("?")[0]
        if "/p/" in base_url:
            base_url = base_url.replace("/p/", "/product-reviews/")
        else:
            base_url = urljoin(product_url, "/product-reviews/")

        pid = product_info.get("product_code", "")
        query = f"pid={pid}&" if pid else ""
        return f"{base_url}?{query}page={page_number}"

    def _scroll_page(self) -> None:
        """Scroll down so lazily-rendered review cards load."""
        try:
            for _ in range(4):
                self.driver.execute_script("window.scrollBy(0, document.body.scrollHeight / 3);")
                time.sleep(0.6)
            self.driver.execute_script("window.scrollTo(0, 0);")
        except WebDriverException:
            pass

    def _find_cards_by_text(self):
        """Layout-independent fallback.

        A review card is the LARGEST element that contains exactly one
        "Verified Purchase" / "Certified Buyer" footer (its parent holds two
        or more). This avoids relying on any CSS class names.
        """
        script = r"""
        const re = /Verified Purchase|Certified Buyer/g;
        const n = el => ((el.innerText || '').match(re) || []).length;
        const out = [];
        for (const el of document.querySelectorAll('div, li, article, section')) {
          const t = el.innerText || '';
          if (t.length < 30 || t.length > 3000) continue;
          if (n(el) !== 1) continue;
          const parent = el.parentElement;
          if (parent && n(parent) === 1 && (parent.innerText || '').length <= 3000) continue;
          out.push(el);
        }
        return out;
        """
        try:
            return self.driver.execute_script(script) or []
        except WebDriverException as exc:
            logger.warning("Text-based review lookup failed: %s", exc)
            return []

    def _log_page_diagnostics(self) -> None:
        """Log what Chrome actually sees, to make failures debuggable."""
        try:
            body = self.driver.execute_script("return document.body.innerText || ''") or ""
            snippet = " | ".join(ln.strip() for ln in body.splitlines() if ln.strip())[:700]
            logger.warning(
                "Review page diagnostics -> url=%s title=%r body=%s",
                self.driver.current_url, self.driver.title, snippet,
            )
        except WebDriverException:
            pass

    @staticmethod
    def _clean_url(url: str) -> str:
        """Strip tracking params; keep only ?pid=... (what Flipkart needs)."""
        from urllib.parse import parse_qs, urlparse
        parsed = urlparse(url.strip())
        pid = parse_qs(parsed.query).get("pid", [""])[0]
        base = f"{parsed.scheme or 'https'}://{parsed.netloc}{parsed.path}"
        return f"{base}?pid={pid}" if pid else base

    def _scrape_reviews(self, product_url: str, product_info: Dict) -> List[Dict]:
        reviews: List[Dict] = []
        page_number = 1
        max_pages = (MAX_REVIEWS // REVIEWS_PER_PAGE) + 2

        while len(reviews) < MAX_REVIEWS and page_number <= max_pages:
            review_url = self._build_review_page_url(product_url, product_info, page_number)

            try:
                self.driver.get(review_url)
                self._wait_for_body()
                WebDriverWait(self.driver, 30).until(
                    lambda d: d.execute_script("return document.readyState") == "complete"
                )
            except TimeoutException:
                logger.warning("Review page %s timed out, stopping pagination.", page_number)
                break
            except WebDriverException as exc:
                logger.warning("Error loading review page %s: %s", page_number, exc)
                break

            try:
                self._check_for_blocking()
            except ScraperError:
                logger.warning("Blocked while fetching review page %s.", page_number)
                break

            self._dismiss_login_popup()

            # Flipkart's current frontend uses machine-generated/hashed CSS
            # classes (e.g. "css-g5y9jx", "r-13awgt0") that can change on any
            # redeploy, so we anchor on the review card's inline layout style
            # instead, which has proven more stable, and additionally filter
            # to only elements whose text actually looks like a review card.
            self._scroll_page()
            candidates = self.driver.find_elements(
                By.CSS_SELECTOR,
                "div[style*='padding-left: 16px'][style*='padding-top: 16px']"
                "[style*='padding-bottom: 16px']",
            )
            review_elements = [
                el
                for el in candidates
                if el.text and any(m in el.text for m in REVIEW_MARKERS)
            ]
            if not review_elements:
                # Layout changed: find review cards by their text markers instead.
                review_elements = self._find_cards_by_text()

            if not review_elements:
                logger.info(
                    "No more reviews found at page %s (stopping pagination).", page_number
                )
                _dump_debug_snapshot(self.driver, f"review_page_{page_number}")
                self._log_page_diagnostics()
                break

            page_reviews = []
            seen_signatures = {r["review_text"] + r["reviewer_name"] for r in reviews}
            for el in review_elements:
                parsed = self._parse_review_element(el)
                if not parsed:
                    continue
                signature = parsed["review_text"] + parsed["reviewer_name"]
                if signature in seen_signatures:
                    continue  # Flipkart may re-render the same reviews if ?page=N isn't honored.
                seen_signatures.add(signature)
                page_reviews.append(parsed)

            if not page_reviews:
                # Either genuinely out of reviews, or Flipkart's new frontend
                # doesn't support ?page=N URL pagination and just re-rendered
                # the same first page again. Either way, stop here.
                logger.info(
                    "No new reviews found at page %s; stopping pagination.", page_number
                )
                break

            reviews.extend(page_reviews)
            page_number += 1

            # Small, bounded politeness delay between page loads only.
            time.sleep(PAGE_TRANSITION_DELAY)

        return reviews[:MAX_REVIEWS]

    def _parse_review_element(self, el) -> Optional[Dict]:
        """
        Parse a single review card by reading its rendered visible text
        (Selenium's `.text`) and pattern-matching known Flipkart review
        card fields, rather than relying on hashed CSS class names that
        change across Flipkart deployments.

        A typical card's visible text looks like:
            5.0
            •
            Excellent
            Review for: Color Mist Blue • Storage 256 GB
            😍😍 awesome phone 😎😎
            Navneet Tiwari, Nagpur
            Helpful for 17
            Verified Purchase · 27 days ago
        """
        try:
            raw_text = el.text.strip()
            if not raw_text:
                return None
            lines = [ln.strip() for ln in raw_text.split("\n") if ln.strip()]

            review_rating = "N/A"
            for ln in lines:
                if re.fullmatch(r"\d(\.\d)?", ln):
                    review_rating = ln
                    break

            # Title: first non-bullet, non-rating, non-"Review for:" line.
            review_title = ""
            title_idx = None
            for i, ln in enumerate(lines):
                if ln == "•" or re.fullmatch(r"\d(\.\d)?", ln):
                    continue
                if ln.startswith("Review for:"):
                    continue
                review_title = ln
                title_idx = i
                break

            # Review body: next substantial line after the title that isn't
            # metadata (reviewer/helpful/verified/date/"more" button text).
            review_text = ""
            if title_idx is not None:
                for ln in lines[title_idx + 1 :]:
                    if ln.startswith("Review for:"):
                        continue
                    if ln.startswith(("Helpful for", "Verified Purchase", "Certified Buyer")):
                        break
                    if ln.lower() in ("more", "read more"):
                        continue
                    review_text = ln
                    break

            # Reviewer name + location: a line containing a comma that isn't
            # the "Review for: <variant>" line and isn't metadata.
            reviewer_name = "Anonymous"
            footer_idx = next(
                (i for i, ln in enumerate(lines)
                 if ln.startswith(("Helpful for", "Verified Purchase", "Certified Buyer"))),
                None,
            )
            if footer_idx and footer_idx >= 1 and lines[footer_idx - 1] not in (review_text, review_title):
                reviewer_name = lines[footer_idx - 1]
            for ln in ([] if reviewer_name != "Anonymous" else lines):
                if (
                    "," in ln
                    and not ln.startswith("Review for:")
                    and "Verified Purchase" not in ln
                    and "Helpful for" not in ln
                    and ln != review_title
                ):
                    reviewer_name = ln
                    break

            # Date: the "Verified Purchase · <date>" line, if present.
            review_date = "N/A"
            for ln in lines:
                if "Verified Purchase" in ln or "Certified Buyer" in ln:
                    parts = ln.split("\u00b7")  # middle-dot separator
                    if len(parts) > 1:
                        review_date = parts[-1].strip()
                    break

            if not review_text and not review_title:
                return None

            return {
                "reviewer_name": reviewer_name,
                "review_title": review_title,
                "review_text": review_text or review_title,
                "review_rating": review_rating,
                "review_date": review_date,
            }
        except StaleElementReferenceException:
            return None
        except WebDriverException as exc:
            logger.warning("Failed to parse a review element: %s", exc)
            return None


def scrape_flipkart_product(url: str) -> Dict:
    # Set SCRAPER_HEADLESS=False in .env to watch the browser live while
    # debugging selector/blocking issues.
    headless = os.environ.get("SCRAPER_HEADLESS", "true").strip().lower() != "false"
    with FlipkartScraper(headless=headless) as scraper:
        return scraper.scrape_product(url)