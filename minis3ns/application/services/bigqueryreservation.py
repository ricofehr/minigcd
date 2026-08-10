"""BigQuery Reservation v1 — capacity commitments, reservations and assignments.

Capacity is bought as a commitment, carved into reservations, and pointed at projects by
assignments. The emulator tracks the arithmetic — a reservation cannot hand out more slots than
its commitments bought — because over-allocating slots is exactly the mistake this API exists
to prevent, and it is cheap to reproduce.

Cloud de Confiance is one region, so every commitment and reservation lives in
``u-france-east1``; a multi-region reservation is refused by the shared location rule.
"""

from __future__ import annotations

from typing import Any

from ...domain.errors import AlreadyExists, FailedPrecondition, InvalidArgument, NotFound
from ...domain.names import validate_gce_name
from ..payload import as_bool, as_enum, as_int, as_str
from .base import ServiceDeps

RESERVATIONS = "bqr_reservations"
COMMITMENTS = "bqr_capacity_commitments"
ASSIGNMENTS = "bqr_assignments"

DEFAULT_EDITION = "ENTERPRISE_PLUS"
JOB_TYPES = ("QUERY", "PIPELINE", "ML_EXTERNAL", "BACKGROUND", "CONTINUOUS")

# ``google-cloud-bigquery-reservation`` asks for ``$alt=json;enum-encoding=int``.
# See :func:`minis3ns.application.payload.as_enum`.
JOB_TYPE_BY_NUMBER = {1: "PIPELINE", 2: "QUERY", 3: "ML_EXTERNAL", 4: "BACKGROUND", 6: "CONTINUOUS"}
EDITION_BY_NUMBER = {1: "STANDARD", 2: "ENTERPRISE", 3: "ENTERPRISE_PLUS"}
PLAN_BY_NUMBER = {2: "MONTHLY", 3: "FLEX", 4: "ANNUAL", 5: "TRIAL", 6: "NONE", 10: "THREE_YEAR"}


