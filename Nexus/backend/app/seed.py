"""Seeds MongoDB with sample users, search runs, and literature records so the
frontend and manual testing have realistic data to work against without
needing a live scraper sweep.

Usage (from backend/):
    python -m app.seed
"""

import asyncio
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from bson import ObjectId

from app.database import close_db_connection, get_db, init_indexes
from app.models.record import LiteratureRecordDoc, NewsMetadata, PatentMetadata
from app.models.run import SearchRunDoc
from app.models.user import UserInDB
from app.routes.auth import hash_password

SEED_PASSWORD = "RamanLinkEng@2026"

SEED_USERS = [
    {
        "fullName": "Dr. Ananya Sharma",
        "email": "ananya.sharma@ramanlink-eng.dev",
        "engineeringField": "Electrical & Computer Engineering",
    },
    {
        "fullName": "Marcus Chen",
        "email": "marcus.chen@ramanlink-eng.dev",
        "engineeringField": "Mechanical & Energy Systems Engineering",
    },
]

TIER_LABEL = {"HIGH": "High", "MODERATE": "Moderate", "LOW": "Low"}
PATENT_SOURCES = {"Google Patents", "Espacenet", "InPASS"}


def _default_rationale(entry: dict) -> str:
    tier_label = TIER_LABEL[entry["tier"]]
    evidence = entry["evidence"]
    if evidence == "Same sentence" and entry.get("verbs"):
        verbs = ", ".join(f"'{v}'" for v in entry["verbs"])
        return f"Direct engineering predicate {verbs} link the two channels inside a single sentence ({tier_label} Confidence)."
    if evidence == "Same sentence":
        return f"Channels co-occur within the same sentence without a direct engineering predicate ({tier_label} Confidence)."
    if evidence == "Adjacent sentences":
        return f"Terms co-occur across adjacent sentences ({tier_label} Confidence)."
    if evidence == "Same document":
        return f"Both channels appear within the same document but in disconnected sentences ({tier_label} Confidence)."
    return f"Matched via source index relevance; channels do not both appear verbatim in the retrieved text ({tier_label} Confidence)."


def _document_url(entry: dict, doi: Optional[str], patent_id: Optional[str]) -> Optional[str]:
    if doi:
        return f"https://doi.org/{doi}"
    if patent_id and entry["source"] == "Google Patents":
        return f"https://patents.google.com/patent/{patent_id}"
    if patent_id and entry["source"] == "Espacenet":
        return f"https://worldwide.espacenet.com/patent/search/publication/{patent_id}"
    return None


def _infer_jurisdiction(patent_id: Optional[str]) -> Optional[str]:
    if patent_id and len(patent_id) >= 2 and patent_id[:2].isalpha():
        return patent_id[:2].upper()
    return None


def _build_record(entry: dict, run_id: str, research_field: str) -> LiteratureRecordDoc:
    is_patent = entry["is_patent"]
    doc_type = entry.get("doc_type") or ("PATENT" if is_patent else "PAPER")
    identifier = entry.get("identifier")
    doi = identifier if not is_patent and identifier else None
    patent_id = identifier if is_patent else None
    document_url = _document_url(entry, doi, patent_id)
    pdf_url = f"{document_url}.pdf" if document_url and entry.get("open_access") else None

    patent_metadata = (
        PatentMetadata(
            patentNumber=patent_id,
            assignee=entry["authors"][0] if entry["authors"] else None,
            priorityYear=entry["year"],
            jurisdiction=_infer_jurisdiction(patent_id),
        )
        if doc_type == "PATENT"
        else None
    )
    news_metadata = (
        NewsMetadata(
            publisher=entry.get("publisher") or entry["source"],
            publishedDate=entry.get("published_at"),
            summarySnippet=entry.get("sentence"),
        )
        if doc_type == "NEWS"
        else None
    )

    return LiteratureRecordDoc(
        runId=run_id,
        docType=doc_type,
        title=entry["title"],
        authors=entry["authors"],
        researchField=research_field,
        applicationCategory=entry["category"],
        publicationYear=entry["year"],
        doi=doi,
        citations=entry["citations"],
        sourceName=entry["source"],
        documentUrl=document_url,
        pdfUrl=pdf_url,
        confidenceScore=entry["score"],
        confidenceTier=entry["tier"],
        evidenceType=entry["evidence"],
        extractedSentence=entry.get("sentence"),
        linkingVerbs=entry.get("verbs", []),
        scoreRationale=entry.get("rationale") or _default_rationale(entry),
        patentMetadata=patent_metadata,
        newsMetadata=news_metadata,
    )


