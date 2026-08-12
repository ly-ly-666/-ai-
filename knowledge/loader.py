"""Load and parse book text files into page-level chunks."""

import hashlib
import os
import re


PAGE_PATTERN = re.compile(r"=====\s*PAGE\s+(\d+)\s*=====")
MIN_FILE_SIZE = 100 * 1024  # 100 KB, skip cover-only extracts
SKIP_FILENAMES = {"daniels_full.txt", "daniels_p1.txt", "daniels_p2.txt"}
NBSP = "\u00a0"


class Book:
    """A single book with its pages loaded into memory."""

    def __init__(self, book_id, title, file_path, file_size):
        self.id = book_id
        self.title = title
        self.file_path = file_path
        self.file_size = file_size
        self.pages = {}

    @property
    def page_count(self):
        return len(self.pages)

    def load(self):
        with open(self.file_path, "r", encoding="utf-8") as fh:
            content = fh.read()
        parts = PAGE_PATTERN.split(content)
        # parts[0] is text before the first marker; then pairs of page_num/content.
        for i in range(1, len(parts) - 1, 2):
            try:
                page_num = int(parts[i])
            except ValueError:
                continue
            page_text = (parts[i + 1] or "").strip()
            if page_text:
                # Normalize non-breaking spaces and stray whitespace.
                page_text = page_text.replace(NBSP, " ").replace("\u3000", " ")
                self.pages[page_num] = re.sub(r"[ \t]+", " ", page_text)


def clean_title(filename):
    """Extract a readable book title from a filename."""
    name = re.sub(r"\.txt$", "", filename)
    name = re.sub(r"\(\d+\)$", "", name)
    name = re.sub(r"（\d+）$", "", name)
    name = re.sub(r"\([^)]*\)", "", name)
    name = re.sub(r"（[^）]*）", "", name)
    # Cut at author/edition separators.
    name = re.split(r"\s*[-–—]\s*", name)[0].strip()
    # Trim anything that starts with an uppercase Latin author name or "etc".
    name = re.split(r"\s+(?:etc\.?|by\s+[A-Z])", name, flags=re.IGNORECASE)[0].strip()
    name = re.sub(r"\s+", " ", name)
    return name


def make_book_id(title):
    book_id = re.sub(r"[^\u4e00-\u9fa5a-zA-Z0-9]", "_", title)
    book_id = book_id.strip("_")
    return book_id or "book"


def load_books(data_dir=None):
    """Scan a directory for .txt books and load them into Book objects."""
    if data_dir is None:
        data_dir = os.getcwd()

    books = []
    files = sorted(
        f for f in os.listdir(data_dir)
        if f.lower().endswith(".txt")
    )
    seen_hashes = set()
    for filename in files:
        file_path = os.path.join(data_dir, filename)
        size = os.path.getsize(file_path)
        if size < MIN_FILE_SIZE:
            continue
        if filename.lower() in SKIP_FILENAMES:
            continue
        title = clean_title(filename)
        book_id = make_book_id(title)
        book = Book(book_id, title, file_path, size)
        book.load()
        if not book.page_count:
            continue
        # Deduplicate identical books by content hash.
        digest = hashlib.sha256(open(file_path, "rb").read()).hexdigest()
        if digest in seen_hashes:
            continue
        seen_hashes.add(digest)
        if book.id in {b.id for b in books}:
            continue
        books.append(book)
    return books
