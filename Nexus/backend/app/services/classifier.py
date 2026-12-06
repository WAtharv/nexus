import re
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple, TypedDict

from app.models.record import LiteratureRecordDoc, NewsMetadata, PatentMetadata
from app.services.nlp_engine import ENGINEERING_VERB_PATTERN, evaluate_relation, tokenize_sentences
from app.services.scrapers.base import RawRecord

# ---------------------------------------------------------------------------
# 2. Hierarchical engineering taxonomy & application categorizer
# ---------------------------------------------------------------------------
#
# categorize_application() below never falls back to a generic bucket like
# "Other". It runs three passes in order of specificity:
#   1. Taxonomy match  - scan the text against this dictionary; a category
#      with distinct keyword hits wins.
#   2. Regex extraction - if nothing in the dictionary matched, look for an
#      explicit "applied in X" / "designed for X" style clause and use its
#      noun phrase directly as the category.
#   3. Noun-chunk fallback - if neither of the above found anything, mine the
#      abstract's own concluding sentences for the most repeated technical
#      noun phrase and mint that as a brand-new dynamic category.

COMPUTER_ARCHITECTURE_KEYWORDS = [
    "cpu", "gpu", "fpga", "asic", "microarchitecture", "instruction set", "risc", "cisc",
    "soc", "edge computing", "edge device", "embedded processor", "von neumann architecture",
    "superscalar", "multicore processor", "processor pipeline", "chip design",
    "semiconductor architecture", "register file", "interconnect fabric", "hardware accelerator",
    "tensor core", "systolic array", "edge inference", "fog computing", "cache hierarchy",
    "memory hierarchy",
]

ARTIFICIAL_INTELLIGENCE_KEYWORDS = [
    "neural network", "deep learning", "machine learning", "transformer", "convolutional neural network",
    "recurrent neural network", "lstm", "gradient descent", "backpropagation", "quantization",
    "model pruning", "model compression", "inference latency", "training dataset", "hyperparameter",
    "reinforcement learning", "attention mechanism", "embedding vector", "classifier model",
    "supervised learning", "unsupervised learning", "generative adversarial network", "diffusion model",
    "large language model", "feature extraction", "computer vision", "natural language processing",
]

DATABASES_DATA_ENGINEERING_KEYWORDS = [
    "relational database", "sql database", "nosql database", "data warehouse", "data lake",
    "etl pipeline", "big data", "hadoop", "apache spark", "database indexing", "data pipeline",
    "distributed database", "database sharding", "database replication", "graph database",
]

NETWORKS_DISTRIBUTED_SYSTEMS_KEYWORDS = [
    "computer network", "tcp/ip", "distributed systems", "microservices", "load balancing",
    "consensus algorithm", "network protocol", "cloud computing", "kubernetes",
    "container orchestration", "service mesh", "network topology", "packet routing",
]

SOFTWARE_ENGINEERING_DEVOPS_KEYWORDS = [
    "software architecture", "continuous integration", "continuous deployment",
    "agile methodology", "version control", "devops", "unit testing", "design pattern",
    "software development lifecycle", "code review", "test-driven development",
]

HCI_UX_KEYWORDS = [
    "user interface", "user experience", "usability testing", "accessibility design",
    "human-computer interaction", "interaction design", "wireframe prototyping",
]

COMPUTER_GRAPHICS_KEYWORDS = [
    "computer graphics", "ray tracing", "rendering pipeline", "3d modeling",
    "virtual reality", "augmented reality", "mixed reality", "game engine", "shader programming",
]

QUANTUM_COMPUTING_KEYWORDS = [
    "quantum computing", "qubit", "quantum algorithm", "quantum entanglement",
    "quantum error correction", "quantum cryptography", "quantum supremacy", "quantum circuit",
    "quantum annealing",
]

CYBERSECURITY_KEYWORDS = [
    "cybersecurity", "cryptography", "encryption", "authentication protocol", "malware",
    "intrusion detection", "firewall", "vulnerability", "exploit", "cyber attack",
    "security protocol", "blockchain", "hash function", "digital signature", "zero-day",
    "penetration testing", "secure communication", "key exchange", "ransomware",
    "safety-critical system",
]

