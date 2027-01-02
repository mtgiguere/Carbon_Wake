"""The vulnerability exceptions list, read by CI and by its scheduled recheck.

    python tools/vuln_exceptions.py args    FILE         # flags for pip-audit
    python tools/vuln_exceptions.py recheck FILE AUDIT   # report; empty = nothing to do

AUDIT is the output of ``pip-audit --format json`` run WITHOUT the exceptions.
Standard library only, so it runs before anything is installed (ADR-0019).
"""

import json
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class VulnException:
    """One ignored vulnerability: what, where, since when, and why."""

    id: str
    package: str
    added: str
    reason: str


def load_exceptions(path: Path) -> tuple[VulnException, ...]:
    """The listed exceptions; one missing or blanking any field is refused."""
    entries = tomllib.loads(path.read_text(encoding="utf-8")).get("exception", [])
    exceptions = []
    for entry in entries:
        values = {
            field: str(entry.get(field, "")).strip()
            for field in ("id", "package", "added", "reason")
        }
        for field, value in values.items():
            if not value:
                raise ValueError(f"exception {entry!r} has no {field}")
        exceptions.append(VulnException(**values))
    return tuple(exceptions)


def recheck(exceptions: tuple[VulnException, ...], audit: dict) -> list[str]:
    """One line per exception that can now be acted on.

    Raises ``ValueError`` when the audit never examined an exception's
    package: not looking is not the same as finding nothing.
    """
    audited = {d["name"].lower(): d for d in audit["dependencies"] if "vulns" in d}
    findings = []
    for exception in exceptions:
        dependency = audited.get(exception.package.lower())
        if dependency is None:
            raise ValueError(f"{exception.package} was not audited; cannot recheck {exception.id}")
        matches = [
            vuln
            for vuln in dependency["vulns"]
            if exception.id in (vuln["id"], *vuln.get("aliases", []))
        ]
        subject = f"**{exception.id}** ({exception.package}, ignored since {exception.added})"
        if not matches:
            findings.append(
                f"{subject}: no longer reported for the installed version "
                f"{dependency['version']}. Remove the exception."
            )
            continue
        fixes = sorted({fix for vuln in matches for fix in vuln["fix_versions"]})
        if fixes:
            findings.append(
                f"{subject}: fixed in {', '.join(fixes)}, but {dependency['version']} is "
                f"installed. Upgrade, then remove the exception."
            )
    return findings


def main(argv: list[str]) -> int:
    """``args FILE`` prints pip-audit's ignore flags; ``recheck FILE AUDIT`` prints findings."""
    command, path, *rest = argv
    exceptions = load_exceptions(Path(path))
    if command == "args":
        print(" ".join(f"--ignore-vuln {exception.id}" for exception in exceptions))
    elif command == "recheck":
        for finding in recheck(exceptions, json.loads(Path(rest[0]).read_text(encoding="utf-8"))):
            print(f"- {finding}")
    else:
        raise SystemExit(f"unknown command {command!r}; expected args or recheck")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
