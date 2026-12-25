"""A picture's address on a page: its name and the first 8 characters of its own SHA-256.

Cloudflare and a visitor's browser keep a picture for up to 4 hours at one address, so a changed
picture needs a new address. test_pictures_carry_their_hash.py holds every page to this.
"""
import hashlib
import re
from pathlib import Path

SITE = Path(__file__).resolve().parents[1]
#: The share picture and every before-and-after pair, with whatever number the address carries.
ADDRESS = re.compile(r'((?:(?:cat-before-after|asters-crisp-max|river-crisp-max|squirrel-crisp-max|interlaced-tram-close)[\w-]*|(?<![\w-])og)\.(?:jpe?g|png|webp|avif))(\?[^"\'\s,)<>]*)?')


def digest(name):
    return hashlib.sha256((SITE / name).read_bytes()).hexdigest()[:8]


def address(name):
    return f'{name}?v={digest(name)}'


def numbered(text):
    """The same text with every picture's address carrying its own file's number."""
    return ADDRESS.sub(lambda m: address(m.group(1)), text)
