import re
import string
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from app.services.scrapers.base import RawRecord

# ---------------------------------------------------------------------------
# 1. Sentence boundary segmentation
# ---------------------------------------------------------------------------

ABBREVIATIONS = [
    "e.g.", "i.e.", "et al.", "fig.", "figs.", "eq.", "eqs.", "ref.", "refs.",
    "vol.", "no.", "pp.", "dept.", "approx.", "vs.", "dr.", "prof.",
]

_ABBREVIATION_PLACEHOLDER = ""  # Unicode Private Use Area char - never appears in real text

_ABBREVIATION_PATTERN = re.compile(
    "|".join(re.escape(abbr) for abbr in sorted(ABBREVIATIONS, key=len, reverse=True)),
    re.IGNORECASE,
)

_WHITESPACE_PATTERN = re.compile(r"\s+")
_SENTENCE_SPLIT_PATTERN = re.compile(r"(?<=[.!?])\s+")
_TRAILING_PUNCTUATION = string.punctuation + " "


def _mask_abbreviations(text: str) -> str:
    return _ABBREVIATION_PATTERN.sub(lambda m: m.group(0).replace(".", _ABBREVIATION_PLACEHOLDER), text)


def tokenize_sentences(text: str) -> List[str]:
    """Splits text into sentence units without breaking on known abbreviations."""
    if not text:
        return []

    normalized = _WHITESPACE_PATTERN.sub(" ", text).strip()
    if not normalized:
        return []

    masked = _mask_abbreviations(normalized)
    candidates = _SENTENCE_SPLIT_PATTERN.split(masked)

    sentences: List[str] = []
    for candidate in candidates:
        restored = candidate.replace(_ABBREVIATION_PLACEHOLDER, ".")
        cleaned = _WHITESPACE_PATTERN.sub(" ", restored).strip()
        cleaned = cleaned.rstrip(_TRAILING_PUNCTUATION).strip()
        if cleaned:
            sentences.append(cleaned)
    return sentences


# ---------------------------------------------------------------------------
# 2. Engineering relational predicate lexicon
# ---------------------------------------------------------------------------

# Root forms (not full infinitives) for ~130 engineering action verbs, matched
# against inflected surface forms (-s, -es, -ed, -ing, -ion(s), -ation(s)) via
# regex suffix alternation in `_verb_pattern_fragment` below. A handful of
# roots are given as whole words rather than stripped stems (e.g. "boost",
# "cluster", "tune") because their base verb doesn't end in a silent "e" that
# needs to be re-inserted before adding a vowel-initial suffix.
ENGINEERING_VERB_ROOTS = {
    # Optimization, Performance & Efficiency
    "optimiz", "accelerat", "enhanc", "maximiz", "minimiz", "boost", "scal",
    "streamlin", "outperform", "upgrad", "speed", "refin", "elevat", "leverag",

    # Design, Synthesis, Fabrication & Manufacturing
    "synthesiz", "fabricat", "manufactur", "construct", "assembl", "etch",
    "print", "deposit", "dope", "prototyp", "formulat", "develop", "engineer",
    "architect", "generat", "produc",

    # Interfacing, Integration & Coupling
    "interfac", "integrat", "coupl", "decoupl", "embed", "interconnect",
    "bridg", "encapsulat", "hybridiz", "link", "bind", "fus", "mesh",

    # Control, Modulation, Actuation & Dynamics
    "modulat", "regulat", "actuat", "stabiliz", "dampen", "tune", "calibrat",
    "trigger", "synchroniz", "driv", "attenuat", "switch", "govern", "steer",

    # Computation, Machine Learning & Signal Processing
    "comput", "decod", "encod", "pars", "compil", "simulat", "model",
    "predict", "classifi", "train", "quantiz", "pipelin", "infer", "cluster",
    "vectoriz", "sampl", "filter", "compress", "process", "interpolat",

    # Chemical, Thermal, Fluid & Material Interactions
    "catalyz", "dissipat", "conduct", "insulat", "react", "oxidiz", "reduc",
    "adsorb", "absorb", "alloy", "crystalliz", "diffus", "cool", "heat",
    "evaporat", "liquefi", "polymeriz", "passivat",

    # Fault Detection, Mitigation, Structural Integrity & Safety
    "mitigat", "suppress", "isolat", "shield", "resist", "withstand",
    "prevent", "diagnos", "rectifi", "bypass", "reinforc", "harden", "secur",

    # Mathematical Derivation, Validation & Measurement
    "validat", "verifi", "benchmark", "deriv", "calculat", "estimat",
    "measur", "evaluat", "quantifi", "characteriz", "corroborat",

    # Additional fabrication, energy, and precision-mechanics roots
    "innovat", "automat", "digitiz", "standardiz", "customiz", "visualiz",
    "normaliz", "laminat", "ventilat", "irrigat", "excavat", "renovat",
    "lubricat", "pressuriz", "throttl", "combust", "ignit", "propel",
    "navigat", "guid", "hover", "glid", "dock", "recycl", "purifi",
    "filtrat", "distill", "separat", "dilut", "concentrat", "titrat",
    "sinter", "anodiz", "galvaniz", "electroplat", "encrypt", "decrypt",
    "authenticat", "authoriz", "weld", "solder", "grind", "polish",
    "temper", "anneal", "extrud", "erect", "anchor", "brac", "torqu",
    "launch", "orbit", "land",
}