POWER_ELECTRONICS_KEYWORDS = [
    "power electronics", "inverter", "power converter", "rectifier", "battery", "energy storage",
    "solar cell", "photovoltaic", "wind turbine", "power grid", "renewable energy",
    "power management", "voltage regulator", "charging circuit", "lithium-ion", "fuel cell",
    "microgrid", "power transformer", "power supply", "energy harvesting", "mosfet",
    "semiconductor power device",
]

WIRELESS_IOT_KEYWORDS = [
    "internet of things", "iot", "sensor network", "telemetry", "bluetooth low energy", "ble",
    "zigbee", "lora", "wifi", "wireless communication", "rfid", "embedded system", "microcontroller",
    "mqtt", "edge sensor", "remote monitoring", "smart sensor", "wearable device", "cellular network",
    "mesh network", "beacon signal", "indoor localization", "tracking system", "spatial id",
]

SIGNAL_PROCESSING_COMMS_KEYWORDS = [
    "signal processing", "fourier transform", "modulation scheme", "5g network", "mimo antenna",
    "channel coding", "digital signal processor", "orthogonal frequency-division multiplexing",
    "spread spectrum", "beamforming",
]

SEMICONDUCTOR_VLSI_KEYWORDS = [
    "semiconductor device", "transistor", "vlsi design", "integrated circuit fabrication",
    "photolithography", "wafer fabrication", "cmos technology", "field-programmable gate array",
    "doping process", "thin-film deposition",
]

CONTROL_INSTRUMENTATION_KEYWORDS = [
    "pid controller", "control system", "feedback control", "kalman filter", "sensor technology",
    "transducer", "instrumentation engineering", "state-space representation", "transfer function",
    "adaptive control",
]

ROBOTICS_CONTROL_KEYWORDS = [
    "robot", "robotic arm", "autonomous vehicle", "drone", "unmanned aerial vehicle", "control system",
    "feedback loop", "pid controller", "actuator", "manipulator", "kinematics", "trajectory planning",
    "slam", "path planning", "motion control", "servo motor", "autonomous navigation",
    "swarm robotics", "humanoid robot", "exoskeleton",
]

THERMAL_FLUID_HVAC_KEYWORDS = [
    "thermodynamics", "heat exchanger", "fluid mechanics", "computational fluid dynamics",
    "hvac system", "refrigeration", "heat transfer", "turbomachinery", "boiler design",
    "psychrometrics",
]

MANUFACTURING_INDUSTRIAL_KEYWORDS = [
    "manufacturing process", "cnc machining", "additive manufacturing", "3d printing",
    "injection molding", "welding process", "lean manufacturing", "quality control",
    "six sigma", "rapid prototyping",
]

AUTOMOTIVE_ENGINEERING_KEYWORDS = [
    "internal combustion engine", "vehicle dynamics", "transmission system", "electric vehicle",
    "hybrid vehicle", "autonomous vehicle technology", "chassis design", "braking system",
    "suspension system", "drivetrain",
]

MECHATRONICS_MEMS_KEYWORDS = [
    "mechatronics", "mems device", "microelectromechanical system", "sensor integration",
    "actuator design", "embedded control system", "cyber-physical system",
]

STRUCTURAL_MECHANICS_KEYWORDS = [
    "structural engineering", "civil infrastructure", "bridge design", "concrete", "seismic",
    "load-bearing", "finite element analysis", "stress analysis", "structural health monitoring",
    "truss", "foundation design", "construction material", "earthquake resistant",
    "building structure", "mechanical stress", "fatigue analysis",
]

GEOTECHNICAL_KEYWORDS = [
    "soil mechanics", "foundation design", "pile foundation", "slope stability",
    "retaining wall", "ground improvement", "geotechnical engineering", "soil stabilization",
    "landslide risk",
]

TRANSPORTATION_TRAFFIC_KEYWORDS = [
    "highway design", "pavement design", "traffic engineering", "traffic signal",
    "transportation planning", "railway engineering", "airport engineering", "traffic flow",
    "intersection design",
]