# ---------------------------------------------------------------------------
# Run 1: "Transformer Architecture" x "Quantization"
# ---------------------------------------------------------------------------
RUN_1_RECORDS = [
    dict(title="Post-Training Quantization for Vision Transformers: A Systematic Study",
         authors=["Wei Zhang", "Elena Kovacs"], year=2023, citations=142, source="arXiv",
         identifier="10.48550/arXiv.2305.12345", is_patent=False, open_access=True,
         score=0.92, tier="HIGH", evidence="Same sentence",
         sentence="The vision transformer architecture quantizes activation tensors to 8-bit integers, reducing inference latency by 3.2x without significant accuracy loss.",
         verbs=["quantizes"], category="Machine Learning Systems & Neural Optimization"),
    dict(title="Hardware-Aware Quantization of Transformer Architectures for Edge Inference",
         authors=["R. Iyer", "T. Nakamura"], year=2022, citations=88, source="IEEE Xplore",
         identifier="10.1109/TCAD.2022.3156789", is_patent=False, open_access=False,
         score=0.88, tier="HIGH", evidence="Same sentence",
         sentence="This work integrates a hardware-aware quantization scheme directly into the transformer architecture, enabling 4-bit weight compression on edge accelerators.",
         verbs=["integrates"], category="Computer Architecture & Edge Computing"),
    dict(title="QuantFormer: Learnable Bit-Width Quantization for Transformer Networks",
         authors=["Priya Patel"], year=2024, citations=34, source="DBLP",
         identifier=None, is_patent=False, open_access=False,
         score=0.85, tier="HIGH", evidence="Same sentence",
         sentence="QuantFormer modulates the bit-width of each transformer layer dynamically, optimizing the trade-off between accuracy and compute cost.",
         verbs=["modulates", "optimizing"], category="Machine Learning Systems & Neural Optimization"),
    dict(title="INT4 Quantization-Aware Training for Transformer Architectures in Speech Recognition",
         authors=["Hana Kobayashi", "Omar Farouk"], year=2024, citations=19, source="IEEE Xplore",
         identifier="10.1109/ICASSP.2024.10098765", is_patent=False, open_access=False,
         score=0.79, tier="HIGH", evidence="Same sentence",
         sentence="Our quantization-aware training pipeline directly targets the transformer architecture's attention and projection layers, validating accuracy retention at INT4 precision.",
         verbs=["validating"], category="Machine Learning Systems & Neural Optimization"),
    dict(title="Efficient Deployment of Large Transformer Models on Resource-Constrained Devices",
         authors=["Daniel Kim", "Sofia Rossi"], year=2023, citations=61, source="Crossref",
         identifier="10.1016/j.neucom.2023.04.019", is_patent=False, open_access=False,
         score=0.58, tier="MODERATE", evidence="Adjacent sentences",
         sentence="The transformer architecture is first pruned to remove redundant attention heads. A subsequent quantization pass compresses the remaining weights to reduce memory footprint.",
         verbs=["compresses"], category="Machine Learning Systems & Neural Optimization"),
    dict(title="Mixed-Precision Training Strategies for Transformer-Based Language Models",
         authors=["Grace Osei"], year=2021, citations=210, source="ACM Digital Library",
         identifier="10.1145/3459637.3482345", is_patent=False, open_access=False,
         score=0.62, tier="MODERATE", evidence="Adjacent sentences",
         sentence="We benchmark several transformer variants under mixed-precision constraints. Aggressive quantization of the feed-forward layers yields the largest speedup.",
         verbs=["benchmark"], category="Machine Learning Systems & Neural Optimization"),
    dict(title="A Comparative Study of Compression Techniques for Deep Transformer Networks",
         authors=["Lucas Bergstrom", "Aiko Tanaka"], year=2020, citations=155, source="SpringerLink",
         identifier="10.1007/s10462-020-09876-4", is_patent=False, open_access=False,
         score=0.51, tier="MODERATE", evidence="Adjacent sentences",
         sentence="Several compression paradigms exist for large transformer networks including pruning and distillation. Quantization is evaluated separately as a post-processing step.",
         verbs=[], category="Machine Learning Systems & Neural Optimization"),
    dict(title="Method and System for Compressing Neural Network Weights",
         authors=["NeuroChip Inc."], year=2022, citations=0, source="Google Patents",
         identifier="US11456789B2", is_patent=True, open_access=False,
         score=0.28, tier="LOW", evidence="Same document",
         sentence="The disclosed system relates generally to transformer architecture optimization for on-device execution.",
         verbs=[], category="Computer Architecture & Edge Computing"),
    dict(title="Survey of Efficient Deep Learning Inference Techniques",
         authors=["Nadia Haddad"], year=2019, citations=302, source="DOAJ",
         identifier="10.3390/electronics8121234", is_patent=False, open_access=True,
         score=0.33, tier="LOW", evidence="Same document",
         sentence="Modern transformer architecture research spans a wide range of efficiency techniques used across the deep learning inference ecosystem.",
         verbs=[], category="Machine Learning Systems & Neural Optimization"),
    dict(title="Apparatus for Low-Bit Neural Network Inference",
         authors=["Quantify Semiconductor"], year=2021, citations=0, source="Espacenet",
         identifier="EP3872654A1", is_patent=True, open_access=False,
         score=0.22, tier="LOW", evidence="No textual overlap",
         sentence=None, verbs=[], category="Computer Architecture & Edge Computing"),
    dict(title="Quantization Techniques for Transformer Architectures: A Systematic Review",
         authors=["Beatrice Nowak", "Yusuf Demir"], year=2024, citations=27, source="Annual Reviews",
         identifier=None, is_patent=False, doc_type="REVIEW", open_access=False,
         score=0.87, tier="HIGH", evidence="Same sentence",
         sentence="This review synthesizes quantization techniques applied across transformer architecture variants, benchmarking accuracy-efficiency trade-offs from 2019 to 2024.",
         verbs=["synthesizes", "benchmarking"], category="Machine Learning Systems & Neural Optimization"),
    dict(title="A Survey of Model Compression: Pruning, Distillation, and Quantization",
         authors=["Chinedu Obi"], year=2021, citations=189, source="ACM Computing Surveys",
         identifier="10.1145/3459637.3482399", is_patent=False, doc_type="REVIEW", open_access=False,
         score=0.55, tier="MODERATE", evidence="Adjacent sentences",
         sentence="Modern transformer architecture deployments increasingly rely on compact representations for on-device execution. Quantization is surveyed alongside pruning and distillation as a complementary compression strategy.",
         verbs=[], category="Machine Learning Systems & Neural Optimization"),
    dict(title="Chipmakers Race to Support 4-Bit Quantized Transformer Models",
         authors=[], year=2024, citations=0, source="IEEE Spectrum",
         identifier=None, is_patent=False, doc_type="NEWS", open_access=True,
         publisher="IEEE Spectrum", published_at="2024-03-11",
         score=0.84, tier="HIGH", evidence="Same sentence",
         sentence="The latest accelerator silicon natively quantizes transformer architecture weights to 4 bits, cutting datacenter inference costs by half, industry engineers report.",
         verbs=["quantizes"], category="Computer Architecture & Edge Computing"),
    dict(title="Why On-Device AI Needs Better Quantization",
         authors=[], year=2023, citations=0, source="MIT Technology Review",
         identifier=None, is_patent=False, doc_type="NEWS", open_access=True,
         publisher="MIT Technology Review", published_at="2023-09-02",
         score=0.47, tier="MODERATE", evidence="Adjacent sentences",
         sentence="Transformer architecture models keep growing larger even as they move onto phones and wearables. Quantization research has accelerated in response, though gains vary widely by hardware target.",
         verbs=[], category="Machine Learning Systems & Neural Optimization"),
    dict(title="Researchers Announce New Benchmark Suite for Efficient Transformers",
         authors=[], year=2020, citations=0, source="ScienceDaily",
         identifier=None, is_patent=False, doc_type="NEWS", open_access=True,
         publisher="ScienceDaily", published_at="2020-06-18",
         score=0.20, tier="LOW", evidence="No textual overlap",
         sentence=None, verbs=[], category="Machine Learning Systems & Neural Optimization"),
]