_VOWELS = set("aeiou")


def _verb_pattern_fragment(root: str) -> str:
    """Builds a suffix-tolerant regex fragment for one engineering verb root.

    English inflection isn't fully regular (irregular forms like "withstood"
    or doubled consonants like "inferred" aren't derivable from a suffix
    rule), so this covers the common regular forms rather than attempting a
    full lemmatizer:
      - roots ending in "i" are treated as a y -> i conversion (classifi ->
        classify/classifies/classified/classifying);
      - roots already ending in "e" (e.g. "tune") are normalized by
        stripping it before the uniform suffix set is applied, so both the
        base form and -ed/-ing inflect correctly;
      - every other root gets the base suffix set directly.
    """
    if root.endswith("i"):
        stem = re.escape(root[:-1])
        return rf"{stem}(?:y|ies|ied|ying)"
    base = root[:-1] if root.endswith("e") else root
    stem = re.escape(base)
    return rf"{stem}(?:e|es|ed|ing|ion|ions|ation|ations|s)?"


_VERB_PATTERN_FRAGMENTS = [_verb_pattern_fragment(verb) for verb in ENGINEERING_VERB_ROOTS]
ENGINEERING_VERB_PATTERN = re.compile(
    r"\b(?:" + "|".join(_VERB_PATTERN_FRAGMENTS) + r")\b",
    re.IGNORECASE,
)


def _find_verbs(text: str) -> List[str]:
    """Returns distinct matched predicate forms, deduped case-insensitively
    while preserving the first-seen surface form for display."""
    seen: Dict[str, str] = {}
    for match in ENGINEERING_VERB_PATTERN.finditer(text):
        word = match.group(0)
        key = word.lower()
        if key not in seen:
            seen[key] = word
    return list(seen.values())


# ---------------------------------------------------------------------------
# 3. Cross-keyword correlation & confidence scoring
# ---------------------------------------------------------------------------

@dataclass
class EvaluatedRecord:
    title: str
    authors: List[str] = field(default_factory=list)
    year: Optional[int] = None
    citations: int = 0
    sourceName: str = "unknown"
    documentUrl: Optional[str] = None
    pdfUrl: Optional[str] = None
    doiOrId: Optional[str] = None
    confidenceScore: float = 0.0
    confidenceTier: str = "LOW"
    evidenceType: str = "Same document"
    extractedSentence: Optional[str] = None
    linkingVerbs: List[str] = field(default_factory=list)
    scoreRationale: str = ""


def _term_pattern(term: str) -> re.Pattern:
    return re.compile(rf"\b{re.escape(term.strip())}\b", re.IGNORECASE)


def _contains_term(text: str, term: str) -> bool:
    if not term or not text:
        return False
    return _term_pattern(term).search(text) is not None


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(value, high))


def _base_fields(record: RawRecord) -> dict:
    return {
        "title": record.title,
        "authors": list(record.authors),
        "year": record.year,
        "citations": record.citations,
        "sourceName": record.source_name,
        "documentUrl": record.doc_url,
        "pdfUrl": record.pdf_url,
        "doiOrId": record.doi_or_patent_id,
    }


