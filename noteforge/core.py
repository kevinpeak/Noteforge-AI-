import pdfplumber
import re
from nltk.tokenize import sent_tokenize
from nltk.corpus import stopwords
from sklearn.feature_extraction.text import TfidfVectorizer
import random
from nltk import pos_tag


def extract_text(pdf_path):

    """ Extract text from a PDF file.

    Args:
        pdf_path: Path of the PDF document.

    Returns:
        Extracted text as a single string.   """

    extracted_text = []

    try:
        with pdfplumber.open(pdf_path) as pdf:

            for page in pdf.pages:
                text = page.extract_text()

                if text:
                    extracted_text.append(text)

        return "\n".join(extracted_text)

    except FileNotFoundError:
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    except Exception as error:
        raise RuntimeError(
            f"Unable to extract PDF text: {error}"
        ) from error



def clean_text(text):
    """Clean extracted PDF text."""

    # Replace multiple spaces and tabs
    text = re.sub(r'[ \t]+', ' ', text)

    # Replace multiple line breaks
    text = re.sub(r'\n+', '\n', text)

    return text.strip()



def split_sentences(text):
    """ Split PDF text into meaningful sentences.
        Handles headings, bullets and wrapped paragraphs. """

    lines = [line.strip() for line in text.splitlines() if line.strip()]

    sentences = []
    paragraph_lines = []

    def flush_paragraph():
        if paragraph_lines:
            paragraph = " ".join(paragraph_lines)

            for sentence in sent_tokenize(paragraph):
                sentence = sentence.strip()
                if sentence:
                    sentences.append(sentence)

            paragraph_lines.clear()

    for line in lines:

        # Detect bullets and numbered list items
        bullet_match = re.match(
            r"^(?:[•▪◦‣*-]\s+|\d+[.)]\s+)",
            line
        )

        # Ignore short section headings
        numbered_heading = (
            bool(re.match(r"^\d+[.)]\s+", line))
            and len(re.sub(r"^\d+[.)]\s+", "", line).split()) <= 6
            and not re.search(r"[.!?]$", line)
        )

        short_heading = (
            not bullet_match
            and len(line.split()) <= 5
            and not re.search(r"[.!?]$", line)
        )

        if numbered_heading or short_heading:
            flush_paragraph()
            continue

        # Process bullet points separately
        if bullet_match:
            flush_paragraph()

            content = re.sub(
                r"^(?:[•▪◦‣*-]\s+|\d+[.)]\s+)",
                "",
                line
            )

            sentences.extend(
                s.strip() for s in sent_tokenize(content) if s.strip()
            )

        else:
            # Join wrapped paragraph lines
            paragraph_lines.append(line)

    flush_paragraph()

    return sentences




def top_terms(sentences, top_n=10):
    """ Extract important keywords using TF-IDF.

    Args:
        sentences: List of sentences from notes.
        top_n: Number of keywords to return.

    Returns:
        List of (keyword, score) tuples.  """

    if top_n < 1:
        raise ValueError("top_n must be at least 1")

    # Remove empty sentences
    documents = [
        sentence.strip()
        for sentence in sentences
        if sentence and sentence.strip()
    ]

    if not documents:
        return []

    # Load English stopwords
    english_stopwords = stopwords.words("english")

    # Initialize TF-IDF vectorizer
    vectorizer = TfidfVectorizer(
                 stop_words=english_stopwords,
                 token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z]+\b",
                 ngram_range=(1, 2)
                )

    # Calculate TF-IDF scores
    try:
        tfidf_matrix = vectorizer.fit_transform(documents)
    except ValueError as error:
        if "empty vocabulary" in str(error).lower():
            return []
        raise

    # Get keywords and their scores
    words = vectorizer.get_feature_names_out()
    scores = tfidf_matrix.sum(axis=0).tolist()[0]

    # Rank keywords from highest to lowest score
    ranked_terms = sorted(
        zip(words, scores),
        key=lambda item: item[1],
        reverse=True
    )

    return [
        (word, round(float(score), 4))
        for word, score in ranked_terms[:top_n]
    ]




def generate_distractors(answer, keywords, sentence="", count=3):
    """
    Generate distractors with the same grammatical
    category and similar TF-IDF scores as the answer.
    """

    answer = answer.strip().lower()

    if not answer or count < 1:
        return []

    # Identify the grammatical category
    def get_word_type(term):
        tags = pos_tag(term.split())
        tag = tags[-1][1]

        if tag.startswith("NN"):
            return "noun"
        elif tag.startswith("VB"):
            return "verb"
        elif tag.startswith("JJ"):
            return "adjective"
        elif tag.startswith("RB"):
            return "adverb"

        return "other"

    answer_type = get_word_type(answer)

    # Find the answer's TF-IDF score
    answer_score = next(
        (
            float(score)
            for word, score in keywords
            if word.lower() == answer
        ),
        None
    )

    candidates = []
    seen = set()

    for word, score in keywords:

        word = word.strip()
        word_lower = word.lower()

        if not word:
            continue

        if word_lower == answer:
            continue

        if word_lower in seen:
            continue

        # Prefer the same number of words
        if len(word.split()) != len(answer.split()):
            continue

        # Require the same grammatical category
        if get_word_type(word) != answer_type:
            continue

        # Don't use words already present in the question
        if sentence and re.search(
            rf"(?<!\w){re.escape(word)}(?!\w)",
            sentence,
            flags=re.IGNORECASE
        ):
            continue

        candidates.append((word, float(score)))
        seen.add(word_lower)

    # Rank candidates by similarity of TF-IDF score
    if answer_score is not None:  
        candidates.sort(
            key=lambda item: abs(item[1] - answer_score)
        )
    else:
        candidates.sort(
            key=lambda item: item[1],
            reverse=True
        )

    if len(candidates) < count:
        return []

    return [
        word for word, score in candidates[:count]
    ]




def generate_question(sentence, answer, keywords):
    """ Generate a fill-in-the-blank MCQ with four options. """

    # 1. Validate the input sentence
    if not sentence or not answer:
        return None

    sentence = sentence.strip()
    answer = answer.strip()

    # 2. Reject multi-line or incomplete text
    if "\n" in sentence:
        return None

    if len(sentence.split()) < 6:
        return None

    # 3. Ensure the sentence ends with punctuation
    if not re.search(r"[.!?]$", sentence):
        return None

    # 4. Find the correct answer in the sentence
    pattern = re.compile(
        rf"(?<!\w){re.escape(answer)}(?!\w)",
        flags=re.IGNORECASE
    )

    if not pattern.search(sentence):
        return None

    # 5. Generate three incorrect options
    distractors = generate_distractors(
        answer,
        keywords,
        sentence=sentence,
        count=3
    )

    # 6. Ensure exactly three distractors are available
    if len(distractors) != 3:
        return None

    # 7. Replace the correct answer with a blank
    question_text = pattern.sub(
        "________",
        sentence,
        count=1
    )

    # 8. Combine correct answer and distractors
    options = [answer] + distractors

    # 9. Shuffle the options randomly
    random.shuffle(options)

    # 10. Return the generated question
    return {
        "question": question_text,
        "options": options,
        "answer": answer
    }

 


