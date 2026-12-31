"""Contract for the pre-push guard (RIGOR rules 1 and 6).

Commits were twice pushed to a branch whose pull request had already merged,
so no CI ran on them; and a failing gate was twice hidden by piping its
output. Both rules were written down and broken again. This runs them.

Written test-first per TDD_CONTRACT.md.
"""

import subprocess

import pre_push
import pytest


def _pull(state: str, merged: bool = False, number: int = 7) -> dict:
    return {
        "number": number,
        "state": state,
        "merged_at": "2026-12-31T00:00:00Z" if merged else None,
    }


@pytest.mark.parametrize(
    "pulls",
    [
        [],
        [_pull("open")],
        [_pull("closed")],
        [_pull("closed", merged=True), _pull("open", number=8)],
    ],
    ids=["no pull request yet", "open", "closed unmerged", "merged, then a new one opened"],
)
def test_a_branch_that_ci_will_check_may_be_pushed(pulls):
    assert pre_push.refusal("feat/x", pulls) is None


def test_a_branch_whose_pull_request_already_merged_is_refused():
    message = pre_push.refusal("feat/x", [_pull("closed", merged=True, number=32)])
    assert "feat/x" in message
    assert "#32" in message
    assert "new branch" in message


def test_main_is_never_pushed_directly():
    assert "pull request" in pre_push.refusal("main", [])


@pytest.mark.parametrize(
    ("remote", "repo"),
    [
        ("https://github.com/owner/Some_Repo.git", "owner/Some_Repo"),
        ("https://github.com/owner/Some_Repo", "owner/Some_Repo"),
        ("git@github.com:owner/Some_Repo.git", "owner/Some_Repo"),
    ],
)
def test_the_repository_is_read_from_the_remote(remote, repo):
    assert pre_push.repository(remote) == repo


def test_a_remote_that_is_not_github_is_refused_by_name():
    with pytest.raises(ValueError, match=r"example\.org"):
        pre_push.repository("https://example.org/a/b.git")


def _run(refs: str, lookup, gate_codes=(0, 0)):
    codes = iter(gate_codes)
    ran = []

    def run(command):
        ran.append(command)
        return subprocess.CompletedProcess(command, next(codes))

    said = []
    code = pre_push.main(
        "https://github.com/o/r.git", refs, lookup=lookup, run=run, say=said.append
    )
    return code, ran, "\n".join(said)


_REF = "refs/heads/feat/x abc refs/heads/feat/x def\n"


def test_a_clean_push_runs_lint_and_format_and_asks_about_the_remote_branch():
    asked = []

    def lookup(repo, branch):
        asked.append((repo, branch))
        return []

    code, ran, _ = _run("refs/heads/local abc refs/heads/feat/x def\n", lookup)
    assert code == 0
    assert asked == [("o/r", "feat/x")]
    assert [command[2:] for command in ran] == [
        ["ruff", "check", "."],
        ["ruff", "format", "--check", "."],
    ]


@pytest.mark.parametrize("codes", [(1, 0), (0, 1)])
def test_a_failing_gate_stops_the_push(codes):
    code, _, said = _run(_REF, lambda *_: [], gate_codes=codes)
    assert code == 1
    assert "ruff" in said


def test_a_merged_branch_stops_the_push():
    code, _, said = _run(_REF, lambda *_: [_pull("closed", merged=True)])
    assert code == 1
    assert "#7" in said


def test_not_being_able_to_ask_is_not_an_all_clear():
    def lookup(*_):
        raise OSError("no network")

    code, _, said = _run(_REF, lookup)
    assert code == 1
    assert "no network" in said
    assert "--no-verify" in said


def test_deleting_a_branch_or_pushing_a_tag_is_not_checked():
    def lookup(*_):
        raise AssertionError("must not ask")

    deleted = f"(delete) {'0' * 40} refs/heads/feat/x abc\n"
    tag = "refs/tags/v1 abc refs/tags/v1 def\n"
    assert _run(deleted + tag, lookup)[0] == 0
