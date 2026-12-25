"""
NOUFAL'S BACKTEST REPORT MODULE
--------------------------------
Reads manager/backtest_trades.csv (or an explicit CSV path) and prints a
terminal report. This module does NOT connect to MT5 or place orders.
"""

import csv
import math
import sys
from pathlib import Path
from collections import defaultdict


MANAGER_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = MANAGER_DIR.parent
PROJECT_DIR = MANAGER_DIR  # Preserved alias for backwards compatibility.
DEFAULT_CSV_PATH = MANAGER_DIR / "backtest_trades.csv"
LEGACY_ROOT_CSV_PATH = PROJECT_ROOT / "backtest_trades.csv"
CSV_FILE = DEFAULT_CSV_PATH

WIN_OUTCOMES = {"tp", "win", "won", "take_profit", "target_hit"}
LOSS_OUTCOMES = {"sl", "loss", "lost", "stop_loss", "stopped_out"}
BREAKEVEN_OUTCOMES = {"be", "breakeven", "break_even", "flat", "scratch"}
AMBIGUOUS_OUTCOMES = {"ambiguous", "collision", "both_hit"}
OPEN_OUTCOMES = {"open", "unresolved", "unknown", "pending", ""}


def normalize(value):
    return str(value or "").strip().lower().replace(" ", "_")


def find_column(headers, candidates):
    normalized = {normalize(h): h for h in headers}
    for candidate in candidates:
        if normalize(candidate) in normalized:
            return normalized[normalize(candidate)]
    return None


def number(value):
    if value is None:
        return None
    text = str(value).replace(",", "").replace("$", "").strip()
    if not text:
        return None
    try:
        parsed = float(text)
        return parsed if math.isfinite(parsed) else None
    except (ValueError, TypeError):
        return None


def resolve_csv_path(csv_path=None):
    """Resolve explicit CSV path or default to manager/backtest_trades.csv."""
    if csv_path is not None:
        return Path(csv_path).expanduser().resolve()
    return CSV_FILE


def load_trades(path):
    path = Path(path)
    if not path.exists():
        print(f"\nERROR: Backtest CSV not found:\n{path}")
        print("\nRun the backtest engine first (`py manager/backtest_engine.py`)")
        print(f"and confirm it creates '{DEFAULT_CSV_PATH}'.")
        if path == DEFAULT_CSV_PATH and LEGACY_ROOT_CSV_PATH.exists():
            print(
                f"Note: A separate CSV exists at '{LEGACY_ROOT_CSV_PATH}'. "
                "Pass its path explicitly if you want to inspect it."
            )
        return None, None

    try:
        with path.open("r", newline="", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)
            headers = reader.fieldnames or []
            rows = list(reader)
        return headers, rows
    except (OSError, csv.Error) as exc:
        print(f"ERROR reading CSV: {exc}")
        return None, None


def print_metric(label, value):
    print(f"  {label:<32} {value}")