# ---------------------------------------------------------------------------
# Run 2: "BLE Tracking" x "Spatial ID"
# ---------------------------------------------------------------------------
RUN_2_RECORDS = [
    dict(title="Spatial ID Encoding for Bluetooth Low Energy Indoor Positioning Systems",
         authors=["Kenji Watanabe", "Meera Nair"], year=2023, citations=47, source="IEEE Xplore",
         identifier="10.1109/JIOT.2023.3245678", is_patent=False, open_access=False,
         score=0.90, tier="HIGH", evidence="Same sentence",
         sentence="The proposed BLE tracking framework encodes each beacon's spatial ID directly into the advertisement payload, enabling sub-meter localization accuracy.",
         verbs=["encodes"], category="Wireless Telemetry & Embedded IoT"),
    dict(title="Real-Time Spatial ID Resolution for Dense BLE Beacon Deployments",
         authors=["Fatima Al-Sayed"], year=2022, citations=22, source="arXiv",
         identifier="10.48550/arXiv.2201.09876", is_patent=False, open_access=True,
         score=0.86, tier="HIGH", evidence="Same sentence",
         sentence="A lightweight BLE tracking protocol integrates spatial ID resolution at the edge, reducing dependency on cloud-based positioning servers.",
         verbs=["integrates"], category="Wireless Telemetry & Embedded IoT"),
    dict(title="SpatialBeacon: A Unified Spatial ID Scheme for BLE-Based Asset Tracking",
         authors=["Ola Eriksson", "Vikram Desai"], year=2021, citations=39, source="DBLP",
         identifier=None, is_patent=False, open_access=False,
         score=0.83, tier="HIGH", evidence="Same sentence",
         sentence="SpatialBeacon synchronizes the spatial ID namespace across all BLE tracking anchors within a facility, eliminating identifier collisions.",
         verbs=["synchronizes"], category="Wireless Telemetry & Embedded IoT"),
    dict(title="Sub-GHz Assisted Spatial ID Broadcasting for Low-Power BLE Tracking Tags",
         authors=["Yuki Sato", "Carlos Mendoza"], year=2024, citations=5, source="DBLP",
         identifier=None, is_patent=False, open_access=False,
         score=0.81, tier="HIGH", evidence="Same sentence",
         sentence="Our tag firmware modulates the spatial ID onto a sub-GHz side channel while the primary BLE tracking beacon remains active, cutting power draw by 40%.",
         verbs=["modulates"], category="Wireless Telemetry & Embedded IoT"),
    dict(title="Indoor Navigation Using Bluetooth Low Energy: Challenges and Opportunities",
         authors=["Chidi Okafor"], year=2020, citations=98, source="SpringerLink",
         identifier="10.1007/s11276-020-02345-x", is_patent=False, open_access=False,
         score=0.60, tier="MODERATE", evidence="Adjacent sentences",
         sentence="BLE tracking remains the dominant technology for indoor asset localization. Spatial ID schemes are increasingly layered on top to standardize zone identification.",
         verbs=[], category="Wireless Telemetry & Embedded IoT"),
    dict(title="A Review of Zone-Based Localization Schemes for Smart Buildings",
         authors=["Ingrid Solberg", "Ravi Chandran"], year=2022, citations=54, source="DOAJ",
         identifier="10.3390/s22083456", is_patent=False, open_access=True,
         score=0.55, tier="MODERATE", evidence="Adjacent sentences",
         sentence="Zone identifiers, often called spatial IDs, partition a building into addressable regions. BLE tracking hardware then reports occupancy per zone.",
         verbs=["reports"], category="Wireless Telemetry & Embedded IoT"),
    dict(title="Energy-Efficient Protocols for Wireless Sensor Networks",
         authors=["Bjorn Lindqvist"], year=2018, citations=176, source="Crossref",
         identifier="10.1016/j.adhoc.2018.02.011", is_patent=False, open_access=False,
         score=0.30, tier="LOW", evidence="Same document",
         sentence="This survey covers BLE tracking, RFID, and other short-range protocols; spatial ID standardization is mentioned only briefly in the concluding remarks.",
         verbs=[], category="Wireless Telemetry & Embedded IoT"),
    dict(title="Design of a Campus-Wide Asset Monitoring System Using Bluetooth Beacons",
         authors=["Sunita Rao"], year=2021, citations=3, source="Shodhganga",
         identifier=None, is_patent=False, open_access=True,
         score=0.26, tier="LOW", evidence="Same document",
         sentence="The dissertation implements a BLE tracking pilot; a future chapter proposes extending it with a spatial ID layer, left as future work.",
         verbs=[], category="Wireless Telemetry & Embedded IoT"),
    dict(title="Bluetooth-Based Proximity Sensing for Warehouse Automation",
         authors=["Anil Kumar Meena"], year=2019, citations=7, source="CSIR-NIScPR (NOPR)",
         identifier=None, is_patent=False, open_access=False,
         score=0.19, tier="LOW", evidence="No textual overlap",
         sentence=None, verbs=[], category="Wireless Telemetry & Embedded IoT"),
    dict(title="A Review of Spatial Identification Schemes in Bluetooth Low Energy Networks",
         authors=["Elin Bakker", "Dev Malhotra"], year=2023, citations=31, source="ScienceDirect Reviews",
         identifier="10.1016/j.cosrev.2023.100567", is_patent=False, doc_type="REVIEW", open_access=False,
         score=0.82, tier="HIGH", evidence="Same sentence",
         sentence="This review characterizes spatial ID encoding schemes used across contemporary BLE tracking deployments, comparing collision rates and update latency.",
         verbs=["characterizes"], category="Wireless Telemetry & Embedded IoT"),
    dict(title="Indoor Positioning Technologies: BLE, UWB, and Beyond",
         authors=["Hugo Almeida"], year=2020, citations=112, source="Nature Tech Reviews",
         identifier="10.1038/s41578-020-00234-1", is_patent=False, doc_type="REVIEW", open_access=False,
         score=0.50, tier="MODERATE", evidence="Adjacent sentences",
         sentence="BLE tracking is the most widely deployed indoor positioning technology in commercial buildings today. Spatial ID standardization efforts are discussed separately in the context of interoperability.",
         verbs=[], category="Wireless Telemetry & Embedded IoT"),
    dict(title="New BLE Chipset Embeds Spatial ID Directly in Silicon",
         authors=[], year=2024, citations=0, source="ACM TechNews",
         identifier=None, is_patent=False, doc_type="NEWS", open_access=True,
         publisher="ACM TechNews", published_at="2024-01-22",
         score=0.79, tier="HIGH", evidence="Same sentence",
         sentence="The chipset's firmware embeds a unique spatial ID into every BLE tracking advertisement packet at the hardware level.",
         verbs=["embeds"], category="Wireless Telemetry & Embedded IoT"),
    dict(title="Universities Collaborate on Next-Generation Indoor Positioning Standard",
         authors=[], year=2022, citations=0, source="Phys.org",
         identifier=None, is_patent=False, doc_type="NEWS", open_access=True,
         publisher="Phys.org", published_at="2022-11-05",
         score=0.44, tier="MODERATE", evidence="Adjacent sentences",
         sentence="A new consortium is drafting a common indoor positioning standard. BLE tracking and spatial ID schemes from multiple vendors are being evaluated for inclusion.",
         verbs=[], category="Wireless Telemetry & Embedded IoT"),
    dict(title="The Race to Standardize Bluetooth Asset Tracking",
         authors=[], year=2019, citations=0, source="IEEE Spectrum",
         identifier=None, is_patent=False, doc_type="NEWS", open_access=True,
         publisher="IEEE Spectrum", published_at="2019-08-14",
         score=0.18, tier="LOW", evidence="No textual overlap",
         sentence=None, verbs=[], category="Wireless Telemetry & Embedded IoT"),
]