def _format_verb_list(verbs: List[str]) -> str:
    quoted = [f"'{v}'" for v in verbs]
    if len(quoted) == 1:
        return quoted[0]
    if len(quoted) == 2:
        return f"{quoted[0]} and {quoted[1]}"
    return ", ".join(quoted[:-1]) + f", and {quoted[-1]}"


def _rationale_same_sentence(verbs: List[str], channel_a: str, channel_b: str) -> str:
    if verbs:
        predicate_word = "predicate" if len(verbs) == 1 else "predicates"
        return (
            f"Direct engineering {predicate_word} {_format_verb_list(verbs)} link "
            f"[{channel_a}] and [{channel_b}] inside a single sentence (High Confidence)."
        )
    return (
        f"[{channel_a}] and [{channel_b}] co-occur within the same sentence "
        f"without a direct engineering predicate (High Confidence)."
    )


def _rationale_adjacent(verbs: List[str], channel_a: str, channel_b: str) -> str:
    if verbs:
        return (
            f"Terms [{channel_a}] and [{channel_b}] co-occur across adjacent sentences, "
            f"alongside engineering predicate(s) {_format_verb_list(verbs)} (Moderate Confidence)."
        )
    return (
        f"Terms [{channel_a}] and [{channel_b}] co-occur across adjacent sentences "
        f"without a direct single-clause predicate (Moderate Confidence)."
    )


def _rationale_same_document(channel_a: str, channel_b: str) -> str:
    return (
        f"[{channel_a}] and [{channel_b}] both appear within the same document but in "
        f"disconnected sentences, with no direct linking clause found (Low Confidence)."
    )


def _rationale_no_overlap(channel_a: str, channel_b: str) -> str:
    return (
        f"[{channel_a}] and [{channel_b}] were matched by the source's search index, but do "
        f"not both appear verbatim in the retrieved title/abstract text (Low Confidence)."
    )


def _rationale_single_channel(
    channel_a: str, freq: int, title_hit: bool, verbs: List[str], citations: int, tier: str
) -> str:
    parts = [f"'{channel_a}' appears {freq} time{'s' if freq != 1 else ''} in the retrieved text"]
    if title_hit:
        parts.append("including the title")
    if verbs:
        parts.append(f"alongside engineering predicate(s) {_format_verb_list(verbs)}")
    parts.append(f"with {citations} citation(s)")
    tier_label = {"HIGH": "High", "MODERATE": "Moderate", "LOW": "Low"}[tier]
    return ", ".join(parts) + f" ({tier_label} Confidence, direct match)."


def _score_same_sentence(verbs: List[str], citations: int) -> float:
    score = 70.0 + 6.0 * len(verbs)
    if citations > 20:
        score += 4.0
    return _clamp(score, 70.0, 98.0)


def _score_adjacent(verbs: List[str]) -> float:
    return _clamp(48.0 + 6.0 * len(verbs), 48.0, 66.0)


def _score_same_document(verbs: List[str]) -> float:
    return _clamp(25.0 + 3.0 * len(verbs), 25.0, 44.0)


