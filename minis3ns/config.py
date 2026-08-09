"""Runtime settings, read once from the environment at startup."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .application.parity import ParityMode

DEFAULT_PORT = 4599
DEFAULT_GRPC_PORT = 4600


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = DEFAULT_PORT
    grpc_port: int = DEFAULT_GRPC_PORT
    parity: ParityMode = ParityMode.STRICT
    persist: bool = False
    state_dir: Path = Path(".minis3ns")
    transparent: bool = False
    log_level: str = "info"

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            host=os.environ.get("MINIS3NS_HOST", "127.0.0.1"),
            port=int(os.environ.get("MINIS3NS_PORT", DEFAULT_PORT)),
            grpc_port=int(os.environ.get("MINIS3NS_GRPC_PORT", DEFAULT_GRPC_PORT)),
            parity=ParityMode.parse(os.environ.get("MINIS3NS_PARITY")),
            persist=_flag("MINIS3NS_PERSIST"),
            state_dir=Path(os.environ.get("MINIS3NS_STATE_DIR", ".minis3ns")),
            transparent=_flag("MINIS3NS_TRANSPARENT"),
            log_level=os.environ.get("MINIS3NS_LOG_LEVEL", "info"),
        )

    @property
    def snapshot_path(self) -> Path | None:
        return self.state_dir / "state.json" if self.persist else None

    @property
    def objects_path(self) -> Path | None:
        return self.state_dir / "objects" if self.persist else None

    @property
    def link_base(self) -> str | None:
        """Base URL for ``selfLink``/``mediaLink``; ``None`` in transparent mode.

        A bound address of ``0.0.0.0`` is not reachable as a URL, so links advertise
        ``localhost`` instead.
        """
        if self.transparent:
            return None
        host = "localhost" if self.host in {"0.0.0.0", "::"} else self.host
        return f"http://{host}:{self.port}"

    @property
    def duckdb_path(self) -> str:
        return str(self.state_dir / "bigquery.duckdb") if self.persist else ":memory:"
