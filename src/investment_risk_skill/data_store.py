from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .models import PriceCandle, RiskAlert


class DataStore:
    def __init__(self, db_path: str, report_output_dir: str, retention_days: int = 365):
        self.db_path = Path(db_path)
        self.report_output_dir = Path(report_output_dir)
        self.retention_days = max(retention_days, 180)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.report_output_dir.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._initialize_schema()

    def _initialize_schema(self) -> None:
        cur = self._conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS price_data_stock (
              symbol TEXT NOT NULL,
              asset_type TEXT NOT NULL,
              timestamp TEXT NOT NULL,
              open REAL NOT NULL,
              high REAL NOT NULL,
              low REAL NOT NULL,
              close REAL NOT NULL,
              volume REAL DEFAULT 0,
              PRIMARY KEY(symbol, timestamp)
            );
            CREATE TABLE IF NOT EXISTS alerts (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              trigger_time TEXT NOT NULL,
              symbol TEXT NOT NULL,
              trigger_name TEXT NOT NULL,
              current_value REAL NOT NULL,
              threshold REAL,
              level TEXT NOT NULL,
              risk_type TEXT NOT NULL,
              event_context INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS reports (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              generated_at TEXT NOT NULL,
              report_path TEXT NOT NULL,
              target_codes TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS prediction_records (
              prediction_id TEXT PRIMARY KEY,
              target_code TEXT NOT NULL,
              dimension TEXT NOT NULL,
              signal_signature TEXT,
              direction TEXT,
              base_price REAL,
              target_price_low REAL,
              target_price_high REAL,
              confidence REAL,
              expiry_date TEXT,
              status TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS verification_results (
              verification_id TEXT PRIMARY KEY,
              prediction_id TEXT NOT NULL,
              actual_close_price REAL,
              actual_change_pct REAL,
              direction_correct INTEGER NOT NULL,
              target_hit INTEGER NOT NULL,
              attribution_json TEXT,
              verified_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS experience_entries (
              experience_id TEXT PRIMARY KEY,
              prediction_id TEXT NOT NULL,
              lesson TEXT NOT NULL,
              attributability TEXT NOT NULL DEFAULT 'attributable',
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS experience_summaries (
              summary_id TEXT PRIMARY KEY,
              period_type TEXT NOT NULL,
              period_start TEXT NOT NULL,
              period_end TEXT NOT NULL,
              total_predictions INTEGER NOT NULL,
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS signal_reliability (
              signal_name TEXT PRIMARY KEY,
              reliability_weight REAL NOT NULL DEFAULT 1.0,
              sample_count_4w INTEGER NOT NULL DEFAULT 0,
              sample_count_attributable INTEGER NOT NULL DEFAULT 0,
              consistency_score REAL NOT NULL DEFAULT 1.0,
              updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS quarterly_summaries (
              summary_id TEXT PRIMARY KEY,
              target_code TEXT NOT NULL,
              quarter TEXT NOT NULL,
              prediction_count INTEGER NOT NULL,
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS macro_events (
              event_id TEXT PRIMARY KEY,
              event_name TEXT NOT NULL,
              event_type TEXT NOT NULL,
              scheduled_date TEXT NOT NULL,
              status TEXT NOT NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS dispatch_failures (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              created_at TEXT NOT NULL,
              channel TEXT NOT NULL,
              error TEXT NOT NULL,
              payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS execution_logs (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              created_at TEXT NOT NULL,
              mode TEXT NOT NULL,
              stage TEXT NOT NULL,
              message TEXT NOT NULL
            );
            """
        )
        self._ensure_prediction_columns()
        self._ensure_verification_columns()
        self._ensure_signal_reliability_columns()
        self._conn.commit()

    def _ensure_prediction_columns(self) -> None:
        cur = self._conn.cursor()
        rows = cur.execute("PRAGMA table_info(prediction_records)").fetchall()
        existing = {_column_name(row) for row in rows}
        additions = {
            "signal_signature": "TEXT",
            "direction": "TEXT",
            "base_price": "REAL",
            "target_price_low": "REAL",
            "target_price_high": "REAL",
            "confidence": "REAL",
            "expiry_date": "TEXT",
        }
        for column, type_sql in additions.items():
            if column in existing:
                continue
            try:
                cur.execute(
                    f"ALTER TABLE prediction_records ADD COLUMN {column} {type_sql}"
                )
            except sqlite3.OperationalError as exc:
                if "duplicate column name" not in str(exc).lower():
                    raise

    def _ensure_verification_columns(self) -> None:
        cur = self._conn.cursor()
        rows = cur.execute("PRAGMA table_info(verification_results)").fetchall()
        existing = {_column_name(row) for row in rows}
        additions = {
            "actual_close_price": "REAL",
            "actual_change_pct": "REAL",
            "attribution_json": "TEXT",
        }
        for column, type_sql in additions.items():
            if column in existing:
                continue
            try:
                cur.execute(
                    f"ALTER TABLE verification_results ADD COLUMN {column} {type_sql}"
                )
            except sqlite3.OperationalError as exc:
                if "duplicate column name" not in str(exc).lower():
                    raise

    def _ensure_signal_reliability_columns(self) -> None:
        cur = self._conn.cursor()
        rows = cur.execute("PRAGMA table_info(signal_reliability)").fetchall()
        existing = {_column_name(row) for row in rows}
        additions = {
            "sample_count_4w": "INTEGER NOT NULL DEFAULT 0",
            "sample_count_attributable": "INTEGER NOT NULL DEFAULT 0",
        }
        for column, type_sql in additions.items():
            if column in existing:
                continue
            try:
                cur.execute(
                    f"ALTER TABLE signal_reliability ADD COLUMN {column} {type_sql}"
                )
            except sqlite3.OperationalError as exc:
                if "duplicate column name" not in str(exc).lower():
                    raise

    def save_prices(self, candles: list[PriceCandle]) -> None:
        cur = self._conn.cursor()
        for candle in candles:
            cur.execute(
                """
                INSERT INTO price_data_stock(symbol, asset_type, timestamp, open, high, low, close, volume)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol, timestamp) DO UPDATE SET
                  asset_type=excluded.asset_type,
                  open=excluded.open,
                  high=excluded.high,
                  low=excluded.low,
                  close=excluded.close,
                  volume=excluded.volume
                """,
                (
                    candle.symbol,
                    candle.asset_type,
                    candle.timestamp.isoformat(),
                    candle.open,
                    candle.high,
                    candle.low,
                    candle.close,
                    candle.volume,
                ),
            )
        self._conn.commit()

    def load_recent_prices(self, symbol: str, lookback: int = 60) -> list[PriceCandle]:
        cur = self._conn.cursor()
        rows = cur.execute(
            """
            SELECT symbol, timestamp, open, high, low, close, volume, asset_type
            FROM price_data_stock
            WHERE symbol = ?
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            (symbol, lookback),
        ).fetchall()
        candles: list[PriceCandle] = []
        for row in reversed(rows):
            candles.append(
                PriceCandle(
                    symbol=row["symbol"],
                    timestamp=datetime.fromisoformat(row["timestamp"]),
                    open=row["open"],
                    high=row["high"],
                    low=row["low"],
                    close=row["close"],
                    volume=row["volume"] or 0.0,
                    asset_type=row["asset_type"],
                )
            )
        return candles

    def save_alerts(self, alerts: list[RiskAlert]) -> None:
        cur = self._conn.cursor()
        for alert in alerts:
            cur.execute(
                """
                INSERT INTO alerts(trigger_time, symbol, trigger_name, current_value, threshold, level, risk_type, event_context)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    alert.timestamp.isoformat(),
                    alert.symbol,
                    alert.trigger_name,
                    alert.current_value,
                    alert.threshold,
                    alert.level,
                    alert.risk_type,
                    int(alert.event_context),
                ),
            )
        self._conn.commit()

    def save_report_metadata(self, report_path: str, target_codes: list[str]) -> None:
        self._conn.execute(
            """
            INSERT INTO reports(generated_at, report_path, target_codes)
            VALUES (?, ?, ?)
            """,
            (datetime.now(UTC).isoformat(), report_path, ",".join(target_codes)),
        )
        self._conn.commit()

    def cleanup_old_data(self) -> dict[str, int]:
        cutoff = datetime.now(UTC) - timedelta(days=self.retention_days)
        cutoff_iso = cutoff.isoformat()
        cur = self._conn.cursor()
        prices_deleted = cur.execute(
            "DELETE FROM price_data_stock WHERE timestamp < ?", (cutoff_iso,)
        ).rowcount
        alerts_deleted = cur.execute(
            "DELETE FROM alerts WHERE trigger_time < ?", (cutoff_iso,)
        ).rowcount
        reports = cur.execute(
            "SELECT id, report_path, generated_at FROM reports"
        ).fetchall()
        reports_deleted = 0
        for row in reports:
            report_time = datetime.fromisoformat(row["generated_at"])
            report_path = Path(row["report_path"])
            stale = report_time < cutoff
            missing = not report_path.exists()
            if stale or missing:
                if report_path.exists():
                    report_path.unlink()
                cur.execute("DELETE FROM reports WHERE id = ?", (row["id"],))
                reports_deleted += 1
        self._conn.commit()
        return {
            "prices_deleted": prices_deleted,
            "alerts_deleted": alerts_deleted,
            "reports_deleted": reports_deleted,
        }

    def save_dispatch_failures(self, errors: list[str], alerts: list[RiskAlert]) -> None:
        if not errors:
            return
        cur = self._conn.cursor()
        payload = ",".join(sorted({a.symbol for a in alerts}))
        for error in errors:
            channel, _, message = error.partition(":")
            cur.execute(
                """
                INSERT INTO dispatch_failures(created_at, channel, error, payload)
                VALUES (?, ?, ?, ?)
                """,
                (datetime.now(UTC).isoformat(), channel.strip(), message.strip(), payload),
            )
        self._conn.commit()

    def should_record_prediction(
        self, symbol: str, signal_signature: str, min_interval_hours: int = 24
    ) -> bool:
        row = self._conn.execute(
            """
            SELECT created_at FROM prediction_records
            WHERE target_code = ? AND status = 'pending' AND signal_signature = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (symbol, signal_signature),
        ).fetchone()
        if not row:
            return True
        created_at = datetime.fromisoformat(str(row["created_at"]))
        age_hours = (datetime.now(UTC) - created_at).total_seconds() / 3600.0
        return age_hours >= float(min_interval_hours)

    def save_prediction_batch(
        self, symbol: str, base_price: float, signal_signature: str
    ) -> int:
        now = datetime.now(UTC)
        dimensions = [("short", 7), ("mid", 30), ("long", 90)]
        inserted = 0
        cur = self._conn.cursor()
        for dimension, days in dimensions:
            prediction_id = str(uuid.uuid4())
            target_low = base_price * 0.98
            target_high = base_price * 1.02
            cur.execute(
                """
                INSERT INTO prediction_records(
                  prediction_id, target_code, dimension, signal_signature, direction,
                  base_price, target_price_low, target_price_high,
                  confidence, expiry_date, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    prediction_id,
                    symbol,
                    dimension,
                    signal_signature,
                    "bullish",
                    base_price,
                    target_low,
                    target_high,
                    0.55,
                    (now + timedelta(days=days)).isoformat(),
                    "pending",
                    now.isoformat(),
                ),
            )
            inserted += 1
        self._conn.commit()
        return inserted

    def log_execution(self, mode: str, stage: str, message: str) -> None:
        self._conn.execute(
            """
            INSERT INTO execution_logs(created_at, mode, stage, message)
            VALUES (?, ?, ?, ?)
            """,
            (datetime.now(UTC).isoformat(), mode, stage, message),
        )
        self._conn.commit()

    def load_due_predictions(self) -> list[sqlite3.Row]:
        now_iso = datetime.now(UTC).isoformat()
        return self._conn.execute(
            """
            SELECT * FROM prediction_records
            WHERE status = 'pending' AND expiry_date IS NOT NULL AND expiry_date <= ?
            ORDER BY expiry_date ASC
            """,
            (now_iso,),
        ).fetchall()

    def get_latest_close(self, symbol: str) -> float | None:
        row = self._conn.execute(
            """
            SELECT close FROM price_data_stock
            WHERE symbol = ?
            ORDER BY timestamp DESC LIMIT 1
            """,
            (symbol,),
        ).fetchone()
        if not row:
            return None
        return float(row["close"])

    def mark_prediction_verified(
        self,
        prediction_id: str,
        actual_close: float,
        direction_correct: bool,
        target_hit: bool,
        attribution_json: dict,
        attributability: str,
        consistency_score: float,
        reliability_weight: float,
        apply_consistency_update: bool,
    ) -> None:
        cur = self._conn.cursor()
        prediction = cur.execute(
            """
            SELECT base_price FROM prediction_records WHERE prediction_id = ?
            """,
            (prediction_id,),
        ).fetchone()
        base_price = float(prediction["base_price"] or actual_close) if prediction else actual_close
        actual_change = 0.0
        if base_price > 0:
            actual_change = (actual_close - base_price) / base_price
        cur.execute(
            """
            UPDATE prediction_records
            SET status = 'verified'
            WHERE prediction_id = ?
            """,
            (prediction_id,),
        )
        cur.execute(
            """
            INSERT INTO verification_results(
              verification_id, prediction_id, actual_close_price, actual_change_pct,
              direction_correct, target_hit, attribution_json, verified_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                prediction_id,
                actual_close,
                actual_change,
                int(direction_correct),
                int(target_hit),
                json.dumps(attribution_json, ensure_ascii=False),
                datetime.now(UTC).isoformat(),
            ),
        )
        lesson = (
            "方向判断有效，保留当前信号权重"
            if direction_correct
            else "方向偏差，降低相关信号权重并复盘假设"
        )
        cur.execute(
            """
            INSERT INTO experience_entries(
              experience_id, prediction_id, lesson, attributability, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                prediction_id,
                lesson,
                attributability,
                datetime.now(UTC).isoformat(),
            ),
        )
        cur.execute(
            """
            INSERT INTO signal_reliability(
              signal_name, reliability_weight, sample_count_4w,
              sample_count_attributable, consistency_score, updated_at
            )
            VALUES ('default_signal', ?, 1, ?, ?, ?)
            ON CONFLICT(signal_name) DO UPDATE SET
              reliability_weight = CASE
                WHEN ? = 1 THEN excluded.reliability_weight
                ELSE signal_reliability.reliability_weight
              END,
              sample_count_4w = signal_reliability.sample_count_4w + 1,
              sample_count_attributable = signal_reliability.sample_count_attributable + excluded.sample_count_attributable,
              consistency_score = CASE
                WHEN ? = 1 THEN excluded.consistency_score
                ELSE signal_reliability.consistency_score
              END,
              updated_at = excluded.updated_at
            """,
            (
                reliability_weight,
                1 if attributability == "attributable" else 0,
                consistency_score,
                datetime.now(UTC).isoformat(),
                int(apply_consistency_update),
                int(apply_consistency_update),
            ),
        )
        self._conn.commit()

    def get_signal_consistency(self, signal_name: str = "default_signal") -> float:
        row = self._conn.execute(
            """
            SELECT consistency_score FROM signal_reliability
            WHERE signal_name = ?
            """,
            (signal_name,),
        ).fetchone()
        if not row:
            return 1.0
        return float(row["consistency_score"] or 1.0)

    def get_signal_reliability_stats(
        self, signal_name: str = "default_signal"
    ) -> dict[str, float]:
        row = self._conn.execute(
            """
            SELECT reliability_weight, sample_count_4w, sample_count_attributable, consistency_score
            FROM signal_reliability WHERE signal_name = ?
            """,
            (signal_name,),
        ).fetchone()
        if not row:
            return {
                "reliability_weight": 1.0,
                "sample_count_4w": 0,
                "sample_count_attributable": 0,
                "consistency_score": 1.0,
            }
        return {
            "reliability_weight": float(row["reliability_weight"] or 1.0),
            "sample_count_4w": float(row["sample_count_4w"] or 0),
            "sample_count_attributable": float(row["sample_count_attributable"] or 0),
            "consistency_score": float(row["consistency_score"] or 1.0),
        }

    def save_experience_summary(self, period_type: str) -> dict[str, int]:
        now = datetime.now(UTC)
        total_predictions = self._conn.execute(
            "SELECT COUNT(*) AS c FROM prediction_records"
        ).fetchone()["c"]
        summary_id = str(uuid.uuid4())
        self._conn.execute(
            """
            INSERT INTO experience_summaries(
              summary_id, period_type, period_start, period_end, total_predictions, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                summary_id,
                period_type,
                (now - timedelta(days=7)).isoformat(),
                now.isoformat(),
                total_predictions,
                now.isoformat(),
            ),
        )
        self._conn.commit()
        return {"total_predictions": total_predictions}

    def close(self) -> None:
        self._conn.close()


def _column_name(row: sqlite3.Row | tuple) -> str:
    if isinstance(row, sqlite3.Row):
        try:
            return str(row["name"])
        except Exception:
            return str(row[1])
    return str(row[1])
