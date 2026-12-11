import argparse
import asyncio
import json
import re
import sys
from pathlib import Path
from typing import Dict, List

import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    cohen_kappa_score,
    confusion_matrix,
    f1_score,
)


def _find_src_dir() -> Path:
    # Locate the project 'src' directory containing headline_analyst.
    here = Path(__file__).resolve()
    for parent in [here.parent, *here.parents]:
        candidate = parent / "src"
        if (candidate / "headline_analyst").exists():
            return candidate
    raise FileNotFoundError("Could not locate 'src/headline_analyst' in parent directories.")


sys.path.insert(0, str(_find_src_dir()))

from headline_analyst.analyzer.framing_analysis import llm_framing_analysis
from headline_analyst.data import Article
from headline_analyst.utils.config_loader import load_config

SCRIPT_DIR = Path(__file__).resolve().parent
DATASETS_DIR = SCRIPT_DIR.parent / "datasets"
LABELS = ["FAVOR", "AGAINST", "NEUTRAL"]

ANTI_CRT_TARGET_RE = re.compile(
    r"\b(ban|bans|banning|block|blocking|repeal|restrict|restriction|restrictions|"
    r"anti[-\s]?crt|crackdown|prohibit|prohibiting|outlaw|end|ending)\b",
    re.IGNORECASE,
)
CRT_MENTION_RE = re.compile(r"\b(crt|critical race theory)\b", re.IGNORECASE)


def align_stance_to_crt(pred_stance: str, pred_target: str) -> tuple[str, bool]:
    # Align open-target polarity to the fixed dataset target (Critical Race Theory).
    """Align open-target polarity to the fixed dataset target (Critical Race Theory)."""
    if pred_stance in ("FAVOR", "AGAINST") and pred_target:
        if CRT_MENTION_RE.search(pred_target) and ANTI_CRT_TARGET_RE.search(pred_target):
            flipped = "AGAINST" if pred_stance == "FAVOR" else "FAVOR"
            return flipped, True
    return pred_stance, False


def compute_metrics(y_true: List[str], y_pred: List[str]) -> Dict:
    # Compute accuracy, F1, kappa, per-class metrics, and confusion matrix.
    report = classification_report(
        y_true, y_pred, labels=LABELS, output_dict=True, zero_division=0
    )
    cm = confusion_matrix(y_true, y_pred, labels=LABELS).tolist()
    return {
        "n_samples": len(y_true),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, labels=LABELS, average="macro", zero_division=0)), 4),
        "weighted_f1": round(float(f1_score(y_true, y_pred, labels=LABELS, average="weighted", zero_division=0)), 4),
        "cohen_kappa": round(float(cohen_kappa_score(y_true, y_pred, labels=LABELS)), 4),
        "per_class": {
            lbl: {
                "precision": round(float(report[lbl]["precision"]), 4),
                "recall": round(float(report[lbl]["recall"]), 4),
                "f1": round(float(report[lbl]["f1-score"]), 4),
                "support": int(report[lbl]["support"]),
            }
            for lbl in LABELS
        },
        "confusion_matrix": {"labels": LABELS, "matrix": cm},
    }


def print_metrics_block(title: str, metrics: Dict) -> None:
    # Print a formatted metrics block.
    print("\n" + "=" * 74)
    print(title)
    print("=" * 74)
    print(
        f"Samples: {metrics['n_samples']} | "
        f"Accuracy: {metrics['accuracy']:.4f} | "
        f"Macro-F1: {metrics['macro_f1']:.4f} | "
        f"Weighted-F1: {metrics['weighted_f1']:.4f} | "
        f"Kappa: {metrics['cohen_kappa']:.4f}"
    )
    print("\nPer-class metrics:")
    print(f"  {'Class':<10} {'Prec':>8} {'Rec':>8} {'F1':>8} {'Support':>8}")
    for lbl in LABELS:
        m = metrics["per_class"][lbl]
        print(f"  {lbl:<10} {m['precision']:>8.4f} {m['recall']:>8.4f} {m['f1']:>8.4f} {m['support']:>8d}")

    print("\nConfusion Matrix (rows=Gold, cols=Pred):")
    print("          " + " ".join(f"{l:>9}" for l in LABELS))
    for lbl, row in zip(LABELS, metrics["confusion_matrix"]["matrix"]):
        print(f"  {lbl:<8}" + " ".join(f"{v:>9d}" for v in row))


