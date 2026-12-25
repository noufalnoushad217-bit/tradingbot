"""
NOUFAL TRADING SYSTEM — READ-ONLY SHADOW-ENGINE SELF-LEARNER MONITOR
====================================================================
Periodically discovers, scores, and ranks all shadow/backtest engines across:
  - manager/modules/research_lab/reports/*.json (incl. mtf_walkforward_validation.json,
    strategy_sweep_500.json, ceo_gate_upgrade_sim.json, ceo_hybrid_plus_btc_sim.json,
    sl_distance_test_hybrid_ca.json, fund_protection_backtest_hybrid_ca.json,
    range_lot_matrix_backtest.json, five_year_*.json, ustec_shadow_backtest_latest.json)
  - manager/research_backtest_leaderboard.json
  - manager/research_lab_candidates.json
  - manager/evaluation_batch_dec28_jan04.json

Safety:
  - Strictly READ-ONLY telemetry & daily winner summary.
  - Never executes orders, never mutates live engines, DEMO_ONLY=True, or Watchdog.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
import json


REPO_ROOT = Path(__file__).resolve().parents[3]
REPORTS_DIR = Path(__file__).resolve().parent / "reports"
SUMMARY_OUT_PATH = REPORTS_DIR / "shadow_daily_winner_summary.json"


def _read_json_safe(path: Path) -> Any:
    try:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None
    return None


def _fnum(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        v = float(val)
        return v if (v == v and abs(v) != float("inf")) else None
    except Exception:
        return None


def _inum(val: Any) -> Optional[int]:
    v = _fnum(val)
    return int(round(v)) if v is not None else None


def build_shadow_engines_leaderboard(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    """Discover, aggregate, badge, and rank all shadow/backtest engines (per-file try/except)."""
    root = Path(repo_root) if repo_root else REPO_ROOT
    reports_dir = root / "manager" / "modules" / "research_lab" / "reports"
    eval_batch = _read_json_safe(root / "manager" / "evaluation_batch_dec28_jan04.json") or {}

    quarantined_ids = set()
    if isinstance(eval_batch, dict):
        for q in (eval_batch.get("quarantined_backtest_only") or []):
            if isinstance(q, dict):
                nm = str(q.get("engine") or q.get("candidate_id") or "").strip().upper()
                if nm:
                    quarantined_ids.add(nm)

    rows_by_key: Dict[str, Dict[str, Any]] = {}
    sources_scanned = 0

    def _badge_priority(badge: str) -> int:
        if badge == "MTF_PASS":
            return 2
        if badge == "ACTIVE_SHADOW":
            return 1
        return 0

    def _add_entry(
        name: str,
        source_file: str,
        tp: Optional[int],
        sl: Optional[int],
        wr: Optional[float],
        net_pnl: Optional[float],
        max_dd_pct: Optional[float],
        max_dd_usd: Optional[float] = None,
        rf: Optional[float] = None,
        trades: Optional[int] = None,
        breached_zero: bool = False,
        explicit_status: Optional[str] = None,
        positive_years_of_5: Optional[int] = None,
        active_years: Optional[int] = None,
        slippage_1_5x_pf: Optional[float] = None,
    ) -> None:
        clean_name = str(name or "").strip()
        if not clean_name:
            return
        if net_pnl is None and wr is None and trades is None:
            return

        net_v = float(net_pnl) if net_pnl is not None else 0.0
        wr_v = float(wr) if wr is not None else 0.0
        dd_pct_v = float(max_dd_pct) if max_dd_pct is not None else None
        dd_usd_v = float(max_dd_usd) if max_dd_usd is not None else None
        if rf is None:
            if dd_usd_v is not None and dd_usd_v > 1e-6:
                rf_v = round(net_v / dd_usd_v, 2)
            elif dd_pct_v is not None and dd_pct_v > 1e-6:
                rf_v = round(net_v / (dd_pct_v * 5.0), 2)
            else:
                rf_v = round(net_v / 100.0, 2)
        else:
            rf_v = round(float(rf), 2)

        upper = clean_name.upper()
        exp_u = str(explicit_status or "").strip().upper()
        if exp_u == "MTF_PASS":
            badge = "MTF_PASS"
        elif "QUARANTIN" in exp_u:
            badge = "QUARANTINED"
        elif any(q and (q == upper or q in upper) for q in quarantined_ids):
            badge = "QUARANTINED"
        elif breached_zero or net_v < 0.0 or (dd_pct_v is not None and dd_pct_v > 35.0):
            badge = "QUARANTINED"
        else:
            badge = "ACTIVE_SHADOW"

        rec = {
            "name": clean_name,
            "source": source_file,
            "trades": trades,
            "tp": tp,
            "sl": sl,
            "win_rate_pct": round(wr_v, 1),
            "net_pnl_usd": round(net_v, 2),
            "max_dd_pct": round(dd_pct_v, 1) if dd_pct_v is not None else None,
            "recovery_factor": rf_v,
            "positive_years_of_5": positive_years_of_5,
            "active_years": active_years,
            "slippage_1_5x_pf": round(float(slippage_1_5x_pf), 2) if slippage_1_5x_pf is not None else None,
            "badge": badge,
        }
        key = upper
        prev = rows_by_key.get(key)
        if prev is None or (
            _badge_priority(rec["badge"]),
            rec["recovery_factor"],
            rec["net_pnl_usd"],
            rec["win_rate_pct"],
        ) > (
            _badge_priority(prev["badge"]),
            prev["recovery_factor"],
            prev["net_pnl_usd"],
            prev["win_rate_pct"],
        ):
            rows_by_key[key] = rec

    # 1) Dynamically scan ALL JSON files under manager/modules/research_lab/reports/*.json
    if reports_dir.is_dir():
        for jf in sorted(reports_dir.glob("*.json")):
            if jf.name == SUMMARY_OUT_PATH.name:
                continue
            try:
                doc = _read_json_safe(jf)
                if not isinstance(doc, dict):
                    continue
                sources_scanned += 1
                fname = jf.name

                # strategy_sweep_500.json
                if isinstance(doc.get("all_passed_ranked"), list) or isinstance(doc.get("top_5_near_misses"), list):
                    for item in (doc.get("all_passed_ranked") or []) + (doc.get("top_5_near_misses") or []):
                        if isinstance(item, dict):
                            _add_entry(
                                name=str(item.get("engine_id") or ""),
                                source_file=fname,
                                tp=_inum(item.get("tp_hits")),
                                sl=_inum(item.get("sl_hits")),
                                wr=_fnum(item.get("win_rate_pct")),
                                net_pnl=_fnum(item.get("net_pnl_usd")),
                                max_dd_pct=_fnum(item.get("max_dd_pct")),
                                max_dd_usd=_fnum(item.get("max_dd_usd")),
                                rf=_fnum(item.get("recovery_factor")),
                                trades=_inum(item.get("trades")),
                            )
                    continue

                # range_lot_matrix_backtest.json
                if isinstance(doc.get("ranked_all_15"), list):
                    for item in doc.get("ranked_all_15") or []:
                        if isinstance(item, dict):
                            nm = f"MATRIX:{item.get('mode')} [{item.get('lot_risk')}]"
                            _add_entry(
                                name=nm,
                                source_file=fname,
                                tp=_inum(item.get("tp_hits")),
                                sl=_inum(item.get("sl_hits") or item.get("reversals_to_sl")),
                                wr=_fnum(item.get("win_rate_pct")),
                                net_pnl=_fnum(item.get("net_pnl_usd")),
                                max_dd_pct=_fnum(item.get("max_dd_pct")),
                                max_dd_usd=_fnum(item.get("max_dd_usd")),
                                rf=_fnum(item.get("recovery_factor")),
                                trades=_inum(item.get("trades")),
                                breached_zero=bool(item.get("breached_zero")),
                            )
                    continue

                # ceo_gate_upgrade_sim.json & mtf_walkforward_validation.json
                if isinstance(doc.get("results"), list) and doc.get("results"):
                    for item in doc["results"]:
                        if not isinstance(item, dict):
                            continue
                        if item.get("variant"):
                            _add_entry(
                                name=f"CEO_GATE:{item.get('variant')}",
                                source_file=fname,
                                tp=_inum(item.get("tp")),
                                sl=_inum(item.get("sl")),
                                wr=_fnum(item.get("win_rate_pct")),
                                net_pnl=_fnum(item.get("net_pnl")),
                                max_dd_pct=_fnum(item.get("max_dd_pct")),
                                max_dd_usd=_fnum(item.get("max_dd_usd")),
                                trades=_inum(item.get("approved")),
                            )
                        elif item.get("candidate"):
                            verdict = str(item.get("verdict") or "").upper()
                            _add_entry(
                                name=f"{item.get('candidate')} [{item.get('tf')}]",
                                source_file=fname,
                                tp=_inum(item.get("tp_hits")),
                                sl=_inum(item.get("sl_hits")),
                                wr=_fnum(item.get("win_rate_pct")),
                                net_pnl=_fnum(item.get("net_pnl_usd")),
                                max_dd_pct=_fnum(item.get("max_dd_pct")),
                                max_dd_usd=_fnum(item.get("max_dd_usd")),
                                rf=_fnum(item.get("recovery_factor")),
                                trades=_inum(item.get("trades")),
                                explicit_status="MTF_PASS" if verdict == "PASS" else "",
                                positive_years_of_5=_inum(item.get("positive_years_of_5")),
                                active_years=_inum(item.get("active_years")),
                                slippage_1_5x_pf=_fnum(item.get("slippage_1_5x_pf")),
                            )
                    continue

                # ceo_hybrid_plus_btc_sim.json
                if isinstance(doc.get("part1_hybrid_portfolio"), dict) or isinstance(doc.get("part2_btcusdm_ceo_gates"), dict):
                    for k, item in (doc.get("part1_hybrid_portfolio") or {}).items():
                        if isinstance(item, dict):
                            _add_entry(
                                name=f"HYBRID:{k}",
                                source_file=fname,
                                tp=_inum(item.get("tp_hits")),
                                sl=_inum(item.get("sl_hits")),
                                wr=_fnum(item.get("win_rate_pct")),
                                net_pnl=_fnum(item.get("net_pnl_usd")),
                                max_dd_pct=_fnum(item.get("max_dd_pct")),
                                max_dd_usd=_fnum(item.get("max_dd_usd")),
                                trades=_inum(item.get("trades")),
                                breached_zero=(_fnum(item.get("min_equity_usd")) or 1.0) <= 0.0,
                            )
                    for k, item in (doc.get("part2_btcusdm_ceo_gates") or {}).items():
                        if isinstance(item, dict):
                            _add_entry(
                                name=f"BTCUSDm_CAND_EMA12_LONDON_NY_RR30_STAG ({k})",
                                source_file=fname,
                                tp=_inum(item.get("tp_hits")),
                                sl=_inum(item.get("sl_hits")),
                                wr=_fnum(item.get("win_rate_pct")),
                                net_pnl=_fnum(item.get("net_pnl_usd")),
                                max_dd_pct=_fnum(item.get("max_dd_pct")),
                                max_dd_usd=_fnum(item.get("max_dd_usd")),
                                trades=_inum(item.get("trades")),
                                breached_zero=(_fnum(item.get("min_equity_usd")) or 1.0) <= 0.0,
                                explicit_status="QUARANTINED",
                            )
                    continue

                # sl_distance_test_hybrid_ca.json & fund_protection_backtest_hybrid_ca.json
                res_obj = doc.get("results")
                if isinstance(res_obj, dict):
                    if isinstance(res_obj.get("combined_portfolio"), dict):
                        for k, item in res_obj["combined_portfolio"].items():
                            if isinstance(item, dict):
                                _add_entry(
                                    name=f"SHIELD:{k}",
                                    source_file=fname,
                                    tp=_inum(item.get("tp_hits")),
                                    sl=_inum(item.get("sl_hits")),
                                    wr=_fnum(item.get("win_rate_pct")),
                                    net_pnl=_fnum(item.get("net_pnl_usd")),
                                    max_dd_pct=_fnum(item.get("max_dd_pct")),
                                    max_dd_usd=_fnum(item.get("max_dd_usd")),
                                    rf=_fnum(item.get("recovery_factor")),
                                    trades=_inum(item.get("trades_taken")),
                                )
                        continue
                    for sym_k, mode_map in res_obj.items():
                        if isinstance(mode_map, dict):
                            for mk, item in mode_map.items():
                                if isinstance(item, dict) and ("net_pnl_usd" in item or "win_rate_pct" in item):
                                    _add_entry(
                                        name=f"{sym_k}_{mk}",
                                        source_file=fname,
                                        tp=_inum(item.get("tp_hits")),
                                        sl=_inum(item.get("sl_hits")),
                                        wr=_fnum(item.get("win_rate_pct")),
                                        net_pnl=_fnum(item.get("net_pnl_usd")),
                                        max_dd_pct=_fnum(item.get("max_dd_pct")),
                                        max_dd_usd=_fnum(item.get("max_dd_usd")),
                                        trades=_inum(item.get("trades")),
                                    )
                    continue

                # five_year_ceo_approved_only.json & per_engine dict reports
                if isinstance(doc.get("per_engine"), dict):
                    for ek, item in doc["per_engine"].items():
                        if isinstance(item, dict):
                            target = item.get("mode_b_risk_cap_05pct") if isinstance(item.get("mode_b_risk_cap_05pct"), dict) else item
                            if isinstance(target, dict) and ("net_pnl_usd" in target or "win_rate_pct" in target):
                                _add_entry(
                                    name=str(ek),
                                    source_file=fname,
                                    tp=_inum(target.get("tp_hits")),
                                    sl=_inum(target.get("sl_hits")),
                                    wr=_fnum(target.get("win_rate_pct")),
                                    net_pnl=_fnum(target.get("net_pnl_usd")),
                                    max_dd_pct=_fnum(target.get("max_dd_pct")),
                                    max_dd_usd=_fnum(target.get("max_dd_usd")),
                                    trades=_inum(target.get("trades")),
                                )
                    continue

                # ustec_shadow_backtest_latest.json
                if isinstance(doc.get("engines"), dict):
                    for ek, item in doc["engines"].items():
                        if isinstance(item, dict) and "win_rate_pct" in item:
                            _add_entry(
                                name=f"USTECm_SHADOW:{ek}",
                                source_file=fname,
                                tp=_inum(item.get("tp_hits") or item.get("wins")),
                                sl=_inum(item.get("sl_hits") or item.get("losses")),
                                wr=_fnum(item.get("win_rate_pct")),
                                net_pnl=_fnum(item.get("net_pnl_usd") or item.get("net_r")),
                                max_dd_pct=_fnum(item.get("max_dd_pct") or item.get("max_drawdown_r")),
                                trades=_inum(item.get("total_trades")),
                            )
            except Exception:
                continue

    # 2) Existing shadow/backtest leaderboard telemetry
    try:
        lb_doc = _read_json_safe(root / "manager" / "research_backtest_leaderboard.json")
        if isinstance(lb_doc, dict):
            sources_scanned += 1
            for item in (lb_doc.get("leaderboard") or lb_doc.get("candidates") or []):
                if isinstance(item, dict):
                    _add_entry(
                        name=str(item.get("candidate_id") or item.get("engine_id") or item.get("name") or ""),
                        source_file="research_backtest_leaderboard.json",
                        tp=_inum(item.get("tp_hits") or item.get("wins")),
                        sl=_inum(item.get("sl_hits") or item.get("losses")),
                        wr=_fnum(item.get("win_rate_pct")),
                        net_pnl=_fnum(item.get("net_pnl_usd") or item.get("virtual_delta_usd")),
                        max_dd_pct=_fnum(item.get("max_dd_pct") or item.get("max_drawdown_pct")),
                        max_dd_usd=_fnum(item.get("max_dd_usd") or item.get("max_drawdown_usd")),
                        trades=_inum(item.get("trades") or item.get("oos_trades")),
                        explicit_status=str(item.get("status") or ""),
                    )
    except Exception:
        pass

    try:
        cand_doc = _read_json_safe(root / "manager" / "research_lab_candidates.json")
        if isinstance(cand_doc, dict):
            sources_scanned += 1
            v100 = cand_doc.get("virtual_100_tracker")
            if isinstance(v100, dict) and v100.get("candidate_id"):
                _add_entry(
                    name=str(v100.get("candidate_id")),
                    source_file="research_lab_candidates.json",
                    tp=_inum(v100.get("wins")),
                    sl=_inum(v100.get("losses")),
                    wr=_fnum(v100.get("win_rate_pct")),
                    net_pnl=_fnum(v100.get("virtual_delta_usd")),
                    max_dd_pct=_fnum(v100.get("max_drawdown_pct")),
                    max_dd_usd=_fnum(v100.get("max_drawdown_usd")),
                    trades=_inum(v100.get("oos_trades")),
                )
    except Exception:
        pass

    sorted_rows = sorted(
        rows_by_key.values(),
        key=lambda r: (
            _badge_priority(r["badge"]),
            float(r["recovery_factor"]),
            float(r["net_pnl_usd"]),
            float(r["win_rate_pct"]),
        ),
        reverse=True,
    )
    for idx, r in enumerate(sorted_rows, 1):
        r["rank"] = idx

    mtf_cnt = sum(1 for r in sorted_rows if r["badge"] == "MTF_PASS")
    act_cnt = sum(1 for r in sorted_rows if r["badge"] == "ACTIVE_SHADOW")
    quar_cnt = sum(1 for r in sorted_rows if r["badge"] == "QUARANTINED")

    return {
        "updated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total": len(sorted_rows),
        "mtf_pass": mtf_cnt,
        "active_shadow": act_cnt,
        "quarantined": quar_cnt,
        "sources_scanned": sources_scanned,
        "rows": sorted_rows,
    }


def run_shadow_self_learner_monitor(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    """Score & rank all shadow engines and save the Daily Winner Summary JSON (read-only)."""
    lb = build_shadow_engines_leaderboard(repo_root=repo_root)
    rows = lb.get("rows") or []
    mtf_winners = [r for r in rows if r.get("badge") == "MTF_PASS"]
    top_5 = rows[:5]
    daily_winner = top_5[0] if top_5 else None

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": "READ_ONLY_SHADOW_SELF_LEARNER_MONITOR",
        "live_execution_enabled": False,
        "total_engines_discovered": lb["total"],
        "mtf_pass_count": lb["mtf_pass"],
        "active_shadow_count": lb["active_shadow"],
        "quarantined_count": lb["quarantined"],
        "sources_scanned": lb["sources_scanned"],
        "daily_winner": daily_winner,
        "mtf_pass_winners": mtf_winners,
        "top_5_shadow_engines": top_5,
    }
    try:
        out_path = (Path(repo_root) / "manager" / "modules" / "research_lab" / "reports" / SUMMARY_OUT_PATH.name) if repo_root else SUMMARY_OUT_PATH
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    except OSError:
        pass
    return summary
