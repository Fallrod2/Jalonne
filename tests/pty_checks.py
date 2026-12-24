"""Check the complete terminal state after the child has restored it."""
import fcntl
import os
import re
import signal
import struct
import subprocess as sp
import sys
import termios
import unicodedata

# A finished interactive frame ends by placing the cursor. Waiting for this keeps
# the last bytes of one frame out of the next.
# A macOS PTY can send CR CR LF at a write boundary. Both CRs return to column 0.
FRAME = re.compile(rb"(?:q quit|Esc q)\r\r?\n\x1b\[\d+;\d+H")


def settings(slave):
    """Terminal attributes without what the kernel leaves undefined."""
    values = termios.tcgetattr(slave)
    if sys.platform == "linux":
        # The kernel has 19 control characters. musl reserves 32 and leaves the rest
        # as they were in memory.
        values[6] = values[6][:19]
    return values


def assert_restored(slave, original):
    if sys.platform == "darwin":
        # XNU sets PENDIN when returning to canonical mode. FIONREAD makes
        # the kernel process pending input without reading or flushing it.
        fcntl.ioctl(slave, termios.FIONREAD, struct.pack("i", 0))
    current = settings(slave)
    assert current == original, [(i, old, new) for i, (old, new) in
                                 enumerate(zip(original, current)) if old != new]


def foreground(command):
    """Run a command in its own session, reading the terminal through /dev/tty.

    This process leads the session and outlives the command, because macOS revokes
    the terminal when the leader exits. The settings must be checked before that."""
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    # The command must notice a closed terminal by itself.
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    original = settings(0)
    with open("/dev/tty", "rb", buffering=0) as controlling:
        assert os.fstat(controlling.fileno()).st_rdev != os.fstat(0).st_rdev
        code = sp.run(command, stdin=controlling).returncode
    assert code == 0, code
    assert_restored(0, original)


def screen(data, rows, columns):
    """Return the lines a terminal still shows, after wrapping and scrolling,
    and the zero-based row and column of its cursor."""
    grid = [[" "] * columns for _ in range(rows)]
    row = column = 0
    for token in re.findall(r"\x1b\[[0-9;?]*[A-Za-z]|.", data.decode("utf-8", "replace"), re.S):
        if token == "\x1b[H":
            row = column = 0
        elif re.fullmatch(r"\x1b\[\d+;\d+H", token):
            row, column = (int(n) - 1 for n in token[2:-1].split(";"))
            assert 0 <= row < rows and 0 <= column < columns, (token, rows, columns)
        elif token == "\x1b[2J":
            grid = [[" "] * columns for _ in range(rows)]
        elif token.startswith("\x1b"):
            assert len(token) > 1 and token[-1] in "mhl", repr(token)
        elif token == "\r":
            column = 0
        elif token == "\n":
            row += 1
        elif token == "\ufe0f" and column and grid[row][column - 1]:
            # Many terminals widen a narrow symbol shown as an emoji.
            grid[row][column - 1] += token
            column += 1
        elif unicodedata.combining(token):
            grid[row][max(0, column - 1)] += token
        else:
            size = 2 if unicodedata.east_asian_width(token) in "WF" else 1
            if column + size > columns:
                row, column = row + 1, 0
            if row == rows:
                grid, row = grid[1:] + [[" "] * columns], rows - 1
            grid[row][column:column + size] = [token] + [""] * (size - 1)
            column += size
        if row == rows:
            grid, row = grid[1:] + [[" "] * columns], rows - 1
    return ["".join(line).rstrip() for line in grid], (row, column)


def visible(data, rows, columns):
    return screen(data, rows, columns)[0]


if __name__ == "__main__":
    foreground(sys.argv[1:])
