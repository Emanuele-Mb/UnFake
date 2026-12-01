from pathlib import Path
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
DATASETS_DIR = SCRIPT_DIR.parent / "datasets"
INPUT_CSV = DATASETS_DIR / "final_labels_SG2.csv"
OUT_CSV = DATASETS_DIR / "babe_lexical_validation.csv"

N_PER_CLASS: int | None = None
BALANCE_CLASSES = False
SEED = 42


def resolve_column(df: pd.DataFrame, candidates: tuple[str, ...]) -> str:
    """Find the first matching column name in a case-insensitive manner."""
    lower_map = {col.lower(): col for col in df.columns}
    for candidate in candidates:
        if candidate.lower() in lower_map:
            return lower_map[candidate.lower()]
    raise KeyError(f"None of {candidates} found in columns: {list(df.columns)}")


def normalize_label_text(series: pd.Series) -> pd.Series:
    """Lowercase text labels and normalize typographic apostrophes to ASCII."""
    return (
        series.astype(str)
        .str.replace("\u2019", "'", regex=False)
        .str.replace("\u2018", "'", regex=False)
        .str.strip()
        .str.lower()
    )


def has_biased_words(val: object) -> bool:
    """Return True if the biased_words annotation contains at least one highlighted token."""
    if pd.isna(val):
        return False
    cleaned = str(val).strip()
    return cleaned not in ("", "[]", "nan", "None", "none")


def prepare_babe_dataset() -> None:
    """Load BABE SG2 annotations and export validation CSV covering lexical bias and opinion."""
    df = pd.read_csv(INPUT_CSV, sep=None, engine="python", encoding="utf-8-sig")
    df.columns = [c.lstrip("\ufeff").strip() for c in df.columns]

    text_col = resolve_column(df, ("text", "sentence", "headline", "content"))
    label_col = resolve_column(df, ("label_bias", "label", "bias_label"))

    labels_norm = normalize_label_text(df[label_col])
    df["bias_bin"] = labels_norm.map({"biased": 1, "1": 1, "non-biased": 0, "0": 0})
    df = df.dropna(subset=["bias_bin", text_col]).copy()
    df["bias_bin"] = df["bias_bin"].astype(int)

    # Keep headline-length sentences (5 to 22 words)
    df["word_count"] = df[text_col].astype(str).str.split().str.len()
    df = df[df["word_count"].between(5, 22)].copy()

    lower_map = {col.lower(): col for col in df.columns}
    has_opinion_col = "label_opinion" in lower_map
    op_norm = (
        normalize_label_text(df[lower_map["label_opinion"]])
        if has_opinion_col
        else pd.Series("", index=df.index)
    )

    # 1. Lexical bias ground truth (STATEMENT / SUBJECTIVE): 1 = Biased with biased_words, 0 = Factual Non-biased
    if "biased_words" in lower_map:
        has_bw = df[lower_map["biased_words"]].apply(has_biased_words)
    else:
        has_bw = pd.Series(True, index=df.index)

    is_factual_non_biased = (df["bias_bin"] == 0) & (
        (op_norm == "entirely factual") if has_opinion_col else True
    )
    if is_factual_non_biased.sum() == 0:
        is_factual_non_biased = df["bias_bin"] == 0

    df["ground_truth"] = -1
    df.loc[(df["bias_bin"] == 1) & has_bw, "ground_truth"] = 1
    df.loc[is_factual_non_biased, "ground_truth"] = 0

    # 2. Writer's opinion ground truth (OPINION): 1 = Expresses writer's opinion, 0 = Factual Non-biased
    df["opinion_ground_truth"] = -1
    if has_opinion_col:
        df.loc[op_norm.str.contains("writer's opinion", na=False), "opinion_ground_truth"] = 1
        df.loc[is_factual_non_biased, "opinion_ground_truth"] = 0

    # Keep rows belonging to at least one of the two evaluation tasks
    valid_df = df[(df["ground_truth"].isin([0, 1])) | (df["opinion_ground_truth"].isin([0, 1]))].copy()
    if valid_df.empty:
        raise ValueError("No valid samples found after filtering BABE annotations.")

    if N_PER_CLASS is not None:
        pos_lex = valid_df[valid_df["ground_truth"] == 1]
        neg_all = valid_df[valid_df["ground_truth"] == 0]
        pos_op = valid_df[(valid_df["opinion_ground_truth"] == 1) & (valid_df["ground_truth"] != 1)]

        sampled_parts = [
            pos_lex.sample(n=min(N_PER_CLASS, len(pos_lex)), random_state=SEED),
            neg_all.sample(n=min(N_PER_CLASS, len(neg_all)), random_state=SEED),
        ]
        if not pos_op.empty:
            sampled_parts.append(pos_op.sample(n=min(N_PER_CLASS, len(pos_op)), random_state=SEED))
        out = pd.concat(sampled_parts, ignore_index=True)
    elif BALANCE_CLASSES:
        pos_any = valid_df[(valid_df["ground_truth"] == 1) | (valid_df["opinion_ground_truth"] == 1)]
        neg_all = valid_df[valid_df["ground_truth"] == 0]
        target_n = min(len(pos_any), len(neg_all))
        out = pd.concat(
            [
                pos_any.sample(n=target_n, random_state=SEED),
                neg_all.sample(n=target_n, random_state=SEED),
            ],
            ignore_index=True,
        )
    else:
        out = valid_df

    out = out.sample(frac=1.0, random_state=SEED).reset_index(drop=True)
    out = out.rename(columns={text_col: "headline"})
    out["target_bias"] = out.apply(
        lambda r: "LEXICAL_BIAS" if r["ground_truth"] in (0, 1) else "OPINION",
        axis=1,
    )
    out["pair_id"] = [f"BABE_{i:04d}" for i in range(len(out))]

    keep_cols = ["pair_id", "target_bias", "ground_truth", "opinion_ground_truth", "headline"]
    for extra in ("label_opinion", "outlet", "topic", "biased_words"):
        if extra in lower_map:
            keep_cols.append(lower_map[extra])

    DATASETS_DIR.mkdir(parents=True, exist_ok=True)
    out[keep_cols].to_csv(OUT_CSV, index=False)

    lex_pos = int((out["ground_truth"] == 1).sum())
    lex_neg = int((out["ground_truth"] == 0).sum())
    op_pos = int((out["opinion_ground_truth"] == 1).sum())
    op_neg = int((out["opinion_ground_truth"] == 0).sum())
    print(f"Saved {len(out)} total samples to {OUT_CSV}")
    print(f"  - Lexical bias subset (STATEMENT/SUBJECTIVE): {lex_pos} pos / {lex_neg} neg")
    print(f"  - Writer opinion subset (OPINION):            {op_pos} pos / {op_neg} neg")


if __name__ == "__main__":
    prepare_babe_dataset()
