"""
URL validation and input sanitization utilities.
"""
import re
from typing import List
from urllib.parse import urlparse


ALLOWED_EXTENSIONS = {
    "2d": {".pdf"},
    "3d": {".stp", ".step"},
    "document": {".pdf", ".docx", ".xlsx", ".xls", ".doc"},
}


def is_valid_url(url: str) -> bool:
    """Return True if the string is a well-formed http/https URL."""
    try:
        parsed = urlparse(url)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except Exception:  # pylint: disable=broad-except
        return False


def validate_urls(urls: List[str]) -> List[str]:
    """
    Return only valid URLs from a list.
    Logs a warning for any that are skipped.
    """
    import logging
    logger = logging.getLogger("validators")
    valid = []
    for url in urls:
        if is_valid_url(url):
            valid.append(url)
        else:
            logger.warning("Skipping invalid URL: %s", url)
    return valid