# ---------------------------------------------------------------------------
# Run 3: "Lithium-Ion Battery" x "Thermal Runaway"
# ---------------------------------------------------------------------------
RUN_3_RECORDS = [
    dict(title="Early Detection of Thermal Runaway in Lithium-Ion Battery Packs via Gas Sensing",
         authors=["Helena Brandt", "Suresh Pillai"], year=2023, citations=76, source="ScienceDirect",
         identifier="10.1016/j.jpowsour.2023.233456", is_patent=False, open_access=False,
         score=0.94, tier="HIGH", evidence="Same sentence",
         sentence="The lithium-ion battery pack is instrumented with electrochemical gas sensors that trigger a warning before thermal runaway propagates to adjacent cells.",
         verbs=["trigger"], category="Power Electronics & Renewable Energy Systems"),
    dict(title="Thermal Management Strategies to Mitigate Runaway Propagation in EV Battery Modules",
         authors=["Diego Fernandez"], year=2022, citations=133, source="Crossref",
         identifier="10.1016/j.est.2022.104521", is_patent=False, open_access=False,
         score=0.89, tier="HIGH", evidence="Same sentence",
         sentence="A phase-change cooling layer mitigates thermal runaway propagation across the lithium-ion battery module by absorbing latent heat during a single-cell failure.",
         verbs=["mitigates"], category="Power Electronics & Renewable Energy Systems"),
    dict(title="Battery Pack Thermal Isolation Barrier for Runaway Containment",
         authors=["VoltGuard Technologies"], year=2021, citations=0, source="Google Patents",
         identifier="US10998765B2", is_patent=True, open_access=False,
         score=0.80, tier="HIGH", evidence="Same sentence",
         sentence="The isolation barrier shields neighboring lithium-ion battery cells from thermal runaway by insulating each cell within a ceramic composite sleeve.",
         verbs=["shields", "insulating"], category="Advanced Materials & Nanotechnology"),
    dict(title="Machine Learning-Based Early Warning System for Battery Thermal Runaway",
         authors=["Julia Becker", "Tarek Aziz"], year=2024, citations=8, source="ScienceDirect",
         identifier="10.1016/j.apenergy.2024.122345", is_patent=False, open_access=False,
         score=0.91, tier="HIGH", evidence="Same sentence",
         sentence="A recurrent neural network classifies incipient thermal runaway events in lithium-ion battery cells 90 seconds before venting, using only voltage and temperature telemetry.",
         verbs=["classifies"], category="Machine Learning Systems & Neural Optimization"),
    dict(title="Method for Manufacturing a Fire-Resistant Battery Enclosure",
         authors=["ThermoCell GmbH"], year=2020, citations=0, source="Espacenet",
         identifier="EP3654321A1", is_patent=True, open_access=False,
         score=0.52, tier="MODERATE", evidence="Adjacent sentences",
         sentence="The enclosure surrounds a standard lithium-ion battery assembly. Should an internal short circuit occur, the resulting thermal runaway is vented through a directional relief channel.",
         verbs=["vented"], category="Power Electronics & Renewable Energy Systems"),
    dict(title="Safety Assessment of Lithium-Ion Battery Systems for Defense Applications",
         authors=["Wing Cdr. R. Bhatia"], year=2022, citations=4, source="DRDO DESIDOC",
         identifier=None, is_patent=False, open_access=False,
         score=0.49, tier="MODERATE", evidence="Adjacent sentences",
         sentence="Lithium-ion battery systems remain the preferred energy source for portable defense electronics. Thermal runaway risk is addressed through redundant fusing in a separate section.",
         verbs=[], category="Power Electronics & Renewable Energy Systems"),
    dict(title="Numerical Modelling of Heat Transfer in Battery Modules",
         authors=["Kavya Subramaniam"], year=2019, citations=12, source="Sadhana (IAS)",
         identifier=None, is_patent=False, open_access=False,
         score=0.31, tier="LOW", evidence="Same document",
         sentence="The paper models heat transfer broadly across lithium-ion battery modules; thermal runaway is referenced only as a boundary condition assumption.",
         verbs=[], category="Power Electronics & Renewable Energy Systems"),
    dict(title="Review of Energy Storage Technologies for Grid Applications",
         authors=["Meenal Deshpande"], year=2018, citations=41, source="CSIR-NIScPR (NOPR)",
         identifier=None, is_patent=False, open_access=False,
         score=0.24, tier="LOW", evidence="No textual overlap",
         sentence=None, verbs=[], category="Power Electronics & Renewable Energy Systems"),
    dict(title="Thermal Runaway Mechanisms in Lithium-Ion Batteries: A Critical Review",
         authors=["Petra Lindholm", "Arjun Krishnan"], year=2023, citations=204, source="ScienceDirect Reviews",
         identifier="10.1016/j.pecs.2023.101089", is_patent=False, doc_type="REVIEW", open_access=False,
         score=0.93, tier="HIGH", evidence="Same sentence",
         sentence="This review characterizes the cascading failure mechanisms that drive thermal runaway across lithium-ion battery chemistries, from electrolyte decomposition to cell venting.",
         verbs=["characterizes"], category="Power Electronics & Renewable Energy Systems"),
    dict(title="Battery Safety Engineering: Progress and Open Challenges",
         authors=["Femi Adeyemi"], year=2021, citations=87, source="Annual Reviews",
         identifier="10.1146/annurev-chembioeng-060220-013456", is_patent=False, doc_type="REVIEW", open_access=False,
         score=0.53, tier="MODERATE", evidence="Adjacent sentences",
         sentence="Lithium-ion battery adoption continues to accelerate across transportation and grid storage. Thermal runaway remains the field's most cited open safety challenge in a separate discussion.",
         verbs=[], category="Power Electronics & Renewable Energy Systems"),
    dict(title="A New Coating Could Stop EV Battery Fires Before They Start",
         authors=[], year=2024, citations=0, source="MIT Technology Review",
         identifier=None, is_patent=False, doc_type="NEWS", open_access=True,
         publisher="MIT Technology Review", published_at="2024-05-09",
         score=0.86, tier="HIGH", evidence="Same sentence",
         sentence="The ceramic coating insulates each lithium-ion battery cell, preventing thermal runaway from spreading to neighboring cells in early tests.",
         verbs=["insulates", "preventing"], category="Advanced Materials & Nanotechnology"),
    dict(title="Engineers Develop Early-Warning Sensor for Battery Fires",
         authors=[], year=2022, citations=0, source="ScienceDaily",
         identifier=None, is_patent=False, doc_type="NEWS", open_access=True,
         publisher="ScienceDaily", published_at="2022-02-27",
         score=0.46, tier="MODERATE", evidence="Adjacent sentences",
         sentence="A university lab has unveiled a compact gas sensor for battery packs. Lithium-ion battery fires often begin with a detectable gas signature well before thermal runaway becomes visible.",
         verbs=[], category="Power Electronics & Renewable Energy Systems"),
    dict(title="Grid-Scale Battery Storage Faces Safety Scrutiny After Fires",
         authors=[], year=2019, citations=0, source="Phys.org",
         identifier=None, is_patent=False, doc_type="NEWS", open_access=True,
         publisher="Phys.org", published_at="2019-04-30",
         score=0.21, tier="LOW", evidence="No textual overlap",
         sentence=None, verbs=[], category="Power Electronics & Renewable Energy Systems"),
]