WATER_RESOURCES_HYDRAULIC_KEYWORDS = [
    "hydrology", "hydraulic engineering", "water distribution", "dam engineering",
    "irrigation engineering", "flood control", "water treatment", "watershed management",
    "stormwater management",
]

CONSTRUCTION_MANAGEMENT_KEYWORDS = [
    "construction management", "building information modeling", "construction safety",
    "project scheduling", "building code", "construction cost estimation",
    "critical path method",
]

AEROSPACE_PROPULSION_KEYWORDS = [
    "aircraft design", "jet engine", "rocket propulsion", "turbofan", "thrust vectoring",
    "combustion chamber", "propulsion system", "gas turbine", "turbojet", "specific impulse",
]

AVIONICS_ORBITAL_KEYWORDS = [
    "avionics", "spacecraft design", "orbital mechanics", "satellite design",
    "flight control system", "attitude control", "launch vehicle", "reentry vehicle",
    "guidance navigation and control",
]

ADVANCED_MATERIALS_KEYWORDS = [
    "graphene", "nanomaterial", "nanoparticle", "composite material", "polymer", "crystallography",
    "nanotube", "thin film", "coating", "alloy", "ceramic material", "biomaterial", "2d material",
    "nanostructure", "self-assembly", "surface functionalization", "material synthesis", "catalysis",
]

METALLURGY_CORROSION_KEYWORDS = [
    "metallurgy", "alloy design", "heat treatment", "corrosion resistance",
    "corrosion protection", "grain boundary", "precipitation hardening", "quenching",
    "annealing process",
]

POLYMER_COMPOSITE_KEYWORDS = [
    "polymer composite", "fiber-reinforced composite", "carbon fiber", "thermoplastic",
    "thermoset", "composite laminate", "polymerization", "elastomer",
]

CHEMICAL_PROCESS_CATALYSIS_KEYWORDS = [
    "chemical reaction engineering", "catalyst design", "reactor design", "distillation",
    "catalysis", "process simulation", "reaction kinetics", "chemical plant design",
]

SEPARATION_REACTION_KEYWORDS = [
    "separation process", "membrane technology", "absorption process", "extraction process",
    "adsorption process", "distillation column", "crystallization process", "filtration process",
]

NUCLEAR_ENGINEERING_KEYWORDS = [
    "nuclear reactor", "nuclear fission", "nuclear fusion", "radiation shielding",
    "radioactive waste", "nuclear safety", "nuclear fuel cycle", "reactor core design",
]

AGRICULTURAL_FOOD_KEYWORDS = [
    "agricultural engineering", "precision agriculture", "irrigation system",
    "farm machinery", "food processing", "crop monitoring", "food preservation",
]

MARINE_OCEAN_KEYWORDS = [
    "marine engineering", "naval architecture", "ship design", "offshore engineering",
    "subsea engineering", "hull design", "marine propulsion", "underwater robotics",
]

BIOMEDICAL_KEYWORDS = [
    "biomedical engineering", "medical device", "biomechanics", "tissue engineering",
    "drug delivery", "medical imaging", "prosthetic", "implantable device", "biosensor",
]

ENVIRONMENTAL_SUSTAINABILITY_KEYWORDS = [
    "environmental engineering", "pollution control", "waste management", "sustainability",
    "carbon capture", "life cycle assessment", "environmental impact assessment",
    "greenhouse gas mitigation",
]

INDUSTRIAL_SYSTEMS_KEYWORDS = [
    "industrial engineering", "operations research", "supply chain", "ergonomics",
    "systems engineering", "reliability engineering", "facility layout", "queueing theory",
]

MINING_GEOLOGICAL_KEYWORDS = [
    "mining engineering", "mineral processing", "ore extraction", "geological engineering",
    "rock mechanics", "mine safety", "mine ventilation", "comminution",
]

PETROLEUM_ENERGY_RESOURCES_KEYWORDS = [
    "petroleum engineering", "drilling engineering", "reservoir engineering",
    "hydraulic fracturing", "oil and gas", "enhanced oil recovery", "petrophysics",
]

TEXTILE_FIBER_KEYWORDS = [
    "textile engineering", "fiber technology", "nonwoven fabric", "textile dyeing",
    "garment manufacturing",
]

