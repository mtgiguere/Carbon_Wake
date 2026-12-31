"""Contract for the vulnerability exceptions list (ADR-0019).

An ignored vulnerability is a debt with a reason attached. One file lists
them; the CI gate ignores exactly those, and the scheduled recheck says when
one can be paid off. An audit that did not really look at the package must
never read as "resolved".

Written test-first per TDD_CONTRACT.md.
"""

import json
from pathlib import Path

import pytest
import vuln_exceptions as ve

_REPO = Path(__file__).parents[2]

_ENTRY = """
[[exception]]
id = "CVE-2026-1"
package = "pillow"
added = 2026-12-31
reason = "feature not used"
"""


def _file(tmp_path, text: str) -> Path:
    path = tmp_path / "exceptions.toml"
    path.write_text(text, encoding="utf-8")
    return path


def _audit(tmp_path, *dependencies: dict) -> Path:
    path = tmp_path / "audit.json"
    path.write_text(json.dumps({"dependencies": list(dependencies), "fixes": []}), encoding="utf-8")
    return path


def _pillow(vuln_id="CVE-2026-1", aliases=(), fixes=(), version="13.0.0") -> dict:
    vuln = {"id": vuln_id, "aliases": list(aliases), "fix_versions": list(fixes)}
    return {"name": "pillow", "version": version, "vulns": [vuln]}


def test_the_gate_ignores_exactly_the_listed_ids(tmp_path, capsys):
    second = _ENTRY.replace("CVE-2026-1", "CVE-2026-2")

    assert ve.main(["args", str(_file(tmp_path, _ENTRY + second))]) == 0
    assert capsys.readouterr().out.split() == [
        "--ignore-vuln",
        "CVE-2026-1",
        "--ignore-vuln",
        "CVE-2026-2",
    ]


def test_an_empty_list_ignores_nothing(tmp_path, capsys):
    assert ve.main(["args", str(_file(tmp_path, ""))]) == 0
    assert capsys.readouterr().out.strip() == ""


@pytest.mark.parametrize("field", ["id", "package", "added", "reason"])
def test_an_exception_missing_a_field_is_refused(tmp_path, field):
    """No silent ignores: every one says what, where, when, and why."""
    text = "\n".join(line for line in _ENTRY.splitlines() if not line.startswith(field))

    with pytest.raises(ValueError, match=field):
        ve.load_exceptions(_file(tmp_path, text))


def test_a_blank_reason_is_refused(tmp_path):
    with pytest.raises(ValueError, match="reason"):
        ve.load_exceptions(_file(tmp_path, _ENTRY.replace("feature not used", " ")))


def _recheck(tmp_path, capsys, *dependencies: dict) -> str:
    args = ["recheck", str(_file(tmp_path, _ENTRY)), str(_audit(tmp_path, *dependencies))]
    assert ve.main(args) == 0
    return capsys.readouterr().out


def test_a_vulnerability_still_without_a_fix_reports_nothing(tmp_path, capsys):
    assert _recheck(tmp_path, capsys, _pillow()) == ""


def test_a_published_fix_is_reported_with_its_version(tmp_path, capsys):
    report = _recheck(tmp_path, capsys, _pillow(fixes=["13.0.1"]))

    assert "CVE-2026-1" in report
    assert "pillow" in report
    assert "13.0.1" in report


def test_a_vulnerability_known_by_an_alias_is_still_recognised(tmp_path, capsys):
    """Advisories get renamed (CVE to PYSEC); that must not look like a fix."""
    assert _recheck(tmp_path, capsys, _pillow("PYSEC-2026-9", aliases=["CVE-2026-1"])) == ""


def test_a_vulnerability_gone_from_the_installed_version_is_reported(tmp_path, capsys):
    """A fresh install picks up the fixed release by itself, so the usual sign
    of a fix is that the audit no longer finds the vulnerability."""
    report = _recheck(tmp_path, capsys, {"name": "Pillow", "version": "13.0.1", "vulns": []})

    assert "CVE-2026-1" in report
    assert "13.0.1" in report


@pytest.mark.parametrize("dependencies", [[], [{"name": "pillow", "skip_reason": "not on PyPI"}]])
def test_a_package_that_was_not_audited_is_an_error_not_a_fix(tmp_path, dependencies):
    with pytest.raises(ValueError, match="pillow was not audited"):
        ve.recheck(
            ve.load_exceptions(_file(tmp_path, _ENTRY)),
            json.loads(_audit(tmp_path, *dependencies).read_text(encoding="utf-8")),
        )


def test_the_repository_exceptions_file_is_valid():
    ve.load_exceptions(_REPO / ".github" / "vuln-exceptions.toml")
