"""
NOUFAL TRADING SYSTEM — ISOLATED TELETHON USER-SESSION SIGNAL LISTENER

Role:
    Read-only Telegram user-session listener (via Telethon; no bot-admin rights
    required) that monitors ONLY ONE configured target Telegram group/channel
    by exact Chat ID (and optional exact title), strictly ignoring all other
    chats and all historical messages predating listener startup.

Safety & Isolation:
    - 100% isolated from AMD, SMC, SR_SHIFT, EMA_PULL12, SystemManager,
      CEOManager, DemoRunner, BacktestEngine, and existing Telegram notifier.
    - Never touches existing historical/backtest/shadow data or status files.
    - Defaults to DRY-RUN mode (`dry_run=True`, no MT5 orders sent).
    - Even when MT5 execution is explicitly opted in, `demo_only=True` is
      strictly enforced (Live and Contest accounts are always blocked).
    - Tags every planned/executed trade with dedicated attribution:
        * magic_number  = 270004
        * order_comment = NOUFAL_TG_SIGNAL
    - Read-only in Telegram: never sends, edits, deletes, or forwards messages.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
import json
import math
import os
import re
import unicodedata
import threading
import time
import uuid


# ============================================================
# DEDICATED ATTRIBUTION & ISOLATED FILE PATHS
# ============================================================

TG_SIGNAL_MAGIC_NUMBER = 270004
TG_SIGNAL_ORDER_COMMENT = "NOUFAL_TG_SIGNAL"
TG_SIGNAL_SOURCE_LABEL = "NOUFAL_TG_SIGNAL"
DEFAULT_TARGET_USERNAME = "XAUUSDGOLDMASTER64"
DEFAULT_TARGET_TITLE = "XAUUSD GOLD MASTER"

MANAGER_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SESSION_FILE = MANAGER_DIR / "tg_signal_user.session"
DEFAULT_JOURNAL_FILE = MANAGER_DIR / "tg_signal_journal.jsonl"
DEFAULT_STATUS_FILE = MANAGER_DIR / "tg_signal_status.json"
DEFAULT_STATE_FILE = MANAGER_DIR / "tg_signal_state.json"

DEFAULT_SYMBOL_MAP: Dict[str, str] = {
    "XAUUSD": "XAUUSDm",
    "XAU/USD": "XAUUSDm",
    "XAUUSDM": "XAUUSDm",
    "GOLD": "XAUUSDm",
    "BTCUSD": "BTCUSDm",
    "BTC/USD": "BTCUSDm",
    "BTCUSDM": "BTCUSDm",
    "BITCOIN": "BTCUSDm",
    "BTC": "BTCUSDm",
    "EURUSD": "EURUSDm",
    "EUR/USD": "EURUSDm",
    "GBPUSD": "GBPUSDm",
    "GBP/USD": "GBPUSDm",
    "USDJPY": "USDJPYm",
    "USD/JPY": "USDJPYm",
    "US30": "US30m",
    "NAS100": "USTECm",
    "USTEC": "USTECm",
}


# ============================================================
# CONFIGURATION
# ============================================================

@dataclass
class TelegramListenerConfig:
    """Configuration for the isolated single-chat Telethon signal listener."""

    api_id: int = 0
    api_hash: str = ""
    session_path: Path = DEFAULT_SESSION_FILE

    # Target single-chat isolation:
    # Defaults to @XAUUSDGOLDMASTER64 ("XAUUSD GOLD MASTER").
    # At startup, Telethon resolves the exact numeric chat_id for target_chat_username
    # and verifies username + title, then strictly ignores every other chat/group.
    target_chat_id: Optional[int] = None
    target_chat_username: Optional[str] = DEFAULT_TARGET_USERNAME
    target_chat_title: Optional[str] = DEFAULT_TARGET_TITLE

    # Safety defaults: DRY-RUN & DEMO_ONLY
    dry_run: bool = True
    demo_only: bool = True
    default_lot: float = 0.01
    magic_number: int = TG_SIGNAL_MAGIC_NUMBER
    order_comment: str = TG_SIGNAL_ORDER_COMMENT

    # Signal parsing & execution flow options
    tp_index: int = 0  # 0 -> TP1 / primary TP
    allow_pending_orders: bool = False  # Reject LIMIT/STOP orders by default (market only)
    allow_immediate_entry_without_sltp: bool = True  # Enter BUY/SELL immediately even before SL/TP is posted
    initial_safety_sl_enabled: bool = True  # Attach budget-safe protective SL on immediate entries without SL
    initial_safety_sl_max_usd: float = 10.0  # Max USD risk for temporary initial safety SL (aligned to Account B demo)
    initial_safety_sl_atr_mult: float = 3.5  # Wide M5 ATR multiple to avoid premature noise stop-out
    min_rr: float = 1.5  # Enforce minimum Reward:Risk >= 1.5 (prevents inverted SL > TP trades)
    max_sl_usd: float = 10.0  # Hard dollar SL risk cap per TG_SIGNAL trade on Account B demo
    max_risk_pct_equity: float = 3.0  # Max % of live Account B equity risked per TG_SIGNAL trade
    allow_news_time: bool = True  # Allow news-time signals without blocking them
    default_symbol: Optional[str] = "XAUUSDm"  # Fallback only when direction + price level exist
    symbol_map: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_SYMBOL_MAP))
    allowed_symbols: Tuple[str, ...] = ("XAUUSDm", "BTCUSDm")

    # Isolated storage files (never overlaps with demo_runner or decision_history)
    journal_file: Path = DEFAULT_JOURNAL_FILE
    status_file: Path = DEFAULT_STATUS_FILE
    state_file: Path = DEFAULT_STATE_FILE

    @classmethod
    def from_env(cls) -> "TelegramListenerConfig":
        raw_api_id = os.environ.get("NOUFAL_TG_API_ID") or os.environ.get("TELEGRAM_API_ID") or "0"
        try:
            api_id = int(str(raw_api_id).strip())
        except ValueError:
            api_id = 0

        api_hash = (
            os.environ.get("NOUFAL_TG_API_HASH")
            or os.environ.get("TELEGRAM_API_HASH")
            or ""
        ).strip()

        raw_chat_id = os.environ.get("NOUFAL_TG_TARGET_CHAT_ID", "").strip()
        target_chat_id: Optional[int] = None
        if raw_chat_id:
            try:
                target_chat_id = int(raw_chat_id)
            except ValueError:
                target_chat_id = None

        target_chat_username = (
            os.environ.get("NOUFAL_TG_TARGET_USERNAME", DEFAULT_TARGET_USERNAME)
            .strip()
            .lstrip("@")
            or None
        )
        target_chat_title = (
            os.environ.get("NOUFAL_TG_TARGET_CHAT_TITLE", DEFAULT_TARGET_TITLE).strip() or None
        )
        raw_allowed = os.environ.get("NOUFAL_TG_ALLOWED_SYMBOLS", "").strip()
        allowed_symbols = (
            tuple(s.strip() for s in raw_allowed.split(",") if s.strip())
            if raw_allowed
            else ("XAUUSDm", "BTCUSDm")
        )

        raw_lot = os.environ.get("NOUFAL_TG_LOT", "0.01").strip()
        try:
            lot = float(raw_lot)
            if not (math.isfinite(lot) and lot > 0):
                lot = 0.01
        except ValueError:
            lot = 0.01

        raw_tp_idx = os.environ.get("NOUFAL_TG_TP_INDEX", "0").strip()
        try:
            tp_index = max(0, int(raw_tp_idx))
        except ValueError:
            tp_index = 0

        session_override = os.environ.get("NOUFAL_TG_SESSION_PATH", "").strip()
        session_path = Path(session_override) if session_override else DEFAULT_SESSION_FILE

        return cls(
            api_id=api_id,
            api_hash=api_hash,
            session_path=session_path,
            target_chat_id=target_chat_id,
            target_chat_username=target_chat_username,
            target_chat_title=target_chat_title,
            dry_run=True,  # Always default safe dry-run; explicit CLI flag required to enable demo execution
            demo_only=True,
            default_lot=lot,
            tp_index=tp_index,
            allowed_symbols=allowed_symbols,
        )


# ============================================================
# STRICT CHAT ID NORMALIZATION & SINGLE-CHAT GUARD
# ============================================================

def normalize_telegram_chat_id(chat_id: Any) -> Optional[int]:
    """Normalize a Telegram chat ID to canonical int (preserving -100 prefix if present)."""
    if chat_id is None or isinstance(chat_id, bool):
        return None
    try:
        return int(str(chat_id).strip())
    except (TypeError, ValueError):
        return None


def _chat_id_equivalent(actual_id: int, target_id: int) -> bool:
    """Match exact chat ID, handling Telegram's channel -100<id> vs bare <id> form safely."""
    if actual_id == target_id:
        return True
    # Only allow equivalence between a positive channel/supergroup peer id and its -100-prefixed marked id
    a_str = str(actual_id)
    t_str = str(target_id)
    if a_str.startswith("-100") and not t_str.startswith("-"):
        return a_str[4:] == t_str
    if t_str.startswith("-100") and not a_str.startswith("-"):
        return t_str[4:] == a_str
    return False


# ============================================================
# DETERMINISTIC BUY / SELL SIGNAL PARSER (NO SCORING SYSTEM)
# ============================================================

@dataclass
class ParsedTelegramSignal:
    """Structured result of deterministic Telegram signal parsing."""

    valid: bool = False                  # True when symbol + direction + complete valid Entry/SL/TP
    partial: bool = False                # True when symbol + direction parsed, but entry/SL/TP incomplete
    symbol: Optional[str] = None
    raw_symbol: Optional[str] = None
    direction: Optional[str] = None      # "BUY" | "SELL"
    order_kind: str = "MARKET"           # "MARKET" | "LIMIT" | "STOP"
    entry: Optional[float] = None
    entry_low: Optional[float] = None
    entry_high: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    take_profits: List[float] = field(default_factory=list)
    reject_reason: Optional[str] = None
    raw_text: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


_NUM_RE = r"\d+(?:,\d{3})*(?:\.\d+)?"
_UPDATE_NOISE_RE = re.compile(
    r"(?:\b(?:tp\s*\d*\s*hit|all\s*tp|hit\s*done|tp\s*done|sl\s*hit|stop\s*loss\s*hit|hit\s*tp|hit\s*sl|"
    r"move\s*sl|sl\s*to\s*(?:be|breakeven|entry)|breakeven|booked|book\s*profit|running\s*in\s*profit|"
    r"closed\s*(?:in\s*)?(?:profit|loss)|partial\s*close|close\s*(?:half|partial|now)|"
    r"pips\s*(?:profit|secured|done|running)|target\s*(?:hit|done|achieved|successful)|"
    r"boom|smashed|congrats|enjoy\s*profit|done|touch\s+\d)\b|_ALL\b)",
    re.IGNORECASE,
)
_PROMO_NOISE_RE = re.compile(
    r"(?:\b(?:join\s*(?:our\s*)?vip|vip\s*(?:group|channel|access|membership)|"
    r"dm\s*(?:me|us|admin|@)|contact\s*(?:us|admin|@)|inbox\s*me|send\s*me|account\s*management|"
    r"loss\s*recover(?:y)?|big\s*loss|investment\s*plan|subscription|promo(?:tion)?|discount|"
    r"register\s*(?:now|here)|good\s*mood|who\s*is\s*(?:big|loss|losing|lossing))\b|"
    r"@[A-Za-z0-9_]{3,}|https?://|t\.me/)",
    re.IGNORECASE,
)
_CHATTER_COMMENTARY_RE = re.compile(
    r"(?:\b(?:ready\s*for|wait\s*for|looking\s*for|watching\s*for|if\s+it\s+breaks|"
    r"maybe|could\s+(?:buy|sell)|might\s+(?:buy|sell)|tomorrow|yesterday|next\s*week|"
    r"in\s+\d+\s*(?:min|mins|minute|minutes|hour|hours)|good\s*morning|good\s*evening|hello\s*guys|"
    r"how\s*much|balance\s*now|will\s*help\s*you)\b|\?)",
    re.IGNORECASE,
)
_SYMBOL_PRICE_BOUNDS: Dict[str, Tuple[float, float]] = {
    "XAUUSDM": (1200.0, 10000.0),
    "BTCUSDM": (10000.0, 500000.0),
    "EURUSDM": (0.5, 2.5),
    "GBPUSDM": (0.5, 2.5),
    "USDJPYM": (50.0, 300.0),
    "US30M": (10000.0, 150000.0),
    "USTECM": (5000.0, 100000.0),
}


