import argparse
import re
from pathlib import Path
from typing import Optional
import pandas as pd

VALIDATION_ROOT = Path(__file__).resolve().parent.parent
DATASETS_DIR = VALIDATION_ROOT / "datasets"
STANCE_DIR = DATASETS_DIR / "Stance"

CONSENSUS_PATH = STANCE_DIR / "consensus_coding.csv"
GPT_PATH = STANCE_DIR / "GPT_coding.csv"
MAIN_XLSX_PATH = STANCE_DIR / "coverage_by_unique_headline.xlsx"

OUT_GOLD_CSV = DATASETS_DIR / "stance_gold_validation.csv"
OUT_FULL_CSV = DATASETS_DIR / "stance_full_validation.csv"

CRT_STANCE_MAP = {
    "defending crt": "FAVOR",
    "anti-crt": "AGAINST",
    "anti crt": "AGAINST",
    "neutral": "NEUTRAL",
}


def read_table(path: Path) -> pd.DataFrame:
    if path.suffix.lower() == ".xlsx":
        return pd.read_excel(path)
    try:
        return pd.read_csv(path)
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding="latin-1")


def clean_tag(val) -> str:
    if pd.isna(val):
        return ""
    return str(val).strip().strip("<>").strip()


def normalize_title_key(text: str) -> str:
    s = str(text or "").strip().lower()
    s = s.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2013", "-").replace("\u2014", "-")
    return re.sub(r"\s+", " ", s)


def normalize_crt_stance(val) -> Optional[str]:
    cleaned = clean_tag(val).lower()
    if not cleaned:
        return None
    if cleaned in CRT_STANCE_MAP:
        return CRT_STANCE_MAP[cleaned]
    if "defend" in cleaned or cleaned.startswith(("pro", "favor")):
        return "FAVOR"
    if "anti" in cleaned or cleaned.startswith(("against", "oppos")):
        return "AGAINST"
    if "neutral" in cleaned:
        return "NEUTRAL"
    return None


def prepare_gold() -> pd.DataFrame:
    cons = read_table(CONSENSUS_PATH)
    gpt = read_table(GPT_PATH)

    gold = pd.DataFrame({
        "row_id": range(len(cons)),
        "headline": cons["Title"].astype(str).str.strip(),
        "_join_key": cons["Title"].apply(normalize_title_key),
        "stance": cons["headline stance"].apply(normalize_crt_stance),
        "action_direction": cons["action direction"].apply(normalize_crt_stance),
        "actor_category": cons["actor"].apply(clean_tag),
        "action_category": cons["action"].apply(clean_tag),
    })

    gpt_df = pd.DataFrame({
        "_join_key": gpt["Title"].apply(normalize_title_key),
        "gpt_stance": gpt["headline stance"].apply(normalize_crt_stance),
        "gpt_action_direction": gpt["action direction"].apply(normalize_crt_stance),
        "gpt_actor_category": gpt["actor"].apply(clean_tag),
    }).drop_duplicates(subset=["_join_key"])

    if gold["stance"].isna().any() or gpt_df["gpt_stance"].isna().any():
        bad_c = cons[gold["stance"].isna()]["headline stance"].tolist()
        bad_g = gpt[gpt_df["gpt_stance"].isna()]["headline stance"].tolist()
        raise ValueError(f"Unmapped stance labels found: consensus={bad_c}, gpt={bad_g}")

    gold = gold.merge(gpt_df, on="_join_key", how="left").drop(columns=["_join_key"])

    matched = gold["gpt_stance"].notna().sum()
    if matched < len(gold):
        unmatched_titles = gold[gold["gpt_stance"].isna()]["headline"].tolist()
        print(f"[WARNING] {len(gold) - matched} consensus titles not matched in GPT_coding.csv:")
        for t in unmatched_titles[:5]:
            print(f"  - {t}")

    gold.to_csv(OUT_GOLD_CSV, index=False)
    print(f"[SAVED] {OUT_GOLD_CSV} ({len(gold)} headlines | GPT-4 matched: {matched}/{len(gold)})")
    print("\nGold 'headline stance' distribution:")
    print(gold["stance"].value_counts().to_string())
    print("\nGold 'action direction' distribution (actor stance):")
    print(gold["action_direction"].value_counts().to_string())
    return gold


def prepare_full(sample_size: int, seed: int) -> pd.DataFrame:
    print(f"\nLoading {MAIN_XLSX_PATH.name}...")
    df = read_table(MAIN_XLSX_PATH)

    clean = pd.DataFrame({
        "headline": df["title"].astype(str).str.strip(),
        "stance": df["stance"].apply(normalize_crt_stance),
        "actor_category": df["actor"].apply(clean_tag),
        "domain": df["domain"].fillna("").astype(str).str.strip(),
        "cluster_label": df["cluster_label"],
    })

    clean = clean.dropna(subset=["headline", "stance"])
    clean = clean[clean["headline"].str.len() > 3].drop_duplicates(subset=["headline"]).reset_index(drop=True)

    if sample_size > 0 and len(clean) > sample_size:
        per_class = sample_size // clean["stance"].nunique()
        parts = [
            group.sample(n=min(len(group), per_class), random_state=seed)
            for _, group in clean.groupby("stance")
        ]
        clean = (
            pd.concat(parts, ignore_index=True)
            .sample(frac=1.0, random_state=seed)
            .reset_index(drop=True)
        )

    clean.to_csv(OUT_FULL_CSV, index=False)
    print(f"[SAVED] {OUT_FULL_CSV} ({len(clean)} headlines)")
    print("Full/sampled stance distribution:")
    print(clean["stance"].value_counts().to_string())
    return clean


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare CRT Stance Detection validation datasets.")
    parser.add_argument(
        "--full-sample",
        type=int,
        default=600,
        help="Stratified sample size for coverage_by_unique_headline.xlsx (0 = all rows).",
    )
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    prepare_gold()
    if MAIN_XLSX_PATH.exists():
        prepare_full(sample_size=args.full_sample, seed=args.seed)


if __name__ == "__main__":
    main()
