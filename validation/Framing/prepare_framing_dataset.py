import ast
import re
from collections import Counter
from pathlib import Path
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
VALIDATION_DIR = SCRIPT_DIR.parent
DATASETS_DIR = VALIDATION_DIR / "datasets"

FRAMING_DIR = DATASETS_DIR / "The power of Framing"
SERP_CSV = FRAMING_DIR / "serp_results.csv"
OUT_CSV = DATASETS_DIR / "framing_validation.csv"

HEADLINE_COL_CANDIDATES = (
    "title", "headline", "result_title", "news_headline", "article_title", "serp_title",
)
LABEL_COL_CANDIDATES = (
    "frame", "framing", "dominant_frame", "generic_frame", "frame_label", "label", "category",
)

LABEL_MAP = {
    "1": "CONFLICT",
    "conflict": "CONFLICT",
    "2": "GAME_STRATEGY",
    "game_strategy": "GAME_STRATEGY",
    "game/strategy": "GAME_STRATEGY",
    "game": "GAME_STRATEGY",
    "strategy": "GAME_STRATEGY",
    "3": "THEMATIC",
    "thematic": "THEMATIC",
    "4": "HUMAN_INTEREST",
    "human_interest": "HUMAN_INTEREST",
    "human interest": "HUMAN_INTEREST",
    "human-interest": "HUMAN_INTEREST",
    "5": "EPISODIC",
    "episodic": "EPISODIC",
    "6": "OTHER",
    "other": "OTHER",
    "none": "OTHER",
    "neutral": "OTHER",
}

FRAMING_NAME_TO_ID = {
    "CONFLICT": 1,
    "GAME_STRATEGY": 2,
    "THEMATIC": 3,
    "HUMAN_INTEREST": 4,
    "EPISODIC": 5,
    "OTHER": 6,
}

SAMPLES_PER_CLASS: int | None = None
SEED = 42


def resolve_column(df: pd.DataFrame, candidates: tuple[str, ...], role: str) -> str:
    lower_map = {c.lower().strip(): c for c in df.columns}
    for cand in candidates:
        if cand in lower_map:
            return lower_map[cand]
    for cand in candidates:
        for col_low, orig_col in lower_map.items():
            if cand in col_low and "query" not in col_low:
                return orig_col
    raise KeyError(
        f"Could not auto-detect {role} column. Available columns in {SERP_CSV.name}: {list(df.columns)}"
    )


def normalize_frame(val: object) -> str | None:
    if pd.isna(val):
        return None
    raw = str(val).strip()
    if raw.startswith("[") and raw.endswith("]"):
        try:
            parsed = ast.literal_eval(raw)
            if isinstance(parsed, list) and len(parsed) == 1:
                raw = str(parsed[0]).strip()
            else:
                return None
        except Exception:
            return None

    cleaned = raw.lower().replace("-", "_").strip("'\"")
    if cleaned.endswith(".0"):
        cleaned = cleaned[:-2]
    return LABEL_MAP.get(cleaned)


def build_framing_dataset() -> None:
    if not SERP_CSV.is_file():
        raise FileNotFoundError(f"Missing {SERP_CSV}")

    df = pd.read_csv(SERP_CSV, low_memory=False)
    print(f"Loaded {len(df)} rows from {SERP_CSV}")
    print(f"Columns: {list(df.columns)}")

    text_col = resolve_column(df, HEADLINE_COL_CANDIDATES, "headline")
    label_col = resolve_column(df, LABEL_COL_CANDIDATES, "frame label")
    print(f"Using text_col='{text_col}' and label_col='{label_col}'")

    df = df.dropna(subset=[text_col, label_col]).copy()
    df["headline"] = df[text_col].astype(str).apply(lambda s: re.sub(r"\s+", " ", s).strip())
    df["ground_truth"] = df[label_col].apply(normalize_frame)

    unmapped = df[df["ground_truth"].isna()][label_col].value_counts()
    if not unmapped.empty:
        print("\n[INFO] Unmapped raw labels dropped:")
        print(unmapped.to_string())

    df = df.dropna(subset=["ground_truth"]).copy()
    df = df[df["headline"].str.split().str.len() >= 4].copy()

    dedup_records = []
    for headline, grp in df.groupby("headline", sort=False):
        counts = Counter(grp["ground_truth"])
        top_label, top_votes = counts.most_common(1)[0]
        if len(counts) > 1 and list(counts.values())[1] == top_votes:
            continue
        dedup_records.append({
            "headline": headline,
            "ground_truth": top_label,
            "ground_truth_id": FRAMING_NAME_TO_ID[top_label],
        })

    out_df = pd.DataFrame(dedup_records)
    if out_df.empty:
        raise ValueError("No valid deduplicated framing samples produced. Check LABEL_MAP and columns.")

    if SAMPLES_PER_CLASS is not None:
        sampled = [
            grp.sample(n=min(SAMPLES_PER_CLASS, len(grp)), random_state=SEED)
            for _, grp in out_df.groupby("ground_truth")
        ]
        out_df = pd.concat(sampled, ignore_index=True)

    out_df = out_df.sample(frac=1.0, random_state=SEED).reset_index(drop=True)
    out_df.insert(0, "sample_id", [f"FRAME_{i:04d}" for i in range(len(out_df))])

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(OUT_CSV, index=False, encoding="utf-8")

    print(f"\nSaved {len(out_df)} unique framing samples to {OUT_CSV}")
    print("\nDistribution by GenericFraming category:")
    print(out_df["ground_truth"].value_counts().to_string())


if __name__ == "__main__":
    build_framing_dataset()
