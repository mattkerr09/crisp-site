#!/usr/bin/env python3
"""Check or update US spelling in the site's English copy and its source strings.

    python3 _tools/us_spelling.py --check
    python3 _tools/us_spelling.py --apply

Edits use source offsets so markup, escapes, whitespace and file names stay in
place. Check mode reports the same edits that apply mode would make.
"""
from __future__ import annotations

import argparse
import ast
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from html import unescape
from io import StringIO
from itertools import chain, zip_longest
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory, gettempdir
import tokenize

sys.dont_write_bytecode = True

from gate_lang import Document
from no_em_dash import BLOCK

SITE = Path(__file__).resolve().parents[1]
LOCALES = {"de", "es", "ja", "pt-br"}
# Each entry gives the script and its base arguments, followed by its write flags.
GENERATORS = (
    (("llms_txt.py",), ()),
    (("hub_notes.py",), ()),
    (("landing_pages.py",), ()),
    (("de_pages.py",), ()),
    *((("lang_pages.py", locale, "--home-only"), ()) for locale in sorted(LOCALES - {"de"})),
    (("product_box.py",), ()),
    (("sitewide_chrome.py",), ()),
    (("faq_jsonld.py",), ("--write",)),
    (("related_links.py",), ()),
    (("schema_matches_page.py",), None),
    (("no_em_dash.py",), None),
    (("shipped_comments.py",), None),
)
HIDDEN_TAGS = {"code", "pre", "kbd", "samp", "style", "template", "textarea"}
QUOTE_TAGS = {"blockquote", "cite", "q"}
COPY_ATTRS = {"alt", "aria-label", "title", "placeholder", "aria-description"}
META_DESCS = {"description", "og:description", "twitter:description"}
META_TITLES = {"og:title", "twitter:title"}
META_SEARCH = META_DESCS | META_TITLES
META_COPY = META_SEARCH | {"og:image:alt", "twitter:image:alt"}
SCHEMA_COPY = {"name", "alternateName", "description", "headline", "text", "question", "answer",
               "featureList", "knowsAbout", "operatingSystem", "applicationCategory",
               "applicationSubCategory", "processorRequirements", "caption", "keywords"}
SCHEMA_LINKS = {"url", "@id", "image", "sameAs", "item", "mainEntityOfPage", "logo",
                "downloadUrl", "installUrl", "screenshot"}
BASELINES = {"claim_dates_baseline.json", "price_sources_baseline.json", "price_unsourced_baseline.json"}
PLAIN_FILES = ("llms.txt", "llms-full.txt")
HTML_START = re.compile(r"</?[a-z][a-z0-9-]*(?=[\s/>])|<!--|<!doctype\b", re.I)
ATTR = re.compile(r"""([^\s=/<>"']+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?""")
ENTITY = re.compile(r"&(?:\#[0-9]+;?|\#[xX][0-9a-fA-F]+;?|[A-Za-z][A-Za-z0-9]*;)")
JSON_STRING = re.compile(r'"(?:\\.|[^"\\])*"')
JSON_ESCAPE = re.compile(r"\\u[dD][89aAbB][0-9a-fA-F]{2}\\u[dD][c-fC-F][0-9a-fA-F]{2}|\\(?:u[0-9a-fA-F]{4}|.)")
PY_ESCAPE = re.compile(r"""\\(?:N\{[^}]+\}|U[0-9a-fA-F]{8}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|[0-7]{1,3}|[abfnrtv'"\\]|\r?\n)""")
PY_LITERAL = re.compile(r"""([rubf]*)(\x22\x22\x22|'''|"|')""", re.I)
FIELD = re.compile(r"""\{\{?|\}\}|\\N\{[^}]+\}""")
EXPR_TOKEN = re.compile(r"""'''(?:\\.|(?!''').)*?'''|\x22\x22\x22(?:\\.|(?!\x22\x22\x22).)*?\x22\x22\x22|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[{}]""", re.S)
FORMAT_FIELD = re.compile(r"\{(?:\w+)(?:[.\[\]!:\w]+)?\}")
JAVASCRIPT = re.compile(r"""//[^\n]*|/\*.*?\*/|(["'`])((?:\\.|(?!\1).)*?)\1""", re.S)
PATHS = re.compile(
    r"""(?<![\w/])(?:[a-z][a-z0-9+.-]*://|(?:mailto|tel|urn|data|blob|sms|file):|www\.|//|\#(?=\w)|(?:\.{1,2})?/)"""
    r"""[^\s"'‘’“”<>\[\]{}]+"""
    r"""|(?<![\w/])(?:[\w.%-]+/)+[\w.%-]*(?:[?#][^\s"'()<>\[\]{}]*)?(?![\w/])"""
    r"""|(?<![\w.@-])(?:[\w+-]+@)?[\w-]+(?:\.[\w-]+)*\.[a-z][a-z0-9]{0,9}(?![\w@-])"""
    r"""(?:[/?#][^\s"'‘’“”()<>\[\]{}]*)?""", re.I)
