from __future__ import annotations

import csv
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .config import SkillConfig, TargetConfig
from .models import PriceCandle


class DataCollector:
    def __init__(self, config: SkillConfig):
        self.config = config
        self.last_collection_meta: dict[str, dict] = {}

    def collect(self) -> dict[str, list[PriceCandle]]:
        result: dict[str, list[PriceCandle]] = {}
        self.last_collection_meta = {}
        for target in self.config.targets:
            candles = self._collect_target_with_fallback(target)
            result[target.code] = candles
        return result

    def _collect_target_with_fallback(self, target: TargetConfig) -> list[PriceCandle]:
        sources = [target.data_source, *target.fallback_sources]
        # Attach default fallback chain if user does not provide one.
        if "csv" not in sources:
            sources.extend(_default_fallback_sources(target.asset_type))
        last_error: Exception | None = None
        errors: list[str] = []
        for source in _dedupe(sources):
            try:
                candles = self._collect_from_source(target, source)
                if candles:
                    self.last_collection_meta[target.code] = {
                        "source_used": source,
                        "attempt_chain": _dedupe(sources),
                        "errors": errors,
                        "latest_timestamp": candles[-1].timestamp.isoformat(),
                        "rows": len(candles),
                    }
                    return candles
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                errors.append(f"{source}:{exc}")
                time.sleep(0.4)
        if last_error is None:
            raise ValueError(f"No usable source for target {target.code}")
        self.last_collection_meta[target.code] = {
            "source_used": None,
            "attempt_chain": _dedupe(sources),
            "errors": errors,
            "latest_timestamp": None,
            "rows": 0,
        }
        raise RuntimeError(
            f"All sources failed for {target.code}. last_error={last_error}"
        ) from last_error

    def _collect_from_source(
        self, target: TargetConfig, source: str
    ) -> list[PriceCandle]:
        if source == "csv":
            return self._from_csv(target)
        if source == "yahoo":
            return self._from_yahoo(target)
        if source == "eastmoney":
            return self._from_eastmoney(target)
        if source == "akshare":
            return self._from_akshare(target)
        raise ValueError(f"Unsupported data source: {source}")

    def _from_csv(self, target: TargetConfig) -> list[PriceCandle]:
        if not target.csv_path:
            raise ValueError(f"Target {target.code} requires csv_path")
        csv_path = Path(target.csv_path)
        if not csv_path.exists():
            raise FileNotFoundError(f"CSV not found: {target.csv_path}")
        candles: list[PriceCandle] = []
        with csv_path.open("r", encoding="utf-8") as file:
            reader = csv.DictReader(file)
            for row in reader:
                candles.append(
                    PriceCandle(
                        symbol=target.code,
                        timestamp=datetime.fromisoformat(row["timestamp"]),
                        open=float(row["open"]),
                        high=float(row["high"]),
                        low=float(row["low"]),
                        close=float(row["close"]),
                        volume=float(row.get("volume", 0) or 0),
                        asset_type=target.asset_type,
                    )
                )
        return candles

    def _from_yahoo(self, target: TargetConfig) -> list[PriceCandle]:
        url = (
            f"https://query1.finance.yahoo.com/v8/finance/chart/{target.code}"
            "?interval=1d&range=6mo"
        )
        payload = _http_json(url)
        chart = payload["chart"]["result"][0]
        timestamps = chart.get("timestamp", [])
        quote = chart["indicators"]["quote"][0]
        candles: list[PriceCandle] = []
        for idx, ts in enumerate(timestamps):
            close = quote["close"][idx]
            open_ = quote["open"][idx]
            high = quote["high"][idx]
            low = quote["low"][idx]
            volume = quote.get("volume", [0] * len(timestamps))[idx]
            if None in (open_, high, low, close):
                continue
            candles.append(
                PriceCandle(
                    symbol=target.code,
                    timestamp=datetime.fromtimestamp(ts, tz=UTC),
                    open=float(open_),
                    high=float(high),
                    low=float(low),
                    close=float(close),
                    volume=float(volume or 0),
                    asset_type=target.asset_type,
                )
            )
        return candles

    def _from_eastmoney(self, target: TargetConfig) -> list[PriceCandle]:
        params = {
            "fundCode": target.code,
            "pageIndex": 1,
            "pageSize": 200,
        }
        url = "https://api.fund.eastmoney.com/f10/lsjz?" + urlencode(params)
        payload = _http_json(
            url,
            headers={
                "Referer": "https://fundf10.eastmoney.com/",
                "User-Agent": "Mozilla/5.0",
            },
        )
        data_rows = payload.get("Data", {}).get("LSJZList", [])
        if not data_rows:
            raise ValueError(f"eastmoney returned no rows for {target.code}")
        candles: list[PriceCandle] = []
        for row in reversed(data_rows):
            nav = float(row["DWJZ"])
            candles.append(
                PriceCandle(
                    symbol=target.code,
                    timestamp=datetime.fromisoformat(row["FSRQ"]).replace(tzinfo=UTC),
                    open=nav,
                    high=nav,
                    low=nav,
                    close=nav,
                    volume=0.0,
                    asset_type=target.asset_type,
                )
            )
        return candles

    def _from_akshare(self, target: TargetConfig) -> list[PriceCandle]:
        try:
            import akshare as ak  # type: ignore
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("akshare is not installed") from exc
        if target.asset_type == "fund":
            df = ak.fund_open_fund_info_em(fund=target.code, indicator="单位净值走势")
            if df.empty:
                raise ValueError(f"akshare returned no rows for {target.code}")
            candles: list[PriceCandle] = []
            for _, row in df.iterrows():
                nav = float(row["单位净值"])
                candles.append(
                    PriceCandle(
                        symbol=target.code,
                        timestamp=datetime.fromisoformat(str(row["净值日期"])).replace(
                            tzinfo=UTC
                        ),
                        open=nav,
                        high=nav,
                        low=nav,
                        close=nav,
                        volume=0.0,
                        asset_type=target.asset_type,
                    )
                )
            return candles
        raise ValueError("akshare collector currently supports fund only")


def _default_fallback_sources(asset_type: str) -> list[str]:
    if asset_type == "fund":
        return ["eastmoney", "akshare", "csv"]
    return ["yahoo", "csv"]


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        output.append(item)
    return output


def _http_json(url: str, headers: dict[str, str] | None = None) -> dict:
    request = Request(url, headers=headers or {})
    with urlopen(request, timeout=15) as response:
        text = response.read().decode("utf-8")
    return json.loads(text)
