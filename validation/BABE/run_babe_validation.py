import asyncio
import inspect
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
import yaml

SCRIPT_DIR = Path(__file__).resolve().parent
VALIDATION_DIR = SCRIPT_DIR.parent
PROJECT_ROOT = SCRIPT_DIR.parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from headline_analyst.analyzer.factory import create_framing_analyzer
from headline_analyst.data import Article

CONFIG_PATH = PROJECT_ROOT / "config.yaml"
DATASETS_DIR = VALIDATION_DIR / "datasets"
INPUT_CSV = DATASETS_DIR / "babe_lexical_validation.csv"
RESULTS_JSON = SCRIPT_DIR / "results_babe.json"

BATCH_SIZE = 10
MAX_RETRIES = 4
SLEEP_BETWEEN_BATCHES = 1.5
LEXICAL_BIASES = {"STATEMENT", "SUBJECTIVE"}
TARGET_BIASES = {"STATEMENT", "SUBJECTIVE", "OPINION"}
RETRYABLE_MARKERS = ("503", "429", "unavailable", "rate limit", "timeout", "timed out")


def normalize_headline(headline: str) -> str:
    """Normalize headline text for content-based cache lookups."""
    return str(headline).strip()


def load_env_files() -> None:
    """Load key-value pairs from .env files in the project root if present."""
    for directory in (PROJECT_ROOT, VALIDATION_DIR, SCRIPT_DIR):
        env_path = directory / ".env"
        if not env_path.is_file():
            continue
        with open(env_path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip("'\"")
                if key and key not in os.environ:
                    os.environ[key] = value


def load_project_yaml() -> Dict[str, Any]:
    """Load config.yaml using the project's config_loader if available, falling back to PyYAML."""
    if not CONFIG_PATH.is_file():
        return {}

    try:
        from headline_analyst.utils import config_loader

        for fn_name in ("load_config", "get_config", "read_config"):
            loader_fn = getattr(config_loader, fn_name, None)
            if callable(loader_fn):
                params = inspect.signature(loader_fn).parameters
                loaded = loader_fn(str(CONFIG_PATH)) if len(params) >= 1 else loader_fn()
                if isinstance(loaded, dict):
                    return loaded
    except Exception:
        pass

    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def build_analyzer() -> Any:
    """Instantiate the framing analyzer from config.yaml or environment variables."""
    load_env_files()
    raw_cfg = load_project_yaml()
    candidates: List[Dict[str, Any]] = []

    if isinstance(raw_cfg, dict):
        for section in ("analyzer", "framing_analyzer", "llm"):
            if isinstance(raw_cfg.get(section), dict):
                candidates.append(raw_cfg[section])

        providers = raw_cfg.get("providers")
        if isinstance(providers, dict) and isinstance(providers.get("gemini"), dict):
            candidates.append({"provider": "gemini", **providers["gemini"]})
        if isinstance(raw_cfg.get("gemini"), dict):
            candidates.append({"provider": "gemini", **raw_cfg["gemini"]})

        flat_key = (
            raw_cfg.get("api_key")
            or raw_cfg.get("gemini_api_key")
            or raw_cfg.get("google_api_key")
        )
        if flat_key:
            candidates.append(
                {
                    "provider": raw_cfg.get("provider", "gemini"),
                    "model": raw_cfg.get("model")
                    or raw_cfg.get("gemini_model")
                    or "gemini-3.1-flash-lite-preview",
                    "url": raw_cfg.get("url"),
                    "api_key": flat_key,
                }
            )

        candidates.append(raw_cfg)

    env_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if env_key:
        candidates.append(
            {
                "provider": "gemini",
                "model": os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite-preview"),
                "url": None,
                "api_key": env_key,
            }
        )

    last_err: Exception | None = None
    for candidate in candidates:
        try:
            return create_framing_analyzer(candidate)
        except Exception as exc:
            last_err = exc

    top_keys = list(raw_cfg.keys()) if isinstance(raw_cfg, dict) else []
    raise RuntimeError(
        f"Unable to initialize FramingAnalyzer from {CONFIG_PATH} (keys={top_keys}): {last_err!r}"
    )


def is_retryable_error(err: Exception) -> bool:
    """Return True if an exception corresponds to a transient network or API rate-limit error."""
    msg = str(err).lower()
    return msg == "" or any(marker in msg for marker in RETRYABLE_MARKERS)


def load_existing_results(path: Path) -> Dict[str, Dict[str, Any]]:
    """Load previously saved validation records keyed by normalized headline text."""
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        records = json.load(f)
    return {normalize_headline(item["headline"]): item for item in records}


def save_results(path: Path, results_by_text: Dict[str, Dict[str, Any]], ordered_texts: List[str]) -> None:
    """Persist validation results to JSON preserving dataset order."""
    ordered_records = [results_by_text[t] for t in ordered_texts if t in results_by_text]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(ordered_records, f, indent=2, ensure_ascii=False)


async def annotate_batch_with_retries(analyzer: Any, articles: List[Article]) -> List[Any]:
    """Run framing analysis on a batch with exponential backoff on transient failures."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            return await analyzer.annotate_headline(articles=articles, tasks=["BIAS"])
        except Exception as exc:
            if attempt == MAX_RETRIES or not is_retryable_error(exc):
                raise
            wait_seconds = 2 ** attempt
            print(f"[WARN] Retry {attempt}/{MAX_RETRIES} after error ({exc!r}); waiting {wait_seconds}s...")
            await asyncio.sleep(wait_seconds)
    raise RuntimeError("Unreachable retry state")


def format_metric_row(name: str, gt_pos: pd.Series, pred_mask: pd.Series) -> str:
    """Format a single Precision / Recall / F1 / TP-FP-FN table row."""
    tp = int((gt_pos & pred_mask).sum())
    fp = int((~gt_pos & pred_mask).sum())
    fn = int((gt_pos & ~pred_mask).sum())
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return f"{name:26s} | {prec:6.2%} | {rec:6.2%} | {f1:6.2%} | {tp:4d}/{fp:4d}/{fn:4d}"


def evaluate_results(records: List[Dict[str, Any]]) -> None:
    """Compute and print classification metrics for lexical bias, opinion, and tone intensity."""
    df = pd.DataFrame(records)
    if df.empty:
        print("No results available to evaluate.")
        return

    # 1. Lexical & Subjective Bias Evaluation (ground_truth in {0, 1})
    lex_df = df[df["ground_truth"].isin([0, 1])].copy()
    if not lex_df.empty:
        n_pos = int((lex_df["ground_truth"] == 1).sum())
        n_neg = int((lex_df["ground_truth"] == 0).sum())
        gt_lex = lex_df["ground_truth"] == 1

        union_2 = lex_df["predicted_biases"].apply(lambda b: any(k in b for k in LEXICAL_BIASES))
        union_3 = lex_df["predicted_biases"].apply(lambda b: any(k in b for k in TARGET_BIASES))
        union_3_strong = lex_df["predicted_biases"].apply(
            lambda b: max((b.get(k, 0) for k in TARGET_BIASES), default=0) >= 2
        )
        stmt_only = lex_df["predicted_biases"].apply(lambda b: "STATEMENT" in b)
        subj_only = lex_df["predicted_biases"].apply(lambda b: "SUBJECTIVE" in b)
        opin_only = lex_df["predicted_biases"].apply(lambda b: "OPINION" in b)
        any_bias = lex_df["predicted_biases"].apply(lambda b: len(b) > 0)

        print(f"\n[1] LEXICAL & SUBJECTIVE BIAS BENCHMARK ({len(lex_df)} samples: {n_pos} pos / {n_neg} neg)")
        print("=" * 80)
        print(f"{'METRIC / RULE':26s} | {'PREC':>6s} | {'REC':>6s} | {'F1':>6s} |   TP/  FP/  FN")
        print("-" * 80)
        print(format_metric_row("STATEMENT U SUBJECTIVE", gt_lex, union_2))
        print(format_metric_row("STMT U SUBJ U OPINION", gt_lex, union_3))
        print(format_metric_row("3-WAY UNION (score >= 2)", gt_lex, union_3_strong))
        print(format_metric_row("STATEMENT only", gt_lex, stmt_only))
        print(format_metric_row("SUBJECTIVE only", gt_lex, subj_only))
        print(format_metric_row("OPINION only", gt_lex, opin_only))
        print(format_metric_row("ANY_BIAS detected", gt_lex, any_bias))
        print("=" * 80)

        tone_lex = lex_df.groupby("ground_truth")["tone_intensity"].agg(["count", "mean", "std"])
        print("\nTone Intensity by Lexical Ground Truth (0 = Non-biased, 1 = Lexical Biased):")
        print(tone_lex.round(3).to_string())

    # 2. Dedicated Writer's Opinion Evaluation (opinion_ground_truth in {0, 1})
    if "opinion_ground_truth" in df.columns:
        op_df = df[df["opinion_ground_truth"].isin([0, 1])].copy()
        if not op_df.empty:
            op_pos = int((op_df["opinion_ground_truth"] == 1).sum())
            op_neg = int((op_df["opinion_ground_truth"] == 0).sum())
            gt_op = op_df["opinion_ground_truth"] == 1

            opin_any = op_df["predicted_biases"].apply(lambda b: "OPINION" in b)
            opin_strong = op_df["predicted_biases"].apply(lambda b: b.get("OPINION", 0) >= 2)
            opin_subj = op_df["predicted_biases"].apply(
                lambda b: "OPINION" in b or "SUBJECTIVE" in b
            )
            opin_all3 = op_df["predicted_biases"].apply(lambda b: any(k in b for k in TARGET_BIASES))

            print(
                f"\n[2] WRITER'S OPINION BENCHMARK ({len(op_df)} samples: "
                f"{op_pos} writer's opinion / {op_neg} entirely factual)"
            )
            print("=" * 80)
            print(f"{'METRIC / RULE':26s} | {'PREC':>6s} | {'REC':>6s} | {'F1':>6s} |   TP/  FP/  FN")
            print("-" * 80)
            print(format_metric_row("OPINION only (score >= 1)", gt_op, opin_any))
            print(format_metric_row("OPINION only (score >= 2)", gt_op, opin_strong))
            print(format_metric_row("OPINION U SUBJECTIVE", gt_op, opin_subj))
            print(format_metric_row("STMT U SUBJ U OPINION", gt_op, opin_all3))
            print("=" * 80)

            tone_op = op_df.groupby("opinion_ground_truth")["tone_intensity"].agg(["count", "mean", "std"])
            print("\nTone Intensity by Opinion Ground Truth (0 = Entirely factual, 1 = Writer's opinion):")
            print(tone_op.round(3).to_string())


async def run_validation() -> None:
    """Execute end-to-end BABE validation pipeline and print evaluation summary."""
    df = pd.read_csv(INPUT_CSV)
    if "opinion_ground_truth" not in df.columns:
        df["opinion_ground_truth"] = -1

    df["_norm_text"] = df["headline"].apply(normalize_headline)
    df = df.drop_duplicates(subset=["_norm_text"]).reset_index(drop=True)

    ordered_texts = df["_norm_text"].tolist()
    results_by_text = load_existing_results(RESULTS_JSON)

    # Sync metadata fields on cached records so metrics reflect the current CSV ground truth
    for _, row in df.iterrows():
        norm_text = row["_norm_text"]
        if norm_text in results_by_text:
            cached = results_by_text[norm_text]
            cached["pair_id"] = row["pair_id"]
            cached["target_bias"] = row["target_bias"]
            cached["ground_truth"] = int(row["ground_truth"])
            cached["opinion_ground_truth"] = int(row["opinion_ground_truth"])
            if "label_opinion" in row and pd.notna(row["label_opinion"]):
                cached["label_opinion"] = str(row["label_opinion"])

    pending_df = df[~df["_norm_text"].isin(results_by_text)].reset_index(drop=True)
    cached_count = len(ordered_texts) - len(pending_df)
    print(f"Loaded {len(df)} unique BABE samples ({cached_count} cached, {len(pending_df)} pending).")

    if not pending_df.empty:
        analyzer = build_analyzer()

        async with analyzer:
            for start in range(0, len(pending_df), BATCH_SIZE):
                batch = pending_df.iloc[start : start + BATCH_SIZE]
                articles = [
                    Article(
                        title=str(row["headline"]),
                        source=str(row.get("outlet", "babe")),
                        query_origin="BABE",
                    )
                    for _, row in batch.iterrows()
                ]

                try:
                    analyses = await annotate_batch_with_retries(analyzer, articles, tasks=["BIAS"])
                except Exception as exc:
                    print(f"[ERROR] Batch {start}-{start + len(batch)} skipped: {exc!r}")
                    continue

                for (_, row), analysis in zip(batch.iterrows(), analyses):
                    pred_biases = {b.name: int(score) for b, score in analysis.biases.items()}
                    combined_score = max((pred_biases.get(k, 0) for k in TARGET_BIASES), default=0)
                    lexical_score = max((pred_biases.get(k, 0) for k in LEXICAL_BIASES), default=0)
                    record: Dict[str, Any] = {
                        "pair_id": row["pair_id"],
                        "target_bias": row["target_bias"],
                        "ground_truth": int(row["ground_truth"]),
                        "opinion_ground_truth": int(row["opinion_ground_truth"]),
                        "headline": row["headline"],
                        "outlet": row.get("outlet", ""),
                        "predicted_biases": pred_biases,
                        "lexical_score": lexical_score,
                        "opinion_score": int(pred_biases.get("OPINION", 0)),
                        "predicted_score": combined_score,
                        "predicted_label": int(combined_score >= 1),
                        "tone_intensity": int(analysis.tone_intensity),
                    }
                    if "label_opinion" in row and pd.notna(row["label_opinion"]):
                        record["label_opinion"] = str(row["label_opinion"])
                    results_by_text[row["_norm_text"]] = record

                save_results(RESULTS_JSON, results_by_text, ordered_texts)
                print(f"Processed {min(start + BATCH_SIZE, len(pending_df))}/{len(pending_df)} pending samples.")
                await asyncio.sleep(SLEEP_BETWEEN_BATCHES)

    ordered_records = [results_by_text[t] for t in ordered_texts if t in results_by_text]
    evaluate_results(ordered_records)


if __name__ == "__main__":
    asyncio.run(run_validation())
