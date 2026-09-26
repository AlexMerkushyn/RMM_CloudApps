import asyncio


def run_async(coro):
    """
    Run a coroutine from a sync Celery task on one persistent event loop per worker process.
    asyncio.run() would create a new loop each call, while the shared asyncpg pool in
    app.db.session keeps connections bound to the first loop ("attached to a different loop").
    """
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = None
    if loop is None or loop.is_closed():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)
