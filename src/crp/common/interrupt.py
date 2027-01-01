"""Ctrl+C while Spark is used. Two things go wrong without this module:

- While Python waits for Spark, the library between the two (py4j) catches the interruption and reports an ordinary
  error instead. A run could not tell that from a failure.
- If Spark is interrupted in its first seconds, its Java process stays behind and keeps its memory.

So Python also writes the signal into a socket. This works with every reaction to Ctrl+C, also with the one that Spark
sets for itself.
"""

import signal
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager

_reader, _writer = socket.socketpair()
_reader.setblocking(False)
_writer.setblocking(False)


def remember_ctrl_c() -> None:
    """Start to take note. Python allows this in the main thread only."""
    signal.set_wakeup_fd(_writer.fileno(), warn_on_full_buffer=False)


def ctrl_c_was_pressed() -> bool:
    try:
        # MSG_PEEK leaves the signal in the socket, so the answer stays the same.
        return signal.SIGINT in _reader.recv(64, socket.MSG_PEEK)
    except BlockingIOError:
        return False


def stop_after_ctrl_c() -> None:
    """Raise the interruption again if it was caught on its way."""
    if ctrl_c_was_pressed():
        raise KeyboardInterrupt


@contextmanager
def ctrl_c_waits() -> Iterator[None]:
    """Let Ctrl+C take effect at the end of the block, and take note of it from now on."""
    if threading.current_thread() is not threading.main_thread():
        yield  # signals reach the main thread only
        return

    def wait(*_: object) -> None:
        """Nothing to do: the signal is already in the socket."""

    remember_ctrl_c()
    already_pressed = ctrl_c_was_pressed()
    before = signal.signal(signal.SIGINT, wait)
    try:
        yield
    finally:
        # If Spark has set its own reaction in the meantime, that one stays.
        if signal.getsignal(signal.SIGINT) is wait:
            signal.signal(signal.SIGINT, before)
    # After an earlier Ctrl+C, the run still records the step that was interrupted.
    if not already_pressed:
        stop_after_ctrl_c()