def summarize_strategy_rows(
    trades,
    result_col=None,
    pnl_col=None,
    r_col=None,
    entry_col=None,
    sl_col=None,
    tp_col=None,
    time_col=None,
):
    """Summarize outcome, P/L, R, breakeven, and AMBIGUOUS transparency metrics."""
    total_rows = len(trades)
    wins = 0
    losses = 0
    breakeven = 0
    ambiguous = 0
    open_unresolved = 0
    other_outcomes = 0

    resolved_rs = []
    conservative_rs = []
    optimistic_rs = []
    raw_rs = []

    for row in trades:
        r_val = number(row.get(r_col)) if r_col else None
        if r_val is not None:
            raw_rs.append(r_val)

        if not result_col:
            continue

        outcome = normalize(row.get(result_col))
        if outcome in WIN_OUTCOMES:
            wins += 1
            if r_val is not None:
                resolved_rs.append(r_val)
                conservative_rs.append(r_val)
                optimistic_rs.append(r_val)
        elif outcome in LOSS_OUTCOMES:
            losses += 1
            if r_val is not None:
                resolved_rs.append(r_val)
                conservative_rs.append(r_val)
                optimistic_rs.append(r_val)
        elif outcome in BREAKEVEN_OUTCOMES:
            breakeven += 1
            be_r = r_val if r_val is not None else 0.0
            resolved_rs.append(be_r)
            conservative_rs.append(be_r)
            optimistic_rs.append(be_r)
        elif outcome in AMBIGUOUS_OUTCOMES:
            ambiguous += 1
            conservative_rs.append(-1.0)
            entry_v = number(row.get(entry_col)) if entry_col else None
            sl_v = number(row.get(sl_col)) if sl_col else None
            tp_v = number(row.get(tp_col)) if tp_col else None
            if (
                entry_v is not None
                and sl_v is not None
                and tp_v is not None
                and abs(entry_v - sl_v) > 0
            ):
                opt_r = abs(tp_v - entry_v) / abs(entry_v - sl_v)
            else:
                opt_r = 0.0
            optimistic_rs.append(opt_r)
        elif outcome in OPEN_OUTCOMES:
            open_unresolved += 1
        else:
            other_outcomes += 1

    resolved = wins + losses + breakeven
    tp_sl = wins + losses
    resolved_plus_amb = resolved + ambiguous

    valid_pnls = []
    if pnl_col:
        valid_pnls = [p for p in (number(t.get(pnl_col)) for t in trades) if p is not None]

    times = []
    if time_col:
        times = [str(t.get(time_col, "")).strip() for t in trades if str(t.get(time_col, "")).strip()]

    return {
        "total_rows": total_rows,
        "has_result_col": bool(result_col),
        "wins": wins,
        "losses": losses,
        "breakeven": breakeven,
        "ambiguous": ambiguous,
        "ambiguous_rate_pct": (ambiguous / total_rows * 100.0) if total_rows else 0.0,
        "open_unresolved": open_unresolved,
        "other_outcomes": other_outcomes,
        "resolved": resolved,
        "tp_sl": tp_sl,
        "win_rate_resolved_pct": (wins / resolved * 100.0) if resolved else None,
        "win_rate_tp_sl_only_pct": (wins / tp_sl * 100.0) if tp_sl else None,
        "win_rate_conservative_pct": (
            (wins / resolved_plus_amb * 100.0) if resolved_plus_amb else None
        ),
        "valid_pnls": valid_pnls,
        "positive_pnl_rows": sum(p > 0 for p in valid_pnls),
        "negative_pnl_rows": sum(p < 0 for p in valid_pnls),
        "zero_pnl_rows": sum(p == 0 for p in valid_pnls),
        "net_pnl": sum(valid_pnls) if valid_pnls else None,
        "avg_pnl": (sum(valid_pnls) / len(valid_pnls)) if valid_pnls else None,
        "raw_rs": raw_rs,
        "resolved_rs": resolved_rs,
        "net_r_resolved": sum(resolved_rs) if resolved_rs else (sum(raw_rs) if raw_rs else None),
        "avg_r_resolved": (
            (sum(resolved_rs) / len(resolved_rs))
            if resolved_rs
            else ((sum(raw_rs) / len(raw_rs)) if raw_rs else None)
        ),
        "net_r_conservative": sum(conservative_rs) if conservative_rs else None,
        "avg_r_conservative": (
            (sum(conservative_rs) / len(conservative_rs)) if conservative_rs else None
        ),
        "net_r_optimistic": sum(optimistic_rs) if optimistic_rs else None,
        "first_time": times[0] if times else None,
        "last_time": times[-1] if times else None,
    }