async def run_validation(
    csv_path: Path,
    output_json: Path,
    batch_size: int = 10,
    delay: float = 1.0,
    limit: int = 0,
) -> None:
    # Run STANCE validation and compute raw, aligned, strict, GPT-4 baseline, and action-direction metrics.
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Prepared dataset not found: {csv_path}. Run prepare_stance_dataset.py first."
        )

    df = pd.read_csv(csv_path)
    if limit > 0:
        df = df.head(limit).copy()

    config = load_config()
    llm_config = config["llm_framing_analyzer"]
    model_name = llm_config.get("model", "unknown")

    print(f"Running STANCE validation on {csv_path.name} ({len(df)} headlines)")
    print(f"Provider: {llm_config.get('provider')} | Model: {model_name} | Batch size: {batch_size}")

    records = []
    total_batches = (len(df) + batch_size - 1) // batch_size

    for b_idx in range(total_batches):
        start = b_idx * batch_size
        end = min(start + batch_size, len(df))
        chunk = df.iloc[start:end]

        articles = [
            Article(title=str(row["headline"]), source="validation", query_origin="stance_val")
            for _, row in chunk.iterrows()
        ]

        try:
            analyses = await llm_framing_analysis(llm_config, articles, tasks=["STANCE"])
        except Exception as e:
            print(f"  [Batch {b_idx + 1}/{total_batches}] ERROR: {e}")
            if delay > 0:
                await asyncio.sleep(delay * 2)
            continue

        by_idx = {a.headline_index: a for a in analyses}
        for local_i, (_, row) in enumerate(chunk.iterrows()):
            an = by_idx.get(local_i)
            if an is None:
                continue

            pred_raw = an.stance.stance.name
            pred_target = an.stance.target
            pred_attributed = bool(an.stance.attributed)
            pred_aligned, was_flipped = align_stance_to_crt(pred_raw, pred_target)

            gold_stance = str(row["stance"]).strip().upper()
            gold_action_dir = (
                None
                if ("action_direction" not in row or pd.isna(row["action_direction"]))
                else str(row["action_direction"]).strip().upper()
            )
            gpt_stance = (
                None
                if ("gpt_stance" not in row or pd.isna(row["gpt_stance"]))
                else str(row["gpt_stance"]).strip().upper()
            )

            records.append({
                "headline": str(row["headline"]),
                "gold_stance": gold_stance,
                "gold_action_direction": gold_action_dir,
                "actor_category": str(row.get("actor_category", "")),
                "pred_stance_raw": pred_raw,
                "pred_stance_aligned": pred_aligned,
                "target_polarity_flipped": was_flipped,
                "pred_stance_strict_unattributed": "NEUTRAL" if pred_attributed else pred_aligned,
                "pred_attributed": pred_attributed,
                "pred_target": pred_target,
                "gpt_stance": gpt_stance,
            })

        print(f"  [Batch {b_idx + 1}/{total_batches}] Processed {end}/{len(df)} headlines")
        if delay > 0 and b_idx + 1 < total_batches:
            await asyncio.sleep(delay)

    if not records:
        print("No predictions collected. Exiting.")
        return

    y_true = [r["gold_stance"] for r in records]
    y_raw = [r["pred_stance_raw"] for r in records]
    y_aligned = [r["pred_stance_aligned"] for r in records]
    y_strict = [r["pred_stance_strict_unattributed"] for r in records]

    raw_metrics = compute_metrics(y_true, y_raw)
    print_metrics_block(f"1. UNFAKE STANCE — RAW OPEN-TARGET ({model_name}) vs GOLD", raw_metrics)

    n_flipped = sum(1 for r in records if r["target_polarity_flipped"])
    aligned_metrics = compute_metrics(y_true, y_aligned)
    print_metrics_block(
        f"2. UNFAKE STANCE — CRT TARGET-ALIGNED ({n_flipped} ban-target flips) vs GOLD",
        aligned_metrics,
    )

    n_attributed = sum(1 for r in records if r["pred_attributed"])
    strict_metrics = compute_metrics(y_true, y_strict)
    print_metrics_block(
        f"3. SENSITIVITY CHECK: attributed=True -> NEUTRAL ({n_attributed} attributed cases) vs GOLD",
        strict_metrics,
    )

    gpt_records = [r for r in records if r["gpt_stance"] in LABELS]
    gpt_metrics = None
    if gpt_records:
        gpt_metrics = compute_metrics(
            [r["gold_stance"] for r in gpt_records],
            [r["gpt_stance"] for r in gpt_records],
        )
        print_metrics_block("4. PUBLISHED BASELINE: GPT-4 (GPT_coding.csv) vs GOLD", gpt_metrics)

    action_records = [r for r in records if r["gold_action_direction"] in LABELS]
    action_dir_metrics = None
    if action_records:
        action_dir_metrics = compute_metrics(
            [r["gold_action_direction"] for r in action_records],
            [r["pred_stance_aligned"] for r in action_records],
        )
        print_metrics_block(
            "5. DIAGNOSTIC: UNFAKE TARGET-ALIGNED vs GOLD 'action direction'",
            action_dir_metrics,
        )

    errors = [r for r in records if r["gold_stance"] != r["pred_stance_aligned"]]

    payload = {
        "dataset": str(csv_path.name),
        "provider": llm_config.get("provider"),
        "model": model_name,
        "evaluated_count": len(records),
        "target_polarity_flips": n_attributed if False else n_flipped,
        "attributed_count": n_attributed,
        "raw_open_target_metrics": raw_metrics,
        "crt_target_aligned_metrics": aligned_metrics,
        "strict_unattributed_metrics": strict_metrics,
        "gpt4_baseline_metrics": gpt_metrics,
        "vs_action_direction_metrics": action_dir_metrics,
        "error_count": len(errors),
        "error_samples": errors[:30],
        "predictions": records,
    }

    output_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[SAVED] Full results written to {output_json}")


def main() -> None:
    # Parse CLI arguments, select the dataset split, and run validation.
    parser = argparse.ArgumentParser(description="Run UnFake STANCE validation.")
    parser.add_argument(
        "--split",
        choices=["gold", "full"],
        default="gold",
        help="gold = consensus_coding.csv (139 rows + GPT-4 baseline); full = coverage_by_unique_headline.xlsx",
    )
    parser.add_argument("--batch-size", type=int, default=10)
    parser.add_argument("--delay", type=float, default=1.0)
    parser.add_argument("--limit", type=int, default=0, help="Limit rows for a quick smoke test (0 = all).")
    args = parser.parse_args()

    if args.split == "gold":
        csv_path = DATASETS_DIR / "stance_gold_validation.csv"
        out_json = SCRIPT_DIR / "results_stance_gold.json"
    else:
        csv_path = DATASETS_DIR / "stance_full_validation.csv"
        out_json = SCRIPT_DIR / "results_stance_full.json"

    asyncio.run(
        run_validation(
            csv_path=csv_path,
            output_json=out_json,
            batch_size=args.batch_size,
            delay=args.delay,
            limit=args.limit,
        )
    )


if __name__ == "__main__":
    main()
