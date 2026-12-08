import argparse
import asyncio
import inspect
import json
import os
import random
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
from headline_analyst.data import Article, GenericFraming

CONFIG_PATH = PROJECT_ROOT / "config.yaml"
DATASETS_DIR = VALIDATION_DIR / "datasets"
INPUT_CSV = DATASETS_DIR / "framing_validation.csv"
RESULTS_JSON = SCRIPT_DIR / "results_framing.json"

ALL_FRAME_NAMES = [f.name for f in GenericFraming]
RETRYABLE_MARKERS = ("503", "429", "500", "502", "504", "unavailable", "rate limit", "timeout", "timed out")


def normalize_headline(text: str) -> str:
    return str(text).strip()


def load_env_files() -> None:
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
    load_env_files()
    raw_cfg = load_project_yaml()
    candidates: List[Dict[str, Any]] = []

    if isinstance(raw_cfg, dict):
        for section in ("llm_framing_analyzer", "analyzer", "framing_analyzer", "llm"):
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
            candidates.append({
                "provider": raw_cfg.get("provider", "gemini"),
                "model": raw_cfg.get("model") or raw_cfg.get("gemini_model") or "gemini-3.1-flash-lite",
                "url": raw_cfg.get("url"),
                "api_key": flat_key,
            })
        candidates.append(raw_cfg)

    env_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if env_key:
        candidates.append({
            "provider": "gemini",
            "model": os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite"),
            "url": None,
            "api_key": env_key,
        })

    last_err: Exception | None = None
    for candidate in candidates:
        try:
            return create_framing_analyzer(candidate)
        except Exception as exc:
            last_err = exc

    raise RuntimeError(f"Unable to initialize FramingAnalyzer from {CONFIG_PATH}: {last_err!r}")


def is_retryable_error(err: Exception) -> bool:
    msg = str(err).lower()
    return msg == "" or any(marker in msg for marker in RETRYABLE_MARKERS)


def is_rate_limit_error(err: Exception) -> bool:
    msg = str(err).lower()
    return "429" in msg or "too many requests" in msg or "rate limit" in msg


