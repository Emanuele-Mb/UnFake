import argparse
import json
from pathlib import Path
import pandas as pd

DEFAULT_RESULTS = Path(__file__).resolve().parent / "results_framing.json"
CANONICAL_FRAMES = [
    "CONFLICT",
    "GAME_STRATEGY",
    "THEMATIC",
    "HUMAN_INTEREST",
    "EPISODIC",
    "OTHER",
]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ispezione completa degli errori di classificazione FRAMING."
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=DEFAULT_RESULTS,
        help="Percorso al file JSON dei risultati (default: results_framing.json).",
    )
    parser.add_argument(
        "--examples",
        type=int,
        default=5,
        help="Numero massimo di headline di esempio per ciascuna coppia di errore.",
    )
    parser.add_argument(
        "--min-count",
        type=int,
        default=1,
        help="Soglia minima di occorrenze per stampare gli esempi di una coppia.",
    )
    args = parser.parse_args()

    with open(args.file, "r", encoding="utf-8") as f:
        res = pd.DataFrame(json.load(f))

    if res.empty:
        print(f"[WARN] Nessun record trovato in {args.file}")
        return

    total = len(res)
    correct = int((res["ground_truth"] == res["predicted_frame"]).sum())
    errors_df = res[res["ground_truth"] != res["predicted_frame"]].copy()
    total_errors = len(errors_df)

    labels = [
        lbl
        for lbl in CANONICAL_FRAMES
        if lbl in set(res["ground_truth"]).union(set(res["predicted_frame"]))
    ]
    for extra in sorted(set(res["ground_truth"]).union(set(res["predicted_frame"]))):
        if extra not in labels:
            labels.append(extra)

    print(f"FILE ANALIZZATO : {args.file}")
    print(f"TOTALE CAMPIONI : {total} | CORRETTE: {correct} ({correct / total:.2%}) | ERRORI: {total_errors} ({total_errors / total:.2%})")
    print("=" * 86)

    # 1. Confronto distribuzione Ground Truth vs Predizioni (bias di sovra/sotto-predizione)
    print("\n1. DISTRIBUZIONE CLASSI (GROUND TRUTH vs PREDIZIONI)")
    print("-" * 86)
    print(
        f"{'CATEGORIA':16s} | {'GT (SUPP)':>10s} | {'PRED':>10s} | "
        f"{'DELTA':>9s} | {'RAPPORTO':>8s} | {'RECALL':>8s} | {'PREC':>8s}"
    )
    print("-" * 86)
    for lbl in labels:
        gt_cnt = int((res["ground_truth"] == lbl).sum())
        pred_cnt = int((res["predicted_frame"] == lbl).sum())
        tp = int(((res["ground_truth"] == lbl) & (res["predicted_frame"] == lbl)).sum())
        delta = pred_cnt - gt_cnt
        ratio = (pred_cnt / gt_cnt) if gt_cnt > 0 else 0.0
        rec = (tp / gt_cnt) if gt_cnt > 0 else 0.0
        prec = (tp / pred_cnt) if pred_cnt > 0 else 0.0
        print(
            f"{lbl:16s} | {gt_cnt:10d} | {pred_cnt:10d} | "
            f"{delta:+9d} | {ratio:7.2f}x | {rec:7.2%} | {prec:7.2%}"
        )

    # 2. Matrice di confusione (assoluta e normalizzata per riga)
    cm_counts = pd.crosstab(
        res["ground_truth"], res["predicted_frame"]
    ).reindex(index=labels, columns=labels, fill_value=0)
    cm_pct = cm_counts.div(cm_counts.sum(axis=1).replace(0, 1), axis=0) * 100

    print("\n2A. MATRICE DI CONFUSIONE (CONTEGGI ASSOLUTI — Righe = GT, Colonne = Pred)")
    print("-" * 86)
    print(cm_counts.to_string())

    print("\n2B. MATRICE DI CONFUSIONE (% PER RIGA — Sulla diagonale c'è la Recall)")
    print("-" * 86)
    print(cm_pct.round(1).to_string())

    # 3. Classifica completa di tutte le transizioni di errore (GT != PRED)
    pair_counts = (
        errors_df.groupby(["ground_truth", "predicted_frame"])
        .size()
        .reset_index(name="count")
        .sort_values("count", ascending=False)
        .reset_index(drop=True)
    )

    gt_totals = res["ground_truth"].value_counts().to_dict()

    print("\n3. CLASSIFICA COMPLETA DI TUTTE LE COPPIE DI ERRORE (GT -> PRED)")
    print("-" * 86)
    print(
        f"{'#':>2s} | {'GROUND TRUTH':15s} -> {'PREDICTED':15s} | "
        f"{'CASI':>6s} | {'% ERRORI':>8s} | {'% CLASSE GT':>11s}"
    )
    print("-" * 86)
    for idx, row in pair_counts.iterrows():
        gt = row["ground_truth"]
        pred = row["predicted_frame"]
        cnt = int(row["count"])
        pct_err = cnt / total_errors if total_errors > 0 else 0.0
        pct_gt = cnt / gt_totals.get(gt, 1)
        print(
            f"{idx + 1:2d} | {gt:15s} -> {pred:15s} | "
            f"{cnt:6d} | {pct_err:7.2%} | {pct_gt:10.2%}"
        )

    # 4. Esempi di headline per ogni coppia di errore in ordine di frequenza
    print("\n4. ESEMPI DI HEADLINE PER OGNI COPPIA DI ERRORE")
    print("=" * 86)
    for idx, row in pair_counts.iterrows():
        gt = row["ground_truth"]
        pred = row["predicted_frame"]
        cnt = int(row["count"])
        if cnt < args.min_count:
            continue
        sub = errors_df[
            (errors_df["ground_truth"] == gt) & (errors_df["predicted_frame"] == pred)
        ]
        pct_err = cnt / total_errors if total_errors > 0 else 0.0
        print(f"\n[{idx + 1}] GT={gt} -> PRED={pred} ({cnt} casi | {pct_err:.2%} degli errori totali)")
        for h in sub["headline"].head(args.examples):
            print(f"  - {h}")


if __name__ == "__main__":
    main()
