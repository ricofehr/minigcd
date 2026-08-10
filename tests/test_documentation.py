"""The ``documentation/`` folder, pinned to the catalog.

Prose cannot be tested, but the facts around it can. These assertions cover the parts most
likely to go stale — a service added without a page, an endpoint renamed, a parity rule id
cited that no longer exists — so the folder fails the suite instead of quietly lying.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from minis3ns.domain import catalog

DOCS = Path(__file__).resolve().parent.parent / "documentation"
PARITY_SOURCE = Path(__file__).resolve().parent.parent / "minis3ns" / "application" / "parity.py"

REQUIRED_SECTIONS = ("## What it is", "## On Cloud de Confiance", "## In minis3ns", "## Terraform")

BACKTICKED = re.compile(r"`([a-z][a-z0-9-]*)`")
"""Any lower-case identifier in backticks. Intersected with the real rule ids, so exact."""

RULE_CITATION = re.compile(
    r"(?:parity rule|fails with|refused with|Enforced by the)\s+`([a-z0-9-]+)`"
)
"""The forms the pages use to name a rule.

Matching every kebab-case token instead would flag `network-endpoint-group` or
`service-account` the moment someone wrote one, and point at the wrong problem.
"""

LINK = re.compile(r"\]\((?!https?:)([^)]+)\)")
"""A relative markdown link. The fragment is stripped before resolving, not excluded — a
pattern that refused to match `#` skipped `../README.md#transparent-mode` entirely."""


def folder_for(category: str) -> str:
    """``Access and resource management`` -> ``access-and-resource-management``."""
    return category.lower().replace(" ", "-")


def page_for(service: catalog.ServiceDescriptor) -> Path:
    return DOCS / folder_for(service.category) / f"{service.key}.md"


def _link_targets(text: str) -> list[str]:
    return LINK.findall(text)


def _resolve(base: Path, target: str) -> Path:
    """Resolve a link relative to ``base``, dropping any fragment.

    ``base / target`` alone would let an absolute target silently escape the folder, because
    pathlib lets an absolute right-hand operand win.
    """
    path = target.split("#", 1)[0] or "README.md"
    return (base / path.lstrip("/")).resolve()


EMULATED = list(catalog.emulated())
PAGES = sorted(path for path in DOCS.rglob("*.md") if path.name != "README.md")


class TestCoverage:
    @pytest.mark.parametrize("service", EMULATED, ids=lambda service: service.key)
    def test_every_emulated_service_has_a_page(self, service):
        assert page_for(service).is_file(), f"missing documentation for {service.key}"

    def test_every_page_belongs_to_a_service(self):
        expected = {page_for(service) for service in EMULATED}
        assert set(PAGES) == expected


class TestPageStructure:
    @pytest.mark.parametrize("page", PAGES, ids=lambda page: page.stem)
    def test_has_the_required_sections(self, page):
        text = page.read_text()
        missing = [section for section in REQUIRED_SECTIONS if section not in text]
        assert not missing, f"{page.name} is missing {missing}"

    @pytest.mark.parametrize("page", PAGES, ids=lambda page: page.stem)
    def test_states_its_real_endpoint(self, page):
        service = catalog.get(page.stem)
        assert service is not None
        assert service.service_name() in page.read_text()

    @pytest.mark.parametrize("page", PAGES, ids=lambda page: page.stem)
    def test_states_its_local_root(self, page):
        """The synthetic root is how a reader reaches the service in override mode."""
        service = catalog.get(page.stem)
        assert service is not None
        root = f"{service.synthetic_root}/{service.default_version}/"
        assert root in page.read_text(), f"{page.name} does not mention {root}"

    @pytest.mark.parametrize("page", PAGES, ids=lambda page: page.stem)
    def test_starts_with_the_service_title(self, page):
        service = catalog.get(page.stem)
        assert service is not None
        assert page.read_text().startswith(f"# {service.title}\n")


@pytest.fixture(scope="session")
def readme() -> str:
    return (DOCS / "README.md").read_text()


@pytest.fixture(scope="session")
def known_rules() -> set[str]:
    """Every rule id ``ParityRules`` can raise, read from the source."""
    return set(re.findall(r'_violation\(\s*"([a-z0-9-]+)"', PARITY_SOURCE.read_text()))


class TestIndex:
    @pytest.mark.parametrize("page", PAGES, ids=lambda page: page.stem)
    def test_readme_links_every_page(self, readme, page):
        link = f"{page.parent.name}/{page.name}"
        assert link in readme, f"documentation/README.md does not link {link}"

    def test_every_readme_link_resolves(self, readme):
        for target in _link_targets(readme):
            assert _resolve(DOCS, target).exists(), f"broken link in README: {target}"

    def test_page_cross_links_resolve(self):
        for page in PAGES:
            for target in _link_targets(page.read_text()):
                assert _resolve(
                    page.parent, target
                ).exists(), f"broken link in {page.name}: {target}"

    def test_the_transparent_mode_link_is_actually_checked(self):
        """A link carrying a fragment used to be skipped by the pattern, not verified."""
        assert "../README.md#transparent-mode" in _link_targets((DOCS / "README.md").read_text())


class TestParityRuleCitations:
    """Pages name parity rules by id, so the doc and the error message stay in one vocabulary."""

    def test_the_rules_are_discoverable(self, known_rules):
        assert {"single-region", "machine-type", "sql-tier"} <= known_rules

    @pytest.mark.parametrize("page", PAGES, ids=lambda page: page.stem)
    def test_cited_rules_exist(self, page, known_rules):
        """A rule named in prose must be a real rule — catches a typo, not every identifier."""
        unknown = set(RULE_CITATION.findall(page.read_text())) - known_rules
        assert not unknown, f"{page.name} cites unknown parity rule(s) {sorted(unknown)}"

    def test_the_documented_rules_are_actually_cited(self, known_rules):
        """Every rule should be findable from the docs, or a reader cannot look one up."""
        cited: set[str] = set()
        for page in PAGES:
            cited |= set(BACKTICKED.findall(page.read_text())) & known_rules
        uncited = known_rules - cited
        assert not uncited, f"parity rules documented nowhere: {sorted(uncited)}"