ACOUSTICS_VIBRATION_KEYWORDS = [
    "acoustics engineering", "vibration analysis", "noise control", "sound insulation",
    "acoustic metamaterial", "architectural acoustics", "vibration damping",
]

# Dict insertion order also serves as the deterministic tie-break order below.
ENGINEERING_TAXONOMY = {
    "Artificial Intelligence & Machine Learning": ARTIFICIAL_INTELLIGENCE_KEYWORDS,
    "Computer Architecture & Edge Computing": COMPUTER_ARCHITECTURE_KEYWORDS,
    "Databases & Data Engineering": DATABASES_DATA_ENGINEERING_KEYWORDS,
    "Computer Networks & Distributed Systems": NETWORKS_DISTRIBUTED_SYSTEMS_KEYWORDS,
    "Software Engineering & DevOps": SOFTWARE_ENGINEERING_DEVOPS_KEYWORDS,
    "Human-Computer Interaction & UX": HCI_UX_KEYWORDS,
    "Computer Graphics & Visualization": COMPUTER_GRAPHICS_KEYWORDS,
    "Quantum Computing & Information": QUANTUM_COMPUTING_KEYWORDS,
    "Cybersecurity, Cryptography & Systems Safety": CYBERSECURITY_KEYWORDS,
    "Power Electronics & Renewable Energy Systems": POWER_ELECTRONICS_KEYWORDS,
    "Wireless Telemetry & Embedded IoT": WIRELESS_IOT_KEYWORDS,
    "Signal Processing & Communications": SIGNAL_PROCESSING_COMMS_KEYWORDS,
    "Semiconductor Devices & VLSI Design": SEMICONDUCTOR_VLSI_KEYWORDS,
    "Control Systems & Instrumentation": CONTROL_INSTRUMENTATION_KEYWORDS,
    "Robotics, Autonomous Systems & Control": ROBOTICS_CONTROL_KEYWORDS,
    "Thermal-Fluid Systems & HVAC": THERMAL_FLUID_HVAC_KEYWORDS,
    "Manufacturing & Industrial Engineering": MANUFACTURING_INDUSTRIAL_KEYWORDS,
    "Automotive Engineering": AUTOMOTIVE_ENGINEERING_KEYWORDS,
    "Mechatronics & MEMS": MECHATRONICS_MEMS_KEYWORDS,
    "Structural Mechanics & Civil Infrastructure": STRUCTURAL_MECHANICS_KEYWORDS,
    "Geotechnical Engineering & Foundations": GEOTECHNICAL_KEYWORDS,
    "Transportation Engineering & Traffic Systems": TRANSPORTATION_TRAFFIC_KEYWORDS,
    "Water Resources & Hydraulic Engineering": WATER_RESOURCES_HYDRAULIC_KEYWORDS,
    "Construction Management & Building Systems": CONSTRUCTION_MANAGEMENT_KEYWORDS,
    "Aerospace & Propulsion": AEROSPACE_PROPULSION_KEYWORDS,
    "Avionics & Orbital Mechanics": AVIONICS_ORBITAL_KEYWORDS,
    "Advanced Materials & Nanotechnology": ADVANCED_MATERIALS_KEYWORDS,
    "Metallurgy & Corrosion Engineering": METALLURGY_CORROSION_KEYWORDS,
    "Polymer & Composite Materials": POLYMER_COMPOSITE_KEYWORDS,
    "Chemical Process Engineering & Catalysis": CHEMICAL_PROCESS_CATALYSIS_KEYWORDS,
    "Separation & Reaction Engineering": SEPARATION_REACTION_KEYWORDS,
    "Nuclear Engineering & Radiation Science": NUCLEAR_ENGINEERING_KEYWORDS,
    "Agricultural & Food Engineering": AGRICULTURAL_FOOD_KEYWORDS,
    "Marine & Ocean Engineering": MARINE_OCEAN_KEYWORDS,
    "Biomedical Engineering & Medical Devices": BIOMEDICAL_KEYWORDS,
    "Environmental Engineering & Sustainability": ENVIRONMENTAL_SUSTAINABILITY_KEYWORDS,
    "Industrial & Systems Engineering": INDUSTRIAL_SYSTEMS_KEYWORDS,
    "Mining & Geological Engineering": MINING_GEOLOGICAL_KEYWORDS,
    "Petroleum & Energy Resources Engineering": PETROLEUM_ENERGY_RESOURCES_KEYWORDS,
    "Textile & Fiber Engineering": TEXTILE_FIBER_KEYWORDS,
    "Acoustics & Vibration Engineering": ACOUSTICS_VIBRATION_KEYWORDS,
}

