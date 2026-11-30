"""Subject-independent, source-grounded definition MCQ generation.

Conservative offline baseline: use only clear term/definition pairs from the
uploaded material. Question stems are domain-neutral. Distractors come from the
same unit/chapter/presentation, not from unrelated built-in subject lists.
"""
from __future__ import annotations

from difflib import SequenceMatcher
import random
import re

BULLET_RE = re.compile(r"^\s*(?:[•▪◦‣*➢✓☑◆★–—-])\s*")
UNIT_RE = re.compile(r"\b(unit|chapter|module|lecture)\s*([0-9]+|[ivxlcdm]+)?\b", re.I)
CONNECTORS = {"of", "the", "and", "for", "or", "to", "in", "on", "by", "with", "from"}
GENERIC_LABELS = {
    "chapter", "unit", "module", "section", "topic", "example", "examples",
    "solution", "sol", "problem", "practice", "contents", "index", "references",
    "objectives", "overview", "introduction", "conclusion", "summary", "definition",
    "basic concept", "key points", "learning outcomes", "goal", "objective", "purpose",
    "scope", "importance", "significance", "types", "advantages", "disadvantages",
    "effects", "causes", "remedies", "problems", "concerns", "applications", "features",
    "characteristics", "red starred points", "speaker notes", "slide notes", "agenda",
    "sources", "methods", "strategy", "principles", "penalties", "led by", "depleted by",
    "natural", "urban", "industrial", "biomedical", "physical", "chemical",
    "concentration", "important", "times", "greek", "base", "t2", "t3", "t4",
    "issues", "initially", "caused by", "example detritus", "depleted by",
}
BAD_STARTS = {
    "a", "an", "the", "this", "that", "these", "those", "once", "when", "if",
    "as", "after", "before", "during", "because", "e.g", "eg", "for", "from",
    "in", "at", "to", "by", "walk", "fill", "point", "keep", "say", "invite",
    "trace", "select", "choose", "read", "look", "remember", "explain", "describe",
    "discuss", "consider", "check", "it", "there", "they", "he", "she",
}
BAD_DEFINITION_STARTS = {
    "of", "on", "to", "from", "by", "with", "at", "in", "as", "and", "but", "or",
}
BAD_ENDINGS = {
    "a", "an", "the", "to", "of", "and", "or", "with", "when", "because", "be",
    "is", "are", "was", "were", "has", "have", "will", "can", "keeps", "attached",
    "until", "from", "for", "some", "many", "which", "that", "who",
    "least", "most", "each", "without", "more", "less", "another", "other",
}

DELIMITED_PAIR_RE = re.compile(
    r"^(?P<term>[A-Za-z][A-Za-z0-9/&()'’.,+-]*(?:\s+[A-Za-z][A-Za-z0-9/&()'’.,+-]*){0,4})"
    r"\s*(?::|=|\s+[–—-]\s+)\s*(?P<definition>.+)$"
)
SENTENCE_PAIR_RE = re.compile(
    r"^(?P<term>[A-Z][A-Za-z0-9/&()'’.-]*(?:\s+(?:[A-Z][A-Za-z0-9/&()'’.-]*|"
    r"of|the|and|for|or|to|in|on|by|with)){0,4})\s+"
    r"(?P<connector>is defined as|can be defined as|refers to|is known as|"
    r"are known as|denotes|means|is|are|allows|consists of|includes|refers to)\s+(?P<definition>.+)$",
)
DEFINITION_START_RE = re.compile(
    r"^(?:a\b|an\b|the\b|all\b|any\b|when\b|if\b|it\b|process\b|"
    r"allows\b|refers\s+to\b|is\s+defined\b|are\s+defined\b|maximum\b|"
    r"minimum\b|layer\b|zone\b|amount\b|gradual\b|introduction\b)", re.I
)
GENERIC_STEMS = (
    "Which concept best matches this description?",
    "Which term is described in the statement below?",
    "Read the explanation and identify the matching concept.",
    "The following definition refers to which term?",
    "Select the concept that matches the explanation.",
    "Which term is being defined here?",
)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _valid_term(term: str) -> bool:
    term = _normalize(term).strip(" :;,.–—-")
    words = term.split()
    if not term or len(term) > 55 or len(words) > 5:
        return False
    if term.casefold() in GENERIC_LABELS:
        return False
    if len(words) == 1 and not (words[0][:1].isupper() or words[0].isupper()):
        return False
    if words[0].casefold() in BAD_STARTS:
        return False
    if re.fullmatch(r"(?:unit|chapter|slide|page)?\s*\d+[.:]?$", term, re.I):
        return False
    if term.startswith(("(", "[", "{")) or re.search(r"\b(?:page|slide)\s*\d+\b", term, re.I):
        return False
    # Multiword answers must look like named concepts, not sentence fragments.
    if len(words) > 1:
        for word in words:
            clean = word.strip(".,:;()[]{}")
            if not clean or clean.casefold() in CONNECTORS:
                continue
            if not clean[0].isupper() and not clean.isupper():
                return False
    return True


