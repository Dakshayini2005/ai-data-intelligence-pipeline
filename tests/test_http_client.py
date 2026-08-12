import pytest
from aiohttp import web

from src.crawlers.http_client import BoundedHttpClient


@pytest.mark.asyncio
async def test_fetch_success(aiohttp_client):
    async def handler(request):
        return web.Response(text="hello", status=200)

    app = web.Application()
    app.router.add_get("/ok", handler)
    server = await aiohttp_client(app)

    async with BoundedHttpClient(max_retries=2, timeout_seconds=5, base_backoff_seconds=0.01) as real_client:
        result = await real_client.fetch(str(server.make_url("/ok")))
    assert result.ok is True
    assert result.status == 200
    assert result.text == "hello"


@pytest.mark.asyncio
async def test_fetch_retries_on_429_then_succeeds(aiohttp_client):
    calls = {"n": 0}

    async def handler(request):
        calls["n"] += 1
        if calls["n"] < 2:
            return web.Response(status=429, headers={"Retry-After": "0"})
        return web.Response(text="ok", status=200)

    app = web.Application()
    app.router.add_get("/flaky", handler)
    server = await aiohttp_client(app)

    async with BoundedHttpClient(max_retries=3, timeout_seconds=5, base_backoff_seconds=0.01) as client:
        result = await client.fetch(str(server.make_url("/flaky")))

    assert result.ok is True
    assert calls["n"] == 2


@pytest.mark.asyncio
async def test_fetch_gives_up_after_max_retries_on_5xx(aiohttp_client):
    async def handler(request):
        return web.Response(status=503)

    app = web.Application()
    app.router.add_get("/broken", handler)
    server = await aiohttp_client(app)

    async with BoundedHttpClient(max_retries=2, timeout_seconds=5, base_backoff_seconds=0.01) as client:
        result = await client.fetch(str(server.make_url("/broken")))

    assert result.ok is False


@pytest.mark.asyncio
async def test_fetch_returns_result_on_4xx_without_retry(aiohttp_client):
    calls = {"n": 0}

    async def handler(request):
        calls["n"] += 1
        return web.Response(status=404, text="nope")

    app = web.Application()
    app.router.add_get("/missing", handler)
    server = await aiohttp_client(app)

    async with BoundedHttpClient(max_retries=3, timeout_seconds=5, base_backoff_seconds=0.01) as client:
        result = await client.fetch(str(server.make_url("/missing")))

    assert result.ok is False
    assert result.status == 404
    assert calls["n"] == 1  # 4xx (non-429) should not be retried