def main(csv_path=None):
    if csv_path is None and len(sys.argv) > 1:
        csv_path = sys.argv[1]
    target_csv = resolve_csv_path(csv_path)

    print("\n" + "=" * 66)
    print("          NOUFAL'S HISTORICAL BACKTEST REPORT")
    print("=" * 66)
    print("Source:", target_csv)
    print("Mode: REPORT ONLY — NO TRADING ORDERS\n")

    headers, rows = load_trades(target_csv)
    if headers is None:
        return 1

    if not rows:
        print("The CSV exists, but it contains no trade rows.")
        print("No performance metrics can be calculated.")
        return 0

    strategy_col = find_column(
        headers, ["strategy", "module", "engine", "strategy_name"]
    )
    result_col = find_column(
        headers, ["result", "outcome", "status", "exit_reason"]
    )
    pnl_col = find_column(
        headers, ["pnl_price", "pnl", "profit", "net_pnl", "profit_loss", "pnl_usd"]
    )
    entry_col = find_column(headers, ["entry", "entry_price"])
    exit_col = find_column(headers, ["exit", "exit_price"])
    sl_col = find_column(headers, ["stop_loss", "sl"])
    tp_col = find_column(headers, ["take_profit", "tp"])
    r_col = find_column(headers, ["r_multiple", "r_multiple_result", "r"])
    time_col = find_column(headers, ["entry_time", "signal_time", "time"])

    print("Rows loaded:", len(rows))
    print("Columns found:", ", ".join(headers))
    if exit_col is None:
        print("Note: Exit price column not present in CSV.")
    print("-" * 66)

    if strategy_col is None:
        print("ERROR: Cannot identify the strategy/module column.")
        print("Expected a column such as strategy or module.")
        print("No AMD/SMC split will be guessed.")
        return 1

    grouped = defaultdict(list)
    for row in rows:
        name = str(row.get(strategy_col, "")).strip() or "UNKNOWN"
        grouped[name].append(row)

    for strategy, trades in sorted(grouped.items()):
        s = summarize_strategy_rows(
            trades,
            result_col=result_col,
            pnl_col=pnl_col,
            r_col=r_col,
            entry_col=entry_col,
            sl_col=sl_col,
            tp_col=tp_col,
            time_col=time_col,
        )
        print(f"\n[{strategy.upper()}]")
        print("-" * 46)
        print_metric("CSV trade rows:", s["total_rows"])

        if s["has_result_col"]:
            print_metric("TP / wins:", s["wins"])
            print_metric("SL / losses:", s["losses"])
            print_metric("Breakeven (BE):", s["breakeven"])
            print_metric(
                "Ambiguous same-candle:",
                f"{s['ambiguous']} ({s['ambiguous_rate_pct']:.2f}%)",
            )
            print_metric("Open / unresolved:", s["open_unresolved"])
            if s["other_outcomes"] > 0:
                print_metric("Other outcomes:", s["other_outcomes"])

            if s["win_rate_resolved_pct"] is not None:
                print_metric(
                    "Win rate (resolved TP/SL/BE):",
                    f"{s['win_rate_resolved_pct']:.2f}%",
                )
                if s["breakeven"] > 0 and s["win_rate_tp_sl_only_pct"] is not None:
                    print_metric(
                        "Win rate (TP/SL only):",
                        f"{s['win_rate_tp_sl_only_pct']:.2f}%",
                    )
            else:
                print_metric("Win rate:", "N/A — no resolved TP/SL/BE outcomes")

            if s["ambiguous"] > 0 and s["win_rate_conservative_pct"] is not None:
                print_metric(
                    "Win rate (AMBIGUOUS as SL):",
                    f"{s['win_rate_conservative_pct']:.2f}%",
                )
        else:
            print_metric("TP / SL / win rate:", "N/A — outcome column not found")

        if pnl_col:
            if s["net_pnl"] is not None:
                print_metric("Net P/L (CSV units):", f"{s['net_pnl']:.4f}")
                print_metric("Average P/L per row:", f"{s['avg_pnl']:.4f}")
                print_metric("Positive P/L rows:", s["positive_pnl_rows"])
                print_metric("Negative P/L rows:", s["negative_pnl_rows"])
                print_metric("Zero / breakeven P/L rows:", s["zero_pnl_rows"])
            else:
                print_metric("P/L metrics:", "N/A — no numeric P/L values")
        else:
            print_metric("P/L metrics:", "N/A — P/L column not found")

        if r_col:
            if s["net_r_resolved"] is not None:
                print_metric("Net R (resolved):", f"{s['net_r_resolved']:.4f}R")
                print_metric("Average R (resolved):", f"{s['avg_r_resolved']:.4f}R")
            if s["ambiguous"] > 0 and s["net_r_conservative"] is not None:
                print_metric(
                    "Conservative Net R (AMB=-1R):",
                    f"{s['net_r_conservative']:.4f}R",
                )
                print_metric(
                    "Conservative Avg R (AMB=-1R):",
                    f"{s['avg_r_conservative']:.4f}R",
                )
                if s["net_r_optimistic"] is not None:
                    print_metric(
                        "AMBIGUOUS Net R band:",
                        f"{s['net_r_conservative']:.4f}R to {s['net_r_optimistic']:.4f}R",
                    )

        if s["first_time"] and s["last_time"]:
            print_metric("First recorded time:", s["first_time"])
            print_metric("Last recorded time:", s["last_time"])

    print("\n" + "=" * 66)
    print("REPORT FINISHED — no orders were sent.")
    print("Note: AMBIGUOUS rows reflect same-candle TP/SL collisions whose")
    print("intrabar fill order is unknown; conservative figures score them as -1R.")
    print("=" * 66)
    return 0


if __name__ == "__main__":
    sys.exit(main())
