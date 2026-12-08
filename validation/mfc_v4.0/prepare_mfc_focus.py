import json
import re
from collections import Counter
from pathlib import Path
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
VALIDATION_DIR = SCRIPT_DIR.parent
DATASETS_DIR = VALIDATION_DIR / "datasets"

MFC_CANDIDATES = [
    DATASETS_DIR / "mfc_v4.0",
    DATASETS_DIR / "mfc_v4.0" / "mfc_v4.0",
]
OUT_CSV = DATASETS_DIR / "mfc_focus_validation.csv"

TOPICS = ("climate", "deathpenalty", "guncontrol", "immigration", "samesex", "tobacco")

MFC_TO_UNFAKE_ID = {
    1: 1,    # Economic -> ECONOMIC
    2: 2,    # Capacity and Resources -> RESOURCES
    3: 3,    # Morality -> MORALITY
    4: 4,    # Fairness and Equality -> FAIRNESS
    5: 5,    # Legality, Constitutionality, Jurisdiction -> LEGAL
    6: 6,    # Policy Prescription and Evaluation -> POLICY
    7: 7,    # Crime and Punishment -> CRIME
    8: 8,    # Security and Defense -> SECURITY
    9: 9,    # Health and Safety -> HEALTH
    10: 10,  # Quality of Life -> QOL
    11: 11,  # Cultural Identity -> CULTURAL_ID
    12: 12,  # Public Opinion -> PUBLIC_OPINION
    13: 13,  # Political -> POLITICAL
    14: 14,  # External Regulation and Reputation -> OTHER
    15: 14,  # Other -> OTHER
}

UNFAKE_FOCUS_NAMES = {
    1: "ECONOMIC",
    2: "RESOURCES",
    3: "MORALITY",
    4: "FAIRNESS",
    5: "LEGAL",
    6: "POLICY",
    7: "CRIME",
    8: "SECURITY",
    9: "HEALTH",
    10: "QOL",
    11: "CULTURAL_ID",
    12: "PUBLIC_OPINION",
    13: "POLITICAL",
    14: "OTHER",
}

METADATA_PREFIXES = (
    "LENGTH:", "BYLINE:", "DATELINE:", "HIGHLIGHT:",
    "SECTION:", "LOAD-DATE:", "LANGUAGE:", "PUBLICATION-TYPE:",
)

# True = keep ONLY headlines with explicit span annotations in the headline text
# False = allow fallback to full-article primary_frame (noisy for headline-only analysis)
REQUIRE_HEADLINE_SPAN = True
SAMPLES_PER_CLASS: int | None = None
SEED = 42


def resolve_mfc_root() -> Path:
    for path in MFC_CANDIDATES:
        if (path / "codes.json").is_file():
            return path
    raise FileNotFoundError(f"codes.json not found in any of: {MFC_CANDIDATES}")


def parse_mfc_code(raw_code: object) -> int | None:
    if raw_code is None:
        return None
    try:
        major = int(float(str(raw_code).strip()))
        return MFC_TO_UNFAKE_ID.get(major)
    except (ValueError, TypeError):
        return None


def extract_headline_and_span(doc: dict) -> tuple[str, int]:
    raw_text = str(doc.get("text", ""))
    for field in ("title", "headline"):
        val = doc.get(field)
        if isinstance(val, str) and len(val.strip().split()) >= 4:
            clean = re.sub(r"\s+", " ", val).strip()
            pos = raw_text.find(val.strip())
            end_offset = (pos + len(val.strip())) if pos >= 0 else len(clean)
            return clean, end_offset

    offset = 0
    for line in raw_text.splitlines():
        stripped = line.strip()
        line_end = offset + len(line)
        offset = line_end + 1
        if not stripped:
            continue
        if any(stripped.upper().startswith(p) for p in METADATA_PREFIXES):
            continue
        words = stripped.split()
        if 4 <= len(words) <= 28:
            return re.sub(r"\s+", " ", stripped), line_end

    return "", 0


def extract_headline_focuses(doc: dict, headline_end: int) -> tuple[int | None, list[int], bool]:
    """Return (primary_id, valid_ids, has_explicit_headline_span)."""
    span_counts: Counter[int] = Counter()
    framing_ann = doc.get("annotations", {}).get("framing", {})

    if isinstance(framing_ann, dict):
        for annotator_spans in framing_ann.values():
            if not isinstance(annotator_spans, list):
                continue
            for span in annotator_spans:
                if not isinstance(span, dict):
                    continue
                start = span.get("start", 0)
                code_str = str(span.get("code", ""))
                if (isinstance(start, (int, float)) and start <= headline_end) or code_str.endswith(".1"):
                    mapped = parse_mfc_code(code_str)
                    if mapped is not None:
                        span_counts[mapped] += 1

    primary_mapped = parse_mfc_code(doc.get("primary_frame"))

    if span_counts:
        ranked = [fid for fid, _ in span_counts.most_common()]
        if primary_mapped is not None and primary_mapped not in ranked:
            ranked.append(primary_mapped)
        return ranked[0], ranked, True

    if not REQUIRE_HEADLINE_SPAN and primary_mapped is not None:
        return primary_mapped, [primary_mapped], False

    return None, [], False


def build_mfc_dataset() -> None:
    mfc_root = resolve_mfc_root()
    records = []
    skipped_no_span = 0

    for topic in TOPICS:
        labeled_path = mfc_root / topic / f"{topic}_labeled.json"
        if not labeled_path.is_file():
            continue

        with open(labeled_path, "r", encoding="utf-8") as f:
            docs = json.load(f)

        for doc_id, doc in docs.items():
            if not isinstance(doc, dict):
                continue
            headline, end_offset = extract_headline_and_span(doc)
            if not headline:
                continue

            primary_id, valid_ids, has_span = extract_headline_focuses(doc, end_offset)
            if primary_id is None:
                skipped_no_span += 1
                continue

            records.append({
                "sample_id": f"MFC_{topic}_{doc_id}",
                "topic": topic,
                "headline": headline,
                "ground_truth_id": primary_id,
                "ground_truth": UNFAKE_FOCUS_NAMES[primary_id],
                "valid_focus_ids": ",".join(str(x) for x in valid_ids),
                "valid_focuses": ",".join(UNFAKE_FOCUS_NAMES[x] for x in valid_ids),
                "has_headline_span": has_span,
            })

    df = pd.DataFrame(records).drop_duplicates(subset=["headline"]).reset_index(drop=True)
    print(f"Extracted {len(df)} unique headlines (skipped {skipped_no_span} without headline-level span).")
    print("\nFull available pool by Focus category:")
    print(df["ground_truth"].value_counts().to_string())

    if SAMPLES_PER_CLASS is not None:
        sampled_groups = [
            grp.sample(n=min(SAMPLES_PER_CLASS, len(grp)), random_state=SEED)
            for _, grp in df.groupby("ground_truth_id")
        ]
        df = pd.concat(sampled_groups, ignore_index=True).sample(frac=1.0, random_state=SEED).reset_index(drop=True)

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_CSV, index=False, encoding="utf-8")
    print(f"\nSaved {len(df)} sampled MFC headlines to {OUT_CSV}")


if __name__ == "__main__":
    build_mfc_dataset()
