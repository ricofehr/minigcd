"""Composition root: the one place that knows both ports and adapters."""

from __future__ import annotations

from dataclasses import dataclass

from .application.parity import ParityRules
from .application.ports import ObjectStore, SqlEngine
from .application.services.accessapproval import AccessApprovalService
from .application.services.accesscontextmanager import AccessContextManagerService
from .application.services.apikeys import ApiKeysService
from .application.services.artifactregistry import ArtifactRegistryService
from .application.services.base import ServiceDeps
from .application.services.biglake import BigLakeService
from .application.services.bigquery import BigQueryService
from .application.services.bigquery import schema_name as bigquery_schema_name
from .application.services.bigqueryreservation import BigQueryReservationService
from .application.services.cloudkms import CloudKmsService
from .application.services.cloudquotas import CloudQuotasService
from .application.services.composer import ComposerService
from .application.services.compute import ComputeService
from .application.services.container import ContainerService
from .application.services.discovery import DiscoveryService
from .application.services.dns import CloudDnsService
from .application.services.essentialcontacts import EssentialContactsService
from .application.services.filestore import FilestoreService
from .application.services.iam import IamService
from .application.services.observability import LoggingService, MonitoringService
from .application.services.orgpolicy import OrgPolicyService
from .application.services.pubsub import PubSubService
from .application.services.resourcemanager import ResourceManagerService
from .application.services.run import RunService
from .application.services.secretmanager import SecretManagerService
from .application.services.servicedirectory import ServiceDirectoryService
from .application.services.serviceusage import ServiceUsageService
from .application.services.sqladmin import CloudSqlService
from .application.services.storage import StorageService
from .application.services.storagetransfer import StorageTransferService
from .application.services.sts import StsService
from .config import Settings
from .domain.catalog import ServiceDescriptor
from .domain.universe import S3NS
from .infrastructure.duckdb_engine import DuckDbEngine
from .infrastructure.objectstore import FilesystemObjectStore, InMemoryObjectStore
from .infrastructure.persistence import InMemoryStore
from .infrastructure.push import HttpxPushDelivery
from .infrastructure.system import SystemClock, UuidGenerator


@dataclass
class Context:
    """Everything the HTTP and gRPC adapters need, wired once at startup."""

    settings: Settings
    deps: ServiceDeps
    store: InMemoryStore
    resourcemanager: ResourceManagerService
    serviceusage: ServiceUsageService
    iam: IamService
    sts: StsService
    apikeys: ApiKeysService
    storage: StorageService
    pubsub: PubSubService
    bigquery: BigQueryService
    logging: LoggingService
    monitoring: MonitoringService
    compute: ComputeService
    container: ContainerService
    cloudkms: CloudKmsService
    sqladmin: CloudSqlService
    artifactregistry: ArtifactRegistryService
    dns: CloudDnsService
    servicedirectory: ServiceDirectoryService
    orgpolicy: OrgPolicyService
    accesscontextmanager: AccessContextManagerService
    bigqueryreservation: BigQueryReservationService
    accessapproval: AccessApprovalService
    biglake: BigLakeService
    discovery: DiscoveryService
    run: RunService
    composer: ComposerService
    file: FilestoreService
    storagetransfer: StorageTransferService
    cloudquotas: CloudQuotasService
    essentialcontacts: EssentialContactsService
    secretmanager: SecretManagerService

    objects: ObjectStore
    sql: SqlEngine

    def reset(self) -> None:
        """Wipe everything, not just the control plane.

        The object store and the DuckDB database hold state too; clearing only the metadata
        left rows and blobs readable after a reset, which quietly broke test isolation.
        """
        for _, dataset in list(self.store.scan("bq_datasets")):
            reference = dataset["datasetReference"]
            self.sql.drop_namespace(
                bigquery_schema_name(reference["projectId"], reference["datasetId"])
            )
        for _, record in list(self.store.scan("objects")):
            self.objects.remove(f"{record['bucket']}/{record['name']}")
        self.store.clear()

    def ensure_project(self, project_id: str) -> None:
        """Auto-create a project the first time a request names one.

        Implicitly created projects get every emulated API enabled: the developer never asked
        for a project, so refusing their next call would be friction with no fidelity gain.
        Projects created *explicitly* through Resource Manager only get the APIs Google turns
        on by default, so the "you forgot 'gcloud services enable'" failure still surfaces
        where it actually bites — in infrastructure-as-code.
        """
        existing = self.resourcemanager.deps.store.get("projects", project_id)
        if existing is None:
            self.resourcemanager.ensure_project(project_id)
            self.serviceusage.bootstrap_project(project_id, enable_all=True)

    def require_service_enabled(self, project_id: str, service: ServiceDescriptor) -> None:
        """Reproduce the S3NS refusal to serve an API that Service Usage has not enabled.

        Skipped for projects that do not exist yet: the handler is about to auto-create one,
        and auto-created projects have everything enabled.
        """
        if self.store.get("projects", project_id) is None:
            return
        service_name = service.service_name(self.deps.universe)
        self.deps.parity.check_service_enabled(
            self.serviceusage.is_enabled(project_id, service_name), service_name
        )


def build_context(settings: Settings | None = None) -> Context:
    settings = settings or Settings.from_env()

    store = InMemoryStore(snapshot_path=settings.snapshot_path)
    objects = (
        FilesystemObjectStore(settings.objects_path)
        if settings.objects_path is not None
        else InMemoryObjectStore()
    )
    sql = DuckDbEngine(settings.duckdb_path)
    deps = ServiceDeps(
        store=store,
        clock=SystemClock(),
        ids=UuidGenerator(),
        parity=ParityRules(mode=settings.parity, universe=S3NS),
        universe=S3NS,
        link_base=settings.link_base,
    )

    # IAM owns the federation pools, and STS resolves an audience against them, so it is
    # built first and shared rather than constructed twice.
    iam = IamService(deps)

    return Context(
        settings=settings,
        deps=deps,
        store=store,
        objects=objects,
        sql=sql,
        resourcemanager=ResourceManagerService(deps),
        serviceusage=ServiceUsageService(deps),
        iam=iam,
        sts=StsService(deps, federation=iam),
        apikeys=ApiKeysService(deps),
        storage=StorageService(deps, objects),
        pubsub=PubSubService(deps, HttpxPushDelivery()),
        bigquery=BigQueryService(deps, sql),
        logging=LoggingService(deps),
        monitoring=MonitoringService(deps),
        compute=ComputeService(deps),
        container=ContainerService(deps),
        cloudkms=CloudKmsService(deps),
        sqladmin=CloudSqlService(deps),
        artifactregistry=ArtifactRegistryService(deps),
        dns=CloudDnsService(deps),
        servicedirectory=ServiceDirectoryService(deps),
        orgpolicy=OrgPolicyService(deps),
        accesscontextmanager=AccessContextManagerService(deps),
        bigqueryreservation=BigQueryReservationService(deps),
        accessapproval=AccessApprovalService(deps),
        biglake=BigLakeService(deps),
        discovery=DiscoveryService(deps),
        run=RunService(deps),
        composer=ComposerService(deps),
        file=FilestoreService(deps),
        storagetransfer=StorageTransferService(deps),
        cloudquotas=CloudQuotasService(deps),
        essentialcontacts=EssentialContactsService(deps),
        secretmanager=SecretManagerService(deps),
    )