def _hide_leading_term_reference(term: str, definition: str) -> str:
    """Remove a repeated answer from the start of its own explanation.

    Lecture notes commonly use headings such as ``One-to-One Model`` followed
    by ``The one-to-one model allows ...``. Rejecting every definition that
    repeats its heading discards exactly the useful concept descriptions needed
    for a quiz. Replace that leading reference with a neutral pronoun so the
    question remains answerable without giving away the answer.
    """
    value = _normalize(definition).strip(" •-–—:;,. ")
    pattern = re.compile(
        r"^(?:(?:the|a|an)\s+)?" + re.escape(_normalize(term)
        ) + r"(?=$|[\s,.;:!?])(?P<tail>.*)$",
        re.IGNORECASE,
    )
    match = pattern.match(value)
    if match:
        tail = match.group("tail").strip(" \t,;:-–—")
        if not tail:
            return ""
        # Preserve singular/plural agreement where the term makes it clear.
        last_word = re.sub(r"[^a-z]", "", term.casefold().split()[-1])
        plural = last_word.endswith("s") and not last_word.endswith(("ss", "us", "is"))
        subject = "They" if plural else "It"
        return _normalize(f"{subject} {tail[0].lower() + tail[1:]}")

    # A repeated answer later in the sentence would leak the key. Do not build
    # an identification question from that sentence.
    if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", value, re.IGNORECASE):
        return ""
    return value


