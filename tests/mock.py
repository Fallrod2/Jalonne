"""Deterministic tests of the evaluator with scripted Git replies."""
import json
import os
import subprocess as sp
import sys


def invoke(*args, scenario=""):
    return sp.run([sys.argv[1], *args], env=dict(os.environ, SCENARIO=scenario),
                  text=True, capture_output=True, timeout=5)


def parse(result):
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        raise AssertionError(f"no JSON from {result.args}, exit status {result.returncode}, "
                             f"stderr:\n{result.stderr}") from None


def case(scenario, code, key, state, detail=None, opts=()):
    res = invoke("receipt", "--json", *opts, scenario=scenario)
    report = parse(res)
    assert res.returncode == code == report["exit_code"], (scenario, report, code)
    assert any(c["id"] == key and c["status"] == state
               and (detail is None or c["detail"] == detail)
               for c in report["checks"]), report
    print(scenario, key, state)


if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")
case('clean', 0, 'revision', 'PASS', 'synchronized')
case('none', 1, 'remote', 'FAIL', 'origin is not configured in this repository')
case('unavailable', 2, 'remote_commit', 'UNKNOWN')
case('ahead', 1, 'unpushed', 'FAIL')
case('behind', 1, 'revision', 'FAIL', 'behind')
case('diverge', 1, 'revision', 'FAIL', 'divergent')
case('file', 1, 'required_file', 'FAIL', 'x"\n', ('--require', 'x"\n'))
case('present', 0, 'required_file', 'PASS', 'Makefile', ('--require', 'Makefile'))
case('dirty', 1, 'untracked', 'WARNING')
case('dirty', 1, 'staged', 'WARNING')
case('dirty', 1, 'unstaged', 'WARNING')
for scenario in ('status-unterminated', 'status-short', 'status-separator'):
    case(scenario, 2, 'worktree', 'UNKNOWN', 'Git scan failed, check git status')
case('detach', 2, 'target', 'UNKNOWN')
case('detach', 0, 'revision', 'PASS', opts=('--branch', 'main'))
case('missing', 1, 'remote_commit', 'FAIL', opts=('--tag', 'v1'))
case('tag', 0, 'revision', 'PASS', opts=('--tag', 'v1'))
case('unborn', 2, 'head', 'UNKNOWN')
case('shallow', 2, 'unpushed', 'UNKNOWN')
case('absent', 2, 'object', 'UNKNOWN')
case('filter', 2, 'worktree', 'UNKNOWN')
case('assumed', 2, 'worktree', 'UNKNOWN', 'index flags may hide edits, check git ls-files -v :/')
case('absent-flag', 2, 'worktree', 'UNKNOWN', 'index flags may hide edits, check git ls-files -v :/')
case('no-flags', 2, 'worktree', 'UNKNOWN', 'Git scan failed, check git status')
case('bad-flags', 2, 'worktree', 'UNKNOWN', 'Git scan failed, check git status')
case('cut-flags', 2, 'worktree', 'UNKNOWN', 'Git scan failed, check git status')
case('filter', 2, 'conflicts', 'PASS', 'none')
case('filter-conflict', 2, 'conflicts', 'FAIL', 'unmerged entries')
case('offline', 2, 'remote_commit', 'UNKNOWN', opts=('--offline',))
case('ignore-unknown', 2, 'directory', 'UNKNOWN')
case('ignore-cut', 2, 'directory', 'UNKNOWN')
case('switched', 2, 'snapshot', 'UNKNOWN')
case('tag', 0, 'expected_commit', 'PASS', opts=('--tag', 'v1', '--expect', 'a'*40))
case('clean', 1, 'expected_commit', 'FAIL', opts=('--expect', 'b'*40))
case('missing', 1, 'expected_commit', 'SKIPPED', opts=('--expect', 'a'*40))
case('offline', 2, 'expected_commit', 'SKIPPED', opts=('--expect', 'a'*40, '--offline'))

# A command without a scripted reply stops the adapter and names what is missing.
result = invoke("receipt", "--json", scenario="local-receipt")
assert result.returncode < 0, result
for text in ("tests/mock_git.c", "for: git version\n", "scenario: local-receipt\n"):
    assert text in result.stderr, result
try:
    parse(result)
except AssertionError as error:
    assert f"exit status {result.returncode}" in str(error) and result.stderr in str(error), error
else:
    raise AssertionError("a command without JSON was accepted")

# The local command can only resolve a commit and inspect that pinned tree.
for scenario in ("local-moved", "local-corrupt"):
    result = invoke("spec", "check", "examples/c.rules", "--json", scenario=scenario)
    report = parse(result)
    assert result.returncode == report["exit_code"] == 2
    checks = report["checks"]
    if scenario == "local-moved":
        assert checks[1]["status"] == "PASS"
        assert checks[-1]["id"] == "snapshot" and checks[-1]["status"] == "UNKNOWN"
    else:
        assert all(row["status"] == "UNKNOWN" for row in checks[1:])
    print("ok", scenario)