CSS = re.compile(r"(?:^|[;{])\s*[\w-]+\s*:\s*[^\n{}]+[;}]", re.M)
REGEX_CODE = re.compile(r"\\[AbBdDsSwWZz]|\(\?P[<=][^>)]*[>)]|\[\^?[^\]]+\]")
RAW_REGEX = re.compile(r"\\[AbBdDsSwWZz]|\(\?|\.\*|\.\+|\|")
INLINE_CODE = re.compile(r"(`+)[^`]+\1")
JS_TEXT = re.compile(r"(?:\b(?:textContent|innerText|placeholder|title|ariaLabel)\s*=|\b(?:alert|confirm|prompt)\()\s*$")
QUOTE_END = {"“": "”", "‘": "’", '"': '"', "'": "'"}
QUOTE_MARK = re.compile(r"""["'“”‘’]""")
DECADE = re.compile(r"\d{2}s\b")
PLACEHOLDER = "\ufffc"


def read(path):
    return path.read_bytes().decode("utf-8")


def line_offsets(source):
    return [0, *(m.end() for m in re.finditer("\n", source))]


def normalized(value):
    return " ".join(unescape(value).split()).casefold()


def same_case(old, new):
    if old.isupper():
        return new.upper()
    if old.islower():
        return new
    if old.istitle():
        return new.title()
    if old[0].isupper() and old[1:].islower():
        return new.capitalize()
    # Keep mixed case on the letters that survive the change.
    result = list(new)
    for _, a, b, c, d in SequenceMatcher(None, old.lower(), new, autojunk=False).get_opcodes():
        for left, right in zip(range(a, b), range(c, d)):
            if old[left].isupper():
                result[right] = new[right].upper()
    return "".join(result)


class Words:
    def __init__(self, file):
        data = json.loads(read(file))
        self.replace = data["replacements"]
        self.report_only = data["report_only"]
        terms = self.replace.keys() | self.report_only.keys()
        if self.replace.keys() & self.report_only.keys() or terms & set(self.replace.values()):
            raise ValueError("The word list overlaps or contains a replacement that would be changed again.")
        self.pattern = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(terms, key=lambda w: (-len(w), w))))
                                  + r")(?!\w)", re.I)


@dataclass
class Copy:
    """Decoded characters and the source span for each one."""
    chars: list[str] = field(default_factory=list)
    spans: list[tuple[int, int]] = field(default_factory=list)
    quoted: list[bool] = field(default_factory=list)

    @property
    def text(self):
        return "".join(self.chars)

    def add(self, value, start, end=None, quoted=False):
        self.chars.extend(value)
        self.quoted.extend([quoted] * len(value))
        if end is None:
            self.spans.extend((pos, pos + 1) for pos in range(start, start + len(value)))
        else:
            self.spans.extend([(start, end)] * len(value))

    def extend(self, other, quoted=False):
        self.chars.extend(other.chars)
        self.spans.extend(other.spans)
        self.quoted.extend([True] * len(other.chars) if quoted else other.quoted)

    def slice(self, start, end):
        return Copy(self.chars[start:end], self.spans[start:end], self.quoted[start:end])


def decode(source, offset=0, pattern=ENTITY, convert=unescape):
    copy = Copy()
    at = 0
    for match in pattern.finditer(source):
        copy.add(source[at:match.start()], offset + at)
        value = convert(match[0])
        copy.add(value, offset + match.start(), None if value == match[0] else offset + match.end())
        at = match.end()
    copy.add(source[at:], offset + at)
    return copy


def decode_copy(copy, pattern=ENTITY, convert=unescape):
    """Decode a second layer, such as HTML entities in a Python template."""
    matches = pattern.finditer(copy.text)
    first = next(matches, None)
    if first is None:
        return copy
    out = Copy()
    at = 0
    for match in chain((first,), matches):
        out.extend(copy.slice(at, match.start()))
        value = convert(match[0])
        if value == match[0]:
            out.extend(copy.slice(*match.span()))
        else:
            out.add(value, copy.spans[match.start()][0], copy.spans[match.end() - 1][1],
                    any(copy.quoted[match.start():match.end()]))
        at = match.end()
    out.extend(copy.slice(at, len(copy.chars)))
    return out


def between_quotes(value):
    stack = []
    spans = []
    for match in QUOTE_MARK.finditer(value):
        i, char = match.start(), match[0]
        before = value[i - 1] if i else " "
        after = value[i + 1] if i + 1 < len(value) else " "
        if char in "'’" and before.isalnum() and after.isalnum():
            continue
        if stack and char == stack[-1][0] and (char in "”’" or not after.isalnum()):
            _, start = stack.pop()
            spans.append((start, i + 1))
        elif char in QUOTE_END and (char in "“‘" or not before.isalnum() and not after.isspace()):
            # A leading apostrophe in a decade is an abbreviation.
            if char != "'" or not DECADE.match(value, i + 1):
                stack.append((QUOTE_END[char], i))
    # A quote can run across inline tags or wrap onto source lines.
    return spans + [(start, len(value)) for _, start in stack]


def apply_edits(source, edits):
    out = []
    at = 0
    for start, end, replacement in sorted(edits):
        if start < at:
            raise ValueError("Two spelling edits overlap.")
        out.extend((source[at:start], replacement))
        at = end
    out.append(source[at:])
    return "".join(out)


