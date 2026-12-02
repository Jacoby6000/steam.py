from unittest.mock import AsyncMock, MagicMock

import pytest

from steam.errors import HTTPException
from steam.package import PartialPackage


@pytest.mark.parametrize("count", [0, 1, 2])
@pytest.mark.asyncio
async def test_fetch_manifest_reports_failures(count: int, monkeypatch: pytest.MonkeyPatch) -> None:
    errors = [HTTPException(MagicMock(status=404, headers={}), None) for _ in range(count)]
    apps = [MagicMock(fetch_manifest=AsyncMock(side_effect=error)) for error in errors]
    monkeypatch.setattr(PartialPackage, "apps", AsyncMock(return_value=apps))
    package = PartialPackage(MagicMock(), 1)

    if errors:
        with pytest.raises(ExceptionGroup) as caught:
            await package.fetch_manifest(id=1, depot_id=2)
        assert caught.value.exceptions == tuple(errors)
    else:
        with pytest.raises(RuntimeError):
            await package.fetch_manifest(id=1, depot_id=2)


@pytest.mark.asyncio
async def test_fetch_manifest_tries_remaining_apps(monkeypatch: pytest.MonkeyPatch) -> None:
    error = HTTPException(MagicMock(status=404, headers={}), None)
    manifest = MagicMock()
    apps = [
        MagicMock(fetch_manifest=AsyncMock(side_effect=error)),
        MagicMock(fetch_manifest=AsyncMock(return_value=manifest)),
    ]
    monkeypatch.setattr(PartialPackage, "apps", AsyncMock(return_value=apps))

    assert await PartialPackage(MagicMock(), 1).fetch_manifest(id=1, depot_id=2) is manifest