# Kept for backwards compatibility with any external caller still importing
# the pre-expansion name (the eight verticals this taxonomy grew out of).
VERTICAL_KEYWORDS = ENGINEERING_TAXONOMY

# Reached only when title, abstract, and matched_sentence are all blank -
# there's no application-noun text of any kind to categorize from.
FALLBACK_APPLICATION_CATEGORY = "Emerging Engineering Applications"


def _compile_taxonomy_patterns() -> dict:
    patterns = {}
    for category, keywords in ENGINEERING_TAXONOMY.items():
        fragment = "|".join(re.escape(kw) for kw in sorted(keywords, key=len, reverse=True))
        patterns[category] = re.compile(rf"\b(?:{fragment})\b", re.IGNORECASE)
    return patterns


_TAXONOMY_PATTERNS = _compile_taxonomy_patterns()


def _match_taxonomy(combined_text: str) -> Optional[str]:
    """Step 1: scans `combined_text` against the taxonomy dictionary and
    returns the category with the strongest distinct-keyword evidence, or
    None if nothing in the dictionary matched at all (a "strong match" here
    means at least one distinct keyword hit; multi-word phrases count double
    so a specific phrase outranks an incidental single common-word hit)."""
    best_category: Optional[str] = None
    best_score = 0
    for category, pattern in _TAXONOMY_PATTERNS.items():
        distinct_hits = {m.lower() for m in pattern.findall(combined_text)}
        score = sum(2 if " " in hit else 1 for hit in distinct_hits)
        if score > best_score:
            best_score = score
            best_category = category
    return best_category


# ---------------------------------------------------------------------------
# 2a. Step 2 - dynamic regex extraction of an explicit application clause
# ---------------------------------------------------------------------------

_NOUN_PHRASE = r"([a-zA-Z][\w\-]*(?:\s+[a-zA-Z][\w\-]*){0,5})"

_APPLICATION_PHRASE_PATTERNS = [
    re.compile(rf"\bapplied (?:in|to|for)\s+{_NOUN_PHRASE}", re.IGNORECASE),
    re.compile(rf"\bapplications? (?:of|in|for)\s+{_NOUN_PHRASE}", re.IGNORECASE),
    re.compile(rf"\bdesigned for\s+{_NOUN_PHRASE}", re.IGNORECASE),
    re.compile(rf"\b(?:used|utilized|employed) (?:in|for)\s+{_NOUN_PHRASE}", re.IGNORECASE),
    re.compile(rf"\bsuit(?:ed|able) for\s+{_NOUN_PHRASE}", re.IGNORECASE),
    re.compile(rf"\bpotential (?:application|use)s? (?:in|for)\s+{_NOUN_PHRASE}", re.IGNORECASE),
    re.compile(rf"\brelevant (?:to|for)\s+{_NOUN_PHRASE}", re.IGNORECASE),
]

_LEADING_PHRASE_STOPWORDS = {
    "the", "a", "an", "various", "several", "many", "such", "other", "these", "those", "its", "our",
}
_TRAILING_PHRASE_STOPWORDS = {
    "and", "or", "but", "which", "that", "with", "for", "to", "of", "in", "as", "also", "the", "a", "an",
}


def _clean_phrase(phrase: str, max_words: int = 6) -> str:
    words = phrase.strip().split()
    while words and words[0].lower() in _LEADING_PHRASE_STOPWORDS:
        words = words[1:]
    words = words[:max_words]
    while words and words[-1].lower() in _TRAILING_PHRASE_STOPWORDS:
        words = words[:-1]
    return " ".join(words).strip()


