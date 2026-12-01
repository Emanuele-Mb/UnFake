from pathlib import Path
import pandas as pd

VALIDATION_DIR = Path(__file__).resolve().parents[1]
DATASETS_DIR = VALIDATION_DIR / "datasets"

FULL_CSV = DATASETS_DIR / "mediaspin_full.csv"
OUT_CSV = DATASETS_DIR / "benchmark_bias.csv"

TARGET_COLS = {
    "opinion_statements_presented_as_fact_value": "OPINION",
    "sensationalism_value": "SENSATIONALISM",
    "mudslinging_value": "ADHOMINEM",
    "subjective_qualifying_adjectives_value": "SUBJECTIVE",
    "word_choice_value": "STATEMENT",
    "slant_value": "POLITICAL",
}

SAMPLES_PER_CATEGORY: int | None = None
SEED = 42


def build_benchmark() -> None:
    """Extract original and edited headline pairs from MediaSpin for all observable categories."""
    use_cols = ["original_headline", "edited_headline", "outlet"] + list(TARGET_COLS.keys())
    df = pd.read_csv(FULL_CSV, usecols=use_cols).dropna(subset=["original_headline", "edited_headline"])

    # Coerce labels to numeric (-1, 0, 1) and drop rows with malformed annotations
    for col in TARGET_COLS:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.dropna(subset=list(TARGET_COLS.keys())).copy()
    df["original_headline"] = df["original_headline"].astype(str).str.strip()
    df["edited_headline"] = df["edited_headline"].astype(str).str.strip()

    df = df[df["original_headline"] != df["edited_headline"]]
    df = df.drop_duplicates(subset=["original_headline", "edited_headline"])

    records = []
    used_indices = set()

    for col, unfake_bias in TARGET_COLS.items():
        candidates = df[(df[col] == 1.0) & (~df.index.isin(used_indices))]
        if SAMPLES_PER_CATEGORY is not None:
            sampled = candidates.sample(n=min(SAMPLES_PER_CATEGORY, len(candidates)), random_state=SEED)
        else:
            sampled = candidates

        for idx, row in sampled.iterrows():
            used_indices.add(idx)
            pair_id = f"{unfake_bias}_{idx}"

            records.append({
                "pair_id": pair_id,
                "target_bias": unfake_bias,
                "version": "original",
                "ground_truth": 0,
                "headline": row["original_headline"],
                "outlet": str(row.get("outlet", "")),
            })

            records.append({
                "pair_id": pair_id,
                "target_bias": unfake_bias,
                "version": "edited",
                "ground_truth": 1,
                "headline": row["edited_headline"],
                "outlet": str(row.get("outlet", "")),
            })

    out_df = pd.DataFrame(records)
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(OUT_CSV, index=False, encoding="utf-8")

    print(f"Benchmark saved to: {OUT_CSV}")
    print(f"Total extracted headlines: {len(out_df)} ({len(out_df) // 2} pairs)")
    print("\nSummary by category:")
    print(out_df.groupby(["target_bias", "ground_truth"]).size().unstack(fill_value=0))


if __name__ == "__main__":
    build_benchmark()
