"""The S3NS hardware catalog: what Compute Engine actually offers on Cloud de Confiance.

A second data table beside :mod:`minis3ns.domain.catalog`, and for the same reason — the
parity rules, the ``machineTypes``/``diskTypes``/``acceleratorTypes``/``images`` endpoints and
the error messages all read from here, so correcting availability is a data change.

That matters: documentation.s3ns.fr mirrors Google's docs, so its pages sometimes describe
machine families (C4, N4, M4) that are not deployed in ``u-france-east1``. The authoritative
statement is the differences page, which says only C3, M3 and one Edge A3 type exist:
https://documentation.s3ns.fr/compute/docs/tpc-differences
"""

from __future__ import annotations

from dataclasses import dataclass

ARCHITECTURE_X86 = "X86_64"
ARCHITECTURE_ARM = "ARM64"


@dataclass(frozen=True)
class MachineType:
    name: str
    guest_cpus: int
    memory_mb: int
    description: str
    accelerator_type: str | None = None
    accelerator_count: int = 0

    @property
    def series(self) -> str:
        return self.name.split("-", 1)[0]

    @property
    def supports_accelerators(self) -> bool:
        return self.accelerator_type is not None


@dataclass(frozen=True)
class DiskType:
    name: str
    description: str
    default_size_gb: int
    minimum_size_gb: int
    maximum_size_gb: int


@dataclass(frozen=True)
class AcceleratorType:
    name: str
    description: str
    maximum_cards_per_instance: int


@dataclass(frozen=True)
class ImageFamily:
    family: str
    project: str
    name: str
    description: str
    architecture: str = ARCHITECTURE_X86


def _c3(shape: str, cpus: int, memory_per_cpu_gb: float) -> MachineType:
    return MachineType(
        name=f"c3-{shape}-{cpus}",
        guest_cpus=cpus,
        memory_mb=int(cpus * memory_per_cpu_gb * 1024),
        description=f"C3 {shape} {cpus} vCPUs, {int(cpus * memory_per_cpu_gb)} GB RAM",
    )


def _m3(shape: str, cpus: int, memory_per_cpu_gb: float) -> MachineType:
    return MachineType(
        name=f"m3-{shape}-{cpus}",
        guest_cpus=cpus,
        memory_mb=int(cpus * memory_per_cpu_gb * 1024),
        description=f"M3 {shape} {cpus} vCPUs, {int(cpus * memory_per_cpu_gb)} GB RAM",
    )


C3_SIZES = (4, 8, 22, 44, 88, 176)
"""C3 offers 2, 4 or 8 GB of memory per vCPU across these vCPU counts."""

EDGE_A3 = MachineType(
    name="a3-edgegpu-8g-nolssd",
    guest_cpus=208,
    memory_mb=1872 * 1024,
    description="Edge A3 with 8 NVIDIA H100 80GB GPUs, no local SSD",
    accelerator_type="nvidia-h100-80gb",
    accelerator_count=8,
)
"""The only accelerator-attached machine type in Cloud de Confiance."""

MACHINE_TYPES: tuple[MachineType, ...] = (
    *(_c3("highcpu", cpus, 2) for cpus in C3_SIZES),
    *(_c3("standard", cpus, 4) for cpus in C3_SIZES),
    *(_c3("highmem", cpus, 8) for cpus in C3_SIZES),
    _m3("megamem", 64, 15.25),
    _m3("megamem", 128, 15.25),
    _m3("ultramem", 32, 30.5),
    _m3("ultramem", 64, 30.5),
    _m3("ultramem", 128, 30.5),
    EDGE_A3,
)

AVAILABLE_SERIES = ("c3", "m3", "a3")

ARM_SERIES = frozenset({"t2a", "c4a"})
"""Arm-based families. Named so the parity rule can say *why* rather than just "unknown"."""

HYPERDISK_BALANCED = DiskType(
    name="hyperdisk-balanced",
    description="Hyperdisk Balanced — the only block storage type in Cloud de Confiance",
    default_size_gb=100,
    minimum_size_gb=4,
    maximum_size_gb=65536,
)

DISK_TYPES: tuple[DiskType, ...] = (HYPERDISK_BALANCED,)

SQL_TIERS: tuple[str, ...] = tuple(f"db-perf-optimized-C-{cpus}" for cpus in C3_SIZES)
"""Cloud SQL machine types.

Cloud SQL in Cloud de Confiance runs on the same C3 shapes Compute Engine offers, which is
why the vCPU counts are :data:`C3_SIZES` rather than a second hand-maintained list.
https://documentation.s3ns.fr/sql/docs/tpc-differences
"""

SQL_STORAGE_TYPES: tuple[str, ...] = (
    "HYPERDISK_BALANCED",
    "HYPERDISK_BALANCED_HIGH_AVAILABILITY",
)
"""Cloud SQL sees Hyperdisk under a screaming-snake name; ``PD_SSD`` and ``PD_HDD`` are gone."""

H100 = AcceleratorType(
    name="nvidia-h100-80gb",
    description="NVIDIA H100 80GB",
    maximum_cards_per_instance=8,
)

ACCELERATOR_TYPES: tuple[AcceleratorType, ...] = (H100,)

IMAGE_FAMILIES: tuple[ImageFamily, ...] = (
    ImageFamily(
        family="debian-12",
        project="debian-cloud",
        name="debian-12-bookworm-v20260701",
        description="Debian 12 (bookworm)",
    ),
    ImageFamily(
        family="ubuntu-2204-lts",
        project="ubuntu-os-cloud",
        name="ubuntu-2204-jammy-v20260701",
        description="Ubuntu 22.04 LTS",
    ),
    ImageFamily(
        family="ubuntu-2404-lts-amd64",
        project="ubuntu-os-cloud",
        name="ubuntu-2404-noble-amd64-v20260701",
        description="Ubuntu 24.04 LTS",
    ),
    ImageFamily(
        family="rocky-linux-9",
        project="rocky-linux-cloud",
        name="rocky-linux-9-v20260701",
        description="Rocky Linux 9",
    ),
    ImageFamily(
        family="cos-117-lts",
        project="cos-cloud",
        name="cos-117-18613-0-95",
        description="Container-Optimized OS 117 LTS",
    ),
)

_MACHINE_TYPES_BY_NAME = {machine.name: machine for machine in MACHINE_TYPES}
_DISK_TYPES_BY_NAME = {disk.name: disk for disk in DISK_TYPES}
_ACCELERATORS_BY_NAME = {accelerator.name: accelerator for accelerator in ACCELERATOR_TYPES}
_IMAGES_BY_FAMILY = {image.family: image for image in IMAGE_FAMILIES}


def machine_type(name: str) -> MachineType | None:
    return _MACHINE_TYPES_BY_NAME.get(name)


def disk_type(name: str) -> DiskType | None:
    return _DISK_TYPES_BY_NAME.get(name)


def accelerator_type(name: str) -> AcceleratorType | None:
    return _ACCELERATORS_BY_NAME.get(name)


def image_family(family: str) -> ImageFamily | None:
    return _IMAGES_BY_FAMILY.get(family)


def series_of(machine_type_name: str) -> str:
    """``c3-standard-4`` -> ``c3``. Used to explain *which* family was refused."""
    return machine_type_name.split("-", 1)[0].lower()


def is_arm(machine_type_name: str) -> bool:
    return series_of(machine_type_name) in ARM_SERIES
