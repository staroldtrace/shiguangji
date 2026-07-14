"""
EPUB Processing Service
Handles EPUB import, metadata extraction, chapter parsing,
text extraction, search, and context retrieval for AI Q&A.
"""

import os
import hashlib
import time
from pathlib import Path
from ebooklib import epub
from bs4 import BeautifulSoup


class EpubService:
    """Service for importing and processing EPUB files."""

    def __init__(self, epub_dir):
        """
        Args:
            epub_dir: Path object pointing to the EPUB storage directory.
        """
        self.epub_dir = Path(epub_dir)
        self.epub_dir.mkdir(parents=True, exist_ok=True)
        (self.epub_dir / "covers").mkdir(exist_ok=True)
        (self.epub_dir / "images").mkdir(exist_ok=True)

    def import_epub(self, file_bytes, filename):
        """
        Import an EPUB file: save it, extract metadata and cover.

        Args:
            file_bytes: Raw bytes of the uploaded EPUB file.
            filename: Original filename.

        Returns:
            dict: {
                "title", "author", "file_path", "cover_path",
                "metadata": {title, author, publisher, language, description},
                "total_chars": int
            }
        """
        file_path = self.epub_dir / filename
        with open(file_path, "wb") as f:
            f.write(file_bytes)

        try:
            book = epub.read_epub(str(file_path), options={"ignore_ncx": True})
        except Exception as e:
            raise RuntimeError(f"Failed to parse EPUB: {e}")

        # Extract metadata
        title = self._get_meta(book, "title") or filename
        author = self._get_meta(book, "creator") or "Unknown"
        publisher = self._get_meta(book, "publisher") or ""
        language = self._get_meta(book, "language") or "zh"
        description = self._get_meta(book, "description") or ""

        metadata = {
            "title": title,
            "author": author,
            "publisher": publisher,
            "language": language,
            "description": description,
        }

        # Extract cover image
        cover_path = self._extract_cover(book, file_path)

        # Count total characters
        total_chars = self._count_total_chars(book)

        return {
            "title": title,
            "author": author,
            "file_path": str(file_path),
            "cover_path": cover_path,
            "metadata": metadata,
            "total_chars": total_chars,
        }

    def get_chapters(self, epub_path):
        """
        Parse EPUB and return a list of chapters with metadata.

        Returns:
            list of dict: {"index": int, "title": str, "href": str, "char_count": int}
        """
        epub_path = Path(epub_path)
        if not epub_path.exists():
            return []

        try:
            book = epub.read_epub(str(epub_path), options={"ignore_ncx": True})
        except Exception:
            return []

        chapters = []
        items = list(book.get_items_of_type(9))  # ITEM_DOCUMENT
        # Fallback: if no documents found, try all items with HTML content
        if not items:
            items = [item for item in book.get_items()
                     if item.get_name().endswith((".xhtml", ".html", ".htm"))]

        for idx, item in enumerate(items):
            html = item.get_content().decode("utf-8", errors="replace")
            text = self._html_to_text(html)
            char_count = len(text.strip())

            # Try to get title from TOC or use filename
            title = item.get_name()
            if title:
                title = Path(title).stem.replace("_", " ").replace("-", " ").title()

            chapters.append({
                "index": idx,
                "title": title,
                "href": item.get_name(),
                "char_count": char_count,
            })

        return chapters

    def extract_chapter_text(self, epub_path, chapter_href):
        """
        Extract plain text from a specific chapter.

        Args:
            epub_path: Path to the EPUB file.
            chapter_href: The href/name of the chapter within the EPUB.

        Returns:
            str: Plain text content of the chapter.
        """
        epub_path = Path(epub_path)
        if not epub_path.exists():
            return ""

        try:
            book = epub.read_epub(str(epub_path), options={"ignore_ncx": True})
        except Exception:
            return ""

        for item in book.get_items():
            if item.get_name() == chapter_href:
                html = item.get_content().decode("utf-8", errors="replace")
                return self._html_to_text(html)

        return ""

    def extract_full_text(self, epub_path, max_chars=50000):
        """
        Extract and concatenate all chapter text, truncated to max_chars.

        Returns:
            str: Full text content.
        """
        epub_path = Path(epub_path)
        if not epub_path.exists():
            return ""

        try:
            book = epub.read_epub(str(epub_path), options={"ignore_ncx": True})
        except Exception:
            return ""

        texts = []
        total = 0
        for item in book.get_items_of_type(9):
            html = item.get_content().decode("utf-8", errors="replace")
            text = self._html_to_text(html).strip()
            if text:
                remaining = max_chars - total
                if remaining <= 0:
                    break
                texts.append(text[:remaining])
                total += len(text[:remaining])

        return "\n\n".join(texts)

    def search_text(self, epub_path, query):
        """
        Search across all chapters for a query string.

        Returns:
            list of dict: {"chapter": str, "text": str, "position": int} (max 10 results)
        """
        epub_path = Path(epub_path)
        if not epub_path.exists():
            return []

        try:
            book = epub.read_epub(str(epub_path), options={"ignore_ncx": True})
        except Exception:
            return []

        results = []
        query_lower = query.lower()

        for item in book.get_items_of_type(9):
            if len(results) >= 10:
                break

            html = item.get_content().decode("utf-8", errors="replace")
            text = self._html_to_text(html).strip()
            text_lower = text.lower()

            start = 0
            while len(results) < 10:
                pos = text_lower.find(query_lower, start)
                if pos == -1:
                    break

                # Extract surrounding context (100 chars before and after)
                ctx_start = max(0, pos - 100)
                ctx_end = min(len(text), pos + len(query) + 100)
                snippet = text[ctx_start:ctx_end]

                results.append({
                    "chapter": item.get_name(),
                    "text": snippet,
                    "position": pos,
                })
                start = pos + 1

        return results

    def get_context_for_question(self, epub_path, question, max_chars=8000):
        """
        Find relevant chapter text for an AI Q&A context.

        Uses simple keyword-based relevance scoring: splits the question into words,
        scores each chapter by word overlap, and returns top-scoring chapter texts.

        Returns:
            str: Concatenated relevant text, up to max_chars.
        """
        epub_path = Path(epub_path)
        if not epub_path.exists():
            return ""

        try:
            book = epub.read_epub(str(epub_path), options={"ignore_ncx": True})
        except Exception:
            return ""

        # Split question into keywords
        keywords = set(question.lower().split())
        # Remove very short/common words
        keywords = {w for w in keywords if len(w) > 1}

        if not keywords:
            # If no useful keywords, return the beginning of the book
            return self.extract_full_text(epub_path, max_chars=max_chars)

        # Score each chapter
        scored_chapters = []
        for item in book.get_items_of_type(9):
            html = item.get_content().decode("utf-8", errors="replace")
            text = self._html_to_text(html).strip()
            if not text:
                continue

            text_lower = text.lower()
            score = sum(1 for kw in keywords if kw in text_lower)
            if score > 0:
                scored_chapters.append((score, text))

        if not scored_chapters:
            # No matches, return beginning of book
            return self.extract_full_text(epub_path, max_chars=max_chars)

        # Sort by score descending
        scored_chapters.sort(key=lambda x: x[0], reverse=True)

        # Concatenate top chapters up to max_chars
        result_parts = []
        total = 0
        for _, text in scored_chapters:
            remaining = max_chars - total
            if remaining <= 0:
                break
            result_parts.append(text[:remaining])
            total += len(text[:remaining])

        return "\n\n".join(result_parts)

    # --- Internal helpers ---

    def _get_meta(self, book, key):
        """Safely extract a single metadata value from an ebooklib book."""
        try:
            values = book.get_metadata("DC", key)
            if values and values[0]:
                return values[0][0]
        except Exception:
            pass
        return None

    def _extract_cover(self, book, epub_path):
        """Extract cover image from the EPUB and save it to the covers directory."""
        cover_path = None
        try:
            # ebooklib cover item type is 9 (COVER) in some versions,
            # but we also check for items named 'cover'
            cover_item = None
            for item in book.get_items():
                if item.get_type() == 9:
                    name_lower = item.get_name().lower()
                    if "cover" in name_lower:
                        cover_item = item
                        break

            # Fallback: look for any image with 'cover' in the name
            if not cover_item:
                for item in book.get_items():
                    name_lower = item.get_name().lower()
                    media_type = item.get_media_type() or ""
                    if "cover" in name_lower and "image" in media_type:
                        cover_item = item
                        break

            # Fallback: first image in the book
            if not cover_item:
                for item in book.get_items():
                    media_type = item.get_media_type() or ""
                    if "image" in media_type:
                        cover_item = item
                        break

            if cover_item:
                book_id = hashlib.md5(str(epub_path).encode()).hexdigest()[:12]
                ext = Path(cover_item.get_name()).suffix or ".jpg"
                cover_filename = f"{book_id}{ext}"
                cover_path = self.epub_dir / "covers" / cover_filename

                with open(cover_path, "wb") as f:
                    f.write(cover_item.get_content())

                return str(cover_path)

        except Exception:
            pass

        return ""

    def _count_total_chars(self, book):
        """Count total characters across all document items."""
        total = 0
        try:
            for item in book.get_items_of_type(9):
                html = item.get_content().decode("utf-8", errors="replace")
                text = self._html_to_text(html)
                total += len(text.strip())
        except Exception:
            pass
        return total

    @staticmethod
    def _html_to_text(html):
        """Strip HTML tags and return plain text using BeautifulSoup with lxml parser."""
        try:
            soup = BeautifulSoup(html, "lxml")
            # Remove script and style elements
            for tag in soup(["script", "style"]):
                tag.decompose()
            text = soup.get_text(separator="\n")
            # Collapse excessive blank lines
            lines = [line.strip() for line in text.splitlines()]
            return "\n".join(line for line in lines if line)
        except Exception:
            # Fallback to html.parser if lxml is not available
            try:
                soup = BeautifulSoup(html, "html.parser")
                for tag in soup(["script", "style"]):
                    tag.decompose()
                return soup.get_text(separator="\n")
            except Exception:
                return ""
