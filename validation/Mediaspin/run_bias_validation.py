import argparse
import asyncio
import json
import random
import sys
from pathlib import Path
from typing import Optional
import pandas as pd

VALIDATION_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = VALIDATION_DIR.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from headline_analyst.utils.config_loader import load_config
from headline_analyst.data import Article, Analysis
from headline_analyst.analyzer.framing_analysis import llm_framing_analysis

BENCHMARK_CSV = VALIDATION_DIR / "datasets" / "benchmark_bias.csv"
RESULTS_JSON = Path(__file__).resolve().parent / "results_mediaspin.json"
SHUFFLE_SEED = 42

RETRYABLE_MARKERS = (
    "503",
    "500",
    "502",
    "504",
    "retryable",
    "overloaded",
    "temporarily unavailable",
    "timeout",
)


def make_row_key(row: dict) -> tuple:
    """Build a unique fingerprint per benchmark row so cache invalidates if the dataset changes."""
    return (
        str(row["pair_id"]),
        str(row["version"]),
        str(row["headline"]).strip(),
        int(row["ground_truth"]),
    )


def load_existing_results(valid_keys: set[tuple]) -> list[dict]:
    """Load previously completed predictions matching the current benchmark."""
    if not RESULTS_JSON.exists():
        return []
    try:
        with open(RESULTS_JSON, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return []
        deduped = {}
        for item in data:
            key = make_row_key(item)
            if key in valid_keys:
                deduped[key] = item
        return list(deduped.values())
    except Exception as e:
        print(f"[WARN] Could not read {RESULTS_JSON}, starting from scratch: {e}")
        return []


def save_results(results: list[dict]) -> None:
    """Persist current validation results to disk in compact JSON format."""
    RESULTS_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(RESULTS_JSON, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, separators=(",", ":"))


def is_retryable_error(err: Exception) -> bool:
    """Return True if the exception indicates a transient server or timeout error."""
    msg = str(err).lower()
    return msg == "" or "timeout" in msg or any(marker in msg for marker in RETRYABLE_MARKERS)


def is_rate_limit_error(err: Exception) -> bool:
    """Return True if the exception is an HTTP 429 rate-limit or quota exhaustion error."""
    msg = str(err).lower()
    return "429" in msg or "too many requests" in msg or "rate limit" in msg


async def call_with_retry(
    llm_config: dict,
    articles: list[Article],
    tasks: Optional[list[str]] = None,
    max_retries: int = 3,
    base_delay: float = 10.0,
) -> list[Analysis]:
    """Run llm_framing_analysis with exponential backoff on transient server errors."""
    active_tasks = tasks if tasks is not None else ["BIAS"]
    for attempt in range(1, max_retries + 1):
        try:
            analyses: list[Analysis] = await llm_framing_analysis(
                llm_config, articles, tasks=active_tasks
            )
            if len(analyses) != len(articles):
                raise ValueError(
                    f"Output length mismatch: expected {len(articles)}, got {len(analyses)}"
                )
            return analyses
        except Exception as e:
            if is_rate_limit_error(e) or attempt == max_retries or not is_retryable_error(e):
                raise
            delay = base_delay * (2 ** (attempt - 1)) + random.uniform(1.0, 3.0)
            print(f"    [RETRY {attempt}/{max_retries - 1}] {e} -> waiting {delay:.1f}s...")
            await asyncio.sleep(delay)
    raise RuntimeError("Unreachable retry state")


async def evaluate_pending(
    df_pending: pd.DataFrame,
    llm_config: dict,
    all_results: list[dict],
    batch_size: int = 10,
    pause: float = 4.2,
) -> None:
    """Run the LLM framing analyzer in batches, stopping cleanly when API quota is exhausted."""
    if df_pending.empty:
        return

    records = df_pending.to_dict(orient="records")
    total = len(records)

    for start in range(0, total, batch_size):
        batch_rows = records[start : start + batch_size]
        articles = [
            Article(
                title=str(r["headline"]),
                source=(
                    str(r["outlet"]).strip()
                    if pd.notna(r["outlet"]) and str(r["outlet"]).strip()
                    else "mediaspin"
                ),
                query_origin=f"{r['pair_id']}_{r['version']}",
            )
            for r in batch_rows
        ]

        end_idx = start + len(batch_rows)
        pct = (end_idx / total) * 100
        print(f"  Batch {start + 1}-{end_idx}/{total} ({pct:5.1f}%)...")

        try:
            analyses = await call_with_retry(llm_config, articles, tasks=["BIAS"])
            for row, analysis in zip(batch_rows, analyses):
                detected = {b.name: score for b, score in analysis.biases.items()}
                all_results.append({
                    **row,
                    "predicted_biases": detected,
                    "predicted_score": detected.get(row["target_bias"], 0),
                    "predicted_label": 1 if row["target_bias"] in detected else 0,
                    "tone_intensity": analysis.tone_intensity,
                })
            save_results(all_results)
        except Exception as e:
            if is_rate_limit_error(e):
                print("\n[STOP] API quota / rate limit (429) reached. Update the key in config.yaml and re-run to resume.")
                break
            print(f"  [ERROR] Batch skipped after retries: {e}")

        if end_idx < total:
            await asyncio.sleep(pause)


def print_metrics(results: list[dict], category_filter: Optional[str] = None) -> None:
    """Compute and display Precision, Recall, F1, pairwise accuracy, and micro/macro averages."""
    if not results:
        print("\n[WARN] No results available to evaluate.")
        return

    df = pd.DataFrame(results)
    if category_filter:
        df = df[df["target_bias"].str.upper() == category_filter.upper()].copy()

    # Keep only complete pairs so partial checkpoints report unbiased pairwise metrics
    pair_counts = df.groupby("pair_id")["version"].nunique()
    complete_pairs = pair_counts[pair_counts == 2].index
    dropped_pairs = len(pair_counts) - len(complete_pairs)
    if dropped_pairs > 0:
        print(f"\n[INFO] {dropped_pairs} incomplete pairs excluded from metrics (awaiting partner headline).")
    df = df[df["pair_id"].isin(complete_pairs)]

    if df.empty:
        print("\n[WARN] No complete pairs available yet.")
        return

    print("\n" + "=" * 86)
    print(
        f"{'CATEGORY':16s} | {'PREC':>6s} | {'REC':>6s} | {'F1':>6s} | "
        f"{'PAIR ACC':>8s} | {'TP/FP/FN':>11s} | {'N':>5s}"
    )
    print("-" * 86)

    cat_metrics = []
    tot_tp = tot_fp = tot_fn = 0

    for bias_name, grp in df.groupby("target_bias"):
        tp = int(((grp["ground_truth"] == 1) & (grp["predicted_label"] == 1)).sum())
        fp = int(((grp["ground_truth"] == 0) & (grp["predicted_label"] == 1)).sum())
        fn = int(((grp["ground_truth"] == 1) & (grp["predicted_label"] == 0)).sum())

        tot_tp += tp
        tot_fp += fp
        tot_fn += fn

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

        # Share of pairs where ground_truth=1 gets a strictly higher bias score than ground_truth=0
        piv = grp.pivot(index="pair_id", columns="ground_truth", values="predicted_score").dropna()
        pair_acc = float((piv[1] > piv[0]).mean()) if (len(piv) > 0 and 1 in piv.columns and 0 in piv.columns) else 0.0

        cat_metrics.append((precision, recall, f1, pair_acc))
        counts_str = f"{tp}/{fp}/{fn}"
        print(
            f"{bias_name:16s} | {precision:6.2%} | {recall:6.2%} | {f1:6.2%} | "
            f"{pair_acc:8.2%} | {counts_str:>11s} | {len(grp):5d}"
        )

    if cat_metrics:
        print("-" * 86)
        micro_p = tot_tp / (tot_tp + tot_fp) if (tot_tp + tot_fp) > 0 else 0.0
        micro_r = tot_tp / (tot_tp + tot_fn) if (tot_tp + tot_fn) > 0 else 0.0
        micro_f1 = 2 * micro_p * micro_r / (micro_p + micro_r) if (micro_p + micro_r) > 0 else 0.0
        micro_counts = f"{tot_tp}/{tot_fp}/{tot_fn}"
        print(
            f"{'MICRO AVG':16s} | {micro_p:6.2%} | {micro_r:6.2%} | {micro_f1:6.2%} | "
            f"{'-':>8s} | {micro_counts:>11s} | {len(df):5d}"
        )

        n_cats = len(cat_metrics)
        macro_p = sum(m[0] for m in cat_metrics) / n_cats
        macro_r = sum(m[1] for m in cat_metrics) / n_cats
        macro_f1 = sum(m[2] for m in cat_metrics) / n_cats
        macro_pa = sum(m[3] for m in cat_metrics) / n_cats
        print(
            f"{'MACRO AVG':16s} | {macro_p:6.2%} | {macro_r:6.2%} | {macro_f1:6.2%} | "
            f"{macro_pa:8.2%} | {'-':>11s} | {len(df):5d}"
        )

    print("=" * 86)


async def main() -> None:
    """Load benchmark headlines, complete started pairs first, and evaluate remaining pairs."""
    parser = argparse.ArgumentParser(description="Run full MediaSpin validation.")
    parser.add_argument("--metrics-only", action="store_true", help="Print metrics from cached results without API calls.")
    parser.add_argument("--batch-size", type=int, default=10, help="Number of headlines per API request.")
    parser.add_argument("--pause", type=float, default=5.0, help="Seconds to wait between batches.")
    parser.add_argument("--category", type=str, default=None, help="Run only a specific target_bias (e.g. ADHOMINEM).")
    parser.add_argument("--max-pairs", type=int, default=None, help="Cap evaluation to N pairs per category.")
    args = parser.parse_args()

    config = load_config()
    llm_config = config["llm_framing_analyzer"]

    full_df = pd.read_csv(BENCHMARK_CSV)
    valid_keys = {make_row_key(r) for r in full_df.to_dict(orient="records")}

    all_results = load_existing_results(valid_keys)
    done_keys = {make_row_key(r) for r in all_results}

    target_df = full_df.copy()
    if args.category:
        target_df = target_df[target_df["target_bias"].str.upper() == args.category.strip().upper()].copy()

    if args.max_pairs is not None:
        selected_pairs = []
        for _, grp in target_df.groupby("target_bias", sort=False):
            uniq = grp["pair_id"].drop_duplicates()
            n_take = min(args.max_pairs, len(uniq))
            selected_pairs.extend(uniq.sample(n=n_take, random_state=SHUFFLE_SEED).tolist())
        target_df = target_df[target_df["pair_id"].isin(set(selected_pairs))].copy()

    pending_mask = [make_row_key(r) not in done_keys for r in target_df.to_dict(orient="records")]
    pending_df = target_df[pending_mask].copy()

    print(
        f"Benchmark: {len(target_df)} headlines | Completed (total cache): {len(done_keys)} | "
        f"Remaining: {len(pending_df)} | Model: {llm_config['model']}\n"
    )

    if not args.metrics_only and not pending_df.empty:
        # Prioritize partner headlines for already-started pairs before evaluating new pairs
        started_pair_ids = {r["pair_id"] for r in all_results}
        unique_pairs = pending_df["pair_id"].drop_duplicates().sample(frac=1, random_state=SHUFFLE_SEED)
        pair_order = {pid: idx for idx, pid in enumerate(unique_pairs)}

        ordered_pending = (
            pending_df.assign(
                _needs_partner=pending_df["pair_id"].isin(started_pair_ids).map({True: 0, False: 1}),
                _pair_order=pending_df["pair_id"].map(pair_order),
            )
            .sort_values(["_needs_partner", "_pair_order", "version"])
            .drop(columns=["_needs_partner", "_pair_order"])
            .reset_index(drop=True)
        )

        try:
            await evaluate_pending(
                ordered_pending,
                llm_config,
                all_results,
                batch_size=args.batch_size,
                pause=args.pause,
            )
        except (KeyboardInterrupt, asyncio.CancelledError):
            print("\n[INFO] Interrupted by user; saving progress and computing metrics on completed pairs...")

        save_results(all_results)

    print(f"\nRaw results saved to: {RESULTS_JSON}")
    print_metrics(all_results, category_filter=args.category)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
