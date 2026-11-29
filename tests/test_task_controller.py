"""Pause / resume / stop behaviour of the cooperative controller."""
import asyncio

import pytest

from conftest import run
from core.errors import StopRequested, TaskAlreadyRunning
from core.models import BlockerKind
from core.task_controller import TaskController, TaskState


def make():
    c = TaskController()
    c.poll_interval = 0.005
    return c


def test_states_through_a_normal_run():
    c = make()
    seen = []

    async def work():
        seen.append(c.state)
        return 42

    assert c.state == TaskState.IDLE
    assert run(c.run("t", work)) == 42
    assert seen == [TaskState.RUNNING]
    assert c.state == TaskState.FINISHED


def test_pause_blocks_at_checkpoint_until_resume():
    c = make()
    order = []

    async def work():
        await asyncio.sleep(0.01)
        order.append("before")
        await c.checkpoint()
        order.append("after")

    async def scenario():
        task = asyncio.create_task(c.run("t", work))
        await asyncio.sleep(0.001)
        c.pause()
        await asyncio.sleep(0.05)
        assert "after" not in order and c.state == TaskState.PAUSED
        c.resume()
        await task

    run(scenario())
    assert order == ["before", "after"]


def test_stop_interrupts_pause_and_sleep_and_reports_stopped():
    c = make()

    async def work():
        await c.sleep(5)  # would take 5 s without stop

    async def scenario():
        task = asyncio.create_task(c.run("t", work))
        await asyncio.sleep(0.02)
        c.stop()
        assert c.state == TaskState.STOPPING
        await asyncio.wait_for(task, timeout=1)

    run(scenario())
    assert c.state == TaskState.STOPPED


def test_stop_while_paused_does_not_deadlock():
    c = make()

    async def work():
        await asyncio.sleep(0.01)
        await c.checkpoint()

    async def scenario():
        task = asyncio.create_task(c.run("t", work))
        await asyncio.sleep(0.001)
        c.pause()
        await asyncio.sleep(0.03)
        c.stop()
        await asyncio.wait_for(task, timeout=1)

    run(scenario())
    assert c.state == TaskState.STOPPED


def test_blocked_state_needs_explicit_resume():
    c = make()

    async def work():
        c.enter_blocked(BlockerKind.CAPTCHA)
        await c.wait_for_resume()
        return "done"

    async def scenario():
        task = asyncio.create_task(c.run("t", work))
        await asyncio.sleep(0.03)
        assert c.state == TaskState.BLOCKED and c.blocker == BlockerKind.CAPTCHA
        c.resume()
        return await task

    assert run(scenario()) == "done"


def test_second_task_is_rejected_while_one_runs():
    c = make()

    async def long():
        await c.sleep(1)

    async def scenario():
        t = asyncio.create_task(c.run("one", long))
        await asyncio.sleep(0.01)
        with pytest.raises(TaskAlreadyRunning):
            await c.run("two", long)
        c.stop()
        await t

    run(scenario())


def test_stop_flag_does_not_leak_into_next_run():
    c = make()

    async def quick():
        await c.sleep(0.001)
        return "ok"

    async def scenario():
        t = asyncio.create_task(c.run("a", lambda: c.sleep(5)))
        await asyncio.sleep(0.01)
        c.stop()
        await t
        return await c.run("b", quick)

    assert run(scenario()) == "ok"