class BigQueryReservationService:
    """Use cases for bigqueryreservation.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    # --- capacity commitments -----------------------------------------------------------

    def create_capacity_commitment(
        self, project_id: str, location: str, commitment_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.deps.parity.check_location(location)
        commitment_id = commitment_id or self.deps.ids.next_id()[:12]
        name = self._name(project_id, location, "capacityCommitments", commitment_id)
        if self.deps.store.get(COMMITMENTS, name) is not None:
            raise AlreadyExists(f"Capacity commitment {name!r} already exists.")
        commitment = {
            "name": name,
            "slotCount": str(as_int(payload, "slotCount")),
            "plan": as_enum(payload, "plan", PLAN_BY_NUMBER, "ANNUAL"),
            "state": "ACTIVE",
            "edition": as_enum(payload, "edition", EDITION_BY_NUMBER, DEFAULT_EDITION),
            "renewalPlan": as_str(payload, "renewalPlan"),
            "commitmentStartTime": self.deps.clock.now_rfc3339(),
            "commitmentEndTime": self.deps.clock.rfc3339_in(365 * 24 * 3600),
        }
        self.deps.store.put(COMMITMENTS, name, commitment)
        return commitment

    def get_capacity_commitment(self, name: str) -> dict[str, Any]:
        commitment = self.deps.store.get(COMMITMENTS, name)
        if commitment is None:
            raise NotFound(f"Capacity commitment {name!r} not found.")
        return commitment

    def list_capacity_commitments(self, parent: str) -> dict[str, Any]:
        return {
            "capacityCommitments": [
                commitment
                for _, commitment in self.deps.store.scan(
                    COMMITMENTS, f"{parent}/capacityCommitments/"
                )
            ]
        }

    def patch_capacity_commitment(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        commitment = self.get_capacity_commitment(name)
        for field in ("plan", "renewalPlan"):
            if field in payload:
                commitment[field] = as_str(payload, field)
        self.deps.store.put(COMMITMENTS, name, commitment)
        return commitment

    def delete_capacity_commitment(self, name: str) -> dict[str, Any]:
        self.get_capacity_commitment(name)
        self.deps.store.delete(COMMITMENTS, name)
        return {}

    # --- reservations -------------------------------------------------------------------

    def create_reservation(
        self, project_id: str, location: str, reservation_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.deps.parity.check_location(location)
        if not reservation_id:
            raise InvalidArgument("Query parameter 'reservationId' is required.")
        validate_gce_name("reservation", reservation_id)
        name = self._name(project_id, location, "reservations", reservation_id)
        if self.deps.store.get(RESERVATIONS, name) is not None:
            raise AlreadyExists(f"Reservation {name!r} already exists.")

        slots = as_int(payload, "slotCapacity")
        self._check_capacity(project_id, location, slots, exclude=name)
        reservation = {
            "name": name,
            "slotCapacity": str(slots),
            "ignoreIdleSlots": as_bool(payload, "ignoreIdleSlots"),
            "edition": as_enum(payload, "edition", EDITION_BY_NUMBER, DEFAULT_EDITION),
            "concurrency": str(as_int(payload, "concurrency")),
            "creationTime": self.deps.clock.now_rfc3339(),
            "updateTime": self.deps.clock.now_rfc3339(),
            "multiRegionAuxiliary": False,
        }
        if payload.get("autoscale"):
            reservation["autoscale"] = payload["autoscale"]
        self.deps.store.put(RESERVATIONS, name, reservation)
        return reservation

    def get_reservation(self, name: str) -> dict[str, Any]:
        reservation = self.deps.store.get(RESERVATIONS, name)
        if reservation is None:
            raise NotFound(f"Reservation {name!r} not found.")
        return reservation

    def list_reservations(self, parent: str) -> dict[str, Any]:
        return {
            "reservations": [
                reservation
                for _, reservation in self.deps.store.scan(RESERVATIONS, f"{parent}/reservations/")
            ]
        }

    def patch_reservation(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        reservation = self.get_reservation(name)
        if "slotCapacity" in payload:
            project_id, location = _parse_location(name)
            self._check_capacity(
                project_id, location, as_int(payload, "slotCapacity"), exclude=name
            )
            reservation["slotCapacity"] = str(as_int(payload, "slotCapacity"))
        if "ignoreIdleSlots" in payload:
            reservation["ignoreIdleSlots"] = as_bool(payload, "ignoreIdleSlots")
        if "autoscale" in payload:
            reservation["autoscale"] = payload["autoscale"]
        reservation["updateTime"] = self.deps.clock.now_rfc3339()
        self.deps.store.put(RESERVATIONS, name, reservation)
        return reservation

    def delete_reservation(self, name: str) -> dict[str, Any]:
        self.get_reservation(name)
        assignments = list(self.deps.store.scan(ASSIGNMENTS, f"{name}/"))
        if assignments:
            raise FailedPrecondition(
                f"Reservation {name!r} still has {len(assignments)} assignment(s); delete them "
                "first."
            )
        self.deps.store.delete(RESERVATIONS, name)
        return {}

    # --- assignments --------------------------------------------------------------------

    def create_assignment(
        self, parent: str, assignment_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.get_reservation(parent)
        job_type = as_enum(payload, "jobType", JOB_TYPE_BY_NUMBER, "QUERY")
        if job_type not in JOB_TYPES:
            raise InvalidArgument(
                f"Field 'jobType' must be one of {', '.join(JOB_TYPES)}, got {job_type!r}."
            )
        assignee = as_str(payload, "assignee")
        if not assignee:
            raise InvalidArgument(
                "Field 'assignee' is required, e.g. 'projects/s3ns:demo-project'."
            )
        assignment_id = assignment_id or self.deps.ids.next_id()[:12]
        name = f"{parent}/assignments/{assignment_id}"
        if self.deps.store.get(ASSIGNMENTS, name) is not None:
            raise AlreadyExists(f"Assignment {name!r} already exists.")
        assignment = {
            "name": name,
            "assignee": assignee,
            "jobType": job_type,
            "state": "ACTIVE",
        }
        self.deps.store.put(ASSIGNMENTS, name, assignment)
        return assignment

    def list_assignments(self, parent: str) -> dict[str, Any]:
        """``parent`` may end in ``reservations/-``, meaning every reservation in the location."""
        prefix = parent[: -len("/-")] + "/" if parent.endswith("/-") else f"{parent}/assignments/"
        return {
            "assignments": [
                assignment for _, assignment in self.deps.store.scan(ASSIGNMENTS, prefix)
            ]
        }

    def delete_assignment(self, name: str) -> dict[str, Any]:
        if self.deps.store.get(ASSIGNMENTS, name) is None:
            raise NotFound(f"Assignment {name!r} not found.")
        self.deps.store.delete(ASSIGNMENTS, name)
        return {}

    def move_assignment(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        assignment = self.deps.store.get(ASSIGNMENTS, name)
        if assignment is None:
            raise NotFound(f"Assignment {name!r} not found.")
        destination = as_str(payload, "destinationId")
        self.get_reservation(destination)
        self.deps.store.delete(ASSIGNMENTS, name)
        moved = {**assignment, "name": f"{destination}/assignments/{name.rsplit('/', 1)[-1]}"}
        self.deps.store.put(ASSIGNMENTS, moved["name"], moved)
        return moved

    def search_all_assignments(self, query: str) -> dict[str, Any]:
        """``query`` is ``assignee=projects/p``; anything else lists everything."""
        assignee = query.partition("assignee=")[2].strip()
        return {
            "assignments": [
                assignment
                for _, assignment in self.deps.store.scan(ASSIGNMENTS)
                if not assignee or assignment["assignee"] == assignee
            ]
        }

    # --- helpers ------------------------------------------------------------------------

    def _check_capacity(self, project_id: str, location: str, requested: int, exclude: str) -> None:
        """Reservations cannot collectively exceed the slots the commitments bought."""
        parent = f"projects/{project_id}/locations/{location}"
        purchased = sum(
            int(commitment["slotCount"])
            for _, commitment in self.deps.store.scan(COMMITMENTS, f"{parent}/")
        )
        if not purchased:
            return
        allocated = sum(
            int(reservation["slotCapacity"])
            for name, reservation in self.deps.store.scan(RESERVATIONS, f"{parent}/")
            if name != exclude
        )
        if allocated + requested > purchased:
            raise FailedPrecondition(
                f"Reserving {requested} slots would allocate {allocated + requested} of the "
                f"{purchased} slots purchased in {location}. Buy a larger capacity commitment "
                "or shrink another reservation."
            )

    def _name(self, project_id: str, location: str, collection: str, resource_id: str) -> str:
        return f"projects/{project_id}/locations/{location}/{collection}/{resource_id}"


def _parse_location(name: str) -> tuple[str, str]:
    parts = name.split("/")
    return parts[1], parts[3]
