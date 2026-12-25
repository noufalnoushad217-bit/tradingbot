"""
NOUFAL'S EXECUTION ENGINE
==========================

ROLE:
    Trading execution department.

FLOW:
    CEO Manager
        ↓
    Execution Engine
        ↓
    MT5
        ↓
    Broker

IMPORTANT:
    - This module does NOT generate trading signals.
    - It does NOT override the CEO Manager.
    - It only executes an already-approved decision.
    - Demo trading is the intended first stage.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict, field
from typing import Optional, Dict, Any

import math


# ============================================================
# CONFIGURATION
# ============================================================

@dataclass
class ExecutionConfig:

    # Demo safety
    demo_only: bool = True

    # Default trading settings
    default_lot: float = 0.01

    deviation_points: int = 30

    magic_number: int = 270001

    order_comment: str = "Noufal_AI_Manager"

    # Risk settings (reserved for compatibility; not currently enforced inside execute())
    max_sl_distance_percent: float = 0.02
    max_tp_distance_percent: float = 0.05

    # Execution retry settings (reserved for compatibility; execute() intentionally
    # avoids blind order retries on uncertain broker outcomes to prevent duplicate
    # orders, and only retries explicit TRADE_RETCODE_INVALID_FILL rejections)
    order_retry_count: int = 2
    retry_delay_seconds: float = 0.5

    # Open-position protection (uses recorded/initial SL distance when available;
    # falls back to TP distance / tp_r_multiple after restarts past breakeven)
    position_protection_enabled: bool = True
    breakeven_trigger_r: float = 0.5
    trailing_start_r: float = 1.0
    trailing_gap_r: float = 0.5
    tp_r_multiple: float = 2.0
    breakeven_buffer_points: int = 5
    # Optional per-symbol protection overrides (e.g. Option A SR_SHIFT or Setup 4)
    symbol_protection_overrides: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    # Optional tuple of magic numbers managed by manage_open_positions()
    # (e.g. Setup 4 manages both 270002 SR_SHIFT and 270003 EMA_PULL12).
    # Empty tuple defaults to (magic_number,).
    managed_magic_numbers: tuple = ()


# ============================================================
# EXECUTION RESULT
# ============================================================

@dataclass
class ExecutionResult:

    status: str

    success: bool

    action: str

    symbol: str

    volume: float

    entry_price: Optional[float] = None

    stop_loss: Optional[float] = None

    take_profit: Optional[float] = None

    ticket: Optional[int] = None

    retcode: Optional[int] = None

    message: str = ""

    broker_comment: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ============================================================
# EXECUTION ENGINE
# ============================================================

class ExecutionEngine:

    def __init__(
        self,
        config: Optional[ExecutionConfig] = None
    ):

        self.cfg = config or ExecutionConfig()

        self.mt5 = None
        self.connected = False
        self._initial_risk_by_ticket: Dict[int, float] = {}

    def _sanitize_order_comment(self, comment: Optional[str]) -> str:
        """Return an MT5-safe ASCII order comment (max 31 chars)."""
        raw = comment if comment else self.cfg.order_comment
        text = "".join(
            ch for ch in str(raw or "")
            if ch.isascii() and (ch.isalnum() or ch in "_-.:")
        )
        if not text:
            text = "".join(
                ch for ch in str(self.cfg.order_comment or "Noufal_AI_Manager")
                if ch.isascii() and (ch.isalnum() or ch in "_-.:")
            ) or "Noufal_AI_Manager"
        return text[:31]

    @staticmethod
    def _parse_finite_float(value: Any) -> Optional[float]:
        if value is None or isinstance(value, bool):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return number if math.isfinite(number) else None

    # --------------------------------------------------------
    # MT5 IMPORT
    # --------------------------------------------------------

    def _load_mt5(self) -> bool:

        try:

            import MetaTrader5 as mt5

            self.mt5 = mt5

            return True

        except ImportError:

            self.mt5 = None

            return False

    # --------------------------------------------------------
    # CONNECT MT5
    # --------------------------------------------------------

    def connect(self) -> bool:

        if self.mt5 is None:

            if not self._load_mt5():

                self.connected = False

                return False

        try:

            if not self.mt5.initialize():

                self.connected = False

                return False

            terminal = self.mt5.terminal_info()

            if terminal is None:

                try:
                    self.mt5.shutdown()
                except Exception:
                    pass

                self.connected = False

                return False

            self.connected = True

            return True

        except Exception:

            self.connected = False

            return False

    # --------------------------------------------------------
    # DISCONNECT
    # --------------------------------------------------------

    def disconnect(self) -> None:

        try:

            if self.mt5 is not None:

                self.mt5.shutdown()

        except Exception:

            pass

        self.connected = False

    # --------------------------------------------------------
    # SYMBOL VALIDATION
    # --------------------------------------------------------

    def validate_symbol(
        self,
        symbol: str
    ) -> bool:

        if not self.connected:

            return False

        try:

            info = self.mt5.symbol_info(symbol)

            if info is None:

                return False

            if not info.visible:

                if not self.mt5.symbol_select(
                    symbol,
                    True
                ):
                    return False

            return True

        except Exception:

            return False

    # --------------------------------------------------------
    # PRICE NORMALIZATION
    # --------------------------------------------------------

    def normalize_price(
        self,
        symbol: str,
        price: float
    ) -> float:

        parsed_price = self._parse_finite_float(price)
        if parsed_price is None or parsed_price <= 0:
            raise ValueError(f"Price must be a finite positive number; received {price!r}.")

        info = self.mt5.symbol_info(symbol) if self.mt5 is not None else None

        if info is None:

            return parsed_price

        digits = int(
            getattr(
                info,
                "digits",
                2
            ) or 2
        )

        tick_size = self._parse_finite_float(
            getattr(
                info,
                "trade_tick_size",
                0.0
            )
        ) or 0.0

        normalized = parsed_price

        if tick_size > 0:

            normalized = round(
                normalized / tick_size
            ) * tick_size

        return round(
            normalized,
            digits
        )

    # --------------------------------------------------------
    # VOLUME NORMALIZATION
    # --------------------------------------------------------

    def normalize_volume(
        self,
        symbol: str,
        volume: float
    ) -> float:

        parsed_volume = self._parse_finite_float(volume)
        if parsed_volume is None or parsed_volume <= 0:
            raise ValueError(f"Volume must be a finite positive number; received {volume!r}.")

        info = self.mt5.symbol_info(symbol) if self.mt5 is not None else None

        if info is None:

            return round(parsed_volume, 8)

        minimum = self._parse_finite_float(
            getattr(
                info,
                "volume_min",
                0.01
            )
        )
        if minimum is None or minimum <= 0:
            minimum = 0.01

        maximum = self._parse_finite_float(
            getattr(
                info,
                "volume_max",
                parsed_volume
            )
        )
        if maximum is None or maximum < minimum:
            maximum = max(minimum, parsed_volume)

        step = self._parse_finite_float(
            getattr(
                info,
                "volume_step",
                0.01
            )
        ) or 0.0

        clamped = max(
            minimum,
            min(maximum, parsed_volume)
        )

        if step > 0:

            clamped = (
                math.floor(
                    clamped / step
                    + 1e-9
                )
                * step
            )
            if clamped < minimum:
                clamped = (
                    math.ceil(
                        minimum / step
                        - 1e-9
                    )
                    * step
                )
            clamped = min(maximum, clamped)

        return round(
            clamped,
            8
        )

    # --------------------------------------------------------
    # CURRENT TICK
    # --------------------------------------------------------

    def get_tick(
        self,
        symbol: str
    ):

        if not self.connected:

            return None

        try:

            return self.mt5.symbol_info_tick(
                symbol
            )

        except Exception:

            return None

    # --------------------------------------------------------
    # OPEN POSITION CHECK
    # --------------------------------------------------------

    def has_open_position(
        self,
        symbol: str,
        magic_number: Optional[int] = None,
    ) -> bool:

        if not self.connected:
            raise RuntimeError("MT5 is not connected; open-position status is unknown.")

        positions = self.mt5.positions_get(symbol=symbol)
        if positions is None:
            # Fail closed: a failed position query must never be treated as no position.
            raise RuntimeError(
                f"MT5 could not verify open positions for {symbol}: {self.mt5.last_error()}"
            )

        target_magic = int(self.cfg.magic_number if magic_number is None else magic_number)
        for position in positions:
            if int(getattr(position, "magic", 0) or 0) == target_magic:
                return True

        return False

    # --------------------------------------------------------
    # ORDER REQUEST
    # --------------------------------------------------------

    def execute(
        self,
        action: str,
        symbol: str,
        volume: Optional[float] = None,
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None,
        comment: Optional[str] = None,
        magic_number: Optional[int] = None,
    ) -> ExecutionResult:

        action = str(action).upper()
        # Optional per-order source tag (e.g. "NOUFAL_SR_SHIFT_R19B" / "NOUFAL_EMA_12_200_R2M")
        # and per-order magic number. Falls back to cfg defaults for backwards compatibility.
        order_comment = self._sanitize_order_comment(comment)
        order_magic = int(self.cfg.magic_number if magic_number is None else magic_number)

        # ----------------------------------------------------
        # BASIC VALIDATION
        # ----------------------------------------------------

        if action not in {
            "BUY",
            "SELL"
        }:

            return ExecutionResult(
                status="REJECTED",
                success=False,
                action=action,
                symbol=symbol,
                volume=0.0,
                message="Invalid action."
            )

        raw_volume = (
            self.cfg.default_lot
            if volume is None
            else volume
        )
        parsed_volume = self._parse_finite_float(raw_volume)
        if parsed_volume is None or parsed_volume <= 0:
            return ExecutionResult(
                status="INVALID_VOLUME",
                success=False,
                action=action,
                symbol=symbol,
                volume=0.0,
                message="Volume must be a finite positive number."
            )
        volume = parsed_volume

        # ----------------------------------------------------
        # MT5 CONNECTION
        # ----------------------------------------------------

        if not self.connected:

            if not self.connect():

                return ExecutionResult(
                    status="MT5_NOT_CONNECTED",
                    success=False,
                    action=action,
                    symbol=symbol,
                    volume=volume,
                    message=(
                        "MT5 connection failed. "
                        "No order was sent."
                    )
                )

        # ----------------------------------------------------
        # SYMBOL
        # ----------------------------------------------------

        if not self.validate_symbol(symbol):

            return ExecutionResult(
                status="INVALID_SYMBOL",
                success=False,
                action=action,
                symbol=symbol,
                volume=volume,
                message="MT5 symbol validation failed."
            )

        # ----------------------------------------------------
        # EXISTING POSITION
        # ----------------------------------------------------

        try:
            position_exists = self.has_open_position(symbol, magic_number=order_magic)
        except Exception as exc:
            return ExecutionResult(
                status="POSITION_CHECK_FAILED",
                success=False,
                action=action,
                symbol=symbol,
                volume=volume,
                message=(
                    "Could not verify existing positions; order blocked for safety. "
                    f"Details: {exc}"
                ),
            )

        if position_exists:
            return ExecutionResult(
                status="POSITION_EXISTS",
                success=False,
                action=action,
                symbol=symbol,
                volume=volume,
                message="Existing Noufal Manager position found.",
            )

        # ----------------------------------------------------
        # TICK
        # ----------------------------------------------------

        tick = self.get_tick(symbol)

        if tick is None:

            return ExecutionResult(
                status="NO_TICK",
                success=False,
                action=action,
                symbol=symbol,
                volume=volume,
                message="Unable to obtain current MT5 tick."
            )

        if action == "BUY":

            raw_price = getattr(tick, "ask", None)

        else:

            raw_price = getattr(tick, "bid", None)

        parsed_price = self._parse_finite_float(raw_price)
        if parsed_price is None or parsed_price <= 0:

            return ExecutionResult(
                status="NO_TICK",
                success=False,
                action=action,
                symbol=symbol,
                volume=volume,
                message="Current MT5 tick price is invalid."
            )

        try:
            price = self.normalize_price(
                symbol,
                parsed_price
            )
        except ValueError as exc:
            return ExecutionResult(
                status="INVALID_PRICE",
                success=False,
                action=action,
                symbol=symbol,
                volume=volume,
                message=str(exc)
            )

        # ----------------------------------------------------
        # VOLUME
        # ----------------------------------------------------

        try:
            volume = self.normalize_volume(
                symbol,
                volume
            )
        except ValueError as exc:
            return ExecutionResult(
                status="INVALID_VOLUME",
                success=False,
                action=action,
                symbol=symbol,
                volume=0.0,
                entry_price=price,
                message=str(exc)
            )

        # ----------------------------------------------------
        # SL / TP
        # ----------------------------------------------------

        if stop_loss is not None:

            parsed_sl = self._parse_finite_float(stop_loss)
            if parsed_sl is None or parsed_sl <= 0:
                return ExecutionResult(
                    status="INVALID_SL_TP",
                    success=False,
                    action=action,
                    symbol=symbol,
                    volume=volume,
                    entry_price=price,
                    message="Stop loss must be a finite positive number."
                )

            stop_loss = self.normalize_price(
                symbol,
                parsed_sl
            )

        if take_profit is not None:

            parsed_tp = self._parse_finite_float(take_profit)
            if parsed_tp is None or parsed_tp <= 0:
                return ExecutionResult(
                    status="INVALID_SL_TP",
                    success=False,
                    action=action,
                    symbol=symbol,
                    volume=volume,
                    entry_price=price,
                    stop_loss=stop_loss,
                    message="Take profit must be a finite positive number."
                )

            take_profit = self.normalize_price(
                symbol,
                parsed_tp
            )

        # Validate SL / TP orientation relative to entry price.
        if action == "BUY":
            if stop_loss is not None and not (stop_loss < price):
                return ExecutionResult(
                    status="INVALID_SL_TP",
                    success=False,
                    action=action,
                    symbol=symbol,
                    volume=volume,
                    entry_price=price,
                    stop_loss=stop_loss,
                    take_profit=take_profit,
                    message="BUY stop loss must be below entry price."
                )
            if take_profit is not None and not (take_profit > price):
                return ExecutionResult(
                    status="INVALID_SL_TP",
                    success=False,
                    action=action,
                    symbol=symbol,
                    volume=volume,
                    entry_price=price,
                    stop_loss=stop_loss,
                    take_profit=take_profit,
                    message="BUY take profit must be above entry price."
                )
        else:
            if stop_loss is not None and not (stop_loss > price):
                return ExecutionResult(
                    status="INVALID_SL_TP",
                    success=False,
                    action=action,
                    symbol=symbol,
                    volume=volume,
                    entry_price=price,
                    stop_loss=stop_loss,
                    take_profit=take_profit,
                    message="SELL stop loss must be above entry price."
                )
            if take_profit is not None and not (take_profit < price):
                return ExecutionResult(
                    status="INVALID_SL_TP",
                    success=False,
                    action=action,
                    symbol=symbol,
                    volume=volume,
                    entry_price=price,
                    stop_loss=stop_loss,
                    take_profit=take_profit,
                    message="SELL take profit must be below entry price."
                )

        # ----------------------------------------------------
        # HARD DEMO-ONLY SAFETY
        # Live and contest accounts are both blocked. Unknown account mode
        # also fails closed. This check is immediately before order creation.
        demo_allowed, demo_reason = self._demo_account_status()

        if not demo_allowed:
            return ExecutionResult(
                status="DEMO_ACCOUNT_BLOCKED",
                success=False,
                action=action,
                symbol=symbol,
                volume=volume,
                message=demo_reason,
            )

        # ORDER TYPE
        # ----------------------------------------------------

        if action == "BUY":

            order_type = self.mt5.ORDER_TYPE_BUY

        else:

            order_type = self.mt5.ORDER_TYPE_SELL

        # ----------------------------------------------------
        # REQUEST
        # ----------------------------------------------------

        filling_modes = []
        info = self.mt5.symbol_info(symbol)
        filling = int(getattr(info, "filling_mode", 0) or 0) if info is not None else 0
        fill_fok = int(getattr(self.mt5, "ORDER_FILLING_FOK", 0))
        fill_ioc = int(getattr(self.mt5, "ORDER_FILLING_IOC", 1))
        fill_return = int(getattr(self.mt5, "ORDER_FILLING_RETURN", 2))
        # SYMBOL_FILLING_* bits: FOK=1, IOC=2, RETURN=4
        if filling & 1:
            filling_modes.append(fill_fok)
        if filling & 2:
            filling_modes.append(fill_ioc)
        if filling & 4:
            filling_modes.append(fill_return)
        if not filling_modes:
            filling_modes = [fill_ioc, fill_fok, fill_return]

        last_exception = None
        result = None
        invalid_fill = int(getattr(self.mt5, "TRADE_RETCODE_INVALID_FILL", 10030))
        for filling_mode in filling_modes:
            request = {
                "action": self.mt5.TRADE_ACTION_DEAL,
                "symbol": symbol,
                "volume": volume,
                "type": order_type,
                "price": price,
                "sl": float(stop_loss) if stop_loss is not None else 0.0,
                "tp": float(take_profit) if take_profit is not None else 0.0,
                "deviation": self.cfg.deviation_points,
                "magic": order_magic,
                "comment": order_comment,
                "type_time": self.mt5.ORDER_TIME_GTC,
                "type_filling": filling_mode,
            }
            try:
                result = self.mt5.order_send(request)
            except Exception as exc:
                # An exception can leave the broker outcome uncertain. Do not resend
                # the same market order with another filling mode automatically.
                last_exception = exc
                result = None
                break

            if result is None:
                # No response does not prove that the broker did not receive the order.
                # Fail closed rather than risking a duplicate entry.
                break

            if int(getattr(result, "retcode", -1)) == invalid_fill:
                # An explicit INVALID_FILL rejection is safe to retry with another mode.
                continue

            break

        if result is None and last_exception is not None:
            return ExecutionResult(
                status="ORDER_EXCEPTION",
                success=False,
                action=action,
                symbol=symbol,
                volume=volume,
                entry_price=price,
                stop_loss=stop_loss,
                take_profit=take_profit,
                message=str(last_exception)
            )

        # ----------------------------------------------------
        # RESULT
        # ----------------------------------------------------

        if result is None:

            return ExecutionResult(
                status="ORDER_FAILED",
                success=False,
                action=action,
                symbol=symbol,
                volume=volume,
                entry_price=price,
                stop_loss=stop_loss,
                take_profit=take_profit,
                message="MT5 returned no order result."
            )

        retcode = int(
            getattr(
                result,
                "retcode",
                -1
            )
        )

        success_codes = {
            getattr(
                self.mt5,
                "TRADE_RETCODE_DONE",
                10009
            ),
            getattr(
                self.mt5,
                "TRADE_RETCODE_PLACED",
                10008
            ),
            getattr(
                self.mt5,
                "TRADE_RETCODE_DONE_PARTIAL",
                10010
            ),
        }

        success = retcode in success_codes

        ticket = getattr(
            result,
            "order",
            None
        )

        if not ticket:

            deal_ticket = getattr(
                result,
                "deal",
                None
            )
            if deal_ticket:
                ticket = deal_ticket

        if success and ticket and stop_loss is not None:
            initial_risk = abs(price - stop_loss)
            if initial_risk > 0:
                self._initial_risk_by_ticket[int(ticket)] = initial_risk

        comment = getattr(
            result,
            "comment",
            ""
        )

        return ExecutionResult(
            status=(
                "EXECUTED"
                if success
                else "REJECTED"
            ),

            success=success,

            action=action,

            symbol=symbol,

            volume=volume,

            entry_price=price,

            stop_loss=stop_loss,

            take_profit=take_profit,

            ticket=(
                int(ticket)
                if ticket is not None
                else None
            ),

            retcode=retcode,

            message=(
                "MT5 order executed successfully."
                if success
                else f"MT5 order rejected: {comment}"
            ),

            broker_comment=comment
        )


    # --------------------------------------------------------
    # POSITION PROTECTION: COST-TO-COST + R-BASED TRAILING SL
    # Call manage_open_positions() periodically from the runner.
    # --------------------------------------------------------

    def _demo_account_status(self):
        """Return (allowed, reason); only a positively verified MT5 DEMO is allowed."""
        if getattr(self.cfg, "demo_only", None) is not True:
            return False, "Blocked: demo_only must be exactly True."

        if self.mt5 is None or not self.connected:
            return False, "Blocked: MT5 connection is not verified."

        try:
            demo_constant = getattr(
                self.mt5,
                "ACCOUNT_TRADE_MODE_DEMO",
                None,
            )
            if demo_constant is None:
                return False, "Blocked: MT5 DEMO account constant is unavailable."

            account = self.mt5.account_info()
            if account is None:
                return False, "Blocked: MT5 account information is unavailable."

            actual_mode = getattr(account, "trade_mode", None)
            if actual_mode is None or int(actual_mode) != int(demo_constant):
                return False, (
                    "Blocked: only an explicitly verified MT5 DEMO account "
                    "is permitted. Live, Contest, and unknown account types "
                    "are blocked."
                )

            # Dual-account routing guard (read from manager/demo_accounts_config.json; no hardcoded passwords)
            try:
                import json as _json
                from pathlib import Path as _Path
                cfg_path = _Path(__file__).resolve().parents[1] / "demo_accounts_config.json"
                if cfg_path.is_file():
                    dac = _json.loads(cfg_path.read_text(encoding="utf-8", errors="ignore"))
                    active_login = int(getattr(account, "login", 0) or 0)
                    legacy_cfg = dac.get("account_a_legacy_readonly") or {}
                    primary_cfg = dac.get("account_b_primary_target") or {}
                    legacy_login = int(legacy_cfg.get("login", 0) or 0)
                    primary_login = int(primary_cfg.get("login", 0) or 0)
                    if legacy_login and active_login == legacy_login and not bool(legacy_cfg.get("allow_execution", False)):
                        return False, (
                            f"Blocked: MT5 account {active_login} is configured as LEGACY_READ_ONLY_MONITOR "
                            "(no new trades, modifications, or closes permitted)."
                        )
                    if primary_login and active_login != primary_login:
                        return False, (
                            f"Blocked: Active MT5 login {active_login} does not match primary demo target "
                            f"{primary_login}."
                        )
            except Exception:
                pass

            tinfo = self.mt5.terminal_info() if hasattr(self.mt5, "terminal_info") else None
            if tinfo is not None and not bool(getattr(tinfo, "trade_allowed", True)):
                return False, "Blocked: MT5 terminal Algo Trading is OFF (enable Algo Trading in MT5)."

            return True, f"Verified MT5 DEMO account ({getattr(account, 'login', 'unknown')})."

        except Exception as exc:
            return False, (
                "Blocked: MT5 DEMO account verification failed: "
                f"{type(exc).__name__}: {exc}"
            )

    def _demo_account_allowed(self) -> bool:
        """Compatibility wrapper used by position-protection checks."""
        allowed, _reason = self._demo_account_status()
        return allowed

    def manage_open_positions(self) -> Dict[str, Any]:
        """
        Manage this engine's open positions only.
        - At +0.5R: move SL to cost-aware breakeven.
        - From +1R: trail SL forward in R increments.
        Never loosens an existing SL and never changes TP.
        This must be called periodically by the bot's running loop.
        """
        summary = {"success": True, "managed": 0, "modified": 0, "skipped": 0, "errors": []}

        if not self.connected and not self.connect():
            summary["success"] = False
            summary["errors"].append("MT5 connection unavailable.")
            return summary

        if not self.cfg.position_protection_enabled:
            summary["message"] = "Position protection disabled in config."
            return summary

        if not self._demo_account_allowed():
            summary["success"] = False
            summary["errors"].append("Demo-only protection blocked: account mode could not be verified as demo.")
            return summary

        try:
            positions = self.mt5.positions_get()
        except Exception as exc:
            summary["success"] = False
            summary["errors"].append(f"positions_get failed: {exc}")
            return summary

        if positions is None:
            summary["success"] = False
            summary["errors"].append("MT5 did not return position data.")
            return summary

        configured_magics = getattr(self.cfg, "managed_magic_numbers", None) or ()
        managed_magics = (
            {int(m) for m in configured_magics}
            if configured_magics
            else {int(self.cfg.magic_number)}
        )

        for position in positions:
            pos_magic = int(getattr(position, "magic", 0) or 0)
            if pos_magic not in managed_magics:
                continue

            summary["managed"] += 1
            symbol = str(getattr(position, "symbol", ""))
            overrides = getattr(self.cfg, "symbol_protection_overrides", None) or {}
            sym_override = (
                overrides.get(symbol)
                or overrides.get(symbol.upper())
                or {}
            )
            if sym_override.get("enabled") is False:
                summary["skipped"] += 1
                continue
            be_trigger_r = float(
                sym_override.get("breakeven_trigger_r", self.cfg.breakeven_trigger_r)
            )
            min_hold_minutes = float(sym_override.get("min_hold_minutes", 0.0) or 0.0)
            be_buffer_atr_mult = float(
                sym_override.get("breakeven_buffer_atr_mult", 0.0) or 0.0
            )
            trailing_enabled = bool(sym_override.get("trailing_enabled", True))
            trailing_start_r = float(
                sym_override.get("trailing_start_r", self.cfg.trailing_start_r)
            )
            trailing_gap_r = float(
                sym_override.get("trailing_gap_r", self.cfg.trailing_gap_r)
            )
            tp_r_mult_cfg = float(
                sym_override.get("tp_r_multiple", self.cfg.tp_r_multiple)
            )
            try:
                info = self.mt5.symbol_info(symbol)
                tick = self.mt5.symbol_info_tick(symbol)
                if info is None or tick is None:
                    summary["skipped"] += 1
                    continue

                entry = float(position.price_open)
                current_sl = float(getattr(position, "sl", 0.0) or 0.0)
                current_tp = float(getattr(position, "tp", 0.0) or 0.0)
                if entry <= 0:
                    summary["skipped"] += 1
                    continue

                pos_type = int(position.type)
                buy_type = int(getattr(self.mt5, "POSITION_TYPE_BUY", 0))
                sell_type = int(getattr(self.mt5, "POSITION_TYPE_SELL", 1))
                if pos_type == buy_type:
                    is_buy = True
                    market_price = float(tick.bid)  # executable close price for BUY
                    favorable_move = market_price - entry
                    tp_distance = (current_tp - entry) if current_tp > 0 else 0.0
                    initial_sl_distance = (entry - current_sl) if (current_sl > 0 and current_sl < entry) else 0.0
                elif pos_type == sell_type:
                    is_buy = False
                    market_price = float(tick.ask)  # executable close price for SELL
                    favorable_move = entry - market_price
                    tp_distance = (entry - current_tp) if current_tp > 0 else 0.0
                    initial_sl_distance = (current_sl - entry) if (current_sl > 0 and current_sl > entry) else 0.0
                else:
                    summary["skipped"] += 1
                    continue

                ticket_id = int(position.ticket)
                risk_distance = self._initial_risk_by_ticket.get(ticket_id, 0.0)
                if risk_distance <= 0 and initial_sl_distance > 0:
                    risk_distance = initial_sl_distance
                    self._initial_risk_by_ticket[ticket_id] = risk_distance
                if risk_distance <= 0 and tp_distance > 0:
                    tp_r_multiple = max(tp_r_mult_cfg, 0.01)
                    risk_distance = tp_distance / tp_r_multiple
                if risk_distance <= 0:
                    summary["skipped"] += 1
                    continue

                profit_r = favorable_move / risk_distance
                point = float(getattr(info, "point", 0.0) or 0.0)
                buffer_price = max(0, int(self.cfg.breakeven_buffer_points)) * point

                # Optional M5 ATR buffer for breakeven (prevents exact-entry choke-outs)
                if be_buffer_atr_mult > 0.0:
                    atr_buf = 0.0
                    try:
                        tf_m5 = getattr(self.mt5, "TIMEFRAME_M5", None)
                        if tf_m5 is not None:
                            rates = self.mt5.copy_rates_from_pos(symbol, tf_m5, 1, 15)
                            if rates is not None and len(rates) >= 5:
                                trs = []
                                for idx in range(1, len(rates)):
                                    hi = float(rates[idx]["high"])
                                    lo = float(rates[idx]["low"])
                                    pc = float(rates[idx - 1]["close"])
                                    trs.append(max(hi - lo, abs(hi - pc), abs(lo - pc)))
                                if trs:
                                    atr_buf = (sum(trs) / len(trs)) * be_buffer_atr_mult
                    except Exception:
                        atr_buf = 0.0
                    if atr_buf <= 0.0:
                        atr_buf = 0.10 * risk_distance
                    # Cap buffer so BE stays comfortably behind current market price
                    max_safe_buf = max(buffer_price, 0.35 * max(favorable_move, 0.0))
                    buffer_price = max(buffer_price, min(atr_buf, max_safe_buf))

                # Optional minimum hold duration before breakeven arms
                hold_ok = True
                if min_hold_minutes > 0.0:
                    try:
                        pos_time = int(getattr(position, "time", 0) or 0)
                        tick_time = int(getattr(tick, "time", 0) or 0)
                        if pos_time > 0 and tick_time >= pos_time:
                            held_min = (tick_time - pos_time) / 60.0
                            if held_min < min_hold_minutes:
                                hold_ok = False
                    except Exception:
                        pass

                candidate_sl = None
                if profit_r >= be_trigger_r and hold_ok:
                    # Cover a small configurable price/ATR buffer beyond entry
                    candidate_sl = entry + buffer_price if is_buy else entry - buffer_price

                if trailing_enabled and profit_r >= trailing_start_r:
                    # Keep a fraction of the achieved R; advance only, never loosen.
                    gap_r = max(0.01, trailing_gap_r)
                    locked_r = max(0.0, profit_r - gap_r)
                    trailing_sl = (
                        entry + locked_r * risk_distance
                        if is_buy
                        else entry - locked_r * risk_distance
                    )
                    if candidate_sl is None:
                        candidate_sl = trailing_sl
                    elif is_buy:
                        candidate_sl = max(candidate_sl, trailing_sl)
                    else:
                        candidate_sl = min(candidate_sl, trailing_sl)

                if candidate_sl is None:
                    summary["skipped"] += 1
                    continue

                candidate_sl = self.normalize_price(symbol, candidate_sl)

                # Never move an existing SL backwards or make it less protective.
                epsilon = point / 2 if point > 0 else 1e-9
                if current_sl > 0:
                    if is_buy and candidate_sl <= current_sl + epsilon:
                        summary["skipped"] += 1
                        continue
                    if not is_buy and candidate_sl >= current_sl - epsilon:
                        summary["skipped"] += 1
                        continue

                # Respect broker stop/freeze levels relative to current close price.
                stops_level = int(getattr(info, "trade_stops_level", 0) or 0)
                freeze_level = int(getattr(info, "trade_freeze_level", 0) or 0)
                min_distance = max(stops_level, freeze_level) * point
                if is_buy and candidate_sl >= market_price - min_distance:
                    summary["skipped"] += 1
                    continue
                if not is_buy and candidate_sl <= market_price + min_distance:
                    summary["skipped"] += 1
                    continue

                request = {
                    "action": self.mt5.TRADE_ACTION_SLTP,
                    "symbol": symbol,
                    "position": int(position.ticket),
                    "sl": float(candidate_sl),
                    "tp": float(current_tp),
                    "magic": pos_magic,
                    "comment": "Cost-to-Cost/Trailing SL",
                }
                result = self.mt5.order_send(request)
                done_code = int(getattr(self.mt5, "TRADE_RETCODE_DONE", 10009))
                if result is not None and int(getattr(result, "retcode", -1)) == done_code:
                    # Confirm broker-side position reflects the requested SL.
                    refreshed = self.mt5.positions_get(ticket=int(position.ticket))
                    if refreshed:
                        actual_sl = float(getattr(refreshed[0], "sl", 0.0) or 0.0)
                        if abs(actual_sl - candidate_sl) <= max(epsilon, 1e-8):
                            summary["modified"] += 1
                        else:
                            summary["errors"].append(
                                f"{symbol} ticket {position.ticket}: SL change not confirmed."
                            )
                    else:
                        # Position may have closed between order_send and confirmation query.
                        self._initial_risk_by_ticket.pop(ticket_id, None)
                        summary["skipped"] += 1
                else:
                    retcode = getattr(result, "retcode", None) if result is not None else None
                    comment = getattr(result, "comment", "") if result is not None else "No MT5 result"
                    summary["errors"].append(
                        f"{symbol} ticket {position.ticket}: SL update failed ({retcode}) {comment}"
                    )

            except Exception as exc:
                summary["errors"].append(
                    f"{symbol} ticket {getattr(position, 'ticket', '?')}: {exc}"
                )

        # Run Stagnation / Time-Decay Profit-Harvest Guard (rule-based, Account B 473214462 DEMO_ONLY)
        try:
            from manager.modules.stagnation_guard import run_stagnation_guard
            stag_res = run_stagnation_guard(
                mt5_module=self.mt5,
                managed_magics=managed_magics,
            )
            summary["stagnation_guard"] = {
                "checked": stag_res.get("checked", 0),
                "harvested": stag_res.get("harvested", 0),
                "advisories": stag_res.get("advisories", 0),
            }
        except Exception as exc:
            summary["errors"].append(f"stagnation_guard: {exc}")

        if summary["errors"]:
            summary["success"] = False
        return summary


# ============================================================
# SIMPLE HELPER
# ============================================================

def execute_trade(
    action: str,
    symbol: str,
    volume: float = 0.01,
    stop_loss: Optional[float] = None,
    take_profit: Optional[float] = None
) -> Dict[str, Any]:

    engine = ExecutionEngine()

    result = engine.execute(
        action=action,
        symbol=symbol,
        volume=volume,
        stop_loss=stop_loss,
        take_profit=take_profit
    )

    return result.to_dict()


# ============================================================
# DIRECT TEST
# ============================================================

if __name__ == "__main__":

    print("=" * 60)
    print("NOUFAL'S EXECUTION ENGINE")
    print("=" * 60)

    print()
    print("Execution Engine loaded successfully.")
    print("Demo-only mode:", ExecutionConfig().demo_only)
    print()
    print("IMPORTANT:")
    print("This module should receive orders only")
    print("after the CEO Manager gives final approval.")
    print()
    print("Status: READY")