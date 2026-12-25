# Noufal Trading Bot — Project Notes

## 1. Current Structure (Active Overview)
- `manager/`: Core managers (`ceo_manager.py`, `system_manager.py`, `system_manager_protection.py`, `check_pipeline.py`, `demo_runner.py`) and `modules/` (engines, `research_lab/`, etc.).
- `Micro_scal.per_demo.py/`: Demo scripts folder.
- `noufal_trading_dashboard.py`: Streamlit dashboard reading `SystemManager` status and session state (`noufal_last_analysis`, `noufal_last_candles`).
- Data & Logs: `backtest_trades.csv`, `GEMINI_LOG.md`, `log_master_scalper.txt`, `project_scan_report.txt`.
- Review / Archive folders: `_hold_for_review`, `_archive_cleanup_review`.

## 2. Completed So Far
- Moved duplicates, backups, and old logs safely to review folders.
- Checked active `.py` syntax with no syntax errors found.
- Updated `manager/check_pipeline.py` to use `CEOManager`, handled missing `config` attribute safely, and replaced missing `analyze()` call with `validate_all_strategies()` and `make_final_decision()`.
- Verified `python -m manager.check_pipeline` runs cleanly (`250` closed candles, `AUTO_EXECUTE` safe, returns `WAIT` decision when no strategy report is submitted yet).
- Checked `noufal_trading_dashboard.py` imports and status/session-state flow.

## 3. Next Steps & Priorities
1. **Dashboard Live Data Check:** Run/inspect the Streamlit dashboard to verify live analysis data (`noufal_last_analysis`, `noufal_last_candles`, `status`) appears as expected, and plan `CEOManager` decision visibility if needed (explain first before editing).
2. **New Strategy Module (Zone Tap + Rejection + Target Move):** Build a clean, focused module detecting zone tap, candle/wick rejection, and target move entry logic without unnecessary complexity.
3. **System Rules & Future Additions:**
   - Keep **shadow trading** enabled (do not remove).
   - Keep **ETH** excluded.
   - Add **LSTM** logic and **session-wise cooldown logic** in planned updates.
   - Always explain proposed edits before modifying existing code; never delete or shrink existing code unexpectedly.
