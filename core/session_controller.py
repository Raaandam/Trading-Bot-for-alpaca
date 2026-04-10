# core/session_controller.py

from datetime import datetime, timezone


class SessionController:

    def __init__(self, trading_client, risk_engine):
        self.trading_client  = trading_client
        self.risk_engine     = risk_engine

        self.current_state   = None
        self.last_trading_day = None

        # BUG FIX: track trade / win counts so end_of_day_log has real data.
        self.daily_trade_count = 0
        self.daily_win_count   = 0

    # ---------------------------------------------------------
    # STATE DETECTION
    # ---------------------------------------------------------

    def get_clock(self):
        return self.trading_client.get_clock()

    def determine_state(self):
        clock = self.get_clock()
        now   = clock.timestamp

        if clock.is_open:
            minutes_to_close = (clock.next_close - now).total_seconds() / 60

            if minutes_to_close <= 10:
                return "CLOSING"
            else:
                return "OPEN"
        else:
            return "CLOSED"

    # ---------------------------------------------------------
    # TRANSITION HANDLER
    # ---------------------------------------------------------

    def update(self):
        new_state = self.determine_state()

        if self.current_state != new_state:
            print(f"[SESSION] Transition {self.current_state} → {new_state}")

            if new_state == "OPEN":
                self._on_market_open()

            elif new_state == "CLOSED":
                self._on_market_close()

        self.current_state = new_state

    def record_trade(self, won: bool):
        """Call after every executed trade to keep intraday counters current."""
        self.daily_trade_count += 1
        if won:
            self.daily_win_count += 1

    # ---------------------------------------------------------
    # EVENT HOOKS
    # ---------------------------------------------------------

    def _on_market_open(self):
        today = datetime.now(timezone.utc).date()

        if self.last_trading_day != today:
            self.last_trading_day = today

            self.risk_engine.start_of_day_equity = self.risk_engine.current_equity
            self.risk_engine.trading_disabled    = False

            # Reset intraday counters for the new session.
            self.daily_trade_count = 0
            self.daily_win_count   = 0

            print("[SESSION] New trading day initialized.")

    def _on_market_close(self):
        # BUG FIX: _on_market_close was completely empty — end-of-day
        # performance was never logged and start_of_day_equity was never
        # reset, so drawdown calculations drifted across sessions.
        print("[SESSION] Market closed. Running end-of-day routine.")

        try:
            self.risk_engine.end_of_day_log(
                self.daily_trade_count,
                self.daily_win_count
            )
        except Exception as e:
            print(f"[SESSION] end_of_day_log failed: {e}")