def _is_plausible_price(symbol: Optional[str], value: Optional[float]) -> bool:
    """Reject non-price numbers like '50 pips', '10 mins', or '4 TP'."""
    if value is None or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        return False
    bounds = _SYMBOL_PRICE_BOUNDS.get(str(symbol or "").strip().upper())
    if bounds is None:
        return True
    lo, hi = bounds
    return lo <= float(value) <= hi


def _to_float(token: str) -> Optional[float]:
    try:
        val = float(token.replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return val if (math.isfinite(val) and val > 0) else None


def _extract_sl_and_tps(upper: str) -> Tuple[Optional[float], List[float]]:
    """Extract Stop Loss (incl. 'SL. 3797') and Take Profits (incl. '1 TP 3780', 'TP1 3780')."""
    sl_match = re.search(
        rf"(?:^|[\s|,;(\[])(?:STOP\s*LOSS\.?|S\.?\s*/?\s*L\.?|SL\.?|STOP\.?)\s*[:=@\-]?\s*({_NUM_RE})\b",
        upper,
        re.MULTILINE,
    )
    sl_val = _to_float(sl_match.group(1)) if sl_match else None

    # Supports both number-before-TP ("1 TP 3780", "2. TP 3775", "3) TP: 3770")
    # and standard TP-before-number ("TP1 3780", "TP. 3780", "Take Profit 3780", "Target 1: 3780").
    tp_pattern = re.compile(
        rf"(?:^|[\s|,;(\[])(?:"
        rf"[1-9]\s*[.)\-]?\s*(?:TP\.?|T\s*/\s*P\.?|TAKE\s*PROFIT\.?|TARGET\.?)\s*[:=@\-]?\s+({_NUM_RE})\b"
        rf"|[1-9]\s*[.)\-]?\s*(?:TP\.?|T\s*/\s*P\.?|TAKE\s*PROFIT\.?|TARGET\.?)\s*[:=@\-]\s*({_NUM_RE})\b"
        rf"|(?:TAKE\s*PROFIT\.?(?:\s*[1-9])?|T\s*/\s*P\.?(?:\s*[1-9])?|TP\.?\s*[1-9]?|TARGET\.?(?:\s*[1-9])?)\s*[:=@\-]?\s+({_NUM_RE})\b"
        rf"|(?:TAKE\s*PROFIT\.?(?:\s*[1-9])?|T\s*/\s*P\.?(?:\s*[1-9])?|TP\.?[1-9]?|TARGET\.?(?:\s*[1-9])?)\s*[:=@\-]\s*({_NUM_RE})\b"
        rf")",
        re.MULTILINE,
    )
    tps: List[float] = []
    for m in tp_pattern.finditer(upper):
        tok = next((g for g in m.groups() if g), None)
        if tok:
            v = _to_float(tok)
            if v is not None and v not in tps:
                tps.append(v)
    return sl_val, tps


def parse_sltp_update(
    text: str,
    *,
    symbol_map: Optional[Dict[str, str]] = None,
    tp_index: int = 0,
    default_symbol: Optional[str] = "XAUUSDm",
) -> Dict[str, Any]:
    """Parse a follow-up SL/TP or Move-SL-to-BE message/edit/reply (no BUY/SELL required)."""
    raw = str(text or "").strip()
    if not raw:
        return {"has_update": False}
    normalized = unicodedata.normalize("NFKC", raw)
    cleaned = re.sub(r"[*_`~]", " ", normalized)
    upper = cleaned.upper()

    move_be = bool(
        re.search(r"\b(?:SL\.?\s*TO\s*(?:BE|BREAKEVEN|ENTRY)|MOVE\s*SL\.?\s*TO\s*(?:BE|BREAKEVEN|ENTRY)|SET\s*BE)\b", upper)
    )

    # Reject promotional spam or celebration chatter unless explicitly requesting Move-SL-to-BE
    if _PROMO_NOISE_RE.search(normalized) and not move_be:
        return {"has_update": False}
    if _UPDATE_NOISE_RE.search(normalized) and not move_be:
        return {"has_update": False}

    smap = {k.upper(): v for k, v in (symbol_map or DEFAULT_SYMBOL_MAP).items()}
    matched_sym: Optional[str] = None
    for alias in sorted(smap.keys(), key=len, reverse=True):
        pattern = r"(?<![A-Z0-9])#?" + re.escape(alias) + r"(?![A-Z0-9])"
        if re.search(pattern, upper):
            matched_sym = smap[alias]
            break

    check_sym = matched_sym or default_symbol
    sl_raw, tps_raw = _extract_sl_and_tps(upper)
    sl_val = sl_raw if _is_plausible_price(check_sym, sl_raw) else None
    tps = [tp for tp in tps_raw if _is_plausible_price(check_sym, tp)]

    has_update = (sl_val is not None) or bool(tps) or move_be
    selected_tp = tps[min(max(0, int(tp_index)), len(tps) - 1)] if tps else None
    return {
        "has_update": has_update,
        "symbol": matched_sym,
        "stop_loss": sl_val,
        "take_profit": selected_tp,
        "take_profits": tps,
        "move_sl_to_be": move_be,
    }


def parse_telegram_signal(
    text: str,
    *,
    symbol_map: Optional[Dict[str, str]] = None,
    allowed_symbols: Optional[Sequence[str]] = ("XAUUSDm", "BTCUSDm"),
    tp_index: int = 0,
    allow_pending_orders: bool = False,
    allow_immediate_entry_without_sltp: bool = True,
    default_symbol: Optional[str] = None,
) -> ParsedTelegramSignal:
    """Parse a Telegram message into a validated BUY/SELL signal (pure deterministic rules)."""
    raw = str(text or "").strip()
    out = ParsedTelegramSignal(raw_text=raw)
    if not raw:
        out.reject_reason = "Empty message."
        return out

    # Normalize stylized Unicode (e.g. mathematical bold '𝐇𝐈𝐓' -> 'HIT') before pattern checks
    normalized = unicodedata.normalize("NFKC", raw)
    # Strip common decorative characters while keeping newlines, slashes, colons, dashes, dots
    cleaned = re.sub(r"[*_`~]", " ", normalized)
    upper = cleaned.upper()

    # Reject promotional spam / @mentions / links immediately
    if _PROMO_NOISE_RE.search(normalized):
        out.reject_reason = "Ignored promotional / VIP / mention / link text (not a trade signal)."
        return out

    # Reject trade-result celebration / update chatter early (e.g. "#XAUUSD_SELL_ALL TP HIT Done")
    if _UPDATE_NOISE_RE.search(normalized):
        sl_check, tp_check = _extract_sl_and_tps(upper)
        if sl_check is None or not tp_check:
            out.reject_reason = "Ignored trade update / result chatter (not a new signal)."
            return out

    # Reject casual commentary / questions / conditional chat when no full SL+TP signal is present
    if _CHATTER_COMMENTARY_RE.search(normalized):
        sl_check, tp_check = _extract_sl_and_tps(upper)
        if sl_check is None or not tp_check:
            out.reject_reason = "Ignored casual commentary / conditional chatter (not an actionable signal)."
            return out

    # 1. Detect direction & order kind
    pending_match = re.search(
        r"\b(BUY|SELL)\s+(LIMIT|STOP)\b", upper
    )
    if pending_match:
        out.direction = pending_match.group(1)
        out.order_kind = pending_match.group(2)
        if not allow_pending_orders:
            out.reject_reason = f"Pending order ({out.direction} {out.order_kind}) is disabled; market signals only."
            return out
    else:
        has_buy = bool(re.search(r"(?<![A-Z])(?:BUY|LONG)(?![A-Z])", upper))
        has_sell = bool(re.search(r"(?<![A-Z])(?:SELL|SHORT)(?![A-Z])", upper))
        if has_buy and has_sell:
            out.reject_reason = "Ambiguous message contains both BUY and SELL keywords."
            return out
        dir_match = re.search(r"(?<![A-Z])(BUY|SELL|LONG|SHORT)(?![A-Z])", upper)
        if not dir_match:
            out.reject_reason = "No BUY/SELL/LONG/SHORT keyword found."
            return out
        tok = dir_match.group(1)
        out.direction = "BUY" if tok in {"BUY", "LONG"} else "SELL"
        out.order_kind = "MARKET"

    # 2. Detect symbol via longest-key match against symbol_map
    smap = {k.upper(): v for k, v in (symbol_map or DEFAULT_SYMBOL_MAP).items()}
    matched_raw: Optional[str] = None
    matched_sym: Optional[str] = None
    for alias in sorted(smap.keys(), key=len, reverse=True):
        # Match whole token (allowing optional # prefix like #XAUUSD)
        pattern = r"(?<![A-Z0-9])#?" + re.escape(alias) + r"(?![A-Z0-9])"
        if re.search(pattern, upper):
            matched_raw = alias
            matched_sym = smap[alias]
            break

    if not matched_sym:
        if default_symbol and not _UPDATE_NOISE_RE.search(cleaned):
            matched_raw = "DEFAULT"
            matched_sym = default_symbol
        else:
            out.reject_reason = "No supported trading symbol recognized."
            return out

    out.raw_symbol = matched_raw
    out.symbol = matched_sym

    if allowed_symbols is not None:
        allowed_upper = {str(s).strip().upper() for s in allowed_symbols}
        if matched_sym.upper() not in allowed_upper:
            out.reject_reason = f"Symbol {matched_sym} is not in allowed_symbols whitelist."
            return out

    # 3 & 4. Extract Stop Loss & Take Profits (shared helper supports 'SL. 3797' and '1 TP 3780')
    sl_raw, tps_raw = _extract_sl_and_tps(upper)
    sl_val = sl_raw if _is_plausible_price(matched_sym, sl_raw) else None
    tps = [tp for tp in tps_raw if _is_plausible_price(matched_sym, tp)]

    # Reject trade-update chatter or promo text if SL and TP are missing
    if _UPDATE_NOISE_RE.search(cleaned) and (sl_val is None or not tps):
        out.reject_reason = "Ignored trade update / result chatter (not a new signal)."
        return out
    if _PROMO_NOISE_RE.search(cleaned) and sl_val is None and not tps:
        out.reject_reason = "Ignored promotional / VIP advertisement text (not a trade signal)."
        return out

    # 5. Extract Entry price or Entry zone/range (even if SL/TP is missing for partial dry-run logging)
    entry_low: Optional[float] = None
    entry_high: Optional[float] = None
    entry_val: Optional[float] = None

    # 5a. Explicit Entry / @ / Zone label (with optional range: "3715 - 3718" or "3715/3718")
    entry_range_re = re.search(
        rf"(?:ENTRY(?:\s*PRICE|\s*ZONE)?|PRICE|ZONE|@)\s*[:=@]?\s*({_NUM_RE})\s*(?:-|–|—|/|TO)\s*({_NUM_RE})\b",
        upper,
    )
    if entry_range_re:
        p1 = _to_float(entry_range_re.group(1))
        p2 = _to_float(entry_range_re.group(2))
        if p1 is not None and p2 is not None:
            entry_low, entry_high = min(p1, p2), max(p1, p2)
            entry_val = round((entry_low + entry_high) / 2.0, 5)
    else:
        entry_single_re = re.search(
            rf"(?:ENTRY(?:\s*PRICE)?|PRICE|@)\s*[:=@]?\s*({_NUM_RE})\b",
            upper,
        )
        if entry_single_re:
            entry_val = _to_float(entry_single_re.group(1))

    # 5b. Fallback: inline price right after BUY/SELL/NOW/SYMBOL on the header line
    if entry_val is None:
        first_line = upper.splitlines()[0] if upper.splitlines() else upper
        header = re.split(r"\b(?:SL\.?|S/L|STOP\s*LOSS|[1-9]\s*TP|TP\.?\d*|T/P|TAKE\s*PROFIT)\b", first_line)[0]
        range_hdr = re.search(rf"({_NUM_RE})\s*(?:-|–|—|/|TO)\s*({_NUM_RE})\b", header)
        if range_hdr:
            p1 = _to_float(range_hdr.group(1))
            p2 = _to_float(range_hdr.group(2))
            if p1 is not None and p2 is not None:
                entry_low, entry_high = min(p1, p2), max(p1, p2)
                entry_val = round((entry_low + entry_high) / 2.0, 5)
        else:
            hdr_no_sym = re.sub(
                r"(?<![A-Z0-9])#?" + re.escape(matched_raw or "") + r"(?![A-Z0-9])",
                " ",
                header,
            )
            nums = re.findall(rf"\b({_NUM_RE})\b", hdr_no_sym)
            if nums:
                entry_val = _to_float(nums[0])

    # Validate extracted entry price against symbol plausibility bounds (kills '50 pips', '10 mins', etc.)
    if entry_val is not None and not _is_plausible_price(matched_sym, entry_val):
        entry_val = None
        entry_low = None
        entry_high = None

    # Populate whatever prices were found
    if entry_val is not None:
        out.entry = entry_val
        out.entry_low = entry_low if entry_low is not None else entry_val
        out.entry_high = entry_high if entry_high is not None else entry_val
    if sl_val is not None:
        out.stop_loss = sl_val
    if tps:
        idx = min(max(0, int(tp_index)), len(tps) - 1)
        out.take_profit = tps[idx]
        out.take_profits = tps

    # If default_symbol was used without any price at all, treat as chatter (not a signal)
    if matched_raw == "DEFAULT" and entry_val is None and sl_val is None and not tps:
        out.symbol = None
        out.reject_reason = "No symbol or price levels found (chatter)."
        return out

    # Check completeness vs immediate entry without SL/TP
    missing: List[str] = []
    if sl_val is None:
        missing.append("SL")
    if not tps:
        missing.append("TP")
    if entry_val is None:
        missing.append("Entry")

    # Validate directional geometry for whichever prices ARE present
    selected_tp = out.take_profit
    if entry_val is not None:
        if out.direction == "BUY":
            if sl_val is not None and not (sl_val < entry_val):
                out.reject_reason = f"Invalid BUY SL geometry (need SL < Entry; got SL={sl_val}, Entry={entry_val})."
                return out
            if selected_tp is not None and not (entry_val < selected_tp):
                out.reject_reason = f"Invalid BUY TP geometry (need Entry < TP; got Entry={entry_val}, TP={selected_tp})."
                return out
        else:
            if sl_val is not None and not (entry_val < sl_val):
                out.reject_reason = f"Invalid SELL SL geometry (need Entry < SL; got Entry={entry_val}, SL={sl_val})."
                return out
            if selected_tp is not None and not (selected_tp < entry_val):
                out.reject_reason = f"Invalid SELL TP geometry (need TP < Entry; got TP={selected_tp}, Entry={entry_val})."
                return out
    elif sl_val is not None and selected_tp is not None:
        if out.direction == "BUY" and not (sl_val < selected_tp):
            out.reject_reason = f"Invalid BUY SL/TP geometry (need SL < TP; got SL={sl_val}, TP={selected_tp})."
            return out
        if out.direction == "SELL" and not (selected_tp < sl_val):
            out.reject_reason = f"Invalid SELL SL/TP geometry (need TP < SL; got TP={selected_tp}, SL={sl_val})."
            return out

    if missing:
        out.partial = True
        if allow_immediate_entry_without_sltp:
            # Strict signal filter for immediate entries before SL/TP arrives:
            # 1. Must have an explicit recognized symbol (never DEFAULT fallback)
            # 2. Must have a concrete plausible Entry price (or both SL & TP)
            # 3. Must use explicit BUY/SELL actionable format (not casual prose 'long'/'short')
            if matched_raw == "DEFAULT":
                out.reject_reason = (
                    "Ignored immediate message without explicit trading symbol (strict signal filter)."
                )
                return out
            if entry_val is None and not (sl_val is not None and tps):
                out.reject_reason = (
                    "Ignored message without plausible Entry price or complete SL/TP (strict signal filter)."
                )
                return out
            if not re.search(r"(?<![A-Z])(?:BUY|SELL)(?![A-Z])", upper):
                out.reject_reason = (
                    "Ignored partial message without explicit BUY/SELL directive (strict signal filter)."
                )
                return out
            # Reject long multi-sentence commentary paragraphs pretending to be an immediate signal
            if sl_val is None and not tps and len(upper.split()) > 16:
                out.reject_reason = (
                    "Ignored lengthy commentary without SL/TP (strict signal filter)."
                )
                return out
            # Immediate BUY/SELL NOW entry allowed even before SL/TP arrives; safety SL + follow-up SL/TP apply
            out.valid = True
            return out
        out.reject_reason = f"Partial signal (missing {', '.join(missing)}; logged only, not auto-executable)."
        return out

    out.valid = True
    return out


# ============================================================
# SIGNAL PROCESSOR (CHAT ISOLATION, DEDUP, JOURNAL & SAFE EXEC)
# ============================================================

def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: Any) -> Optional[datetime]:
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    if isinstance(dt, (int, float)):
        return datetime.fromtimestamp(float(dt), tz=timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(dt).replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except ValueError:
        return None


class TelegramSignalProcessor:
    """Processes live messages from ONE target Telegram chat with strict isolation."""

    def __init__(
        self,
        config: TelegramListenerConfig,
        *,
        started_at_utc: Optional[datetime] = None,
        executor_factory: Optional[Callable[[], Any]] = None,
    ) -> None:
        if config.demo_only is not True:
            raise ValueError("TelegramListenerConfig.demo_only must remain strictly True.")
        self.cfg = config
        self.started_at_utc = _as_utc(started_at_utc) or _now_utc()
        self._executor_factory = executor_factory
        self._executor: Any = None
        self._lock = threading.Lock()
        self._processed_keys: List[str] = []
        self._processed_set: set[str] = set()
        self._active_by_msg: Dict[str, Dict[str, Any]] = {}
        self._active_by_symbol: Dict[str, Dict[str, Any]] = {}
        self._recent_signal_fingerprints: Dict[str, float] = {}
        self.stats: Dict[str, int] = {
            "messages_seen_target": 0,
            "ignored_other_chat": 0,
            "ignored_historical": 0,
            "ignored_duplicate": 0,
            "ignored_non_signal": 0,
            "signals_parsed": 0,
            "dry_run_logged": 0,
            "demo_executed": 0,
            "sltp_modified": 0,
            "sltp_modify_failed": 0,
            "execution_failed": 0,
        }
        self._load_state()

    # --------------------------------------------------------
    # PERSISTENCE (ISOLATED FILES ONLY)
    # --------------------------------------------------------

    def _load_state(self) -> None:
        try:
            data = json.loads(Path(self.cfg.state_file).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        keys = data.get("processed_keys")
        if isinstance(keys, list):
            cleaned = [str(k) for k in keys[-2000:]]
            self._processed_keys = cleaned
            self._processed_set = set(cleaned)
        act_msg = data.get("active_by_msg")
        if isinstance(act_msg, dict):
            self._active_by_msg = {str(k): dict(v) for k, v in list(act_msg.items())[-50:] if isinstance(v, dict)}
        act_sym = data.get("active_by_symbol")
        if isinstance(act_sym, dict):
            self._active_by_symbol = {str(k): dict(v) for k, v in act_sym.items() if isinstance(v, dict)}
        fps = data.get("recent_signal_fingerprints")
        if isinstance(fps, dict):
            now_ts = time.time()
            self._recent_signal_fingerprints = {
                str(k): float(v)
                for k, v in fps.items()
                if isinstance(v, (int, float)) and (now_ts - float(v)) < 3600.0
            }

    def _save_state(self) -> None:
        state_path = Path(self.cfg.state_file)
        now_ts = time.time()
        fresh_fps = {
            k: v for k, v in self._recent_signal_fingerprints.items()
            if (now_ts - float(v)) < 3600.0
        }
        payload = {
            "source": TG_SIGNAL_SOURCE_LABEL,
            "target_chat_id": self.cfg.target_chat_id,
            "updated_at": _now_utc().isoformat(),
            "processed_keys": self._processed_keys[-2000:],
            "active_by_msg": dict(list(self._active_by_msg.items())[-50:]),
            "active_by_symbol": dict(self._active_by_symbol),
            "recent_signal_fingerprints": fresh_fps,
        }
        self._atomic_write_json(state_path, payload)

    @staticmethod
    def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            tmp.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
            for attempt in range(8):
                try:
                    os.replace(tmp, path)
                    return
                except PermissionError:
                    if attempt == 7:
                        raise
                    time.sleep(0.12 * (attempt + 1))
        except OSError as exc:
            print(f"[TG_SIGNAL WARNING] Failed writing {path.name}: {exc}")
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    def save_status(self, **updates: Any) -> None:
        status_path = Path(self.cfg.status_file)
        data: Dict[str, Any] = {}
        try:
            existing = json.loads(status_path.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                data = existing
        except (OSError, ValueError):
            pass
        data.update(
            {
                "source": TG_SIGNAL_SOURCE_LABEL,
                "magic_number": int(self.cfg.magic_number),
                "order_comment": str(self.cfg.order_comment),
                "target_chat_id": self.cfg.target_chat_id,
                "target_chat_username": self.cfg.target_chat_username,
                "target_chat_title": self.cfg.target_chat_title,
                "dry_run": bool(self.cfg.dry_run),
                "demo_only": bool(self.cfg.demo_only),
                "allow_immediate_entry_without_sltp": bool(self.cfg.allow_immediate_entry_without_sltp),
                "allow_news_time": bool(self.cfg.allow_news_time),
                "run_mode": "DRY_RUN" if self.cfg.dry_run else "DEMO_AUTO",
                "started_at_utc": self.started_at_utc.isoformat(),
                "stats": dict(self.stats),
                "updated_at": _now_utc().isoformat(),
            }
        )
        data.update(updates)
        self._atomic_write_json(status_path, data)

    def _journal(self, event_type: str, **fields: Any) -> Dict[str, Any]:
        record: Dict[str, Any] = {
            "event_type": event_type,
            "source": TG_SIGNAL_SOURCE_LABEL,
            "magic_number": int(self.cfg.magic_number),
            "order_comment": str(self.cfg.order_comment),
            "dry_run": bool(self.cfg.dry_run),
            "logged_at": _now_utc().isoformat(),
        }
        record.update(fields)
        jpath = Path(self.cfg.journal_file)
        jpath.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record, ensure_ascii=False, default=str)
        with self._lock:
            try:
                with jpath.open("a", encoding="utf-8", newline="\n") as fh:
                    fh.write(line + "\n")
            except OSError as exc:
                print(f"[TG_SIGNAL WARNING] Journal append failed: {exc}")
        return record

    # --------------------------------------------------------
    # STRICT SINGLE-CHAT GUARD
    # --------------------------------------------------------

    def matches_target_chat(
        self,
        chat_id: Any,
        chat_title: Optional[str] = None,
        chat_username: Optional[str] = None,
    ) -> bool:
        """Fail-closed check: returns True ONLY for the exact configured target chat."""
        target_id = normalize_telegram_chat_id(self.cfg.target_chat_id)
        target_user = (self.cfg.target_chat_username or "").strip().lstrip("@").casefold()
        actual_id = normalize_telegram_chat_id(chat_id)
        actual_user = str(chat_username or "").strip().lstrip("@").casefold()

        # Must have at least target_chat_id OR target_chat_username configured
        if target_id is None and not target_user:
            return False
        if target_id is not None:
            if actual_id is None or not _chat_id_equivalent(actual_id, target_id):
                return False
        if target_user:
            if actual_user != target_user:
                return False
        if self.cfg.target_chat_title:
            expected_title = self.cfg.target_chat_title.strip().casefold()
            actual_title = str(chat_title or "").strip().casefold()
            if actual_title != expected_title:
                return False
        return True

    # --------------------------------------------------------
    # ISOLATED MT5 DEMO EXECUTOR (ONLY WHEN dry_run=False)
    # --------------------------------------------------------

    def _get_executor(self) -> Any:
        if self._executor is not None:
            return self._executor
        if self._executor_factory is not None:
            self._executor = self._executor_factory()
            return self._executor
        from manager.modules.execution_engine import ExecutionConfig, ExecutionEngine

        cfg = ExecutionConfig(
            demo_only=True,
            default_lot=float(self.cfg.default_lot),
            magic_number=int(self.cfg.magic_number),
            order_comment=str(self.cfg.order_comment),
            managed_magic_numbers=(int(self.cfg.magic_number),),
        )
        self._executor = ExecutionEngine(config=cfg)
        return self._executor

    # --------------------------------------------------------
    # SAFETY SL & PROFIT-SIDE TP HELPERS
    # --------------------------------------------------------

    @staticmethod
    def _min_tp_profit_margin(symbol: Optional[str], fill_price: float) -> float:
        """Minimum meaningful TP distance from actual fill so near/slipped TP1 promotes to channel's next original TP."""
        sym_up = str(symbol or "").strip().upper()
        if "XAU" in sym_up:
            return 5.0  # $5.00 (50 pips, matching channel TP1 step) -> keeps original TP1 on clean fill, promotes to TP2 if slipped
        if "BTC" in sym_up:
            return 150.0
        return max(float(fill_price) * 0.0012, 0.0) if fill_price > 0 else 0.0

    @staticmethod
    def _select_profitable_tp(
        direction: str,
        fill_price: float,
        take_profits: Optional[Sequence[float]] = None,
        fallback_tp: Optional[float] = None,
        min_margin: float = 0.0,
        stop_loss: Optional[float] = None,
        min_rr: float = 1.5,
    ) -> Optional[float]:
        """Pick the earliest channel TP in profit meeting >= min_margin AND >= min_rr * SL distance.

        When stop_loss is provided and min_rr > 0, returns None if NO candidate TP satisfies
        the minimum Risk:Reward ratio (caller rejects the signal to prevent inverted SL > TP trades).
        """
        if not (isinstance(fill_price, (int, float)) and fill_price > 0):
            return float(fallback_tp) if isinstance(fallback_tp, (int, float)) else None
        candidates: List[float] = []
        for v in (take_profits or []):
            try:
                fv = float(v)
                if fv > 0 and fv not in candidates:
                    candidates.append(fv)
            except (TypeError, ValueError):
                continue
        if isinstance(fallback_tp, (int, float)) and float(fallback_tp) > 0:
            if float(fallback_tp) not in candidates:
                candidates.append(float(fallback_tp))
        dir_up = str(direction or "").upper()
        # Sort candidates from nearest to furthest in profit direction so we pick the earliest qualifying TP
        candidates.sort(reverse=(dir_up == "SELL"))

        sl_dist = 0.0
        enforce_rr = False
        if isinstance(stop_loss, (int, float)) and float(stop_loss) > 0 and min_rr > 0:
            sl_f = float(stop_loss)
            if (dir_up == "BUY" and sl_f < fill_price) or (dir_up == "SELL" and sl_f > fill_price):
                sl_dist = abs(float(fill_price) - sl_f)
                enforce_rr = sl_dist > 0

        req_margin = max(float(min_margin or 0.0), sl_dist * float(min_rr) if enforce_rr else 0.0)
        for tp in candidates:
            if dir_up == "BUY" and tp >= fill_price + req_margin:
                return tp
            if dir_up == "SELL" and tp <= fill_price - req_margin:
                return tp

        if enforce_rr:
            # Strict R:R gate: do NOT fall back to a sub-1.5R / inverted TP
            return None

        # Only when no SL is known yet: pick furthest strictly profitable TP
        profitable = [
            tp for tp in candidates
            if (dir_up == "BUY" and tp > fill_price) or (dir_up == "SELL" and tp < fill_price)
        ]
        if profitable:
            return max(profitable) if dir_up == "BUY" else min(profitable)
        return None

    def _evaluate_pre_exec_context_gate(
        self,
        *,
        mt5_h: Any,
        symbol: str,
        direction: str,
        fill_price: Optional[float],
        stop_loss: Optional[float],
        message_id: Any,
    ) -> Dict[str, Any]:
        """Lightweight opposite-direction pre-check for TG_SIGNAL (270004) ONLY.

        Pure boolean rules (zero scoring). Blocks with TG_BLOCKED_OPPOSITE_CONTEXT if:
          1. Signal conflicts with aligned opposing regime direction (TREND or H1==H4 opposing)
          2. Recent M5 opposing liquidity sweep / structure shift detected (last 3 closed bars)
          3. Abnormal spread spike (> 2.5x 20-bar M5 median) or opposing volume spike (> 3.0x 20-bar avg)
        Also logs spread/ATR SL buffer and daily engine cap telemetry.
        """
        now_utc = datetime.now(timezone.utc)
        sym_u = str(symbol or "XAUUSDm")
        dir_u = str(direction or "").upper()
        flags: List[str] = []
        block_reasons: List[str] = []

        # 1. Regime direction conflict check (aligned HTF opposing or TREND opposing)
        regime_label = "UNKNOWN"
        regime_dir = "UNKNOWN"
        htf_aligned = False
        regime_conflict = False
        try:
            rr_path = Path(__file__).resolve().parent / "research_lab" / "reports" / "regime_router_latest.json"
            if rr_path.is_file():
                rr_doc = json.loads(rr_path.read_text(encoding="utf-8-sig"))
                sym_reg = (rr_doc.get("symbols") or {}).get(sym_u) or {}
                regime_label = str(sym_reg.get("regime") or "UNKNOWN").upper()
                regime_dir = str(sym_reg.get("direction") or "UNKNOWN").upper()
                htf_aligned = bool(sym_reg.get("htf_aligned"))
                if regime_dir == "BEARISH" and dir_u == "BUY" and (regime_label == "TREND" or htf_aligned):
                    regime_conflict = True
                    msg = f"OPPOSING_REGIME ({dir_u} vs {regime_label}/{regime_dir}, htf_aligned={htf_aligned})"
                    flags.append(msg)
                    block_reasons.append(msg)
                elif regime_dir == "BULLISH" and dir_u == "SELL" and (regime_label == "TREND" or htf_aligned):
                    regime_conflict = True
                    msg = f"OPPOSING_REGIME ({dir_u} vs {regime_label}/{regime_dir}, htf_aligned={htf_aligned})"
                    flags.append(msg)
                    block_reasons.append(msg)
        except Exception:
            pass

        # 2. Recent opposing sweep / structure shift + abnormal spread / volume spike (read-only on mt5_h)
        spread_px = None
        median_spread_px = None
        atr_m5 = None
        sl_dist = None
        min_sl_buf = None
        sl_buffer_ok = True
        opposing_sweep_shift = False
        abnormal_spread_or_vol = False
        try:
            if mt5_h is not None and fill_price is not None and fill_price > 0:
                si = mt5_h.symbol_info(sym_u)
                pt = float(getattr(si, "point", 0.01) or 0.01) if si is not None else 0.01
                tk = mt5_h.symbol_info_tick(sym_u)
                if tk is not None:
                    spread_px = round(max(0.0, float(tk.ask) - float(tk.bid)), 4)
                rates = mt5_h.copy_rates_from_pos(sym_u, mt5_h.TIMEFRAME_M5, 1, 25)
                if rates is not None and len(rates) >= 20:
                    trs = []
                    for k in range(1, len(rates)):
                        hi = float(rates[k]["high"])
                        lo = float(rates[k]["low"])
                        pc = float(rates[k - 1]["close"])
                        trs.append(max(hi - lo, abs(hi - pc), abs(lo - pc)))
                    atr_m5 = round(sum(trs[-14:]) / 14.0, 4)

                    # Median spread over prior 20 M5 bars
                    sps = sorted(float(r["spread"]) * pt for r in rates[-20:])
                    median_spread_px = round(sps[len(sps) // 2], 4)
                    if spread_px is not None and median_spread_px > 0 and spread_px > (2.5 * median_spread_px):
                        abnormal_spread_or_vol = True
                        msg = f"ABNORMAL_SPREAD_SPIKE (spread={spread_px} > 2.5x median={median_spread_px})"
                        flags.append(msg)
                        block_reasons.append(msg)

                    # Opposing volume spike on latest closed M5 bar (> 3.0x 20-bar avg)
                    vols = [float(r["tick_volume"]) for r in rates[-21:-1]]
                    avg_vol = (sum(vols) / len(vols)) if vols else 0.0
                    last_bar = rates[-1]
                    last_vol = float(last_bar["tick_volume"])
                    last_bear = float(last_bar["close"]) < float(last_bar["open"])
                    last_bull = float(last_bar["close"]) > float(last_bar["open"])
                    if avg_vol > 0 and last_vol > (3.0 * avg_vol):
                        if (dir_u == "BUY" and last_bear) or (dir_u == "SELL" and last_bull):
                            abnormal_spread_or_vol = True
                            msg = f"OPPOSING_VOLUME_SPIKE (vol={int(last_vol)} > 3.0x avg={int(avg_vol)})"
                            flags.append(msg)
                            block_reasons.append(msg)

                    # Recent opposing liquidity sweep + structure shift (last 3 closed M5 bars)
                    prior_hi = max(float(r["high"]) for r in rates[-14:-3])
                    prior_lo = min(float(r["low"]) for r in rates[-14:-3])
                    recent_3 = rates[-3:]
                    for r in recent_3:
                        op_b, hi_b, lo_b, cl_b = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])
                        rng_b = max(hi_b - lo_b, 1e-9)
                        body_pct = abs(cl_b - op_b) / rng_b
                        if dir_u == "BUY":
                            # Swept above prior high then closed strongly bearish back below, OR broke prior low cleanly
                            swept_bear = (hi_b > prior_hi and cl_b < prior_hi and cl_b < op_b and body_pct >= 0.45)
                            bos_bear = (cl_b < prior_lo and cl_b < op_b and body_pct >= 0.50)
                            if swept_bear or bos_bear:
                                opposing_sweep_shift = True
                                msg = "OPPOSING_SWEEP_OR_BOS_BEARISH (M5 reversal against BUY)"
                                flags.append(msg)
                                block_reasons.append(msg)
                                break
                        elif dir_u == "SELL":
                            swept_bull = (lo_b < prior_lo and cl_b > prior_lo and cl_b > op_b and body_pct >= 0.45)
                            bos_bull = (cl_b > prior_hi and cl_b > op_b and body_pct >= 0.50)
                            if swept_bull or bos_bull:
                                opposing_sweep_shift = True
                                msg = "OPPOSING_SWEEP_OR_BOS_BULLISH (M5 reversal against SELL)"
                                flags.append(msg)
                                block_reasons.append(msg)
                                break

                if stop_loss is not None and stop_loss > 0:
                    sl_dist = round(abs(float(fill_price) - float(stop_loss)), 4)
                    min_sl_buf = round(max(1.2 * (atr_m5 or 0.0), 3.0 * (spread_px or 0.0)), 4)
                    if min_sl_buf > 0 and sl_dist < min_sl_buf:
                        sl_buffer_ok = False
                        msg = f"TIGHT_SL_BUFFER (sl_dist={sl_dist} < min={min_sl_buf})"
                        flags.append(msg)
                        block_reasons.append(msg)
                else:
                    flags.append("NO_SIGNAL_SL_USING_SAFETY_OR_NONE")
        except Exception:
            pass

        # 2b. Account B equity / max_sl_usd risk cap check
        risk_cap_ok = True
        sl_risk_usd = None
        max_allowed_risk_usd = float(self.cfg.max_sl_usd or 10.0)
        try:
            if mt5_h is not None and stop_loss is not None and stop_loss > 0 and fill_price is not None and fill_price > 0:
                acc = mt5_h.account_info()
                si_r = mt5_h.symbol_info(sym_u)
                eq = float(getattr(acc, "equity", 0.0) or 0.0) if acc is not None else 0.0
                pct_cap = float(os.environ.get("NOUFAL_TG_MAX_RISK_PCT") or self.cfg.max_risk_pct_equity or 3.0)
                usd_cap = float(os.environ.get("NOUFAL_TG_MAX_SL_USD") or self.cfg.max_sl_usd or 10.0)
                max_allowed_risk_usd = round(min(usd_cap, eq * (pct_cap / 100.0)), 2) if eq > 0 else round(usd_cap, 2)
                c_size = float(getattr(si_r, "trade_contract_size", 0.0) or 0.0) if si_r is not None else 0.0
                if c_size <= 0:
                    c_size = 100.0 if "XAU" in sym_u else 1.0
                sl_risk_usd = round(abs(float(fill_price) - float(stop_loss)) * float(self.cfg.default_lot) * c_size, 2)
                if max_allowed_risk_usd > 0 and sl_risk_usd > max_allowed_risk_usd:
                    risk_cap_ok = False
                    msg = f"TG_RISK_CAP_EXCEEDED (sl_risk=${sl_risk_usd:.2f} > cap=${max_allowed_risk_usd:.2f} on ${eq:.2f} equity)"
                    flags.append(msg)
                    block_reasons.append(msg)
        except Exception:
            pass

        # 3. Daily engine cap (4/day for 270004, unified Oman GST midnight)
        daily_cap = 4
        daily_used = 0
        daily_cap_ok = True
        try:
            lim_path = Path(__file__).resolve().parents[1] / "exposure_limits.json"
            if lim_path.is_file():
                lim = json.loads(lim_path.read_text(encoding="utf-8-sig"))
                per_eng = lim.get("per_engine_daily_caps") or {}
                daily_cap = int(per_eng.get(str(self.cfg.magic_number), lim.get("max_daily_per_engine", 4)) or 4)
            if mt5_h is not None:
                gst = timezone(timedelta(hours=4))
                d_gst = now_utc.astimezone(gst).date()
                start_u = datetime(d_gst.year, d_gst.month, d_gst.day, 0, 0, 0, tzinfo=gst).astimezone(timezone.utc)
                deals = mt5_h.history_deals_get(start_u, now_utc + timedelta(minutes=2)) or []
                daily_used = sum(
                    1 for d in deals
                    if int(getattr(d, "magic", 0) or 0) == int(self.cfg.magic_number)
                    and int(getattr(d, "entry", -1)) == 0
                )
            if daily_cap > 0 and daily_used >= daily_cap:
                daily_cap_ok = False
                msg = f"DAILY_CAP_REACHED ({daily_used}/{daily_cap})"
                flags.append(msg)
                block_reasons.append(msg)
        except Exception:
            pass

        should_block = bool(
            regime_conflict
            or opposing_sweep_shift
            or abnormal_spread_or_vol
            or (not sl_buffer_ok)
            or (not daily_cap_ok)
            or (not risk_cap_ok)
        )
        gate_doc = {
            "logged_at_utc": now_utc.isoformat(timespec="seconds"),
            "mode": "ENFORCED_OPPOSITE_REVERSAL_AND_RISK_GATE",
            "blocks_execution": should_block,
            "decision": "TG_BLOCKED_PRE_EXEC_GATE" if should_block else "PASS",
            "magic_number": int(self.cfg.magic_number),
            "message_id": message_id,
            "symbol": sym_u,
            "direction": dir_u,
            "would_pass": not should_block,
            "checks": {
                "regime_conflict": regime_conflict,
                "regime_label": regime_label,
                "regime_direction": regime_dir,
                "htf_aligned": htf_aligned,
                "opposing_sweep_shift": opposing_sweep_shift,
                "abnormal_spread_or_vol": abnormal_spread_or_vol,
                "spread_px": spread_px,
                "median_spread_px": median_spread_px,
                "atr_m5": atr_m5,
                "sl_buffer_ok": sl_buffer_ok,
                "sl_dist": sl_dist,
                "min_sl_buf": min_sl_buf,
                "risk_cap_ok": risk_cap_ok,
                "sl_risk_usd": sl_risk_usd,
                "max_allowed_risk_usd": max_allowed_risk_usd,
                "daily_cap_ok": daily_cap_ok,
                "daily_used": daily_used,
                "daily_cap": daily_cap,
            },
            "block_reasons": block_reasons,
            "flags": flags,
        }
        try:
            gate_log = Path(__file__).resolve().parents[1] / "tg_signal_context_gate.jsonl"
            with gate_log.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(gate_doc, ensure_ascii=False) + "\n")
        except OSError:
            pass
        return gate_doc

    def _compute_initial_safety_sl(
        self,
        symbol: str,
        direction: str,
        volume: float,
    ) -> Optional[float]:
        """Compute a wide, budget-safe initial protective SL for immediate entries without SL."""
        if not self.cfg.initial_safety_sl_enabled:
            return None
        try:
            executor = self._get_executor()
            if not getattr(executor, "connected", False):
                if not executor.connect():
                    return None
            mt5 = getattr(executor, "mt5", None)
            if mt5 is None:
                return None
            info = mt5.symbol_info(symbol)
            tick = mt5.symbol_info_tick(symbol)
            if info is None or tick is None:
                return None
            dir_up = str(direction or "").upper()
            ref_price = float(tick.ask) if dir_up == "BUY" else float(tick.bid)
            if ref_price <= 0:
                return None
            digits = int(getattr(info, "digits", 2) or 2)
            point = float(getattr(info, "point", 0.01) or 0.01)
            tick_val = float(getattr(info, "trade_tick_value", 0.0) or 0.0)
            tick_size = float(getattr(info, "trade_tick_size", 0.0) or 0.0)

            # Live M5 ATR(14) for noise-resistant width
            atr = 0.0
            try:
                tf_m5 = getattr(mt5, "TIMEFRAME_M5", None)
                if tf_m5 is not None:
                    rates = mt5.copy_rates_from_pos(symbol, tf_m5, 1, 15)
                    if rates is not None and len(rates) >= 5:
                        trs = []
                        for i in range(1, len(rates)):
                            hi = float(rates[i]["high"])
                            lo = float(rates[i]["low"])
                            pc = float(rates[i - 1]["close"])
                            trs.append(max(hi - lo, abs(hi - pc), abs(lo - pc)))
                        if trs:
                            atr = sum(trs) / len(trs)
            except Exception:
                atr = 0.0

            sym_up = str(symbol or "").upper()
            if "XAU" in sym_up:
                min_noise_dist = 15.0
                max_price_dist = 25.0
            elif "BTC" in sym_up:
                min_noise_dist = 500.0
                max_price_dist = 1500.0
            else:
                min_noise_dist = max(atr * 3.0, 200 * point)
                max_price_dist = max(atr * 6.0, 500 * point)

            atr_dist = atr * float(self.cfg.initial_safety_sl_atr_mult) if atr > 0 else min_noise_dist
            dist = max(atr_dist, min_noise_dist)

            # Enforce USD budget cap aligned to Account B equity (% cap and max_sl_usd)
            max_usd = float(self.cfg.initial_safety_sl_max_usd or self.cfg.max_sl_usd or 10.0)
            acc_info = mt5.account_info()
            if acc_info is not None:
                eq = float(getattr(acc_info, "equity", 0.0) or 0.0)
                pct_cap = float(os.environ.get("NOUFAL_TG_MAX_RISK_PCT") or self.cfg.max_risk_pct_equity or 3.0)
                if eq > 0 and pct_cap > 0:
                    max_usd = min(max_usd, eq * (pct_cap / 100.0))
            if tick_val > 0 and tick_size > 0 and volume > 0 and max_usd > 0:
                usd_per_price_unit = (tick_val / tick_size) * float(volume)
                if usd_per_price_unit > 0:
                    budget_dist = max_usd / usd_per_price_unit
                    dist = min(dist, budget_dist)
            dist = min(dist, max_price_dist)

            # Respect broker stops level
            stops_level = int(getattr(info, "trade_stops_level", 0) or 0)
            min_broker_dist = max(stops_level, 20) * point
            dist = max(dist, min_broker_dist)

            safety_sl = ref_price - dist if dir_up == "BUY" else ref_price + dist
            return round(safety_sl, digits)
        except Exception:
            return None

    # --------------------------------------------------------
    # MESSAGE PROCESSING ENTRY POINT
    # --------------------------------------------------------

    def _modify_demo_position_sltp(
        self,
        *,
        symbol: str,
        stop_loss: Optional[float],
        take_profit: Optional[float],
        take_profits: Optional[List[float]] = None,
        move_sl_to_be: bool = False,
        ticket: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Modify SL/TP on an open MT5 DEMO position belonging ONLY to magic 270004."""
        if self.cfg.demo_only is not True:
            return {"success": False, "message": "Blocked: demo_only must remain True."}
        executor = self._get_executor()
        custom_mod = getattr(executor, "modify_position_sltp", None)
        if callable(custom_mod):
            return custom_mod(
                symbol=symbol,
                stop_loss=stop_loss,
                take_profit=take_profit,
                move_sl_to_be=move_sl_to_be,
                ticket=ticket,
                magic_number=int(self.cfg.magic_number),
            )

        if not getattr(executor, "connected", False):
            if not executor.connect():
                return {"success": False, "message": "MT5 connection failed during SL/TP modification."}
        mt5 = getattr(executor, "mt5", None)
        if mt5 is None:
            return {"success": False, "message": "MT5 handle unavailable."}
        account = mt5.account_info()
        if account is None:
            # Self-heal if MT5 IPC was disconnected/restarted since initial entry
            try:
                if hasattr(mt5, "initialize"):
                    mt5.initialize()
                elif hasattr(executor, "connect"):
                    executor.connect()
                account = mt5.account_info()
            except Exception:
                account = None
        demo_mode = getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", None)
        if account is None or demo_mode is None or int(getattr(account, "trade_mode", -1)) != int(demo_mode):
            return {"success": False, "message": "Blocked: MT5 account is not verified DEMO."}

        positions = mt5.positions_get(symbol=symbol)
        if not positions:
            return {"success": False, "message": f"No open MT5 position found for {symbol}."}

        target_pos = None
        for pos in positions:
            if int(getattr(pos, "magic", 0) or 0) != int(self.cfg.magic_number):
                continue
            if ticket and int(getattr(pos, "ticket", 0) or 0) == int(ticket):
                target_pos = pos
                break
            target_pos = pos
        if target_pos is None:
            return {"success": False, "message": f"No open magic={self.cfg.magic_number} position for {symbol}."}

        cur_sl = float(getattr(target_pos, "sl", 0.0) or 0.0)
        cur_tp = float(getattr(target_pos, "tp", 0.0) or 0.0)
        entry_px = float(getattr(target_pos, "price_open", 0.0) or 0.0)
        buy_type = int(getattr(mt5, "POSITION_TYPE_BUY", 0))
        pos_dir = "BUY" if int(getattr(target_pos, "type", buy_type)) == buy_type else "SELL"

        new_sl = entry_px if move_sl_to_be and entry_px > 0 else (float(stop_loss) if stop_loss is not None else cur_sl)

        # Proposal PROP_TG_TP_FILL_ALIGNMENT:
        # Select the first TP strictly in profit relative to actual MT5 open fill price.
        tp_skipped_wrong_side = False
        if take_profits or take_profit is not None:
            info = mt5.symbol_info(symbol)
            point = float(getattr(info, "point", 0.0) or 0.0) if info is not None else 0.0
            chosen_tp = self._select_profitable_tp(
                direction=pos_dir,
                fill_price=entry_px,
                take_profits=take_profits or [],
                fallback_tp=take_profit,
                min_margin=max(point * 5, self._min_tp_profit_margin(symbol, entry_px)),
            )
            if chosen_tp is not None:
                new_tp = float(chosen_tp)
            else:
                new_tp = cur_tp
                tp_skipped_wrong_side = True
        else:
            new_tp = cur_tp

        # Safe no-op duplicate guard against live MT5 position SL/TP
        if abs(new_sl - cur_sl) < 1e-5 and abs(new_tp - cur_tp) < 1e-5:
            return {
                "success": True,
                "already_matched": True,
                "tp_skipped_wrong_side": tp_skipped_wrong_side,
                "ticket": int(target_pos.ticket),
                "symbol": symbol,
                "stop_loss": cur_sl,
                "take_profit": cur_tp,
                "retcode": 0,
                "message": "SL/TP already matched on live MT5 position (no-op).",
            }

        req = {
            "action": mt5.TRADE_ACTION_SLTP,
            "symbol": symbol,
            "position": int(target_pos.ticket),
            "sl": new_sl,
            "tp": new_tp,
            "magic": int(self.cfg.magic_number),
            "comment": str(self.cfg.order_comment),
        }
        res = mt5.order_send(req)
        done_code = int(getattr(mt5, "TRADE_RETCODE_DONE", 10009))
        ok = res is not None and int(getattr(res, "retcode", -1)) == done_code
        return {
            "success": ok,
            "tp_skipped_wrong_side": tp_skipped_wrong_side,
            "ticket": int(target_pos.ticket),
            "symbol": symbol,
            "stop_loss": new_sl,
            "take_profit": new_tp,
            "retcode": int(getattr(res, "retcode", -1)) if res is not None else None,
            "message": str(getattr(res, "comment", "OK" if ok else "SL/TP modify failed")),
        }

    def _apply_sltp_followup(
        self,
        upd: Dict[str, Any],
        *,
        message_id: Any,
        reply_to_msg_id: Any,
        is_edit: bool,
        base_meta: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """Attach/modify SL/TP on an active TG trade from a follow-up message, reply, or edit."""
        if not upd.get("has_update"):
            return None

        target = None
        if is_edit and str(message_id) in self._active_by_msg:
            target = self._active_by_msg[str(message_id)]
        elif reply_to_msg_id is not None and str(reply_to_msg_id) in self._active_by_msg:
            target = self._active_by_msg[str(reply_to_msg_id)]
        elif upd.get("symbol") and upd["symbol"] in self._active_by_symbol:
            target = self._active_by_symbol[upd["symbol"]]
        elif self._active_by_symbol:
            # Most recently tracked active TG signal (e.g. XAUUSDm in @XAUUSDGOLDMASTER64)
            target = list(self._active_by_symbol.values())[-1]

        # Restart-safe fallback: recover open MT5 position belonging strictly to magic 270004
        if target is None and not self.cfg.dry_run and self.cfg.demo_only:
            try:
                executor = self._get_executor()
                if not getattr(executor, "connected", False):
                    executor.connect()
                mt5_h = getattr(executor, "mt5", None)
                if mt5_h is not None:
                    sym_filter = upd.get("symbol") or self.cfg.default_symbol
                    positions = (
                        mt5_h.positions_get(symbol=sym_filter)
                        if sym_filter
                        else mt5_h.positions_get()
                    ) or []
                    buy_t = int(getattr(mt5_h, "POSITION_TYPE_BUY", 0))
                    for pos in positions:
                        if int(getattr(pos, "magic", 0) or 0) == int(self.cfg.magic_number):
                            target = {
                                "message_id": None,
                                "symbol": str(getattr(pos, "symbol", sym_filter or "XAUUSDm")),
                                "direction": "BUY" if int(getattr(pos, "type", buy_t)) == buy_t else "SELL",
                                "entry": float(getattr(pos, "price_open", 0.0) or 0.0),
                                "stop_loss": float(getattr(pos, "sl", 0.0) or 0.0) or None,
                                "take_profit": float(getattr(pos, "tp", 0.0) or 0.0) or None,
                                "ticket": int(getattr(pos, "ticket", 0) or 0),
                                "awaiting_signal_sl": True,
                            }
                            self._active_by_symbol[target["symbol"]] = target
                            break
            except Exception:
                pass

        if target is None:
            return None

        sym = str(target["symbol"])
        direction = str(target["direction"])
        new_sl = upd.get("stop_loss")
        new_tp = upd.get("take_profit")
        move_be = bool(upd.get("move_sl_to_be"))
        ticket = target.get("ticket")

        if self.cfg.dry_run or not self.cfg.demo_only:
            self.stats["sltp_modified"] += 1
            if new_sl is not None:
                target["stop_loss"] = new_sl
            if new_tp is not None:
                target["take_profit"] = new_tp
            rec = self._journal(
                "dry_run_sltp_modify",
                symbol=sym,
                direction=direction,
                entry=target.get("entry"),
                stop_loss=target.get("stop_loss"),
                take_profit=target.get("take_profit"),
                take_profits=upd.get("take_profits") or [],
                move_sl_to_be=move_be,
                trigger="EDIT" if is_edit else ("REPLY" if reply_to_msg_id else "FOLLOWUP"),
                linked_message_id=target.get("message_id"),
                **base_meta,
            )
            self.save_status(
                listener_running=True,
                last_event="dry_run_sltp_modify",
                last_message_id=message_id,
            )
            return {"action": "DRY_RUN_SLTP_MODIFY", "processed": True, "record": rec}

        # Proposal PROP_TG_SLTP_EDIT_RETRY (safe hygiene guard):
        # Skip redundant MT5 modify call when an edit/follow-up repeats the exact SL/TP already attached.
        if not move_be:
            cur_sl = target.get("stop_loss")
            cur_tp = target.get("take_profit")
            sl_same = (new_sl is None) or (isinstance(cur_sl, (int, float)) and abs(float(cur_sl) - float(new_sl)) < 1e-5)
            tp_same = (new_tp is None) or (isinstance(cur_tp, (int, float)) and abs(float(cur_tp) - float(new_tp)) < 1e-5)
            if sl_same and tp_same and (new_sl is not None or new_tp is not None):
                return {"action": "SLTP_ALREADY_MATCHED", "processed": True, "skipped_redundant": True}

        try:
            mod_res = self._modify_demo_position_sltp(
                symbol=sym,
                stop_loss=new_sl,
                take_profit=new_tp,
                take_profits=list(upd.get("take_profits") or []),
                move_sl_to_be=move_be,
                ticket=ticket,
            )
            if mod_res.get("already_matched"):
                if new_sl is not None:
                    target["awaiting_signal_sl"] = False
                return {"action": "SLTP_ALREADY_MATCHED", "processed": True, "skipped_redundant": True, "execution": mod_res}
            ok = bool(mod_res.get("success", False))
            ev_type = "demo_sltp_modified" if ok else "sltp_modify_failed"
            if ok:
                self.stats["sltp_modified"] += 1
                applied_sl = mod_res.get("stop_loss", new_sl)
                applied_tp = mod_res.get("take_profit", new_tp)
                if applied_sl is not None and float(applied_sl or 0.0) > 0:
                    target["stop_loss"] = float(applied_sl)
                    if new_sl is not None:
                        target["awaiting_signal_sl"] = False
                        target["initial_safety_sl"] = False
                if applied_tp is not None and float(applied_tp or 0.0) > 0:
                    target["take_profit"] = float(applied_tp)
            else:
                self.stats["sltp_modify_failed"] += 1
            rec = self._journal(
                ev_type,
                symbol=sym,
                direction=direction,
                entry=target.get("entry"),
                stop_loss=mod_res.get("stop_loss", new_sl),
                take_profit=mod_res.get("take_profit", new_tp),
                take_profits=upd.get("take_profits") or [],
                move_sl_to_be=move_be,
                trigger="EDIT" if is_edit else ("REPLY" if reply_to_msg_id else "FOLLOWUP"),
                linked_message_id=target.get("message_id"),
                execution=mod_res,
                **base_meta,
            )
            self.save_status(
                listener_running=True,
                last_event=ev_type,
                last_message_id=message_id,
                last_execution=mod_res,
            )
            return {"action": ev_type.upper(), "processed": True, "execution": mod_res, "record": rec}
        except Exception as exc:
            self.stats["sltp_modify_failed"] += 1
            err_msg = f"{type(exc).__name__}: {exc}"
            rec = self._journal(
                "sltp_modify_failed",
                symbol=sym,
                direction=direction,
                error=err_msg,
                **base_meta,
            )
            self.save_status(listener_running=True, last_event="sltp_modify_failed", last_error=err_msg)
            return {"action": "SLTP_MODIFY_FAILED", "processed": True, "error": err_msg, "record": rec}

    def _check_tg_exposure_cap(self, symbol: str) -> Optional[str]:
        """Enforce separate per-engine daily & open-position caps for TG_SIGNAL (270004) only."""
        max_open_sym = 1
        max_open_eng = 2
        max_day_eng = 4
        magic = int(self.cfg.magic_number)
        try:
            cfg_file = MANAGER_DIR / "exposure_limits.json"
            if cfg_file.is_file():
                ov = json.loads(cfg_file.read_text(encoding="utf-8-sig"))
                if isinstance(ov, dict):
                    max_open_sym = int(ov.get("max_open_per_engine_symbol", max_open_sym))
                    max_open_eng = int(ov.get("max_open_per_engine", max_open_eng))
                    max_day_eng = int(ov.get("max_daily_per_engine", max_day_eng))
                    per_eng = ov.get("per_engine_daily_caps")
                    if isinstance(per_eng, dict) and str(magic) in per_eng:
                        max_day_eng = int(per_eng[str(magic)])
        except Exception:
            pass
        try:
            import MetaTrader5 as mt5
            if not mt5.initialize():
                return None
            positions = mt5.positions_get() or []
            sym_up = str(symbol or "").upper()
            open_sym = 0
            open_eng = 0
            for p in positions:
                if int(getattr(p, "magic", 0) or 0) == magic:
                    open_eng += 1
                    if str(getattr(p, "symbol", "")).upper() == sym_up:
                        open_sym += 1
            if max_open_sym > 0 and open_sym >= max_open_sym:
                return f"Blocked by TG_SIGNAL cap: already {open_sym}/{max_open_sym} open position on {symbol}."
            if max_open_eng > 0 and open_eng >= max_open_eng:
                return f"Blocked by TG_SIGNAL cap: already {open_eng}/{max_open_eng} concurrent open positions."

            now_utc = _now_utc()
            gst = timezone(timedelta(hours=4))
            d_gst = now_utc.astimezone(gst).date()
            day_start = datetime(d_gst.year, d_gst.month, d_gst.day, 0, 0, 0, tzinfo=gst).astimezone(timezone.utc)
            deals = mt5.history_deals_get(day_start, now_utc + timedelta(minutes=2)) or []
            entry_in = int(getattr(mt5, "DEAL_ENTRY_IN", 0))
            day_eng = sum(
                1 for d in deals
                if int(getattr(d, "entry", -1)) == entry_in and int(getattr(d, "magic", 0) or 0) == magic
            )
            if max_day_eng > 0 and day_eng >= max_day_eng:
                return f"Blocked by TG_SIGNAL daily cap: reached {day_eng}/{max_day_eng} trades today (magic {magic})."
        except Exception:
            return None
        return None

    def process_message(
        self,
        *,
        chat_id: Any,
        chat_title: Optional[str],
        message_id: Any,
        message_date: Any,
        text: str,
        chat_username: Optional[str] = None,
        reply_to_msg_id: Any = None,
        is_edit: bool = False,
    ) -> Dict[str, Any]:
        """Process one incoming/edited Telegram message with strict chat, live-time, and dedup guards."""
        # 1. Strict single-chat isolation (silent ignore for all non-target chats)
        if not self.matches_target_chat(chat_id, chat_title, chat_username):
            self.stats["ignored_other_chat"] += 1
            return {"action": "IGNORED_OTHER_CHAT", "processed": False}

        # 2. Strictly ignore historical / pre-startup messages (edits to live-tracked entries are allowed)
        msg_dt = _as_utc(message_date)
        if not is_edit and (msg_dt is None or msg_dt <= self.started_at_utc):
            self.stats["ignored_historical"] += 1
            return {"action": "IGNORED_HISTORICAL", "processed": False}

        norm_chat = normalize_telegram_chat_id(chat_id)
        base_meta = {
            "chat_id": norm_chat,
            "chat_username": str(chat_username or "").lstrip("@") or None,
            "chat_title": chat_title,
            "message_id": message_id,
            "reply_to_msg_id": reply_to_msg_id,
            "is_edit": bool(is_edit),
            "message_date_utc": (msg_dt or _now_utc()).isoformat(),
            "raw_preview": str(text or "").strip()[:400],
        }

        # 2b. Message edit of an already-tracked signal -> apply SL/TP modification!
        if is_edit:
            upd = parse_sltp_update(text, symbol_map=self.cfg.symbol_map, tp_index=self.cfg.tp_index)
            mod_out = self._apply_sltp_followup(
                upd,
                message_id=message_id,
                reply_to_msg_id=reply_to_msg_id,
                is_edit=True,
                base_meta=base_meta,
            )
            if mod_out is not None:
                return mod_out
            return {"action": "IGNORED_EDIT_NO_UPDATE", "processed": False}

        # 3. Restart-safe message ID deduplication
        dedup_key = f"{norm_chat}:{message_id}"
        with self._lock:
            if dedup_key in self._processed_set:
                self.stats["ignored_duplicate"] += 1
                return {"action": "IGNORED_DUPLICATE", "processed": False}
            self._processed_set.add(dedup_key)
            self._processed_keys.append(dedup_key)
            if len(self._processed_keys) > 2500:
                self._processed_keys = self._processed_keys[-2000:]
                self._processed_set = set(self._processed_keys)
            self._save_state()

        self.stats["messages_seen_target"] += 1

        # 3b. Reply to an already-tracked signal containing SL/TP/BE -> update that trade first
        # (even if the reply repeats '#XAUUSD_SELL' in its header, never open a duplicate trade)
        if reply_to_msg_id is not None and str(reply_to_msg_id) in self._active_by_msg:
            upd_reply = parse_sltp_update(text, symbol_map=self.cfg.symbol_map, tp_index=self.cfg.tp_index)
            mod_reply = self._apply_sltp_followup(
                upd_reply,
                message_id=message_id,
                reply_to_msg_id=reply_to_msg_id,
                is_edit=False,
                base_meta=base_meta,
            )
            if mod_reply is not None:
                return mod_reply

        # 4. Pure deterministic signal parsing (news-time signals allowed; immediate BUY/SELL entry supported)
        parsed = parse_telegram_signal(
            text,
            symbol_map=self.cfg.symbol_map,
            allowed_symbols=self.cfg.allowed_symbols,
            tp_index=self.cfg.tp_index,
            allow_pending_orders=self.cfg.allow_pending_orders,
            allow_immediate_entry_without_sltp=self.cfg.allow_immediate_entry_without_sltp,
            default_symbol=self.cfg.default_symbol,
        )

        # 4b. Subsequent message repeating same symbol+direction while existing trade is still awaiting SL/TP
        if parsed.valid and (parsed.stop_loss is not None or parsed.take_profit is not None):
            existing = self._active_by_symbol.get(str(parsed.symbol))
            if (
                existing is not None
                and str(existing.get("direction")) == str(parsed.direction)
                and (
                    existing.get("stop_loss") is None
                    or existing.get("take_profit") is None
                    or existing.get("awaiting_signal_sl")
                )
            ):
                upd_same = {
                    "has_update": True,
                    "symbol": parsed.symbol,
                    "stop_loss": parsed.stop_loss,
                    "take_profit": parsed.take_profit,
                    "take_profits": list(parsed.take_profits),
                    "move_sl_to_be": False,
                }
                mod_same = self._apply_sltp_followup(
                    upd_same,
                    message_id=message_id,
                    reply_to_msg_id=existing.get("message_id"),
                    is_edit=False,
                    base_meta=base_meta,
                )
                if mod_same is not None:
                    return mod_same

        if not parsed.valid:
            # Check if this is a follow-up SL/TP or Move-to-BE message/reply for an active trade
            upd = parse_sltp_update(text, symbol_map=self.cfg.symbol_map, tp_index=self.cfg.tp_index)
            mod_out = self._apply_sltp_followup(
                upd,
                message_id=message_id,
                reply_to_msg_id=reply_to_msg_id,
                is_edit=False,
                base_meta=base_meta,
            )
            if mod_out is not None:
                return mod_out

            if parsed.partial:
                self.stats["signals_parsed"] += 1
                self.stats["dry_run_logged"] += 1
                signal_dict = parsed.to_dict()
                rec = self._journal(
                    "dry_run_partial_signal",
                    signal=signal_dict,
                    symbol=parsed.symbol,
                    direction=parsed.direction,
                    entry=parsed.entry,
                    stop_loss=parsed.stop_loss,
                    take_profit=parsed.take_profit,
                    reject_reason=parsed.reject_reason,
                    **base_meta,
                )
                self.save_status(
                    listener_running=True,
                    last_event="dry_run_partial_signal",
                    last_message_id=message_id,
                    last_signal=signal_dict,
                )
                return {
                    "action": "DRY_RUN_PARTIAL_SIGNAL",
                    "processed": True,
                    "signal": signal_dict,
                    "record": rec,
                }
            self.stats["ignored_non_signal"] += 1
            rec = self._journal(
                "ignored_non_signal",
                reject_reason=parsed.reject_reason,
                **base_meta,
            )
            self.save_status(
                listener_running=True,
                last_event="ignored_non_signal",
                last_message_id=message_id,
            )
            return {"action": "IGNORED_NON_SIGNAL", "processed": True, "record": rec}

        self.stats["signals_parsed"] += 1
        signal_dict = parsed.to_dict()

        # Content-fingerprint duplicate guard (prevents reposted identical signals with new message_id within 10 min)
        sig_fp = f"{parsed.symbol}:{parsed.direction}:{round(float(parsed.entry or 0.0), 1)}"
        now_ts = time.time()
        last_fp_ts = self._recent_signal_fingerprints.get(sig_fp)
        if last_fp_ts is not None and (now_ts - float(last_fp_ts)) < 600.0:
            self.stats["ignored_duplicate"] += 1
            rec = self._journal(
                "ignored_duplicate_signal",
                signal=signal_dict,
                symbol=parsed.symbol,
                direction=parsed.direction,
                entry=parsed.entry,
                reject_reason=f"Duplicate signal fingerprint ({sig_fp}) within 10-minute cooldown.",
                **base_meta,
            )
            self.save_status(
                listener_running=True,
                last_event="ignored_duplicate_signal",
                last_message_id=message_id,
            )
            return {"action": "IGNORED_DUPLICATE_SIGNAL", "processed": True, "record": rec}
        self._recent_signal_fingerprints[sig_fp] = now_ts
        self._save_state()

        tracked = {
            "message_id": message_id,
            "symbol": parsed.symbol,
            "direction": parsed.direction,
            "entry": parsed.entry,
            "stop_loss": parsed.stop_loss,
            "take_profit": parsed.take_profit,
            "ticket": None,
        }

        # 5. Safe DRY-RUN default: log planned order only, NEVER send MT5 order
        if self.cfg.dry_run or not self.cfg.demo_only:
            self._active_by_msg[str(message_id)] = tracked
            self._active_by_symbol[str(parsed.symbol)] = tracked
            self.stats["dry_run_logged"] += 1
            rec = self._journal(
                "dry_run_planned",
                signal=signal_dict,
                symbol=parsed.symbol,
                direction=parsed.direction,
                entry=parsed.entry,
                stop_loss=parsed.stop_loss,
                take_profit=parsed.take_profit,
                immediate_entry_without_sltp=bool(parsed.partial),
                volume=float(self.cfg.default_lot),
                **base_meta,
            )
            self.save_status(
                listener_running=True,
                last_event="dry_run_planned",
                last_message_id=message_id,
                last_signal=signal_dict,
            )
            return {"action": "DRY_RUN_PLANNED", "processed": True, "signal": signal_dict, "record": rec}

        # 6. Explicit DEMO auto-execution path (strictly demo_only=True, magic=270004)
        # Enforce separate TG_SIGNAL (270004) daily/open exposure cap (never combined with other engines)
        cap_block = self._check_tg_exposure_cap(str(parsed.symbol))
        if cap_block is not None:
            rec = self._journal(
                "demo_cap_blocked",
                signal=signal_dict,
                symbol=parsed.symbol,
                direction=parsed.direction,
                reject_reason=cap_block,
                **base_meta,
            )
            self.save_status(
                listener_running=True,
                last_event="demo_cap_blocked",
                last_message_id=message_id,
                last_signal=signal_dict,
            )
            return {"action": "DEMO_CAP_BLOCKED", "processed": True, "signal": signal_dict, "record": rec}

        # Supports immediate BUY/SELL entry even when SL/TP is None:
        # attaches a budget-safe wide initial protective SL so the trade is never unprotected,
        # validates entry price sanity against live MT5 market price (±3.0%),
        # and selects the first profit-side TP relative to current market fill price if TPs exist.
        try:
            executor = self._get_executor()
            if not getattr(executor, "connected", False):
                executor.connect()
            mt5_h = getattr(executor, "mt5", None)
            tick = mt5_h.symbol_info_tick(str(parsed.symbol)) if mt5_h is not None else None
            mkt_fill = None
            if tick is not None:
                mkt_fill = float(tick.ask) if str(parsed.direction).upper() == "BUY" else float(tick.bid)

            # Live entry-chase guard (tightened for Gold/BTC/FX so slipped entries do not invert R:R)
            if parsed.entry is not None and mkt_fill is not None and mkt_fill > 0:
                sym_u = str(parsed.symbol or "").upper()
                dir_u = str(parsed.direction or "").upper()
                max_chase_pct = 0.15 if "XAU" in sym_u else (0.50 if "BTC" in sym_u else 0.30)
                zone_low = float(parsed.entry_low) if parsed.entry_low is not None else float(parsed.entry)
                zone_high = float(parsed.entry_high) if parsed.entry_high is not None else float(parsed.entry)
                if zone_low <= mkt_fill <= zone_high:
                    chase_dist = 0.0
                else:
                    chase_dist = min(abs(mkt_fill - zone_low), abs(mkt_fill - zone_high))
                chase_pct = (chase_dist / mkt_fill) * 100.0
                # Also enforce strict $2.50 max chase beyond entry zone on XAUUSDm
                xau_over_chased = ("XAU" in sym_u) and (
                    (dir_u == "BUY" and mkt_fill > zone_high + 2.50)
                    or (dir_u == "SELL" and mkt_fill < zone_low - 2.50)
                )
                if chase_pct > max_chase_pct or xau_over_chased:
                    reason = (
                        f"Rejected entry chase: live {parsed.symbol} price {mkt_fill:.2f} drifted "
                        f"{chase_dist:.2f} ({chase_pct:.2f}%) outside signal zone [{zone_low:.2f}, {zone_high:.2f}] "
                        f"(limit {max_chase_pct:.2f}% / $2.50 XAU)."
                    )
                    self.stats["ignored_non_signal"] += 1
                    rec = self._journal(
                        "rejected_entry_chase",
                        signal=signal_dict,
                        symbol=parsed.symbol,
                        direction=parsed.direction,
                        entry=parsed.entry,
                        live_price=mkt_fill,
                        reject_reason=reason,
                        **base_meta,
                    )
                    self.save_status(
                        listener_running=True,
                        last_event="rejected_entry_chase",
                        last_message_id=message_id,
                        last_error=reason,
                    )
                    return {"action": "REJECTED_ENTRY_CHASE", "processed": True, "record": rec}

            exec_sl = float(parsed.stop_loss) if parsed.stop_loss is not None else None
            used_safety_sl = False
            if exec_sl is None and self.cfg.initial_safety_sl_enabled:
                safety_sl = self._compute_initial_safety_sl(
                    symbol=str(parsed.symbol),
                    direction=str(parsed.direction),
                    volume=float(self.cfg.default_lot),
                )
                if safety_sl is not None:
                    exec_sl = safety_sl
                    used_safety_sl = True

            exec_tp = float(parsed.take_profit) if parsed.take_profit is not None else None
            had_tp_candidates = bool(parsed.take_profits or exec_tp is not None)
            if had_tp_candidates and mkt_fill is not None and mkt_fill > 0:
                exec_tp = self._select_profitable_tp(
                    direction=str(parsed.direction),
                    fill_price=mkt_fill,
                    take_profits=list(parsed.take_profits or []),
                    fallback_tp=exec_tp,
                    min_margin=self._min_tp_profit_margin(str(parsed.symbol), mkt_fill),
                    stop_loss=exec_sl,
                    min_rr=float(self.cfg.min_rr or 1.5),
                )
                if exec_tp is None and exec_sl is not None:
                    sl_dist_chk = abs(mkt_fill - float(exec_sl))
                    reason = (
                        f"TG_REJECTED_LOW_RR: No channel TP meets minimum {self.cfg.min_rr:.1f}R "
                        f"(fill={mkt_fill:.2f}, SL={exec_sl:.2f}, sl_dist={sl_dist_chk:.2f}, TPs={list(parsed.take_profits or [])})."
                    )
                    self.stats["ignored_non_signal"] += 1
                    rec = self._journal(
                        "tg_rejected_low_rr",
                        signal=signal_dict,
                        symbol=parsed.symbol,
                        direction=parsed.direction,
                        entry=mkt_fill,
                        stop_loss=exec_sl,
                        take_profit=None,
                        reject_reason=reason,
                        **base_meta,
                    )
                    self.save_status(
                        listener_running=True,
                        last_event="tg_rejected_low_rr",
                        last_message_id=message_id,
                        last_error=reason,
                    )
                    return {"action": "TG_REJECTED_LOW_RR", "processed": True, "record": rec}

            context_gate = self._evaluate_pre_exec_context_gate(
                mt5_h=mt5_h,
                symbol=str(parsed.symbol),
                direction=str(parsed.direction),
                fill_price=mkt_fill,
                stop_loss=exec_sl,
                message_id=message_id,
            )
            if context_gate.get("blocks_execution") is True:
                reason = "TG_BLOCKED_OPPOSITE_CONTEXT: " + "; ".join(context_gate.get("block_reasons") or ["Opposite-reversal risk detected"])
                rec = self._journal(
                    "tg_blocked_opposite_context",
                    signal=signal_dict,
                    symbol=parsed.symbol,
                    direction=parsed.direction,
                    entry=mkt_fill or parsed.entry,
                    stop_loss=exec_sl,
                    take_profit=exec_tp,
                    reject_reason=reason,
                    pre_exec_context_gate=context_gate,
                    **base_meta,
                )
                self.save_status(
                    listener_running=True,
                    last_event="tg_blocked_opposite_context",
                    last_message_id=message_id,
                    last_signal=signal_dict,
                    last_error=reason,
                )
                return {
                    "action": "TG_BLOCKED_OPPOSITE_CONTEXT",
                    "processed": True,
                    "signal": signal_dict,
                    "context_gate": context_gate,
                    "record": rec,
                }

            exec_res = executor.execute(
                action=str(parsed.direction),
                symbol=str(parsed.symbol),
                volume=float(self.cfg.default_lot),
                stop_loss=exec_sl,
                take_profit=exec_tp,
                comment=str(self.cfg.order_comment),
                magic_number=int(self.cfg.magic_number),
            )
            exec_dict = exec_res.to_dict() if hasattr(exec_res, "to_dict") else dict(exec_res)
            ok = bool(exec_dict.get("success", False))
            if ok:
                self.stats["demo_executed"] += 1
                ev_type = "demo_executed"
                tracked["ticket"] = exec_dict.get("ticket")
                tracked["stop_loss"] = exec_sl
                tracked["take_profit"] = exec_tp
                tracked["initial_safety_sl"] = used_safety_sl
                tracked["awaiting_signal_sl"] = bool(parsed.stop_loss is None)
                self._active_by_msg[str(message_id)] = tracked
                self._active_by_symbol[str(parsed.symbol)] = tracked
                self._save_state()
            else:
                self.stats["execution_failed"] += 1
                ev_type = "execution_failed"
            rec = self._journal(
                ev_type,
                signal=signal_dict,
                symbol=parsed.symbol,
                direction=parsed.direction,
                entry=exec_dict.get("entry_price") or parsed.entry,
                stop_loss=exec_sl,
                take_profit=exec_tp,
                initial_safety_sl=used_safety_sl,
                volume=float(self.cfg.default_lot),
                pre_exec_context_gate=context_gate,
                execution=exec_dict,
                **base_meta,
            )
            self.save_status(
                listener_running=True,
                last_event=ev_type,
                last_message_id=message_id,
                last_signal=signal_dict,
                last_execution=exec_dict,
            )
            return {
                "action": ev_type.upper(),
                "processed": True,
                "signal": signal_dict,
                "execution": exec_dict,
                "record": rec,
            }
        except Exception as exc:
            self.stats["execution_failed"] += 1
            err_msg = f"{type(exc).__name__}: {exc}"
            rec = self._journal(
                "execution_failed",
                signal=signal_dict,
                symbol=parsed.symbol,
                direction=parsed.direction,
                error=err_msg,
                **base_meta,
            )
            self.save_status(
                listener_running=True,
                last_event="execution_failed",
                last_message_id=message_id,
                last_error=err_msg,
            )
            return {
                "action": "EXECUTION_FAILED",
                "processed": True,
                "signal": signal_dict,
                "error": err_msg,
                "record": rec,
            }


# ============================================================
# TELETHON READ-ONLY USER-SESSION CLIENT WRAPPER
# ============================================================

def _import_telethon():
    try:
        from telethon import TelegramClient, events  # type: ignore
        return TelegramClient, events
    except ImportError as exc:
        raise RuntimeError(
            "Telethon is not installed in this Python environment. "
            "Install it with: py -m pip install telethon"
        ) from exc


class TelethonSignalListener:
    """Read-only Telethon user-session listener bound to ONE target chat."""

    def __init__(self, config: TelegramListenerConfig) -> None:
        self.cfg = config
        self.processor = TelegramSignalProcessor(config)

    def _validate_credentials(self) -> None:
        if not self.cfg.api_id or not self.cfg.api_hash:
            raise ValueError(
                "Missing Telegram API credentials. Set NOUFAL_TG_API_ID and NOUFAL_TG_API_HASH "
                "(from https://my.telegram.org) or pass --api-id and --api-hash."
            )

    async def list_dialogs(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Read-only listing of user's Telegram groups/channels to find exact Chat ID & title."""
        self._validate_credentials()
        TelegramClient, _ = _import_telethon()
        session_str = str(self.cfg.session_path)
        rows: List[Dict[str, Any]] = []
        async with TelegramClient(session_str, self.cfg.api_id, self.cfg.api_hash) as client:
            async for dialog in client.iter_dialogs(limit=limit):
                if dialog.is_group or dialog.is_channel:
                    kind = "CHANNEL" if dialog.is_channel and not dialog.is_group else "GROUP"
                    rows.append(
                        {
                            "chat_id": int(dialog.id),
                            "kind": kind,
                            "title": str(dialog.name or ""),
                        }
                    )
        return rows

    async def run_forever(self) -> None:
        """Connect read-only user session and listen ONLY to the single configured target chat."""
        self._validate_credentials()
        target_user = (self.cfg.target_chat_username or "").strip().lstrip("@")
        if normalize_telegram_chat_id(self.cfg.target_chat_id) is None and not target_user:
            raise ValueError(
                "Refusing to start without an explicit target_chat_username or target_chat_id. "
                "Set --chat-username @XAUUSDGOLDMASTER64 or --chat-id."
            )
        if self.cfg.demo_only is not True:
            raise ValueError("Refusing to start: demo_only must remain strictly True.")

        TelegramClient, events = _import_telethon()
        session_str = str(self.cfg.session_path)

        # Reset startup cutoff right before connecting so only NEW live messages are processed
        self.processor.started_at_utc = _now_utc()

        async with TelegramClient(session_str, self.cfg.api_id, self.cfg.api_hash) as client:
            # Resolve exact target entity by chat_id or @username and lock numeric peer ID
            lookup = int(self.cfg.target_chat_id) if self.cfg.target_chat_id is not None else target_user
            entity = await client.get_entity(lookup)
            resolved_id = int(getattr(entity, "id"))
            # Use Telethon's marked peer ID when available (e.g. -100<id> for channels/supergroups)
            try:
                from telethon import utils as tg_utils  # type: ignore
                resolved_id = int(tg_utils.get_peer_id(entity))
            except Exception:
                pass
            resolved_username = str(getattr(entity, "username", None) or "").lstrip("@")
            resolved_title = str(
                getattr(entity, "title", None)
                or resolved_username
                or ""
            )

            if target_user and resolved_username.casefold() != target_user.casefold():
                raise RuntimeError(
                    f"Target chat username mismatch: expected @{target_user}, got @{resolved_username or '(none)'}."
                )
            if self.cfg.target_chat_title:
                if resolved_title.strip().casefold() != self.cfg.target_chat_title.strip().casefold():
                    raise RuntimeError(
                        f"Target chat title mismatch for @{resolved_username or resolved_id}: "
                        f"expected {self.cfg.target_chat_title!r}, got {resolved_title!r}."
                    )

            # Lock resolved numeric ID into config so every incoming message is double-checked
            self.cfg.target_chat_id = resolved_id
            if resolved_username:
                self.cfg.target_chat_username = resolved_username

            print("=" * 68)
            print("NOUFAL ISOLATED TELEGRAM SIGNAL LISTENER (READ-ONLY USER SESSION)")
            print("=" * 68)
            print(f"Target username   : @{resolved_username or '(none)'}")
            print(f"Target chat ID    : {resolved_id}")
            print(f"Target chat title : {resolved_title or '(untitled)'}")
            print("All other chats   : STRICTLY IGNORED")
            print(f"Live cutoff (UTC) : {self.processor.started_at_utc.isoformat()}")
            print(f"Mode              : {'DRY-RUN (no MT5 orders sent)' if self.cfg.dry_run else 'DEMO AUTO-EXECUTION (DEMO_ONLY=True)'}")
            print(f"Attribution       : magic={self.cfg.magic_number} | comment={self.cfg.order_comment}")
            print(f"Allowed symbols   : {', '.join(self.cfg.allowed_symbols)}")
            print(f"Journal           : {self.cfg.journal_file}")
            print("Press Ctrl+C to stop.")
            print("=" * 68)

            self.processor.save_status(
                listener_running=True,
                target_chat_id=resolved_id,
                target_chat_username=resolved_username or self.cfg.target_chat_username,
                target_chat_title=resolved_title or self.cfg.target_chat_title,
                last_error=None,
            )

            async def _dispatch_event(event: Any, *, is_edit: bool) -> None:
                msg = getattr(event, "message", None)
                if msg is None:
                    return
                text = str(getattr(msg, "message", "") or getattr(event, "raw_text", "") or "")
                chat = await event.get_chat()
                chat_title = str(getattr(chat, "title", None) or "")
                chat_username = str(getattr(chat, "username", None) or "").lstrip("@")
                reply_id = getattr(msg, "reply_to_msg_id", None)
                outcome = self.processor.process_message(
                    chat_id=event.chat_id,
                    chat_title=chat_title,
                    chat_username=chat_username,
                    message_id=msg.id,
                    message_date=msg.date,
                    text=text,
                    reply_to_msg_id=reply_id,
                    is_edit=is_edit,
                )
                action = outcome.get("action")
                if action in {
                    "DRY_RUN_PLANNED",
                    "DRY_RUN_PARTIAL_SIGNAL",
                    "DRY_RUN_SLTP_MODIFY",
                    "DEMO_EXECUTED",
                    "DEMO_SLTP_MODIFIED",
                    "EXECUTION_FAILED",
                    "SLTP_MODIFY_FAILED",
                }:
                    rec = outcome.get("record") or {}
                    print(
                        f"[TG_SIGNAL] {action} | msg={msg.id} | {rec.get('symbol')} {rec.get('direction')} "
                        f"entry={rec.get('entry')} SL={rec.get('stop_loss')} TP={rec.get('take_profit')} "
                        f"| magic={self.cfg.magic_number} comment={self.cfg.order_comment}"
                    )
                elif action == "IGNORED_NON_SIGNAL":
                    rec = outcome.get("record") or {}
                    print(f"[TG_SIGNAL] IGNORED msg={msg.id}: {rec.get('reject_reason')}")

            @client.on(events.NewMessage(chats=[resolved_id]))
            async def _on_new_message(event: Any) -> None:
                await _dispatch_event(event, is_edit=False)

            @client.on(events.MessageEdited(chats=[resolved_id]))
            async def _on_edited_message(event: Any) -> None:
                await _dispatch_event(event, is_edit=True)

            try:
                await client.run_until_disconnected()
            finally:
                self.processor.save_status(listener_running=False)
