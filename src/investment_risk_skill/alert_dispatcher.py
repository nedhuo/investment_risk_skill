from __future__ import annotations

import json
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .config import SkillConfig
from .models import RiskAlert


class AlertDispatcher:
    def __init__(self, config: SkillConfig):
        self.config = config

    def dispatch(self, alerts: list[RiskAlert]) -> list[str]:
        if not alerts:
            return []
        channels = self.config.alerts.channels
        errors: list[str] = []
        if channels.get("console", None) and channels["console"].enabled:
            self._to_console(alerts)
        if channels.get("log_file", None) and channels["log_file"].enabled:
            log_path = channels["log_file"].path or "logs/alerts.log"
            self._to_log_file(alerts, log_path)
        if channels.get("webhook", None) and channels["webhook"].enabled:
            try:
                self._to_webhook(alerts)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"webhook: {exc}")
        if channels.get("telegram", None) and channels["telegram"].enabled:
            try:
                self._to_telegram(alerts)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"telegram: {exc}")
        if channels.get("wecom", None) and channels["wecom"].enabled:
            try:
                self._to_wecom(alerts)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"wecom: {exc}")
        return errors

    def _to_console(self, alerts: list[RiskAlert]) -> None:
        for alert in alerts:
            print(
                f"[ALERT] {alert.symbol} {alert.trigger_name} "
                f"value={alert.current_value:.4f} threshold={alert.threshold} level={alert.level}"
            )

    def _to_log_file(self, alerts: list[RiskAlert], path: str) -> None:
        log_path = Path(path)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as file:
            for alert in alerts:
                file.write(json.dumps(_alert_payload(alert), ensure_ascii=False) + "\n")

    def _to_webhook(self, alerts: list[RiskAlert]) -> None:
        channel = self.config.alerts.channels["webhook"]
        if not channel.url:
            raise ValueError("webhook.url is required")
        timeout = channel.timeout_seconds
        headers = {"Content-Type": "application/json", **channel.headers}
        payload = {"alerts": [_alert_payload(alert) for alert in alerts]}
        self._post_with_retry(
            url=channel.url,
            payload=payload,
            headers=headers,
            timeout_seconds=timeout,
        )

    def _to_telegram(self, alerts: list[RiskAlert]) -> None:
        channel = self.config.alerts.channels["telegram"]
        if not channel.bot_token or not channel.chat_id:
            raise ValueError("telegram.bot_token and telegram.chat_id are required")
        timeout = channel.timeout_seconds
        url = (
            f"https://api.telegram.org/bot{channel.bot_token}/sendMessage"
        )
        lines = []
        for alert in alerts:
            lines.append(
                f"{alert.symbol} {alert.trigger_name} value={alert.current_value:.4f} "
                f"threshold={alert.threshold} level={alert.level}"
            )
        payload = {"chat_id": channel.chat_id, "text": "\n".join(lines)}
        self._post_with_retry(
            url=url,
            payload=payload,
            headers={"Content-Type": "application/json"},
            timeout_seconds=timeout,
        )

    def _to_wecom(self, alerts: list[RiskAlert]) -> None:
        channel = self.config.alerts.channels["wecom"]
        webhook_url = channel.url
        if not webhook_url and channel.webhook_key:
            webhook_url = (
                "https://qyapi.weixin.qq.com/cgi-bin/webhook/send"
                f"?key={channel.webhook_key}"
            )
        if not webhook_url:
            raise ValueError("wecom.url or wecom.webhook_key is required")
        timeout = channel.timeout_seconds
        lines = []
        for alert in alerts:
            lines.append(
                f"{alert.symbol} | {alert.trigger_name} | "
                f"v={alert.current_value:.4f} | th={alert.threshold} | {alert.level}"
            )
        payload = {"msgtype": "text", "text": {"content": "\n".join(lines)}}
        self._post_with_retry(
            url=webhook_url,
            payload=payload,
            headers={"Content-Type": "application/json"},
            timeout_seconds=timeout,
        )

    def _post_with_retry(
        self,
        url: str,
        payload: dict,
        headers: dict[str, str],
        timeout_seconds: int,
    ) -> None:
        retry = self.config.alerts.retry
        last_error: Exception | None = None
        for attempt in range(retry.max_attempts):
            try:
                request = Request(
                    url=url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                with urlopen(request, timeout=timeout_seconds) as response:
                    if response.status >= 400:
                        raise RuntimeError(f"HTTP {response.status}")
                return
            except (HTTPError, URLError, TimeoutError, RuntimeError) as exc:
                last_error = exc
                if attempt < retry.max_attempts - 1:
                    delay = retry.backoff_seconds[min(attempt, len(retry.backoff_seconds) - 1)]
                    time.sleep(delay)
        if last_error is not None:
            raise RuntimeError(last_error)


def _alert_payload(alert: RiskAlert) -> dict:
    return {
        "alert_type": "risk",
        "target": alert.symbol,
        "trigger_name": alert.trigger_name,
        "current_value": alert.current_value,
        "threshold": alert.threshold,
        "level": alert.level,
        "risk_type": alert.risk_type,
        "event_context": alert.event_context,
        "event_window_name": None,
        "timestamp": alert.timestamp.isoformat(),
    }