RUN_SPECS = [
    {
        "owner": 0,
        "channel_a": "Transformer Architecture",
        "channel_b": "Quantization",
        "rows_per_source": 25,
        "research_field": "Neural Network Compression",
        "created_hours_ago": 50,
        "records": RUN_1_RECORDS,
    },
    {
        "owner": 0,
        "channel_a": "BLE Tracking",
        "channel_b": "Spatial ID",
        "rows_per_source": 25,
        "research_field": "Indoor Wireless Localization",
        "created_hours_ago": 26,
        "records": RUN_2_RECORDS,
    },
    {
        "owner": 1,
        "channel_a": "Lithium-Ion Battery",
        "channel_b": "Thermal Runaway",
        "rows_per_source": 25,
        "research_field": "Battery Safety & Thermal Management",
        "created_hours_ago": 3,
        "records": RUN_3_RECORDS,
    },
]

RELATION_EVIDENCE = {"Same sentence", "Adjacent sentences"}
MODERATE_CONFIDENCE_GATE = 0.40


def _source_telemetry_from_records(records: List[LiteratureRecordDoc]) -> dict:
    telemetry: dict = {}
    for record in records:
        entry = telemetry.setdefault(record.sourceName, {"latencyMs": 0, "yields": 0})
        entry["yields"] += 1
    # Deterministic-looking latency per source (no live sweep ran for seed data).
    for index, source_name in enumerate(sorted(telemetry)):
        telemetry[source_name]["latencyMs"] = 180 + (index * 37) % 900
    return telemetry