def _valid_definition(definition: str, term: str) -> bool:
    definition = _normalize(definition).strip(" •-–—:;,. ")
    words = definition.split()
    if len(words) < 6 or len(words) > 42:
        return False
    if words[0].casefold().strip(".,;:") in BAD_DEFINITION_STARTS:
        return False
    if words[-1].casefold().strip(".,;:") in BAD_ENDINGS:
        return False
    if re.match(r"^(?:unit|chapter|slide|page)\s*\d+\b", definition, re.I):
        return False
    if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", definition, re.I):
        return False
    # Reject mostly numeric/table fragments and incomplete rows.
    alpha_words = sum(any(ch.isalpha() for ch in word) for word in words)
    if alpha_words < max(4, len(words) // 2):
        return False
    if re.search(r"\b(?:CT|TAT|WT|P[0-9])\s+(?:CT|TAT|WT|P[0-9])\b", definition, re.I):
        return False
    return True



def _extend_wrapped_definition(lines: list[str], start_index: int, definition: str) -> str:
    """Join obvious PDF line wraps when a definition ends mid-phrase."""
    parts = [_normalize(definition)]
    for offset in range(1, 4):
        next_index = start_index + offset
        if next_index >= len(lines):
            break
        raw = lines[next_index].strip()
        if not raw:
            break
        had_bullet = bool(BULLET_RE.match(raw))
        candidate = _normalize(BULLET_RE.sub("", raw))
        if not candidate:
            break
        if DELIMITED_PAIR_RE.match(candidate) or SENTENCE_PAIR_RE.match(candidate):
            break
        # A new capitalized bullet is probably a separate fact, not a continuation.
        if candidate[:1].isupper() and not candidate[:1].islower():
            break
        # Continue only for a lowercase wrapped line; this avoids merging adjacent facts.
        if not candidate[:1].islower():
            break
        parts.append(candidate)
        if candidate.endswith((".", "!", "?")):
            break
    return _normalize(" ".join(parts))

def _unit_scope(lines: list[str], current_scope: str, first_unit: int) -> tuple[str, int]:
    """Use only broad unit/chapter boundaries, not every subheading."""
    for raw in lines:
        line = _normalize(BULLET_RE.sub("", raw))
        match = UNIT_RE.search(line)
        if match:
            # Avoid interpreting a normal sentence mentioning 'module' as a boundary.
            if len(line.split()) <= 12 and (line.isupper() or line[:1].isupper()):
                current_scope = line[:100]
                first_unit += 1
                return current_scope, first_unit
        if not current_scope and line and len(line.split()) <= 10:
            current_scope = line[:100]
    return current_scope or "This presentation", first_unit


def _extract_records(source: str | list[str]) -> list[dict]:
    pages = source.split("\f") if isinstance(source, str) and "\f" in source else (
        source.splitlines() if isinstance(source, str) else list(source or [])
    )
    # Normalize input to source units. A string is one unit; a list preserves PDF pages/PPTX slides.
    if isinstance(source, str):
        units = [source]
    else:
        units = [str(value or "") for value in pages]

    records: list[dict] = []
    current_scope = ""
    scope_number = 0
    group_number = 0

    for unit_index, unit_text in enumerate(units, start=1):
        lines = unit_text.splitlines()
        inside_speaker_notes = False
        # Carry the current unit/chapter scope across page boundaries.
        for index, raw_line in enumerate(lines):
            raw = raw_line.strip()
            if not raw:
                continue
            if raw.casefold().startswith("speaker notes:"):
                inside_speaker_notes = True
                continue
            if inside_speaker_notes:
                continue
            line = _normalize(BULLET_RE.sub("", raw))
            # Numbered concept headings are common in lecture notes (for example,
            # "2. One-to-One Model" or "3.1 Many-to-Many Model"). Keep the
            # numbering for section detection above, but remove it from the label.
            line = re.sub(r"^\d+(?:\.\d+)*[.)]?\s+", "", line)
            if not line:
                continue

            unit_match = UNIT_RE.search(line)
            if unit_match and len(line.split()) <= 12 and (line.isupper() or line[:1].isupper()):
                new_scope = line[:100]
                if new_scope.casefold() != current_scope.casefold():
                    current_scope = new_scope
                    scope_number += 1
                    group_number += 1
                continue
            if not current_scope and len(line.split()) <= 10:
                current_scope = line[:100]
                scope_number = max(scope_number, 1)
                group_number += 1

            # Explicit numbered/marked subsection headings define a related
            # distractor pool. Plain headings are deliberately not treated as
            # boundaries because many slide decks use a heading as a concept name.
            is_subsection = bool(re.match(r"^(?:[◆★▪◦➢✓]\s*|\d+\.\d+(?:\.\d+)*\s*)", raw))
            if is_subsection and not (DELIMITED_PAIR_RE.match(line) or SENTENCE_PAIR_RE.match(line)):
                group_number += 1

            explicit = DELIMITED_PAIR_RE.match(line)
            sentence = SENTENCE_PAIR_RE.match(line)
            term = definition = None
            if explicit:
                term, definition = explicit.group("term"), _extend_wrapped_definition(lines, index, explicit.group("definition"))
            elif sentence:
                term = re.sub(r"^(?:a|an|the)\s+", "", sentence.group("term"), flags=re.I)
                definition = _extend_wrapped_definition(lines, index, sentence.group("definition"))
            else:
                # A named heading may be followed by a clear defining sentence.
                if index + 1 < len(lines) and _valid_term(line):
                    next_line = _normalize(BULLET_RE.sub("", lines[index + 1].strip()))
                    if next_line and DEFINITION_START_RE.match(next_line):
                        term, definition = line, _extend_wrapped_definition(lines, index + 1, next_line)

            if term and definition and _valid_term(term):
                clean_term = _normalize(term).strip(" :;,.–—-")
                clean_definition = _hide_leading_term_reference(clean_term, definition)
                if not clean_definition or not _valid_definition(clean_definition, clean_term):
                    continue
                records.append({
                    "term": clean_term,
                    "definition": clean_definition,
                    "line": index,
                    "unit": unit_index,
                    "scope": current_scope or "This presentation",
                    "scope_number": scope_number,
                    "group_number": group_number,
                })

    # Deduplicate repeated labels and near-identical definitions.
    unique: dict[str, dict] = {}
    for record in records:
        key = record["term"].casefold()
        existing = unique.get(key)
        if existing is None or len(record["definition"]) > len(existing["definition"]):
            unique[key] = record
    return list(unique.values())


def extract_definition_pairs(text: str | list[str]) -> list[tuple[str, str]]:
    """Return source-extracted concept/definition pairs for diagnostics/tests."""
    return [(item["term"], item["definition"]) for item in _extract_records(text)]


def _similarity(left: str, right: str) -> float:
    a = re.sub(r"[^a-z0-9]+", " ", left.casefold()).strip()
    b = re.sub(r"[^a-z0-9]+", " ", right.casefold()).strip()
    return SequenceMatcher(None, a, b).ratio()


def _word_overlap(left: str, right: str) -> float:
    a = {w for w in re.findall(r"[a-z0-9]+", left.casefold()) if w not in CONNECTORS}
    b = {w for w in re.findall(r"[a-z0-9]+", right.casefold()) if w not in CONNECTORS}
    return len(a & b) / len(a | b) if a and b else 0.0


def _make_options(answer_record: dict, records: list[dict], rng: random.Random) -> list[str]:
    answer = answer_record["term"]
    # Same marked subsection or, for unmarked lecture documents, the same chapter.
    def eligible(record: dict) -> bool:
        return (
            record["term"].casefold() != answer.casefold()
            and _similarity(record["term"], answer) < 0.97
            and _word_overlap(record["term"], answer) < 0.95
        )

    # Prefer concepts from the same small subsection. In many PDFs/PPTs, each
    # concept heading is numbered or bulleted, so a strict group-only filter
    # isolates every term and leaves it with no distractors. Widen to the same
    # unit/chapter scope before giving up; never pull answers from another file.
    candidates = [
        record for record in records
        if record["group_number"] == answer_record["group_number"] and eligible(record)
    ]
    if len(candidates) < 3:
        candidates = [
            record for record in records
            if record["scope_number"] == answer_record["scope_number"] and eligible(record)
        ]
    if len(candidates) < 3:
        same_scope = [
            record for record in records
            if record["scope"].casefold() == answer_record["scope"].casefold() and eligible(record)
        ]
        if len(same_scope) >= 3:
            candidates = same_scope
    if len(candidates) < 3:
        return []

    # Prefer alternatives whose definitions use related vocabulary and whose terms
    # have comparable specificity. Only source-derived concepts are used.
    target_words = set(re.findall(r"[a-z0-9]+", answer_record["definition"].casefold()))
    scored = []
    for record in candidates:
        words = set(re.findall(r"[a-z0-9]+", record["definition"].casefold()))
        shared = len(target_words & words) / max(1, len(target_words | words))
        length_gap = abs(len(record["term"].split()) - len(answer.split()))
        scored.append((shared - 0.08 * length_gap, record["term"]))
    scored.sort(key=lambda item: item[0], reverse=True)
    pool = [term for _, term in scored[:min(10, len(scored))]]
    options = rng.sample(pool, 3) + [answer]
    rng.shuffle(options)
    return options


def generate_quiz(text: str | list[str], num_questions: int = 10, seed: int | None = None) -> list[dict]:
    """Generate subject-agnostic MCQs from explicit, source-supported definitions.

    Accepts either one text string or a list of page/slide strings. Returns the
    same question dictionaries expected by NoteForge's current quiz interface.
    """
    if not isinstance(num_questions, int) or isinstance(num_questions, bool) or num_questions < 1:
        raise ValueError("num_questions must be a positive integer")
    if isinstance(text, str):
        if not text.strip():
            return []
    elif not text or not any(str(block).strip() for block in text):
        return []

    records = _extract_records(text)
    if len(records) < 4:
        return []

    rng = random.Random(seed)
    shuffled = list(records)
    rng.shuffle(shuffled)
    questions: list[dict] = []
    used_definitions: list[str] = []

    for record in shuffled:
        normalized_definition = re.sub(r"[^a-z0-9]+", " ", record["definition"].casefold()).strip()
        if any(_similarity(normalized_definition, old) > 0.88 for old in used_definitions):
            continue
        options = _make_options(record, records, rng)
        if len(options) != 4:
            continue
        questions.append({
            "question": f"{rng.choice(GENERIC_STEMS)}\n\n{record['definition']}",
            "options": options,
            "answer": record["term"],
            "explanation": f"{record['term']}: {record['definition']}",
            "question_type": "definition",
            "source_section": record["scope"],
            "source_unit": record["unit"],
        })
        used_definitions.append(normalized_definition)
        if len(questions) >= num_questions:
            break
    return questions
