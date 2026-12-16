"""Make Ctrl-C finish the current job and then stop, instead of ending the program on the spot."""

import signal
import threading
from contextlib import contextmanager

from runtime.stop_flag import request_stop, stop_requested


def enable_soft_stop():
    """Make Ctrl-C ask running loops to stop instead of raising KeyboardInterrupt.

    Returns a function that puts the normal Ctrl-C back. A second Ctrl-C does nothing more.
    Only works in the main thread; elsewhere it changes nothing.
    """
    if threading.current_thread() is not threading.main_thread():
        return lambda: None

    def on_ctrl_c(signum, frame):
        if not stop_requested():
            from console.lines import decision
            print()
            decision("warn", "stopping: finishing the current request, then moving on")
        request_stop()

    previous = signal.signal(signal.SIGINT, on_ctrl_c)
    return lambda: signal.signal(signal.SIGINT, previous)


@contextmanager
def soft_stop():
    """enable_soft_stop() as a with-block: the normal Ctrl-C is put back when the block ends."""
    restore = enable_soft_stop()
    try:
        yield
    finally:
        restore()