def _telemetry_from_records(records: List[LiteratureRecordDoc]) -> dict:
    years = [r.publicationYear for r in records if r.publicationYear]
    return {
        "recordsPulled": len(records),
        "passedGate": sum(1 for r in records if r.confidenceScore >= MODERATE_CONFIDENCE_GATE),
        "highConfidence": sum(1 for r in records if r.confidenceTier == "HIGH"),
        "moderateConfidence": sum(1 for r in records if r.confidenceTier == "MODERATE"),
        "lowConfidence": sum(1 for r in records if r.confidenceTier == "LOW"),
        "relationHits": sum(1 for r in records if r.evidenceType in RELATION_EVIDENCE),
        "newsItems": sum(1 for r in records if r.docType == "NEWS"),
        "originYear": min(years) if years else None,
        "latestYear": max(years) if years else None,
        "sourceTelemetry": _source_telemetry_from_records(records),
    }


async def _already_seeded(db) -> bool:
    marker = await db.users.find_one({"email": SEED_USERS[0]["email"]})
    return marker is not None


async def _seed_users(db) -> List[str]:
    user_ids: List[str] = []
    for spec in SEED_USERS:
        user = UserInDB(
            fullName=spec["fullName"],
            email=spec["email"],
            passwordHash=hash_password(SEED_PASSWORD),
            engineeringField=spec["engineeringField"],
        )
        document = user.model_dump(by_alias=True)
        document["_id"] = ObjectId(user.id)
        await db.users.insert_one(document)
        user_ids.append(user.id)
        print(f"[seed] user created: {user.fullName} <{user.email}> (id={user.id})")
    return user_ids