def load_existing_results(path: Path) -> Dict[str, Dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            records = json.load(f)
        if not isinstance(records, list):
            return {}
        return {normalize_headline(r["headline"]): r for r in records if "headline" in r}
    except Exception as exc:
        print(f"[WARN] Could not load {path}, starting fresh: {exc}")
        return {}


def save_results(path: Path, results_by_text: Dict[str, Dict[str, Any]], ordered_texts: List[str]) -> None:
    ordered_records = [results_by_text[t] for t in ordered_texts if t in results_by_text]
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(ordered_records, f, indent=2, ensure_ascii=False)


async def annotate_batch_with_retries(
    analyzer: Any,
    articles: List[Article],
    max_retries: int = 4,
    base_delay: float = 5.0,
) -> List[Any]:
    for attempt in range(1, max_retries + 1):
        try:
            outputs = await analyzer.annotate_headline(articles=articles, tasks=["FRAMING"])
            if len(outputs) != len(articles):
                raise ValueError(f"Expected {len(articles)} outputs, got {len(outputs)}")
            return outputs
        except Exception as exc:
            if attempt == max_retries or not is_retryable_error(exc):
                raise
            delay = base_delay * (2 ** (attempt - 1)) + random.uniform(0.5, 2.0)
            print(f"    [RETRY {attempt}/{max_retries - 1}] {exc!r} -> waiting {delay:.1f}s...")
            await asyncio.sleep(delay)
    raise RuntimeError("Unreachable retry state")


def evaluate_results(records: List[Dict[str, Any]]) -> None:
    if not records:
        print("\n[WARN] No Framing results available to evaluate.")
        return

    df = pd.DataFrame(records)
    total = len(df)
    exact_hits = int((df["predicted_frame"] == df["ground_truth"]).sum())

    print(f"\nGENERIC FRAMING VALIDATION SUMMARY (N = {total} headlines)")
    print("=" * 74)
    print(f"  Overall Multi-Class Accuracy : {exact_hits / total:6.2%} ({exact_hits}/{total})")
    print("=" * 74)

    print("\nPER-CATEGORY METRICS")
    print("=" * 74)
    print(
        f"{'FRAMING CATEGORY':18s} | {'PREC':>6s} | {'REC':>6s} | {'F1':>6s} | "
        f"{'TP/FP/FN':>11s} | {'SUPP':>5s}"
    )
    print("-" * 74)

    cat_metrics = []
    tot_tp = tot_fp = tot_fn = 0

    for fname in ALL_FRAME_NAMES:
        gt_mask = df["ground_truth"] == fname
        pred_mask = df["predicted_frame"] == fname
        supp = int(gt_mask.sum())
        if supp == 0 and int(pred_mask.sum()) == 0:
            continue

        tp = int((gt_mask & pred_mask).sum())
        fp = int((~gt_mask & pred_mask).sum())
        fn = int((gt_mask & ~pred_mask).sum())

        tot_tp += tp
        tot_fp += fp
        tot_fn += fn

        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = 2 * prec * rec / (prec + rec) if (prec + rec) > 0 else 0.0

        if supp > 0:
            cat_metrics.append((prec, rec, f1))

        counts_str = f"{tp}/{fp}/{fn}"
        print(
            f"{fname:18s} | {prec:6.2%} | {rec:6.2%} | {f1:6.2%} | "
            f"{counts_str:>11s} | {supp:5d}"
        )

    if cat_metrics:
        print("-" * 74)
        micro_p = tot_tp / (tot_tp + tot_fp) if (tot_tp + tot_fp) > 0 else 0.0
        micro_r = tot_tp / (tot_tp + tot_fn) if (tot_tp + tot_fn) > 0 else 0.0
        micro_f1 = 2 * micro_p * micro_r / (micro_p + micro_r) if (micro_p + micro_r) > 0 else 0.0
        micro_counts = f"{tot_tp}/{tot_fp}/{tot_fn}"
        print(
            f"{'MICRO AVG':18s} | {micro_p:6.2%} | {micro_r:6.2%} | {micro_f1:6.2%} | "
            f"{micro_counts:>11s} | {total:5d}"
        )

        n_c = len(cat_metrics)
        macro_p = sum(m[0] for m in cat_metrics) / n_c
        macro_r = sum(m[1] for m in cat_metrics) / n_c
        macro_f1 = sum(m[2] for m in cat_metrics) / n_c
        print(
            f"{'MACRO AVG':18s} | {macro_p:6.2%} | {macro_r:6.2%} | {macro_f1:6.2%} | "
            f"{'-':>11s} | {total:5d}"
        )

    print("=" * 74)

    print("\nCONFUSION MATRIX (Rows = Ground Truth, Cols = Predicted)")
    cm = pd.crosstab(df["ground_truth"], df["predicted_frame"], dropna=False)
    print(cm.to_string())


async def main() -> None:
    parser = argparse.ArgumentParser(description="Validate FRAMING macro-task on The Power of Framing dataset.")
    parser.add_argument("--metrics-only", action="store_true", help="Print metrics from cache without API calls.")
    parser.add_argument("--batch-size", type=int, default=10, help="Headlines per API request.")
    parser.add_argument("--pause", type=float, default=1.5, help="Seconds to wait between batches.")
    args = parser.parse_args()

    df = pd.read_csv(INPUT_CSV)
    df["_norm_text"] = df["headline"].apply(normalize_headline)
    df = df.drop_duplicates(subset=["_norm_text"]).reset_index(drop=True)

    ordered_texts = df["_norm_text"].tolist()
    results_by_text = load_existing_results(RESULTS_JSON)

    for _, row in df.iterrows():
        key = row["_norm_text"]
        if key in results_by_text:
            results_by_text[key]["sample_id"] = row["sample_id"]
            results_by_text[key]["ground_truth"] = row["ground_truth"]
            results_by_text[key]["ground_truth_id"] = int(row["ground_truth_id"])

    pending_df = df[~df["_norm_text"].isin(results_by_text)].reset_index(drop=True)
    cached_count = len(ordered_texts) - len(pending_df)
    print(f"Loaded {len(df)} unique Framing samples ({cached_count} cached, {len(pending_df)} pending).")

    if not args.metrics_only and not pending_df.empty:
        analyzer = build_analyzer()
        try:
            async with analyzer:
                for start in range(0, len(pending_df), args.batch_size):
                    batch = pending_df.iloc[start : start + args.batch_size]
                    articles = [
                        Article(
                            title=str(row["headline"]),
                            source="power_of_framing",
                            query_origin="FRAMING",
                        )
                        for _, row in batch.iterrows()
                    ]

                    end_idx = min(start + len(batch), len(pending_df))
                    print(f"  Batch {start + 1}-{end_idx}/{len(pending_df)} ({end_idx / len(pending_df):5.1%})...")

                    try:
                        analyses = await annotate_batch_with_retries(analyzer, articles)
                    except Exception as exc:
                        if is_rate_limit_error(exc):
                            print("\n[STOP] Rate limit / quota (429) reached. Progress saved; re-run to resume.")
                            break
                        print(f"  [ERROR] Batch skipped after retries: {exc!r}")
                        continue

                    for (_, row), analysis in zip(batch.iterrows(), analyses):
                        results_by_text[row["_norm_text"]] = {
                            "sample_id": row["sample_id"],
                            "headline": row["headline"],
                            "ground_truth": row["ground_truth"],
                            "ground_truth_id": int(row["ground_truth_id"]),
                            "predicted_frame": analysis.frame.name,
                            "predicted_frame_id": analysis.frame.value,
                        }

                    save_results(RESULTS_JSON, results_by_text, ordered_texts)
                    if end_idx < len(pending_df):
                        await asyncio.sleep(args.pause)
        except (KeyboardInterrupt, asyncio.CancelledError):
            print("\n[INFO] Interrupted by user; saving progress...")

        save_results(RESULTS_JSON, results_by_text, ordered_texts)

    ordered_records = [results_by_text[t] for t in ordered_texts if t in results_by_text]
    print(f"\nResults saved to: {RESULTS_JSON}")
    evaluate_results(ordered_records)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