def _evaluate_dual_channel(
    record: RawRecord, channel_a: str, channel_b: str, sentences: List[str], full_text: str
) -> EvaluatedRecord:
    a_hits = {i for i, s in enumerate(sentences) if _contains_term(s, channel_a)}
    b_hits = {i for i, s in enumerate(sentences) if _contains_term(s, channel_b)}

    # Tier 1: same sentence - pick the co-occurring sentence with the strongest predicate evidence.
    same_sentence_hits = sorted(a_hits & b_hits)
    if same_sentence_hits:
        best_index = max(same_sentence_hits, key=lambda i: len(_find_verbs(sentences[i])))
        verbs = _find_verbs(sentences[best_index])
        score = _score_same_sentence(verbs, record.citations)
        return EvaluatedRecord(
            **_base_fields(record),
            confidenceScore=round(score / 100, 4),
            confidenceTier="HIGH",
            evidenceType="Same sentence",
            extractedSentence=sentences[best_index],
            linkingVerbs=verbs,
            scoreRationale=_rationale_same_sentence(verbs, channel_a, channel_b),
        )

    # Tier 2: adjacent sentences - pick the pair with the strongest combined predicate evidence.
    best_pair: Optional[tuple] = None
    best_verb_count = -1
    for i in a_hits:
        for j in (i - 1, i + 1):
            if j in b_hits:
                verbs = _find_verbs(sentences[i])
                seen_lower = {v.lower() for v in verbs}
                verbs += [v for v in _find_verbs(sentences[j]) if v.lower() not in seen_lower]
                if len(verbs) > best_verb_count:
                    best_verb_count = len(verbs)
                    ordered = tuple(sorted((i, j)))
                    best_pair = (ordered[0], ordered[1], verbs)

    if best_pair:
        i, j, verbs = best_pair
        score = _score_adjacent(verbs)
        return EvaluatedRecord(
            **_base_fields(record),
            confidenceScore=round(score / 100, 4),
            confidenceTier="MODERATE",
            evidenceType="Adjacent sentences",
            extractedSentence=f"{sentences[i]} {sentences[j]}",
            linkingVerbs=verbs,
            scoreRationale=_rationale_adjacent(verbs, channel_a, channel_b),
        )

    # Tier 3: both terms present somewhere in the document, but never co-located.
    if a_hits and b_hits:
        all_verbs = _find_verbs(full_text)
        score = _score_same_document(all_verbs)
        representative = sentences[min(a_hits)] if a_hits else sentences[min(b_hits)]
        return EvaluatedRecord(
            **_base_fields(record),
            confidenceScore=round(score / 100, 4),
            confidenceTier="LOW",
            evidenceType="Same document",
            extractedSentence=representative,
            linkingVerbs=all_verbs,
            scoreRationale=_rationale_same_document(channel_a, channel_b),
        )

    # Fallback: the source matched via metadata/index relevance, not literal text overlap.
    return EvaluatedRecord(
        **_base_fields(record),
        confidenceScore=0.15,
        confidenceTier="LOW",
        evidenceType="No textual overlap",
        extractedSentence=None,
        linkingVerbs=[],
        scoreRationale=_rationale_no_overlap(channel_a, channel_b),
    )


def _evaluate_single_channel(
    record: RawRecord, channel_a: str, sentences: List[str], full_text: str
) -> EvaluatedRecord:
    freq = len(_term_pattern(channel_a).findall(full_text))
    title_hit = _contains_term(record.title, channel_a)

    candidate_sentences = [s for s in sentences if _contains_term(s, channel_a)]
    best_sentence: Optional[str] = None
    best_verbs: List[str] = []
    for sentence in candidate_sentences:
        verbs = _find_verbs(sentence)
        if len(verbs) > len(best_verbs):
            best_sentence, best_verbs = sentence, verbs
    if best_sentence is None and candidate_sentences:
        best_sentence = candidate_sentences[0]

    doc_verbs = best_verbs if best_sentence else _find_verbs(full_text)

    # "citation percentile" is approximated with a saturating curve since this
    # function scores one record at a time and has no corpus to rank against.
    freq_score = min(freq, 5) * 8.0
    title_bonus = 15.0 if title_hit else 0.0
    verb_score = min(len(doc_verbs), 4) * 7.0
    citation_score = _clamp(record.citations / 50.0, 0.0, 1.0) * 12.0
    score = _clamp(5.0 + freq_score + title_bonus + verb_score + citation_score, 0.0, 98.0)

    if score >= 70:
        tier = "HIGH"
    elif score >= 45:
        tier = "MODERATE"
    else:
        tier = "LOW"

    return EvaluatedRecord(
        **_base_fields(record),
        confidenceScore=round(score / 100, 4),
        confidenceTier=tier,
        evidenceType="Direct match",
        extractedSentence=best_sentence,
        linkingVerbs=doc_verbs,
        scoreRationale=_rationale_single_channel(channel_a, freq, title_hit, doc_verbs, record.citations, tier),
    )


def evaluate_relation(record: RawRecord, channel_a: str, channel_b: Optional[str] = None) -> EvaluatedRecord:
    """Scores how strongly a scraped record relates channel_a (and, if given,
    channel_b) based on sentence-level proximity and engineering predicates."""
    full_text = f"{record.title}. {record.abstract}".strip()
    sentences = tokenize_sentences(full_text)

    if channel_b:
        return _evaluate_dual_channel(record, channel_a, channel_b, sentences, full_text)
    return _evaluate_single_channel(record, channel_a, sentences, full_text)