def word_edits(copy, start, end, replacement):
    spans = copy.spans[start:end]
    if all(a[1] == b[0] for a, b in zip(spans, spans[1:])):
        return [(spans[0][0], spans[-1][1], replacement)]
    # A split word can cross inline tags. Edit its letters without moving tags.
    edits = []
    old = "".join(copy.chars[start:end])
    for op, a, b, c, d in SequenceMatcher(None, old, replacement, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if a == b:
            pos = spans[a][0] if a < len(spans) else spans[-1][1]
            edits.append((pos, pos, replacement[c:d]))
            continue
        for index in range(a, b):
            first, last = spans[index]
            edits.append((first, last, replacement[c:d] if index == a else ""))
    return edits


@dataclass
class Hit:
    line: int
    word: str
    value: str = ""


class ReaderCopy:
    def __init__(self):
        self.editable = set()
        self.protected = set()
        self.context = set()

    def matches(self, value, context=False):
        text = normalized(value)
        return bool(text) and any(text in item for item in (self.context if context else self.editable))

    def pinned(self, value):
        text = normalized(value)
        return bool(text) and any(text in item for item in self.protected) and not self.matches(text)


class Pass:
    def __init__(self, source, words, reader=None):
        self.source = source
        self.lines = line_offsets(source)
        self.words = words
        self.reader = reader
        self.hits = defaultdict(list)
        self.edits = []
        self.search = []
        self.strings = 0
        self.keys = 0

    def line(self, offset):
        return bisect_right(self.lines, offset)

    def copy(self, piece, *, locked=False, read_only="", search="", regex=False, remember=False, follow=False):
        value = piece.text
        matches = list(self.words.pattern.finditer(value))
        # Protect URL and path text even when it appears in a paragraph or string.
        if not matches:
            return value
        if follow and self.reader.pinned(value):
            return value
        paths = [m.span() for m in PATHS.finditer(value)] + [m.span() for m in FORMAT_FIELD.finditer(value)]
        if regex:
            paths += [m.span() for m in REGEX_CODE.finditer(value)]
        else:
            paths += [m.span() for m in INLINE_CODE.finditer(value)]
        quotes = [] if regex else between_quotes(value)
        if any(piece.quoted):
            quotes += [m.span() for m in re.finditer("1+", "".join("1" if flag else "0" for flag in piece.quoted))]
        if remember and self.reader:
            if locked:
                self.reader.protected.add(normalized(value))
            else:
                self.reader.context.add(normalized(value))
                at = 0
                for a, b in sorted(quotes + paths):
                    if a > at:
                        self.reader.editable.add(normalized(value[at:a]))
                    if (a, b) in quotes:
                        self.reader.protected.add(normalized(value[a:b]))
                    at = max(at, b)
                self.reader.editable.add(normalized(value[at:]))
        visible_edits = []
        for match in matches:
            start, end = match.span()
            if any(a < end and start < b for a, b in paths):
                continue
            old = match[0]
            term = old.lower()
            line = self.line(piece.spans[start][0])
            quote = next(((a, b) for a, b in quotes if a < end and start < b), None)
            if quote:
                self.hits["quoted"].append(Hit(line, old, " ".join(value[slice(*quote)].split())))
            elif term in self.words.report_only:
                self.hits["report only"].append(Hit(line, old, self.words.report_only[term]))
            elif locked or read_only:
                self.hits["read only"].append(Hit(line, old, read_only or "locked experiment copy"))
            else:
                new = same_case(old, self.words.replace[term])
                self.hits["change"].append(Hit(line, old, new))
                self.edits.extend(word_edits(piece, start, end, new))
                visible_edits.append((start, end, new))
        changed = apply_edits(value, visible_edits)
        if changed != value and search:
            self.search.append((self.line(piece.spans[0][0]), search, " ".join(value.split()), " ".join(changed.split())))
        return changed

    def result(self):
        return apply_edits(self.source, self.edits)


def attributes(tag):
    """Yield names and exact value spans from an opening tag."""
    prefix = re.match(r"<[^\s/>]+", tag)
    if prefix:
        for match in ATTR.finditer(tag, prefix.end()):
            for group in (2, 3, 4):
                if match[group] is not None:
                    yield match[1].lower(), *match.span(group)
                    break


def is_english(lang):
    return lang is None or isinstance(lang, str) and lang.lower().split("-")[0] == "en"


def page_copy(update, source, mapped=None, lock="", remember=False, follow=False, shared=False):
    doc = Document(source)
    pending = Copy()
    search = ""
    locked_values = set()
    schema = []

    def piece_at(start, end, *, entities=True):
        # Build source spans only for the parts of the page the pass reads.
        if mapped is not None:
            piece = mapped.slice(start, end)
            return decode_copy(piece) if entities else piece
        value = source[start:end]
        if entities:
            return decode(value, start)
        piece = Copy()
        piece.add(value, start)
        return piece

    def copy_piece(piece, **options):
        if not shared or normalized(piece.text) in update.reader.context:
            update.copy(piece, **options)

    def flush():
        nonlocal pending
        if pending.chars:
            if lock == "title" and search == "title":
                locked_values.add(normalized(pending.text))
            copy_piece(pending, locked=lock == "page" or lock == "title" and search == "title",
                       search=search, remember=remember, follow=follow)
        pending = Copy()

    def visit(node, quoted=False):
        nonlocal search
        tag = node.tag
        if tag == "#text":
            pending.extend(piece_at(node.start, node.end), quoted)
            return
        # A generator can carry English copy under the translated page's root.
        # The shared check follows that copy and still respects nested languages.
        if not is_english(node.attrs.get("lang")) and not (shared and tag == "html"):
            flush()
            return
        quoted = quoted or tag in QUOTE_TAGS
        boundary = BLOCK.fullmatch(tag) or tag in {"hr", "textarea"}
        if boundary:
            flush()
        old_search = search
        if tag in {"title", "h1"}:
            search = tag
        if tag == "script":
            data = piece_at(node.open_end, node.close_start, entities=False)
            if (node.attrs.get("type") or "").lower() == "application/ld+json":
                schema.append((data, quoted))
            else:
                script_notes(update, data)
            flush()
            return
        if tag == "textarea" or tag not in HIDDEN_TAGS:
            meta = (node.attrs.get("name") or node.attrs.get("property") or "").lower()
            opening = source[node.start:node.open_end]
            for name, start, end in attributes(opening):
                if name not in COPY_ATTRS and not (tag == "meta" and name == "content" and meta in META_COPY):
                    continue
                text = piece_at(node.start + start, node.start + end)
                if quoted:
                    text.quoted[:] = [True] * len(text.chars)
                title_lock = lock == "title" and name == "content" and meta in META_SEARCH
                if title_lock:
                    locked_values.add(normalized(text.text))
                copy_piece(text, locked=lock == "page" or title_lock,
                           search=meta if tag == "meta" and name == "content" and meta in META_DESCS else "",
                           remember=remember, follow=follow)
        if tag not in HIDDEN_TAGS:
            for child in node.children:
                visit(child, quoted)
        elif tag not in {"style", "template"}:
            # Inline code can be read. Its spelling does not fail the check.
            code = piece_at(node.open_end, node.close_start)
            update.copy(code, read_only=f"<{tag}>")
            # Keep open quotes across inline elements without joining words across code.
            pending.add(" ", node.start)
        if boundary:
            flush()
        search = old_search

    visit(doc.root)
    flush()
    for data, quoted in schema:
        json_copy(update, data, quoted=quoted, lock=lock, locked_values=locked_values,
                  remember=remember, follow=follow, shared=shared)


class Object(list):
    """A JSON object in source order, including duplicate keys."""


def json_copy(update, source, *, baseline=False, quoted=False, lock="", locked_values=(),
              remember=False, follow=False, shared=False):
    raw = source.text
    tokens = JSON_STRING.finditer(raw)
    data = json.loads(raw, object_pairs_hook=Object)

    def take():
        token = next(tokens)
        return decode_copy(source.slice(token.start() + 1, token.end() - 1),
                           JSON_ESCAPE, lambda escape: json.loads('"' + escape + '"'))

    def visit(value, path=(), english=True):
        if isinstance(value, Object):
            english = english and is_english(dict(value).get("inLanguage"))
            keys = set()
            for key, child in value:
                text = take()
                if baseline:
                    new = key
                    if re.search(r"\s", key) and not PATHS.fullmatch(key) and not update.reader.pinned(key):
                        new = update.copy(text)
                        update.keys += new != key
                    if new in keys:
                        raise ValueError(f"Duplicate baseline key: {new!r}")
                    keys.add(new)
                visit(child, (*path, key), english and key not in SCHEMA_LINKS)
        elif isinstance(value, list):
            for child in value:
                visit(child, path, english)
        elif isinstance(value, str):
            text = take()
            if not path:
                return
            if quoted:
                text.quoted[:] = [True] * len(text.chars)
            if baseline and path[0] == "undated" and path[-1] == "text":
                if not update.reader.pinned(value):
                    update.keys += update.copy(text) != value
            elif not baseline and path[-1] in SCHEMA_COPY:
                if shared:
                    if normalized(value) not in update.reader.context or SCHEMA_LINKS.intersection(path):
                        return
                elif not english:
                    return
                locked = lock == "page" or lock == "title" and normalized(value) in locked_values
                if HTML_START.search(text.text) and not quoted:
                    page_copy(update, text.text, text, lock="page" if locked else "", remember=remember, follow=follow)
                else:
                    update.copy(decode_copy(text), locked=locked, remember=remember, follow=follow)

    visit(data)


def script_notes(update, source):
    text = source.text
    if not update.words.pattern.search(text):
        return
    for match in JAVASCRIPT.finditer(text):
        if match[1] is None:
            continue
        value = match[2]
        nearby = text[max(0, match.start() - 80):match.start()]
        if HTML_START.search(value) or JS_TEXT.search(nearby) or (re.search(r"\s", value) and not CSS.search(value)):
            piece = decode_copy(source.slice(*match.span(2)), PY_ESCAPE, py_escape)
            # HTML in JavaScript strings can contain attributes and paths. Read
            # it as markup, but keep every JavaScript byte unchanged.
            if HTML_START.search(value):
                notes = Pass(update.source, update.words)
                try:
                    page_copy(notes, piece.text, piece)
                except ValueError:
                    continue
                for hit in notes.hits["change"] + notes.hits["read only"]:
                    update.hits["read only"].append(Hit(hit.line, hit.word, "JavaScript string"))
                for kind in ("quoted", "report only"):
                    update.hits[kind].extend(notes.hits[kind])
            else:
                update.copy(piece, read_only="JavaScript string")


def py_escape(escape):
    return ast.literal_eval("'" + escape + "'")


def f_literal_parts(value):
    """Yield f-string text spans, excluding all replacement fields."""
    at = 0
    for marker in FIELD.finditer(value):
        if marker.start() < at or marker[0] != "{":
            continue
        yield at, marker.start()
        depth = 1
        for token in EXPR_TOKEN.finditer(value, marker.end()):
            if token[0] == "{":
                depth += 1
            elif token[0] == "}":
                depth -= 1
                if depth == 0:
                    at = token.end()
                    break
        else:
            raise ValueError("Unclosed f-string field.")
    yield at, len(value)


def python_literals(source):
    """Group implicitly joined literals and keep f-string expressions inside their token."""
    nested = 0
    lines = line_offsets(source)
    parts = []
    for token in tokenize.generate_tokens(StringIO(source).readline):
        kind = tokenize.tok_name[token.type]
        if nested == 0 and kind in {"STRING", "FSTRING_START"}:
            start = lines[token.start[0] - 1] + token.start[1]
        elif nested == 0 and kind not in {"NL", "COMMENT"} and parts:
            yield parts
            parts = []
        if kind == "FSTRING_START":
            nested += 1
        elif kind == "FSTRING_END":
            nested -= 1
        if nested == 0 and kind in {"STRING", "FSTRING_END"}:
            end = lines[token.end[0] - 1] + token.end[1]
            parts.append((start, end))
    if parts:
        yield parts


def python_protection(source, tree):
    """Find string positions used as keys, identifiers or developer messages."""
    lines = source.splitlines(keepends=True)
    offsets = line_offsets(source)
    ranges, labels = [], []
    names = set()
    values = set()
    bindings = defaultdict(list)

    def positions(node):
        # The AST counts UTF-8 bytes. The tokenizer counts characters.
        # Python 3.9 gives names inside an f-string a column that can fall in the middle of an accented letter.
        start = offsets[node.lineno - 1] + len(lines[node.lineno - 1].encode()[:node.col_offset].decode(errors="ignore"))
        end = offsets[node.end_lineno - 1] + len(lines[node.end_lineno - 1].encode()[:node.end_col_offset].decode(errors="ignore"))
        return start, end

    def protect(node, key=False):
        if node is None:
            return
        if key:
            for part in ast.walk(node):
                if isinstance(part, ast.Name):
                    names.add(part.id)
                elif isinstance(part, ast.Constant) and isinstance(part.value, str):
                    values.add(part.value)
        if hasattr(node, "end_lineno") and node.end_lineno is not None:
            ranges.append(positions(node))

    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if ast.get_docstring(node, clean=False) is not None:
                protect(node.body[0])
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                protect(key, key=True)
                if isinstance(key, ast.Constant) and key.value in SCHEMA_COPY | COPY_ATTRS | {"h1", "title", "desc"}:
                    labels.append(positions(value))
        elif isinstance(node, ast.Subscript):
            protect(node.slice, key=True)
        elif isinstance(node, ast.Assert):
            protect(node.msg)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            for target in node.targets if isinstance(node, ast.Assign) else (node.target,):
                if isinstance(target, ast.Name):
                    bindings[target.id].append(node.value)
        elif isinstance(node, ast.Call):
            operation = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if operation in {"get", "pop", "setdefault", "getattr", "setattr", "hasattr", "getenv"}:
                index = 1 if operation in {"getattr", "setattr", "hasattr"} else 0
                if len(node.args) > index:
                    protect(node.args[index], key=True)
            elif operation in {"print", "add_argument", "SystemExit", "ValueError", "RuntimeError"}:
                for arg in [*node.args, *(item.value for item in node.keywords)]:
                    protect(arg)
            elif operation == "one" and len(node.args) == 3:
                # The site generator's pattern reader labels errors with its third argument.
                protect(node.args[2])
    done = set()
    while names - done:
        name = min(names - done)
        done.add(name)
        for node in bindings[name]:
            protect(node, key=True)
    return ranges, values, labels


def python_copy(update, known_paths, *, gate=False):
    source = update.source
    if not update.words.pattern.search(source) and not re.search(r"\\(?:[xuUN]|[0-7])", source):
        return
    protected, keys, labels = python_protection(source, ast.parse(source))
    for tokens in python_literals(source):
        if any(a <= tokens[0][0] < b for a, b in protected):
            continue
        literals = [(start, end, PY_LITERAL.match(source, start)) for start, end in tokens]
        if any("b" in opening[1].lower() for _, _, opening in literals):
            continue
        piece = Copy()
        raw = all("r" in opening[1].lower() for _, _, opening in literals)
        for _, end, opening in literals:
            flags, quote = opening[1].lower(), opening[2]
            offset = opening.end()
            body = source[offset:end - len(quote)]
            at = 0
            for left, right in f_literal_parts(body) if "f" in flags else [(0, len(body))]:
                if at < left:
                    piece.add(PLACEHOLDER, offset + at, offset + left)
                part = body[left:right]
                if "r" in flags:
                    piece.add(part, offset + left)
                else:
                    piece.extend(decode(part, offset + left, PY_ESCAPE, py_escape))
                at = right
        value = piece.text
        if not update.words.pattern.search(value) or value in keys or value in known_paths:
            continue
        before = len(update.edits)
        if raw and RAW_REGEX.search(value):
            # Matchers that already accept both spellings keep both alternatives.
            subject = REGEX_CODE.sub(lambda match: " " * len(match[0]), value)
            for match in update.words.pattern.finditer(subject):
                old = match[0].lower()
                if old in update.words.replace:
                    new = update.words.replace[old]
                    if re.search(r"(?<!\w)" + re.escape(new) + r"(?!\w)", value, re.I):
                        subject = subject[:match.start()] + " " * len(old) + subject[match.end():]
            piece.chars = list(subject)
            update.copy(piece, regex=True)
        elif HTML_START.search(value):
            page_copy(update, value, piece, follow=True)
        elif not CSS.search(value) and (not gate or update.reader.matches(value, context=True)):
            if re.search(r"\s|[.!?]", value) or any(a <= tokens[0][0] < b for a, b in labels):
                update.copy(decode_copy(piece), follow=True)
        update.strings += len(update.edits) != before
    if update.edits:
        ast.parse(update.result())


def locks(site):
    # Full arms are skipped by the site gates. The title-only marker locks the
    # search fields while allowing work on the rest of the page.
    arms = Path.home() / "ops" / "search" / "ARMS.md"
    if not arms.is_file():
        raise ValueError("~/ops/search/ARMS.md is missing. The experiment locks are unknown.")
    result = {}
    for line in read(arms).splitlines():
        if line.startswith("crispvideo.app") and "|" in line:
            route = line.split("|")[1].strip()
            if route.endswith(" [title-only]"):
                result[route.removesuffix(" [title-only]")] = "title"
            else:
                result[route] = "page"
    frozen = site / "_tools" / "frozen_arms.txt"
    if frozen.is_file():
        for line in read(frozen).splitlines():
            route = line.strip()
            if route and not route.startswith("#"):
                result[route] = "page"
    return result


def public_files(site):
    for file in sorted(site.rglob("*")):
        rel = file.relative_to(site)
        if rel.parts[0] in LOCALES or any(part.startswith((".", "_")) or part == "node_modules" for part in rel.parts):
            continue
        if file.is_file() and not file.is_symlink():
            yield rel, file


def route_for(path):
    return "/" + path.as_posix().removesuffix("index.html") if path.name == "index.html" else "/" + path.as_posix()


def analyze(site, words, reader):
    locked = locks(site)
    results = {}
    known_paths = set()
    for rel, file in public_files(site):
        known_paths.update({rel.as_posix(), *rel.parts})
        if file.suffix not in {".html", ".js"} and rel.as_posix() not in PLAIN_FILES:
            continue
        source = read(file)
        update = Pass(source, words, reader)
        if file.suffix == ".html":
            lock = locked.get(route_for(rel), "")
            page_copy(update, source, lock=lock, remember=True)
            if lock == "page":
                continue
        elif file.suffix == ".js":
            mapped = Copy()
            mapped.add(source, 0)
            script_notes(update, mapped)
        else:
            at = 0
            for line in source.splitlines(keepends=True):
                update.copy(decode(line, at))
                at += len(line)
        if update.hits:
            results[rel] = update
    for file in sorted((site / "_tools").iterdir()):
        if not file.is_file() or file.is_symlink():
            continue
        rel = file.relative_to(site)
        if file.name in BASELINES:
            update = Pass(read(file), words, reader)
            mapped = Copy()
            mapped.add(update.source, 0)
            json_copy(update, mapped, baseline=True)
        elif file.suffix == ".py" and not file.name.startswith(("strings_", "de_strings", "us_spelling", "test_us_spelling")):
            update = Pass(read(file), words, reader)
            gate = file.name.startswith("gate_") or file.name.endswith("_audit.py") or file.name == "schema_matches_page.py"
            python_copy(update, known_paths, gate=gate)
        else:
            continue
        if update.edits:
            results[rel] = update
    return results


def spelling_lines(old, new, words, allowed=None):
    """Yield changed lines after checking every byte against the word map."""
    offset = 0
    for line, (left, right) in enumerate(zip_longest(old.splitlines(keepends=True), new.splitlines(keepends=True)), 1):
        if left is None or right is None:
            raise ValueError(f"{line}: spelling changed the number of lines")
        if left != right:
            positions = {0}
            at = 0
            for match in words.pattern.finditer(left):
                word = match[0]
                replacement = words.replace.get(word.lower())
                if replacement is None:
                    continue
                fixed = same_case(word, replacement)
                start, end = match.span()
                if allowed is not None and (offset + start, offset + end, fixed) not in allowed:
                    continue
                # Keep every possible match when an old and new word share a prefix.
                unchanged = left[at:start]
                following = set()
                for pos in positions:
                    if right.startswith(unchanged, pos):
                        word_start = pos + len(unchanged)
                        for choice in (word, fixed):
                            if right.startswith(choice, word_start):
                                following.add(word_start + len(choice))
                positions = following
                at = end
            tail = left[at:]
            if not any(pos + len(tail) == len(right) and right.startswith(tail, pos) for pos in positions):
                problem = "changed beyond the word list" if allowed is None else "changed protected copy"
                raise ValueError(f"{line}: {problem}")
            yield line, left.rstrip("\r\n"), right.rstrip("\r\n")
        offset += len(left)


def copy_ignores(folder, names):
    ignored = {name for name in names if name in {".git", "__pycache__", "node_modules"}
               or name.endswith((".env", ".pyc")) or name.startswith(".env.")}
    for name in sorted(set(names) - ignored):
        path = Path(folder) / name
        if path.is_symlink():
            raise ValueError(f"{path}:1: cannot copy a symbolic link for generator runs")
    return ignored


def snapshot(site):
    files = {}
    for path in site.rglob("*"):
        rel = path.relative_to(site)
        mode = path.lstat().st_mode
        if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
            raise ValueError(f"{rel}:1: unexpected file type in generator copy")
        files[rel] = mode, None if stat.S_ISDIR(mode) else path.read_bytes()
    return files


def differences(before, after):
    return [path for path in sorted(before.keys() | after.keys()) if before.get(path) != after.get(path)]


def run_generator(site, command):
    script, *args = command
    return subprocess.run([sys.executable, "-B", str(site / "_tools" / script), *args], cwd=site,
                          env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
                          capture_output=True, text=True, timeout=300)


def check_generators(site, commands, snapshot_before):
    checks = {command: run_generator(site, (*command, "--check")) for command in commands}
    after = snapshot(site)
    if paths := differences(snapshot_before, after):
        path = paths[0]
        left = (snapshot_before.get(path, (None, None))[1] or b"").splitlines()
        right = (after.get(path, (None, None))[1] or b"").splitlines()
        line = next((i for i, pair in enumerate(zip_longest(left, right), 1) if pair[0] != pair[1]), 1)
        raise ValueError(f"{path}:{line}: a generator check wrote to the site")
    return checks


def generator_changes(before, old, new, words, reader, locked):
    for path in differences(old, new):
        if path not in before or path not in new or old[path][0] != new[path][0] or new[path][1] is None:
            raise ValueError(f"{path}:1: generator changed a file name or type")
        try:
            original, left, right = (tree[path][1].decode("utf-8") for tree in (before, old, new))
        except UnicodeError as error:
            raise ValueError(f"{path}:1: generator changed a file that is not UTF-8") from error
        try:
            list(spelling_lines(original, right, words))
            update = Pass(left, words, reader)
            if path.suffix == ".html":
                page_copy(update, left, lock=locked.get(route_for(path), ""), shared=path.parts[0] in LOCALES)
            elif path.as_posix() in PLAIN_FILES:
                update.copy(decode(left))
            list(spelling_lines(left, right, words, set(update.edits)))
        except ValueError as error:
            raise ValueError(f"{path}:{error}") from error


def plan_generators(site, changes, words, reader):
    temp_root = Path(gettempdir()).resolve()
    if temp_root.is_relative_to(site):
        temp_root = Path("/tmp").resolve()
    with TemporaryDirectory(prefix="crisp-spelling-generators-", dir=temp_root) as directory:
        folder = Path(directory)
        copy = folder / "site"
        shutil.copytree(site, copy, ignore=copy_ignores)
        # The price generators read one app file beside the site. Resolve it as
        # landing_pages does for a normal checkout or a site-only worktree.
        import landing_pages

        landing_pages.prepare_facts()
        engine = landing_pages.llms_txt.ENGINE
        if engine.is_file():
            target = folder / "backend/crisp_engine/entitlement.py"
            target.parent.mkdir(parents=True)
            shutil.copyfile(engine, target)
        before = snapshot(copy)
        writers = dict(GENERATORS)
        baseline = check_generators(copy, writers, before)
        active = [command for command, result in baseline.items() if result.returncode == 0]
        for command, result in baseline.items():
            if result.returncode:
                print(f"Left alone, check already failed (exit {result.returncode}): {' '.join(command)} --check")
        if not changes:
            return {}, []

        for path, (original, new) in changes.items():
            if before[path][1] != original:
                raise ValueError(f"{path}:1: file changed while spelling edits were prepared")
            (copy / path).write_bytes(new)
        current = snapshot(copy)
        stale = check_generators(copy, active, current)
        locked = locks(site)
        wrote = False
        for command in active:
            flags = writers[command]
            if not stale[command].returncode or flags is None:
                continue
            write_command = (*command, *flags)
            print(f"Running generator: {' '.join(write_command)}")
            result = run_generator(copy, write_command)
            after = snapshot(copy)
            generator_changes(before, current, after, words, reader, locked)
            if result.returncode:
                raise ValueError(f"{' '.join(write_command)} exited {result.returncode}: "
                                 f"{(result.stderr or result.stdout).strip()}")
            current = after
            checked = check_generators(copy, (command,), current)[command]
            if checked.returncode:
                raise ValueError(f"{' '.join(command)} --check still fails: {(checked.stderr or checked.stdout).strip()}")
            wrote = True
        final = check_generators(copy, active, current) if wrote else stale
        for command, result in final.items():
            if result.returncode:
                raise ValueError(f"{' '.join(command)} --check failed after spelling edits: "
                                 f"{(result.stderr or result.stdout).strip()}")

        updated, translated = {}, []
        for path in differences(before, current):
            original, new = before[path][1], current[path][1]
            updated[site / path] = original, new
            if path.parts[0] in LOCALES:
                translated.extend((path, *line) for line in spelling_lines(original.decode(), new.decode(), words))
        return updated, translated


def write_changes(changes):
    """Stage the new bytes and a rollback copy before replacing any originals."""
    staged, backups, replaced = {}, {}, []
    try:
        for path, (old, new) in changes.items():
            if path.is_symlink() or path.read_bytes() != old:
                raise ValueError(f"{path}:1: file changed while spelling edits were prepared")
            mode = path.stat().st_mode & 0o7777
            for files, source in ((staged, new), (backups, old)):
                with NamedTemporaryFile(mode="wb", dir=path.parent, prefix=".us-spelling-", delete=False) as stream:
                    files[path] = Path(stream.name)
                    stream.write(source)
                files[path].chmod(mode)
        try:
            for path, new in staged.items():
                new.replace(path)
                replaced.append(path)
        except BaseException:
            for path in reversed(replaced):
                backups[path].replace(path)
            raise
    finally:
        for new in (*staged.values(), *backups.values()):
            new.unlink(missing_ok=True)


def report(results):
    counts = Counter()
    files = Counter()
    for path, update in results.items():
        if not update.edits:
            continue
        kind = ("pages" if path.suffix == ".html" else "baselines" if path.suffix == ".json" else
                "reader text files" if path.suffix == ".txt" else "tests" if path.name.startswith("test_") else
                "gates" if path.name.startswith("gate_") or path.name == "schema_matches_page.py" else "generators")
        files[kind] += 1
        for hit in sorted(update.hits["change"], key=lambda hit: hit.line):
            print(f"{path}:{hit.line}:{hit.word} -> {hit.value}")
            counts[hit.word.lower()] += 1
    print(f"us_spelling: {sum(counts.values())} word changes across {sum(files.values())} files")
    print(", ".join(f"{files[kind]} {kind}" for kind in
                    ("pages", "reader text files", "generators", "gates", "tests", "baselines")))
    print(f"{sum(change.strings for change in results.values())} Python strings, "
          f"{sum(change.keys for change in results.values())} baseline keys")
    print("Most frequent: " + ", ".join(f"{word} {count}" for word, count in counts.most_common(10)))
    search = [(path, item) for path, update in results.items() if path.suffix == ".html" for item in update.search]
    print(f"\nSearch copy ({len(search)})")
    for path, (line, kind, before, after) in search:
        print(f"{path}:{line}:{kind}")
        print(f"  Before: {before}\n  After:  {after}")
    for kind in ("quoted", "report only", "read only"):
        count = sum(len(update.hits[kind]) for update in results.values())
        print(f"\nNotes, {kind} ({count})")
        for path, update in results.items():
            for hit in sorted(update.hits[kind], key=lambda hit: hit.line):
                print(f"{path}:{hit.line}:{hit.word} | {hit.value}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true")
    modes.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        if args.apply and (SITE / ".git").exists():
            # Dates depend on Git history. Record the live check before editing;
            # the date writer runs separately after the spelling diff is reviewed.
            dates = run_generator(SITE, ("page_dates.py", "--check"))
            print(f"Before spelling: page_dates.py --check exited {dates.returncode}.")
        words = Words(SITE / "_tools" / "us_spelling_words.json")
        reader = ReaderCopy()
        results = analyze(SITE, words, reader)
        report(results)
        direct = {path: (update.source.encode("utf-8"), update.result().encode("utf-8"))
                  for path, update in results.items() if update.edits}
        changes, translated = plan_generators(SITE, direct, words, reader) if direct or args.apply else ({}, [])
        print(f"\nTranslated generator changes ({len(translated)})")
        for path, line, before, after in translated:
            print(f"{path}:{line}\n  Before: {before}\n  After:  {after}")
        if args.apply:
            write_changes(changes)
            print(f"Updated {len(changes)} files.")
        return int(bool(changes) and not args.apply)
    except (OSError, ValueError, SyntaxError, tokenize.TokenError, subprocess.TimeoutExpired) as error:
        print(f"us_spelling: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
