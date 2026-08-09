"""Clock and id-generator adapters."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timedelta, timezone


class SystemClock:
    def now_rfc3339(self) -> str:
        return _format(datetime.now(timezone.utc))

    def rfc3339_in(self, seconds: int) -> str:
        return _format(datetime.now(timezone.utc) + timedelta(seconds=seconds))

    def now_epoch_millis(self) -> int:
        return int(time.time() * 1000)


class UuidGenerator:
    def next_id(self, prefix: str = "") -> str:
        return f"{prefix}{uuid.uuid4().hex}"


def _format(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")
