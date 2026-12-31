"""Rules the CI configuration itself must keep (ADR-0020).

Each one is here because its absence cost us: three of the project's first
four CI failures were a dependency changing under us, merges to main were
cancelled before CI finished, and the site published without waiting for CI.

Written test-first per TDD_CONTRACT.md.
"""

from pathlib import Path

import pytest
import yaml

_REPO = Path(__file__).parents[2]
_WORKFLOWS = _REPO / ".github" / "workflows"


def _workflow(name: str) -> dict:
    # BaseLoader keeps every scalar a string; YAML 1.1 reads a bare `on` as True.
    return yaml.load((_WORKFLOWS / name).read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


def _commands(workflow: dict) -> str:
    jobs = workflow["jobs"].values()
    return "\n".join(step.get("run", "") for job in jobs for step in job.get("steps", []))


def test_the_site_publishes_only_after_every_other_ci_job_has_passed():
    jobs = _workflow("ci.yml")["jobs"]
    publish = jobs["publish"]
    assert set(publish["needs"]) == set(jobs) - {"publish"}
    assert publish["uses"] == "./.github/workflows/pages.yml"
    assert publish["if"] == "github.event_name == 'push' && github.ref == 'refs/heads/main'"


def test_publishing_never_starts_from_a_push_of_its_own():
    assert set(_workflow("pages.yml")["on"]) == {"workflow_call", "workflow_dispatch"}


def test_a_newer_merge_never_cancels_a_running_check_of_main():
    concurrency = _workflow("ci.yml")["concurrency"]
    assert concurrency["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"


@pytest.mark.parametrize("name", ["ci.yml", "pages.yml", "vuln-recheck.yml"])
def test_every_install_uses_the_pinned_versions(name):
    installs = [
        line.strip()
        for line in _commands(_workflow(name)).splitlines()
        if "pip install" in line and "--upgrade pip" not in line
    ]
    assert installs
    for line in installs:
        assert "-c constraints.txt" in line


def test_the_deployed_image_uses_the_pinned_versions():
    dockerfile = (_REPO / "Dockerfile").read_text(encoding="utf-8")
    assert "pip install --no-cache-dir -c constraints.txt . gunicorn" in dockerfile


def test_ci_refuses_an_installed_package_that_is_not_pinned():
    assert "! pip freeze --exclude-editable | grep -vxFf constraints.txt" in _commands(
        _workflow("ci.yml")
    )


def test_pins_are_exact_and_updates_arrive_on_a_schedule():
    lines = (_REPO / "constraints.txt").read_text(encoding="utf-8").splitlines()
    pins = [line for line in lines if line and not line.startswith("#")]
    assert pins
    assert all(line.count("==") == 1 for line in pins)

    config = yaml.load(
        (_REPO / ".github" / "dependabot.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader
    )
    updates = {u["package-ecosystem"]: u["schedule"]["interval"] for u in config["updates"]}
    assert updates == {"pip": "weekly", "github-actions": "weekly"}
