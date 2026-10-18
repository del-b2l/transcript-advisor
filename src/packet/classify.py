import re
from dataclasses import dataclass

"""
Classifying pages based on their text content. 
- Thresholds -> min. score needed to classify a page as exemption form / transcript.
- Signal patterns -> define specific keywords or phrases to indicate presence of these docs.
"""

FORM_THRESHOLD = 5
TRANSCRIPT_THRESHOLD = 5

FORM_SIGNALS = {
    r"exemption request form": 5,
    r"nuces courses": 3,
    r"already passed courses": 3,
    r"study plan": 2,
}
TRANSCRIPT_SIGNALS = {
    r"\btranscript\b": 1,
    r"\bcgpa\b": 2,
    r"\bgpa\b": 1,
    r"\b(fall|spring|summer)\s+\d{4}\b": 2,
    r"credit hours|\bcrd\b|cr\.\s?hrs": 1,
    r"\bgrade\b|\bgrd\b": 1,
}


@dataclass
class PageClass:
    label: str  # exemption_form | transcript | skip
    form_score: int
    transcript_score: int


def _score(text: str, signals: dict) -> int:
    return sum(w for pat, w in signals.items() if re.search(pat, text)) # scoring function to sum weights of matched patterns in text


def classify_page(items: list[dict]) -> PageClass:
    """
    Classify from OCR items. The text is used in memory only, never stored.
        - Parameters: [items] list of OCR items, each item is a dict with a "text" key
    """
    text = " ".join(i["text"] for i in items).lower()
    f = _score(text, FORM_SIGNALS)
    t = _score(text, TRANSCRIPT_SIGNALS)
    if f >= FORM_THRESHOLD:  # form checked first, so it is never called a transcript
        label = "exemption_form"
    elif t >= TRANSCRIPT_THRESHOLD:
        label = "transcript"
    else:
        label = "skip"
    return PageClass(label, f, t)