"""Subject-independent, offline study-card generation for NoteForge AI.

The engine uses page boundaries, explicit heading markers, wrapped-line repair,
and TF-IDF ranking to organize content from arbitrary text-based PDFs. It does
not contain any CPU-scheduling or other subject-specific explanations.

Because this is an extractive/offline engine, it preserves source wording rather
than pretending to understand and rewrite every subject in natural language.
"""

from __future__ import annotations

import re
from collections import OrderedDict
from typing import Iterable

from sklearn.feature_extraction.text import TfidfVectorizer

try:
    from nltk.tokenize import sent_tokenize as _nltk_sent_tokenize
except Exception:
    _nltk_sent_tokenize = None


BULLET_RE = re.compile(r"^\s*(?:[•▪◦‣*➢✓☑□★🔴]|[-–])\s*")
MAIN_HEADING_RE = re.compile(r"^\s*[◆♦■]\s*(?P<title>.+?)\s*$")
SUB_HEADING_RE = re.compile(r"^\s*[▸►▶▷]\s*(?P<title>.+?)\s*$")
NUMBERED_HEADING_RE = re.compile(r"^\s*(?P<number>\d+(?:\.\d+)+)\s+(?P<title>.+?)\s*$")
UNIT_RE = re.compile(r"^\s*(?:UNIT|CHAPTER|MODULE|SECTION)\b\s*:?\s*(.*)$", re.I)
PAGE_NUMBER_RE = re.compile(r"^(?:(?:page|slide)\s*)?\d{1,4}(?:\s*(?:of|/)\s*\d{1,4})?$", re.I)


def _split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", (text or "")).strip()
    if not text:
        return []
    if _nltk_sent_tokenize is not None:
        try:
            result = [s.strip() for s in _nltk_sent_tokenize(text) if s.strip()]
            if result:
                return result
        except LookupError:
            pass
    return [p.strip() for p in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(])", text) if p.strip()]


def rank_sentences(sentences: Iterable[str]) -> list[tuple[str, float]]:
    """Rank source sentences using TF-IDF term coverage."""
    documents = [s.strip() for s in sentences if isinstance(s, str) and s.strip()]
    if not documents:
        return []
    vectorizer = TfidfVectorizer(
        stop_words="english",
        token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z0-9+#.-]*\b",
        ngram_range=(1, 2),
        sublinear_tf=True,
    )
    try:
        matrix = vectorizer.fit_transform(documents)
    except ValueError as error:
        if "empty vocabulary" in str(error).lower():
            return []
        raise
    scores = matrix.sum(axis=1).A1
    ranked = sorted(zip(documents, scores), key=lambda item: item[1], reverse=True)
    return [(sentence, round(float(score), 4)) for sentence, score in ranked]


def _normalize_line(line: str) -> str:
    return re.sub(r"[ \t]+", " ", (line or "").replace("\u00a0", " ").replace("\ufeff", " ")).strip()


def _is_noise(line: str) -> bool:
    if not line or PAGE_NUMBER_RE.fullmatch(line):
        return True
    if re.fullmatch(r"[-_=|]{2,}", line):
        return True
    if len(line) == 1 and not line.isalnum():
        return True
    return False


def _clean_point(line: str) -> str:
    line = _normalize_line(line)
    line = re.sub(r"^[•▪◦‣*➢✓☑□★🔴◆♦■▸►▶▷–-]+\s*", "", line)
    line = re.sub(r"^\(?\d{1,3}[.)]\s*", "", line)
    line = re.sub(r"\s+", " ", line)
    return line.strip(" \t•▪◦‣*-–")