async def _seed_runs(db, user_ids: List[str]) -> tuple:
    run_ids: List[str] = []
    record_ids: List[str] = []
    now = datetime.now(timezone.utc)

    for spec in RUN_SPECS:
        owner_id = user_ids[spec["owner"]]
        # Telemetry is derived from the records rather than typed by hand, so it can
        # never drift out of sync with the record set that actually backs a run.
        draft_records = [_build_record(entry, run_id="", research_field=spec["research_field"]) for entry in spec["records"]]
        telemetry = _telemetry_from_records(draft_records)
        created_at = now - timedelta(hours=spec["created_hours_ago"])

        run = SearchRunDoc(
            userId=owner_id,
            channel_a=spec["channel_a"],
            channel_b=spec["channel_b"],
            channel_c=None,
            rowsPerSource=spec["rows_per_source"],
            status="completed",
            sweepTimeSeconds=round(8 + spec["created_hours_ago"] * 0.15, 2),
            isPinned=spec["created_hours_ago"] < 10,
            createdAt=created_at,
            completedAt=created_at + timedelta(seconds=15),
            **telemetry,
        )
        run_document = run.model_dump(by_alias=True)
        run_document["_id"] = ObjectId(run.id)
        await db.search_runs.insert_one(run_document)
        run_ids.append(run.id)

        records = [_build_record(entry, run_id=run.id, research_field=spec["research_field"]) for entry in spec["records"]]
        record_documents = []
        for record in records:
            document = record.model_dump(by_alias=True)
            document["_id"] = ObjectId(record.id)
            record_documents.append(document)
            record_ids.append(record.id)
        await db.literature_records.insert_many(record_documents)

        print(
            f"[seed] run created: '{spec['channel_a']}' x '{spec['channel_b']}' "
            f"(id={run.id}, records={len(records)}, high={telemetry['highConfidence']}, "
            f"moderate={telemetry['moderateConfidence']}, low={telemetry['lowConfidence']})"
        )

    return run_ids, record_ids


