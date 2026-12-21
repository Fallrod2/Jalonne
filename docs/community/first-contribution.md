# Your first change to Jarvis

Start with a behavior you can observe. The example below follows one receipt check from the command line to a test. It needs a local checkout, a C17 compiler, Make, Git 2.45+ and Python 3.9+. You do not need an account on a forge to run it.

## Follow one check

From the checkout root, run these commands on a development branch.

```sh
make
./j receipt --help
python3 -B tests/receipt.py ./j
```

Look for the check of `Makefile` from a nested directory. The test creates a bare remote on disk and compares the working directory, index and refs before and after each receipt. It should report `PASS` because the file exists at the advertised commit.

1. Find the test case in [tests/receipt.py](../../tests/receipt.py). Follow its `receipt` helper to the JSON assertion.
2. Follow the `--require` option in [src/receipt.c](../../src/receipt.c). Check how the code distinguishes a path missing from a tree from a tree that cannot be inspected.
3. In the test only, try replacing the required path with a nonexistent one. Keep the original assertion for the first run. Confirm you see the failure you predicted. Undo only your experiment.
4. Choose a real gap below or bring one of your own. Explain the behavior in the pull request and run the [contribution checks](../../CONTRIBUTING.md).

## Candidate first issues

These are proposals. Search for current work before starting and check whether the problem still exists. Maintainers can open an issue when someone can help review it.

### Document recovery from an unknown receipt

**Reader:** Someone sees exit code 2 alongside a failed file check and does not know which problem to address first.

Add a troubleshooting table to [the command reference](../commands.md). Cover a missing target, an unreachable remote and a missing local tree. Demonstrate which check is unknown, which failure remains actionable, and how to inspect the intended branch safely. Verify every example against a disposable repository. Keep account information and real URLs out.

### Check the exact checklist size boundary

**Reader:** A course assistant wants to know whether a generated set of rules will be accepted.

Extend [tests/rules.py](../../tests/rules.py) with a 65,536-byte valid checklist padded with a comment, then append one byte. Confirm the exact limit is accepted and the oversized file exits 64. Use the same rule text in both tests. Also verify the documented count limit of 64 valid rules. Do not exercise a live service.

### Protect the terminal from an overlong branch label

**Reader:** A developer uses SSH from a narrow window.

Extend [tests/terminal.py](../../tests/terminal.py) using a valid long ASCII branch name and a 40-column pseudo-terminal. Verify that the visible label is clipped, navigation is still available and quitting restores the original terminal settings. Assert a few stable cues instead of matching a whole screen with timestamps.

### Explain a failed checklist at the source line

**Reader:** Someone has a long checklist and sees a generic validation error.

Propose a diagnostic for one common error such as a duplicate rule. In [src/rules.c](../../src/rules.c), retain the physical line number across comments and blank lines. Test LF and CRLF. Show the line number and reason on stderr without echoing paths or rule text. Preserve exit code 64 and clean stdout. Agree on the message with a reviewer before changing the parser.

## Need a smaller step?

Try reproducing a report using an isolated example. Record the platform, command, expected result and observed exit code. Explain which hypothesis your test supports. This can be enough to unblock the author.
