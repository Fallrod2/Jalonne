"""Check the complete terminal state after the child has restored it."""
import fcntl
import struct
import sys
import termios


def assert_restored(slave, original):
    if sys.platform == "darwin":
        # XNU sets PENDIN when returning to canonical mode. FIONREAD makes
        # the kernel process pending input without reading or flushing it.
        fcntl.ioctl(slave, termios.FIONREAD, struct.pack("i", 0))
    current = termios.tcgetattr(slave)
    assert current == original, [(i, old, new) for i, (old, new) in
                                 enumerate(zip(original, current)) if old != new]
