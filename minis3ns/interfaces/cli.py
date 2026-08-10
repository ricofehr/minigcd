"""The ``minis3ns`` command."""

from __future__ import annotations

import argparse
import json
import logging
import platform
import sys
from pathlib import Path

from .. import __version__
from ..application.parity import ParityMode
from ..config import DEFAULT_GRPC_PORT, DEFAULT_PORT, Settings
from ..context import build_context
from ..domain import catalog
from ..domain.universe import S3NS
from ..infrastructure import tls
from ..infrastructure.grpc.pubsub_server import serve as serve_grpc
from ..infrastructure.http.gateway import create_app
from . import generators

TRANSPARENT_PORT = 443
DEFAULT_PROJECT = "s3ns:minis3ns-demo"


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(levelname)s %(name)s: %(message)s",
    )
    return args.handler(args)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="minis3ns",
        description="Local emulator for the GCP services available on S3NS Cloud de Confiance.",
    )
    parser.add_argument("--version", action="version", version=f"minis3ns {__version__}")
    parser.add_argument(
        "--log-level", default="info", choices=["debug", "info", "warning", "error"]
    )
    subparsers = parser.add_subparsers(required=True)

    serve = subparsers.add_parser("serve", help="start the emulator")
    serve.add_argument("--host", default=None, help="bind address (default 127.0.0.1)")
    serve.add_argument("--port", type=int, default=None, help=f"HTTP port (default {DEFAULT_PORT})")
    serve.add_argument(
        "--grpc-port",
        type=int,
        default=None,
        help=f"Pub/Sub gRPC port (default {DEFAULT_GRPC_PORT})",
    )
    serve.add_argument(
        "--parity",
        choices=[mode.value for mode in ParityMode],
        default=None,
        help="how to treat S3NS restrictions (default strict)",
    )
    serve.add_argument("--persist", action="store_true", help="keep state across restarts")
    serve.add_argument("--state-dir", default=None, help="where to keep state and certificates")
    serve.add_argument(
        "--transparent",
        action="store_true",
        help=f"serve https://*.{S3NS.api_domain} on :{TRANSPARENT_PORT} using the local CA",
    )
    serve.set_defaults(handler=_serve)

    catalog_command = subparsers.add_parser("catalog", help="list the S3NS product catalog")
    catalog_command.add_argument("--json", action="store_true", help="machine-readable output")
    catalog_command.set_defaults(handler=_catalog)

    doctor = subparsers.add_parser("doctor", help="check the local setup")
    doctor.add_argument("--host", default="127.0.0.1")
    doctor.add_argument("--port", type=int, default=DEFAULT_PORT)
    doctor.set_defaults(handler=_doctor)

    tf_provider = subparsers.add_parser(
        "tf-provider", help="print a google provider block pointing at the emulator"
    )
    tf_provider.add_argument("--host", default="localhost")
    tf_provider.add_argument("--port", type=int, default=DEFAULT_PORT)
    tf_provider.add_argument("--project", default=DEFAULT_PROJECT)
    tf_provider.set_defaults(handler=_tf_provider)

    gcloud_config = subparsers.add_parser(
        "gcloud-config", help="print the gcloud config commands for the emulator"
    )
    gcloud_config.add_argument("--host", default="localhost")
    gcloud_config.add_argument("--port", type=int, default=DEFAULT_PORT)
    gcloud_config.set_defaults(handler=_gcloud_config)

    env = subparsers.add_parser("env", help="print the client-library environment variables")
    env.add_argument("--host", default="localhost")
    env.add_argument("--port", type=int, default=DEFAULT_PORT)
    env.add_argument("--grpc-port", type=int, default=DEFAULT_GRPC_PORT)
    env.set_defaults(handler=_env)

    ca = subparsers.add_parser("ca", help="generate the local CA and show how to trust it")
    ca.add_argument("--state-dir", default=None)
    ca.set_defaults(handler=_ca)

    dns = subparsers.add_parser(
        "dns", help=f"print the /etc/hosts block mapping *.{S3NS.api_domain} to localhost"
    )
    dns.set_defaults(handler=_dns)

    seed = subparsers.add_parser(
        "seed", help="print a fake service-account key carrying the S3NS universe domain"
    )
    seed.add_argument("--project", default=DEFAULT_PROJECT)
    seed.add_argument("--account-id", default="minis3ns-dev")
    seed.set_defaults(handler=_seed)

    return parser


def _settings_from(args: argparse.Namespace) -> Settings:
    base = Settings.from_env()
    return Settings(
        host=args.host or base.host,
        port=args.port or base.port,
        grpc_port=args.grpc_port or base.grpc_port,
        parity=ParityMode(args.parity) if args.parity else base.parity,
        persist=args.persist or base.persist,
        state_dir=Path(args.state_dir) if args.state_dir else base.state_dir,
        transparent=args.transparent or base.transparent,
        log_level=args.log_level,
    )


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    settings = _settings_from(args)
    context = build_context(settings)
    app = create_app(context)

    grpc_server = serve_grpc(context, f"{settings.host}:{settings.grpc_port}")

    ssl_arguments: dict[str, str] = {}
    port = settings.port
    if settings.transparent:
        paths = tls.ensure_certificates(settings.state_dir / "tls", S3NS.api_domain)
        ssl_arguments = {
            "ssl_certfile": str(paths.server_certificate),
            "ssl_keyfile": str(paths.server_key),
        }
        port = TRANSPARENT_PORT
        print(
            f"transparent mode: serving https://*.{S3NS.api_domain} on :{port}\n"
            f"  trust the CA:  {paths.ca_certificate}\n"
            "  map the hosts: minis3ns dns | sudo tee -a /etc/hosts",
            file=sys.stderr,
        )
    else:
        print(
            f"endpoint-override mode: http://{settings.host}:{port}\n"
            "  terraform: minis3ns tf-provider > provider_override.tf\n"
            "  gcloud:    minis3ns gcloud-config | bash",
            file=sys.stderr,
        )

    try:
        uvicorn.run(
            app, host=settings.host, port=port, log_level=settings.log_level, **ssl_arguments
        )
    finally:
        if grpc_server is not None:
            grpc_server.stop(0)
    return 0


