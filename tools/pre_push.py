"""The pre-push guard: gates run with their real exit codes, and no commit goes
to a branch whose pull request has already merged (RIGOR rules 1 and 6).

Git runs this through ``.githooks/pre-push`` once a clone opts in:

    git config core.hooksPath .githooks

Standard library only.
"""

import json
import re
import subprocess
import sys
from collections.abc import Callable
from urllib.parse import quote
from urllib.request import Request, urlopen

_GATES = (["ruff", "check", "."], ["ruff", "format", "--check", "."])
_BRANCH = "refs/heads/"


def repository(remote: str) -> str:
    """``owner/name`` from a GitHub remote address."""
    match = re.fullmatch(
        r"(?:https://github\.com/|git@github\.com:)([^/]+/[^/]+?)(?:\.git)?", remote
    )
    if match is None:
        raise ValueError(f"{remote} is not a GitHub repository; cannot check its pull requests")
    return match[1]


def refusal(branch: str, pulls: list[dict]) -> str | None:
    """Why ``branch`` must not be pushed, given its pull requests; None if it may be."""
    if branch in ("main", "master"):
        return f"{branch} only changes through a pull request"
    merged = [pull["number"] for pull in pulls if pull["merged_at"]]
    if merged and not any(pull["state"] == "open" for pull in pulls):
        return (
            f"{branch} already merged as #{max(merged)}, so CI would not run on this push. "
            f"Move the commits to a new branch from main."
        )
    return None


def pull_requests(repo: str, branch: str) -> list[dict]:
    """Every pull request ever opened from ``branch``; public, so no token."""
    head = quote(f"{repo.split('/')[0]}:{branch}")
    request = Request(
        f"https://api.github.com/repos/{repo}/pulls?state=all&per_page=100&head={head}",
        headers={"User-Agent": "pre-push-hook"},
    )
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def main(
    remote: str,
    refs: str,
    *,
    lookup: Callable[[str, str], list[dict]] = pull_requests,
    run: Callable[[list[str]], subprocess.CompletedProcess] = subprocess.run,
    say: Callable[[str], None] = print,
) -> int:
    """Check one push. ``refs`` is what git feeds the hook, one line per ref:
    local name, local commit, remote name, remote commit. Nonzero stops it."""
    branches = []
    for line in refs.splitlines():
        local, _, target, _ = line.split()
        if target.startswith(_BRANCH) and local != "(delete)":
            branches.append(target.removeprefix(_BRANCH))
    if not branches:
        return 0

    problems = []
    for branch in branches:
        try:
            problem = refusal(branch, lookup(repository(remote), branch))
        except (OSError, ValueError) as error:
            problem = f"could not check {branch}'s pull requests: {error}"
        if problem:
            problems.append(problem)
    for gate in _GATES:
        if run([sys.executable, "-m", *gate]).returncode != 0:
            problems.append(f"{' '.join(gate)} failed")

    for problem in problems:
        say(f"push refused: {problem}")
    if problems:
        say("(git push --no-verify skips this check)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[2], sys.stdin.read()))
