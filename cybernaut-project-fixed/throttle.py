"""Shared rate limiter (fixed window, per client IP).

Backend: MongoDB (shared across serverless instances) with automatic fallback
to in-process memory if Mongo is unreachable or MONGO_URI is unset.
Set RATE_LIMIT_ENABLED=0 to switch it off.
"""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta, timezone
from functools import wraps

_lock = threading.Lock()
_mem: dict[str, tuple[int, int]] = {}   # key -> (bucket, count)
_coll = None
_coll_failed = False


def _enabled() -> bool:
    return os.environ.get("RATE_LIMIT_ENABLED", "1") != "0"


def _collection():
    global _coll, _coll_failed
    if _coll is not None or _coll_failed:
        return _coll
    uri = os.environ.get("MONGO_URI", "")
    if not uri:
        _coll_failed = True
        return None
    try:
        from pymongo import MongoClient
        client = MongoClient(uri, serverSelectionTimeoutMS=2000)
        coll = client[os.environ.get("MONGO_DB_NAME", "sentiment_dashboard")]["rate_limits"]
        coll.create_index("expireAt", expireAfterSeconds=0)
        _coll = coll
    except Exception:  # noqa: BLE001
        _coll_failed = True
    return _coll


def client_ip(headers, remote_addr: str | None) -> str:
    fwd = headers.get("X-Forwarded-For", "")
    return fwd.split(",")[0].strip() if fwd else (remote_addr or "unknown")


def check(name: str, ip: str, limit: int, window: int) -> tuple[bool, int]:
    """Count one hit. Returns (allowed, retry_after_seconds)."""
    if not _enabled():
        return True, 0
    now = time.time()
    bucket = int(now // window)
    retry = int((bucket + 1) * window - now) + 1
    key = f"{name}:{ip}"

    coll = _collection()
    if coll is not None:
        try:
            doc = coll.find_one_and_update(
                {"_id": f"{key}:{bucket}"},
                {"$inc": {"count": 1},
                 "$setOnInsert": {"expireAt": datetime.now(timezone.utc) + timedelta(seconds=window * 2)}},
                upsert=True, return_document=True,
            )
            return doc["count"] <= limit, retry
        except Exception:  # noqa: BLE001 - fall back to memory
            pass

    with _lock:
        if len(_mem) > 5000:
            _mem.clear()
        b, c = _mem.get(key, (bucket, 0))
        c = c + 1 if b == bucket else 1
        _mem[key] = (bucket, c)
        return c <= limit, retry


# ----------------------------- Flask ---------------------------------- #
def flask_limit(name: str, limit: int, window: int):
    """Decorator for Flask views. Returns JSON 429 for /api/ paths, else text."""
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            from flask import jsonify, make_response, request
            ok, retry = check(name, client_ip(request.headers, request.remote_addr), limit, window)
            if ok:
                return fn(*args, **kwargs)
            msg = f"Too many requests. Try again in {retry}s."
            if "/api/" in request.path:
                resp = jsonify({"success": False, "error": msg, "retry_after": retry})
            else:
                resp = make_response(msg)
            resp.status_code = 429
            resp.headers["Retry-After"] = str(retry)
            return resp
        return wrapper
    return deco


# ----------------------------- Django --------------------------------- #
def django_limit(name: str, limit: int, window: int, json_only: bool = False):
    """Decorator for Django views.

    JSON/fetch requests get a JSON 429. Normal form posts get a flash message
    and a redirect back (unless json_only is True).
    """
    def deco(fn):
        @wraps(fn)
        def wrapper(request, *args, **kwargs):
            ok, retry = check(name, client_ip(request.headers, request.META.get("REMOTE_ADDR")), limit, window)
            if ok:
                return fn(request, *args, **kwargs)
            from django.contrib import messages
            from django.http import JsonResponse
            from django.shortcuts import redirect
            msg = f"Too many requests. Try again in {retry}s."
            if json_only or request.headers.get("x-requested-with") == "fetch":
                resp = JsonResponse({"ok": False, "error": msg, "message": msg, "retry_after": retry}, status=429)
            else:
                messages.error(request, msg)
                resp = redirect(request.META.get("HTTP_REFERER") or "home")
            resp["Retry-After"] = str(retry)
            return resp
        return wrapper
    return deco
