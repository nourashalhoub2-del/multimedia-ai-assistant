"""Drain bounded synchronous SQL work before its async worker can be closed."""
import asyncio
import threading
from contextvars import ContextVar

_cancel_event = ContextVar("sql_worker_cancel_event", default=None)


class DatabaseOperationCancelled(Exception):
    """Cooperative cancellation at a SQL boundary, before transaction commit."""


def check_sql_cancellation():
    event = _cancel_event.get()
    if event is not None and event.is_set():
        raise DatabaseOperationCancelled("Database worker cancelled")


async def drained_thread_call(function, *args):
    event = threading.Event()

    def run():
        token = _cancel_event.set(event)
        try:
            return function(*args)
        finally:
            _cancel_event.reset(token)

    task = asyncio.create_task(asyncio.to_thread(run))
    cancelled = False
    while True:
        try:
            result = await asyncio.shield(task)
            break
        except asyncio.CancelledError:
            event.set()
            cancelled = True
            if task.done():
                if not task.cancelled():
                    task.exception()  # retrieve a simultaneous thread failure
                raise
            # Even repeated cancellation cannot detach an in-flight SQL thread.
        except Exception:
            if cancelled:
                raise asyncio.CancelledError from None
            raise
    if cancelled:
        raise asyncio.CancelledError
    return result