_MINOR_TITLE_WORDS = {
    "a", "an", "the", "and", "or", "but", "nor", "for", "of", "in", "on", "at",
    "to", "by", "with", "as", "vs",
}


def _title_case_preserving_acronyms(phrase: str) -> str:
    words = phrase.split()
    titled = []
    for index, word in enumerate(words):
        if word.isupper() and 1 < len(word) <= 5:
            titled.append(word)
        elif index not in (0, len(words) - 1) and word.lower() in _MINOR_TITLE_WORDS:
            titled.append(word.lower())
        else:
            titled.append(word[:1].upper() + word[1:])
    return " ".join(titled)


def _extract_application_phrase(text: str) -> Optional[str]:
    for pattern in _APPLICATION_PHRASE_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        cleaned = _clean_phrase(match.group(1))
        if cleaned and len(cleaned) >= 3:
            return _title_case_preserving_acronyms(cleaned)
    return None


# ---------------------------------------------------------------------------
# 2b. Step 3 - lightweight noun-chunk mining fallback (dependency-free)
# ---------------------------------------------------------------------------
#
# There's no spaCy/NLTK dependency in this project (see requirements.txt),
# so "POS tagging" here is approximated: strip function words and known
# engineering verb inflections (reusing nlp_engine's verb pattern) from a
# sentence, then treat runs of the remaining content words as noun-phrase
# candidates, scored by how often they recur across the abstract.

_GENERIC_STOPWORDS = {
    "a", "an", "the", "this", "that", "these", "those", "which", "who", "whom", "whose",
    "is", "are", "was", "were", "be", "been", "being", "has", "have", "had", "having",
    "do", "does", "did", "doing", "can", "could", "may", "might", "will", "would", "shall",
    "should", "must", "with", "from", "into", "onto", "upon", "using", "based", "via",
    "through", "between", "among", "both", "either", "neither", "also", "thus", "therefore",
    "hence", "however", "moreover", "furthermore", "in", "on", "at", "by", "for", "to", "of",
    "and", "or", "but", "as", "it", "its", "their", "our", "we", "they", "you", "he", "she",
    "his", "her", "them", "us", "i", "not", "no", "yes", "so", "than", "then", "there", "here",
    "when", "where", "while", "if", "because", "about", "over", "under", "after", "before",
    "novel", "new", "proposed", "present", "paper", "study", "method", "approach", "results",
    "work", "research", "shows", "show", "shown", "provide", "provides", "provided",
    "demonstrate", "demonstrates", "demonstrated", "propose", "proposes", "significant",
    "significantly", "various", "several", "many", "much", "more", "most", "some", "any",
    "all", "each", "such", "other", "further", "additional", "recent", "recently", "current",
}

_WORD_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9\-]*")


def _is_content_word(word: str) -> bool:
    if len(word) < 3 or word.lower() in _GENERIC_STOPWORDS:
        return False
    return not ENGINEERING_VERB_PATTERN.fullmatch(word)


def _content_word_runs(sentence: str) -> List[List[str]]:
    """Splits a sentence into maximal runs of consecutive content words,
    i.e. the raw material for candidate noun phrases."""
    words = _WORD_PATTERN.findall(sentence)
    runs: List[List[str]] = []
    current: List[str] = []
    for word in words:
        if _is_content_word(word):
            current.append(word)
        elif current:
            runs.append(current)
            current = []
    if current:
        runs.append(current)
    return runs


def _candidate_noun_phrases(sentences: List[str]) -> List[str]:
    candidates: List[str] = []
    for sentence in sentences:
        for run in _content_word_runs(sentence):
            for size in (3, 2):
                for start in range(0, max(len(run) - size + 1, 0)):
                    candidates.append(" ".join(run[start:start + size]))
    return candidates


def _most_frequent_phrase(candidates: List[str], full_text: str) -> Optional[str]:
    if not candidates:
        return None
    best_phrase: Optional[str] = None
    best_key: Optional[Tuple[int, int, int]] = None
    lower_text = full_text.lower()
    for index, phrase in enumerate(candidates):
        frequency = lower_text.count(phrase.lower())
        # Prefer more frequent, then longer (3-word beats 2-word), then earliest.
        key = (frequency, len(phrase.split()), -index)
        if best_key is None or key > best_key:
            best_key = key
            best_phrase = phrase
    return best_phrase