async def _verify_foreign_keys(db, user_ids: List[str], run_ids: List[str]) -> None:
    print("[seed] verifying foreign key integrity...")

    for run_id in run_ids:
        run_doc = await db.search_runs.find_one({"_id": ObjectId(run_id)})
        assert run_doc is not None, f"run {run_id} missing after insert"
        owner = await db.users.find_one({"_id": ObjectId(run_doc["userId"])})
        assert owner is not None, f"run {run_id} references a non-existent userId {run_doc['userId']}"

    total_records = 0
    async for record_doc in db.literature_records.find({}):
        total_records += 1
        parent_run = await db.search_runs.find_one({"_id": ObjectId(record_doc["runId"])})
        assert parent_run is not None, f"record {record_doc['_id']} references a non-existent runId {record_doc['runId']}"

    assert total_records >= 40, f"expected at least 40 seeded records, found {total_records}"
    print(f"[seed] PASS: all {len(run_ids)} runs reference valid users; all {total_records} records reference valid runs.")


async def seed() -> None:
    await init_indexes()
    db = get_db()

    if await _already_seeded(db):
        print("[seed] Seed data already present (found existing seed user) - skipping. "
              "Drop the database first if you want to reseed from scratch.")
        await close_db_connection()
        return

    user_ids = await _seed_users(db)
    run_ids, record_ids = await _seed_runs(db, user_ids)
    await _verify_foreign_keys(db, user_ids, run_ids)

    print(
        f"[seed] Done. Seeded {len(user_ids)} users, {len(run_ids)} runs, "
        f"{len(record_ids)} literature records."
    )
    await close_db_connection()


if __name__ == "__main__":
    asyncio.run(seed())
