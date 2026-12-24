"""The census's refresh, with the servers stood in for."""

import asyncio
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def census(monkeypatch, tmp_path):
    """Return the census tool, its listings stored in an empty directory."""
    spec = importlib.util.spec_from_file_location("census", ROOT / "tools" / "census.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "LISTINGS", tmp_path)
    return module


class TestRefresh:
    def test_every_server_is_started_before_any_is_waited_for(self, census, monkeypatch):
        everyone = asyncio.Barrier(len(census.SERVERS))

        async def listing(_command, arguments):
            # A server asked alone would wait here for the others until the time runs out.
            async with asyncio.timeout(5):
                await everyone.wait()
            return [{"name": arguments[-1]}]

        monkeypatch.setattr(census, "_listing", listing)
        census.refresh()
        for server in census.SERVERS:
            stored = json.loads((census.LISTINGS / f"{server}.json").read_text(encoding="utf-8"))
            assert stored["server"] == server
            assert stored["release"] == census._release(server)
            assert len(stored["tools"]) == 1

    def test_a_server_that_fails_leaves_every_stored_listing_as_it_was(self, census, monkeypatch):
        for server in census.SERVERS:
            (census.LISTINGS / f"{server}.json").write_text("stored", encoding="utf-8")

        async def listing(_command, arguments):
            if any("server-memory" in argument for argument in arguments):
                msg = "no answer"
                raise ConnectionError(msg)
            return []

        monkeypatch.setattr(census, "_listing", listing)
        with pytest.raises(ExceptionGroup):
            census.refresh()
        left = {path.read_text(encoding="utf-8") for path in census.LISTINGS.iterdir()}
        assert left == {"stored"}

    def test_a_listing_that_is_not_the_stored_one_is_named(self, census, monkeypatch):
        titles = {"mcp-server-time": "Timezone"}

        async def listing(_command, arguments):
            return [{"name": "t", "title": titles.get(arguments[0].partition("==")[0], "")}]

        monkeypatch.setattr(census, "_listing", listing)
        assert census.refresh() == list(census.SERVERS)
        assert census.refresh() == []
        titles.clear()
        assert census.refresh() == ["time"]