def _dynamic_noun_phrase_category(title: str, abstract: str) -> str:
    for source_text in (abstract, title):
        if not source_text:
            continue
        sentences = tokenize_sentences(source_text)
        if not sentences:
            continue
        concluding = sentences[-2:] if len(sentences) > 1 else sentences
        phrase = _most_frequent_phrase(_candidate_noun_phrases(concluding), source_text)
        if not phrase:
            phrase = _most_frequent_phrase(_candidate_noun_phrases(sentences), source_text)
        if phrase:
            return _title_case_preserving_acronyms(phrase)
    return FALLBACK_APPLICATION_CATEGORY


# ---------------------------------------------------------------------------
# 2c. Public entry point
# ---------------------------------------------------------------------------

def categorize_application(title: str, abstract: str, matched_sentence: str) -> str:
    """NLP-driven application categorizer with three fallback tiers, so the
    frontend always gets a specific, dynamically-populated `applicationCategory`
    pill instead of a generic bucket - even for a keyword no dictionary entry
    anticipated.

    1. Taxonomy match: scan title+abstract+matched_sentence against the
       hierarchical engineering taxonomy dictionary.
    2. Dynamic regex extraction: pull an explicit application clause
       ("applied in X", "designed for X", ...) out of the matched sentence,
       then the abstract, then the title.
    3. Noun-chunk mining: mine the most statistically significant technical
       noun phrase out of the abstract's (or failing that, the title's)
       concluding sentences and mint it as a new dynamic category.
    """
    combined = " ".join(part for part in (title, abstract, matched_sentence) if part).strip()
    if not combined:
        return FALLBACK_APPLICATION_CATEGORY

    taxonomy_match = _match_taxonomy(combined)
    if taxonomy_match:
        return taxonomy_match

    for source_text in (matched_sentence, abstract, title):
        if not source_text:
            continue
        extracted = _extract_application_phrase(source_text)
        if extracted:
            return extracted

    return _dynamic_noun_phrase_category(title, abstract)


# ---------------------------------------------------------------------------
# 1. Temporal & citation ingestion pipeline
# ---------------------------------------------------------------------------

def compute_temporal_range(records: List[LiteratureRecordDoc]) -> Tuple[Optional[int], Optional[int]]:
    """Returns (origin_year, latest_year) - T_min/T_max across all records
    that carry a publication/filing year."""
    years = [r.publicationYear for r in records if r.publicationYear]
    if not years:
        return None, None
    return min(years), max(years)


class YearBucket(TypedDict):
    year: int
    count: int
    heightPct: float


class PublicationHistogram(TypedDict):
    histogramData: List[YearBucket]
    oldestYear: Optional[int]
    newestYear: Optional[int]
    medianYear: Optional[int]
    last5YearsCount: int


LAST_N_CALENDAR_YEARS = 5


def compute_publication_histogram(records: List[LiteratureRecordDoc]) -> PublicationHistogram:
    """Builds the publication-year histogram for the Results page.

    Buckets run ONLY from T_min to T_max (the earliest and latest years that
    actually appear in `records`) - years before T_min are never emitted, so
    a handful of very old outliers can't stretch the chart's x-axis out with
    long runs of empty filler bars. `heightPct` is each bucket's count as a
    percentage of the single tallest bucket (0-100), for the frontend to
    scale bar heights against without recomputing the peak itself.
    """
    years = sorted(r.publicationYear for r in records if r.publicationYear)
    if not years:
        return PublicationHistogram(
            histogramData=[], oldestYear=None, newestYear=None, medianYear=None, last5YearsCount=0
        )

    oldest_year, newest_year = years[0], years[-1]

    year_counts: Dict[int, int] = {}
    for year in years:
        year_counts[year] = year_counts.get(year, 0) + 1
    peak_count = max(year_counts.values())

    histogram_data: List[YearBucket] = [
        YearBucket(
            year=year,
            count=year_counts.get(year, 0),
            heightPct=round((year_counts.get(year, 0) / peak_count) * 100, 1) if peak_count else 0.0,
        )
        for year in range(oldest_year, newest_year + 1)
    ]

    mid = len(years) // 2
    median_year = years[mid] if len(years) % 2 == 1 else round((years[mid - 1] + years[mid]) / 2)

    current_year = datetime.now(timezone.utc).year
    last_5_years_count = sum(1 for year in years if year >= current_year - LAST_N_CALENDAR_YEARS)

    return PublicationHistogram(
        histogramData=histogram_data,
        oldestYear=oldest_year,
        newestYear=newest_year,
        medianYear=median_year,
        last5YearsCount=last_5_years_count,
    )


