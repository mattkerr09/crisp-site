"""A picture's address on a page: its name and the first 8 characters of its own SHA-256.

Cloudflare and a visitor's browser keep a picture for up to 4 hours at one address, so a changed
picture needs a new address. test_pictures_carry_their_hash.py holds every page to this.
"""
import hashlib
from pathlib import Path

SITE = Path(__file__).resolve().parents[1]


def digest(name):
    return hashlib.sha256((SITE / name).read_bytes()).hexdigest()[:8]


def address(name):
    return f'{name}?v={digest(name)}'
