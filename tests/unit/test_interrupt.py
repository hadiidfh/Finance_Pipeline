"""Ctrl+C during the start of Spark. What a run does after Ctrl+C is in test_tasks.py."""

import signal
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import pytest

from crp.common.interrupt import ctrl_c_waits, stop_after_ctrl_c


def test_ctrl_c_waits_for_the_end_of_the_block(press_ctrl_c: Callable[[], None]) -> None:
    before, reached = signal.getsignal(signal.SIGINT), []
    with pytest.raises(KeyboardInterrupt), ctrl_c_waits():
        press_ctrl_c()
        reached.append("the end")
    assert reached == ["the end"]
    assert signal.getsignal(signal.SIGINT) is before


def test_an_earlier_ctrl_c_does_not_stop_the_block(press_ctrl_c: Callable[[], None]) -> None:
    """The run still needs Spark then, to record the step that was interrupted."""
    press_ctrl_c()
    with ctrl_c_waits():
        pass
    with pytest.raises(KeyboardInterrupt):
        stop_after_ctrl_c()


def test_the_reaction_that_spark_sets_stays(press_ctrl_c: Callable[[], None]) -> None:
    def reaction_of_spark(*_: object) -> None: ...

    before = signal.getsignal(signal.SIGINT)
    try:
        with ctrl_c_waits():
            signal.signal(signal.SIGINT, reaction_of_spark)
        assert signal.getsignal(signal.SIGINT) is reaction_of_spark
    finally:
        signal.signal(signal.SIGINT, before)


def test_spark_can_also_start_in_another_thread() -> None:
    """Python refuses to change the reaction to a signal there."""

    def start() -> str:
        with ctrl_c_waits():
            return "started"

    with ThreadPoolExecutor(1) as pool:
        assert pool.submit(start).result() == "started"
