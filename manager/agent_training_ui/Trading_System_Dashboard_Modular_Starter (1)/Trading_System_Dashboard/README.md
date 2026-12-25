# Trading System Dashboard — Modular Starter

This folder is the separate dashboard workspace. It is intentionally kept separate from the existing trading bot.

## Structure

- `dashboard/app.py` — lightweight local web server / page router
- `dashboard/pages/` — one module per dashboard page
- `dashboard/components/` — reusable UI fragments
- `dashboard/services/` — future adapters for bot status, MT5 market data, and reports
- `dashboard/static/dashboard.css` — shared visual styling
- `dashboard/static/dashboard_preview_v1.html` — the previous visual prototype retained as a reference

## Run

From this folder:

```bash
python dashboard/app.py
```

Then open `http://127.0.0.1:8503`.

Requirements: Python 3.9+; no extra packages required.

## Important status

This is a modular UI starter, not yet integrated with the real trading bot or MT5. Market values are not fabricated; unconnected data is shown as unavailable. Live order execution is not implemented. Keep execution disabled until the real backend is connected and reviewed.