def sort_records(records: List[LiteratureRecordDoc]) -> List[LiteratureRecordDoc]:
    """Descending citation count, with confidence score as the tie-breaker."""
    return sorted(records, key=lambda r: (r.citations, r.confidenceScore), reverse=True)


# ---------------------------------------------------------------------------
# 3. Unified pipeline
# ---------------------------------------------------------------------------

_JURISDICTION_PATTERN = re.compile(r"^([A-Z]{2})")
_SOURCE_JURISDICTION_HINTS = {"InPASS": "IN", "Espacenet": "EP"}


def _looks_like_doi(identifier: Optional[str]) -> bool:
    return bool(identifier) and identifier.startswith("10.")


def _infer_jurisdiction(source_name: str, patent_number: Optional[str]) -> Optional[str]:
    if patent_number:
        match = _JURISDICTION_PATTERN.match(patent_number)
        if match:
            return match.group(1)
    return _SOURCE_JURISDICTION_HINTS.get(source_name)


def _build_patent_metadata(evaluation, raw_record: RawRecord) -> PatentMetadata:
    patent_number = evaluation.doiOrId
    assignee = raw_record.assignee or (evaluation.authors[0] if evaluation.authors else None)
    return PatentMetadata(
        patentNumber=patent_number,
        assignee=assignee,
        priorityYear=evaluation.year,
        jurisdiction=_infer_jurisdiction(evaluation.sourceName, patent_number),
    )


def _build_news_metadata(evaluation, raw_record: RawRecord) -> NewsMetadata:
    return NewsMetadata(
        publisher=raw_record.publisher or evaluation.sourceName,
        publishedDate=raw_record.published_at,
        summarySnippet=raw_record.abstract or None,
    )


def process_and_rank(
    raw_records: List[RawRecord],
    channel_a: str,
    channel_b: Optional[str] = None,
    run_id: str = "",
) -> List[LiteratureRecordDoc]:
    """Evaluates, categorizes, and ranks a sweep's raw records into the
    final sorted set of LiteratureRecordDoc instances for a search run."""
    records: List[LiteratureRecordDoc] = []

    for raw_record in raw_records:
        evaluation = evaluate_relation(raw_record, channel_a, channel_b)
        category = categorize_application(
            evaluation.title, raw_record.abstract, evaluation.extractedSentence or ""
        )
        doc_type = raw_record.doc_type

        records.append(
            LiteratureRecordDoc(
                runId=run_id,
                docType=doc_type,
                title=evaluation.title,
                authors=evaluation.authors,
                researchField=None,
                applicationCategory=category,
                publicationYear=evaluation.year,
                doi=evaluation.doiOrId if _looks_like_doi(evaluation.doiOrId) else None,
                citations=evaluation.citations,
                sourceName=evaluation.sourceName,
                documentUrl=evaluation.documentUrl,
                pdfUrl=evaluation.pdfUrl,
                confidenceScore=evaluation.confidenceScore,
                confidenceTier=evaluation.confidenceTier,
                evidenceType=evaluation.evidenceType,
                extractedSentence=evaluation.extractedSentence,
                linkingVerbs=evaluation.linkingVerbs,
                scoreRationale=evaluation.scoreRationale,
                patentMetadata=_build_patent_metadata(evaluation, raw_record) if doc_type == "PATENT" else None,
                newsMetadata=_build_news_metadata(evaluation, raw_record) if doc_type == "NEWS" else None,
            )
        )

    return sort_records(records)