def _should_join(previous: str, next_line: str) -> bool:
    """Join wrapped PDF lines without gluing separate bullets together."""
    if not previous or not next_line or BULLET_RE.match(next_line):
        return False
    # A colon at the end of the previous line introduces a list/definition.
    if previous.endswith(":"):
        return False
    if next_line.endswith(":") and next_line[:1].isupper():
        return False
    if re.search(r"[.!?][\"')\]]*$", previous):
        return False
    if previous.endswith(("-", "/")):
        return True
    if re.search(r"\b(?:a|an|and|as|at|by|for|from|in|into|of|on|or|the|to|with|is|are|was|were)$", previous, re.I):
        return True
    if next_line[:1].islower() or next_line.startswith((",", ";", ")", "%")):
        return True
    # Do not join a capitalized new line merely because the previous line is long;
    # that often merges two separate slide bullets or examples.
    return False


def _is_cover_or_unit(line: str) -> bool:
    return bool(UNIT_RE.match(line))


def _looks_like_generic_heading(line: str) -> bool:
    """Conservative heading detection for PDFs without explicit heading symbols."""
    line = _normalize_line(line)
    if not line or len(line.split()) > 7 or re.search(r"[.!?]$", line):
        return False
    if line.endswith((":", ";")):
        return False
    if BULLET_RE.match(line) or re.match(r"^(?:P\d+|Q\d+)\b", line, re.I):
        return False
    words = line.split()
    if words[-1].lower() in {"of", "and", "or", "to", "the", "for", "with", "in"}:
        return False
    letters = [c for c in line if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.68:
        return True
    significant = [w for w in words if w.lower() not in {"of", "and", "or", "to", "the", "for", "with", "in", "a", "an"}]
    return bool(significant) and all(w[:1].isupper() for w in significant)


def _new_topic_title(line: str) -> tuple[str, str] | None:
    """Return (heading type, clean title) when a line explicitly starts a topic."""
    match = MAIN_HEADING_RE.match(line)
    if match:
        title = _normalize_line(match.group("title"))
        title = re.sub(r"^(\d+(?:\.\d+)+)\s+", r"\1 ", title)
        return "main", title

    match = NUMBERED_HEADING_RE.match(line)
    if match and len(match.group("title").split()) <= 12:
        return "main", f"{match.group('number')} {match.group('title').strip()}"

    match = SUB_HEADING_RE.match(line)
    if match:
        return "sub", _normalize_line(match.group("title"))

    return None


def _point_is_useful(point: str) -> bool:
    if not point:
        return False
    words = point.split()
    if len(words) < 3 and not re.search(r"[:=→]", point):
        return False
    if len(words) == 1 and point.endswith(":"):
        return False
    if PAGE_NUMBER_RE.fullmatch(point):
        return False
    if re.fullmatch(r"(?:P\d+\s*){1,6}", point, re.I):
        return False
    return True


def _parse_page(page_text: str, page_number: int, inherited_unit: str = "") -> tuple[list[dict], str, str]:
    """Parse one page into zero or more topic sections.

    Returns (sections, updated_unit_heading, detected_document_title).
    """
    lines = [_normalize_line(line) for line in (page_text or "").splitlines()]
    lines = [line for line in lines if not _is_noise(line)]
    if not lines:
        return [], inherited_unit, ""

    unit_heading = inherited_unit
    document_title = ""
    body_start = 0

    # A cover/chapter or unit heading may span two extracted lines.
    unit_match = UNIT_RE.match(lines[0])
    if unit_match:
        first = lines[0]
        remainder = unit_match.group(1).strip()
        next_is_heading = len(lines) > 1 and _new_topic_title(lines[1]) is not None
        next_is_bullet = len(lines) > 1 and bool(BULLET_RE.match(lines[1]))
        if (
            len(lines) > 1
            and len(lines[1].split()) <= 8
            and not re.search(r"[.!?]$", lines[1])
            and not next_is_heading
            and not next_is_bullet
        ):
            combined = (remainder + " " + lines[1]).strip()
        else:
            combined = remainder
        if page_number == 1:
            document_title = combined or first
            return [], unit_heading, document_title
        unit_heading = combined or first
        if re.match(r"^\d+\s*:", unit_heading):
            unit_heading = "Unit " + unit_heading
        body_start = 2 if combined and len(lines) > 1 and combined != remainder else 1
    elif page_number == 1 and (
        lines[0].isupper()
        or (len(lines[0].split()) <= 6 and len(lines) > 1 and lines[0] == lines[0].upper())
    ):
        # Treat an all-caps first page heading as the document cover title.
        title_parts = [lines[0]]
        if len(lines) > 1 and len(lines[1].split()) <= 7 and not _new_topic_title(lines[1]):
            title_parts.append(lines[1])
        document_title = " — ".join(title_parts)[:120]
        return [], unit_heading, document_title

    # If a unit title was not present on this page, the first short title-like
    # line is used as the topic title for slide-style PDFs.
    page_title = ""
    if body_start == 0 and lines and not _new_topic_title(lines[0]):
        first = lines[0]
        if len(first.split()) <= 13 and not BULLET_RE.match(first) and not re.search(r"[.!?]$", first):
            page_title = first
            body_start = 1
            if body_start < len(lines) and (page_title.endswith(("/", "-", ":")) or page_title.count("(") > page_title.count(")")):
                page_title += " " + lines[body_start]
                body_start += 1

    sections: list[dict] = []
    current_title = page_title or (f"Key Ideas — Page {page_number}" if not unit_heading else "")
    current_points: list[str] = []
    current_point = ""
    current_unit = unit_heading

    def flush_point():
        nonlocal current_point
        point = _clean_point(current_point)
        if _point_is_useful(point) and point not in current_points:
            current_points.append(point)
        current_point = ""

    def flush_section():
        nonlocal current_points
        flush_point()
        if current_title:
            sections.append({
                "title": current_title,
                "unit": current_unit,
                "points": list(current_points),
                "page": page_number,
            })
        current_points = []

    for raw_line in lines[body_start:]:
        line = _normalize_line(raw_line)
        if not line or _is_noise(line):
            continue

        # New unit heading updates context; it is not itself a study card.
        if _is_cover_or_unit(line):
            flush_section()
            match = UNIT_RE.match(line)
            current_unit = (match.group(1).strip() if match else line) or line
            current_title = ""
            continue

        title_match = _new_topic_title(line)
        if title_match:
            flush_section()
            current_title = title_match[1]
            continue

        # Exam-tip banners are useful as separate revision cards.
        if line.startswith("🔴"):
            flush_section()
            current_title = "Exam Tip"
            current_point = _clean_point(line)
            flush_point()
            continue

        is_bullet = bool(BULLET_RE.match(raw_line))
        clean_line = _clean_point(line)
        if not clean_line:
            continue

        # Starred facts are still content. The star is removed from display.
        if is_bullet:
            flush_point()
            current_point = clean_line
            continue

        if current_point and _should_join(current_point, clean_line):
            current_point = current_point.rstrip("-") + " " + clean_line
        else:
            flush_point()
            current_point = clean_line

        if re.search(r"[.!?][\"')\]]*$", current_point):
            flush_point()

    flush_section()

    # Do not create a fake empty card when a page is a diagram-only slide,
    # unless it has a useful title worth pointing the learner back to.
    if not sections and page_title:
        sections.append({
            "title": page_title,
            "unit": current_unit,
            "points": [],
            "page": page_number,
        })

    return sections, unit_heading, document_title


def _title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").casefold()).strip()


def _point_score(point: str, tfidf_score: float) -> float:
    lower = point.casefold()
    score = min(len(point.split()), 34) / 34 + tfidf_score * 0.1
    if ":" in point or " = " in point or "→" in point:
        score += 0.12
    if re.search(r"\b(definition|means|refers to|is the|are the|known as|called)\b", lower):
        score += 0.18
    if re.search(r"\b(example|for instance|e\.g\.)\b", lower):
        score -= 0.05
    if re.fullmatch(r"[A-Z][A-Za-z0-9 /+-]{1,35}", point) and len(point.split()) <= 4:
        score -= 0.35
    return score


def _select_key_points(points: list[str], max_points: int) -> list[str]:
    if not points:
        return []
    ranked = rank_sentences(points)
    scores = {sentence: score for sentence, score in ranked}
    order = sorted(
        enumerate(points),
        key=lambda pair: _point_score(pair[1], scores.get(pair[1], 0.0)),
        reverse=True,
    )
    selected = {index for index, _ in order[:max_points]}
    return [point for index, point in enumerate(points) if index in selected]


def _main_idea(points: list[str]) -> str:
    if not points:
        return (
            "This source page contains little selectable text. It may rely on a diagram, "
            "image, or table. Review the original PDF page for the visual information."
        )

    idea = points[0].strip()

    # A safe, subject-independent readability adjustment for explicit definitions.
    # It changes only the connector; the definition itself remains source wording.
    definition_match = re.match(r"^(.{2,75}?)\s*=\s*(.+)$", idea)
    if definition_match:
        term = definition_match.group(1).strip(" :-")
        definition = definition_match.group(2).strip()
        idea = f"{term} means {definition}"

    if len(idea) > 420:
        idea = idea[:417].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
    return idea


def generate_summaries(
    pages_or_text,
    detailed_count: int = 250,
    revision_count: int = 200,
    max_points_per_card: int = 6,
) -> dict:
    """Convert a PDF's page text into general-purpose topic and revision cards.

    There are no subject-specific topic maps. Explicit headings/markers are used
    when available; otherwise the engine falls back to one card per slide/page.
    The content remains grounded in the source document.
    """
    if detailed_count < 1 or revision_count < 1 or max_points_per_card < 1:
        raise ValueError("Summary limits must be positive integers")

    if isinstance(pages_or_text, str):
        pages = pages_or_text.split("\f") if "\f" in pages_or_text else [pages_or_text]
    else:
        pages = list(pages_or_text or [])

    grouped: OrderedDict[str, dict] = OrderedDict()
    inherited_unit = ""
    document_title = "Study Notes"

    for page_number, page_text in enumerate(pages, start=1):
        sections, inherited_unit, detected_title = _parse_page(
            page_text, page_number, inherited_unit
        )
        if detected_title and document_title == "Study Notes":
            document_title = detected_title

        for section in sections:
            title = section["title"]
            key = _title_key(title)
            if not key:
                continue

            # Include unit context as metadata, but don't repeat it in the title.
            if key not in grouped:
                grouped[key] = {
                    "title": title,
                    "unit": section.get("unit", ""),
                    "points": [],
                    "source_pages": [],
                }
            group = grouped[key]
            if section.get("unit") and not group.get("unit"):
                group["unit"] = section["unit"]
            group["source_pages"].append(section["page"])
            for point in section.get("points", []):
                if point not in group["points"]:
                    group["points"].append(point)

    cards = []
    revisions = []

    for group in grouped.values():
        all_points = group["points"]
        key_points = _select_key_points(all_points, max_points_per_card)
        pages_for_topic = sorted(set(group["source_pages"]))
        examples = [
            point for point in all_points
            if re.search(r"\b(example|for instance|e\.g\.)\b", point, re.I)
        ][:3]

        overview = _main_idea(all_points)
        unit = group.get("unit", "")
        card = {
            "title": group["title"],
            "unit": unit,
            "overview": overview,
            "explanation": overview,
            "key_points": key_points,
            "examples": examples,
            "source_pages": pages_for_topic,
            "self_check": f"Can you explain the main ideas of {group['title']} without looking at the PDF?",
            "understand_prompt": f"Can you explain the main ideas of {group['title']} in your own words?",
        }
        cards.append(card)

        if key_points:
            revisions.append({
                "title": group["title"],
                "prompt": f"Recall one important point about {group['title']}.",
                "fact": key_points[0],
                "answer": key_points[0],
                "source_pages": pages_for_topic,
            })

    cards = cards[:detailed_count]
    revisions = revisions[:revision_count]

    return {
        "document_title": document_title,
        "detailed": cards,
        "quick_revision": revisions,
        "notes": (
            "Created offline from the uploaded PDF. Topic headings and key points are "
            "organized from the source text; they are not AI-rewritten explanations. "
            "Check diagrams, scanned pages, tables, and calculations in the original PDF."
        ),
    }
