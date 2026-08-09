"""``s3nslocal`` — run gcloud (or any command) against the emulator.

The equivalent of ministack's ``awslocal``: it injects the universe domain and every
per-service endpoint override, so ``s3nslocal gcloud storage buckets list`` talks to the
emulator without touching the user's real gcloud configuration.
"""

from __future__ import annotations

import os
import subprocess
import sys

from ..config import DEFAULT_GRPC_PORT, DEFAULT_PORT
from ..domain.universe import S3NS
from . import generators

USAGE = """usage: s3nslocal [--endpoint HOST:PORT] COMMAND [ARGS...]

examples:
  s3nslocal gcloud storage buckets list --project s3ns:demo-project
  s3nslocal gcloud pubsub topics create t1 --project s3ns:demo-project
  s3nslocal python my_script.py
"""


def main(argv: list[str] | None = None) -> int:
    arguments = list(argv if argv is not None else sys.argv[1:])
    if not arguments or arguments[0] in {"-h", "--help"}:
        print(USAGE, end="")
        return 0 if arguments else 2

    host, port = "localhost", DEFAULT_PORT
    if arguments[0] == "--endpoint":
        if len(arguments) < 2:
            print(USAGE, end="", file=sys.stderr)
            return 2
        host, _, raw_port = arguments[1].partition(":")
        port = int(raw_port) if raw_port else DEFAULT_PORT
        arguments = arguments[2:]

    if not arguments:
        print(USAGE, end="", file=sys.stderr)
        return 2

    environment = {**os.environ, **_environment(host, port)}
    try:
        return subprocess.call(arguments, env=environment)
    except FileNotFoundError:
        print(f"s3nslocal: command not found: {arguments[0]}", file=sys.stderr)
        return 127


def _environment(host: str, port: int) -> dict[str, str]:
    """gcloud reads endpoint overrides from ``CLOUDSDK_API_ENDPOINT_OVERRIDES_<SERVICE>``."""
    variables = dict(generators.environment(host, port, DEFAULT_GRPC_PORT))
    for name, value in generators.gcloud_overrides(host, port):
        if name == "universe_domain":
            continue
        service = name.rsplit("/", 1)[-1]
        variables[f"CLOUDSDK_API_ENDPOINT_OVERRIDES_{service.upper()}"] = value
    variables["CLOUDSDK_AUTH_ACCESS_TOKEN"] = "minis3ns-local"
    variables["CLOUDSDK_CORE_UNIVERSE_DOMAIN"] = S3NS.api_domain
    return variables


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