def _catalog(args: argparse.Namespace) -> int:
    if args.json:
        print(
            json.dumps(
                [
                    {
                        "key": service.key,
                        "title": service.title,
                        "category": service.category,
                        "availability": service.availability.value,
                        "endpoint": service.service_name(),
                        "syntheticRoot": service.synthetic_root,
                        "alsoServes": [
                            product.title for product in catalog.products_served_by(service.key)
                        ],
                    }
                    for service in catalog.CATALOG
                ]
                + [
                    {
                        "title": product.title,
                        "category": product.category,
                        "availability": "emulated" if product.served_by else "no-api",
                        "servedBy": product.served_by,
                    }
                    for product in catalog.PRODUCTS
                ],
                indent=2,
            )
        )
        return 0

    by_category: dict[str, list[catalog.ServiceDescriptor]] = {}
    for service in catalog.CATALOG:
        by_category.setdefault(service.category, []).append(service)

    print(f"S3NS Cloud de Confiance — {S3NS.api_domain} — region {S3NS.region}\n")
    for category, services in by_category.items():
        print(category)
        for service in services:
            mark = "ok " if service.is_emulated else "-- "
            print(f"  {mark} {service.title:<38} {service.service_name()}")
            # Several catalogued products share one endpoint — Cloud Armor is Compute Engine.
            # Listing them under it keeps this output a mirror of documentation.s3ns.fr.
            for product in catalog.products_served_by(service.key):
                print(f"       {product.title:<38} (same endpoint)")
        print()

    no_api = [product for product in catalog.PRODUCTS if product.served_by is None]
    if no_api:
        print("No API surface (client-side tooling)")
        for product in no_api:
            print(f"   -- {product.title}")
        print()

    served = len(catalog.PRODUCTS) - len(no_api)
    print(
        f"{len(catalog.emulated())}/{len(catalog.CATALOG)} APIs emulated (ok = emulated), "
        f"covering {len(catalog.emulated()) + served} catalogued products."
    )
    return 0


def _doctor(args: argparse.Namespace) -> int:
    import httpx

    url = f"{generators.base_url(args.host, args.port)}/_minis3ns/health"
    try:
        response = httpx.get(url, timeout=5.0)
    except httpx.HTTPError as error:
        print(f"FAIL  cannot reach {url}: {error}")
        print("      start it with 'minis3ns serve'")
        return 1

    if response.status_code != 200:
        print(f"FAIL  {url} returned {response.status_code}")
        return 1

    health = response.json()
    print(f"OK    minis3ns {health['version']} on {url}")
    print(f"OK    universe {health['universe']['apiDomain']} region {health['universe']['region']}")
    print(f"OK    parity {health['parity']}, persist {health['persist']}")
    print(f"OK    {len(health['services']['emulated'])} services emulated")
    if health["parity"] != ParityMode.STRICT.value:
        print("WARN  parity is not strict: S3NS restrictions will not fail requests")
    return 0


def _tf_provider(args: argparse.Namespace) -> int:
    print(generators.terraform_provider(args.host, args.port, args.project), end="")
    return 0


def _gcloud_config(args: argparse.Namespace) -> int:
    print(generators.gcloud_script(args.host, args.port), end="")
    return 0


def _env(args: argparse.Namespace) -> int:
    for key, value in generators.environment(args.host, args.port, args.grpc_port):
        print(f"export {key}={value}")
    return 0


def _ca(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    directory = Path(args.state_dir) if args.state_dir else settings.state_dir
    paths = tls.ensure_certificates(directory / "tls", S3NS.api_domain)
    print(f"CA certificate: {paths.ca_certificate}")
    print(f"Server certificate for *.{S3NS.api_domain}: {paths.server_certificate}")
    print("\nTrust it:")
    if platform.system() == "Darwin":
        print(
            "  sudo security add-trusted-cert -d -r trustRoot "
            f"-k /Library/Keychains/System.keychain {paths.ca_certificate}"
        )
    else:
        print(f"  sudo cp {paths.ca_certificate} /usr/local/share/ca-certificates/minis3ns.crt")
        print("  sudo update-ca-certificates")
    print(f"\nFor Python clients: export REQUESTS_CA_BUNDLE={paths.ca_certificate}")
    print(f"                    export SSL_CERT_FILE={paths.ca_certificate}")
    return 0


def _dns(args: argparse.Namespace) -> int:
    del args
    print(generators.hosts_block(), end="")
    return 0


def _seed(args: argparse.Namespace) -> int:
    context = build_context(Settings())
    context.ensure_project(args.project)
    account = context.iam.create_service_account(args.project, {"accountId": args.account_id})
    print(json.dumps(context.iam.build_key_file(account), indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
