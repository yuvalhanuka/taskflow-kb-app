"""Tests for serving the web UI."""

import re
import sys

import pytest
from fastapi.testclient import TestClient

from api.app import WEB_DIR


def test_ui_page_and_its_assets_are_served(client: TestClient) -> None:
    page = client.get("/ui/")
    assert page.status_code == 200
    assets = re.findall(r'(?:src|href)="((?:css|js|vendor)/[^"]+)"', page.text)
    assert assets
    assert all(client.get(f"/ui/{asset}").status_code == 200 for asset in assets)


def test_every_module_import_exists() -> None:
    for module in (WEB_DIR / "js").rglob("*.js"):
        for target in re.findall(r'from "(\.[^"]+)"', module.read_text()):
            assert (module.parent / target).is_file(), f"{module.name} imports {target}"


def test_ui_loads_nothing_from_other_hosts(client: TestClient) -> None:
    assert "default-src 'self'" in client.get("/ui/").text


def test_browser_revalidates_ui_files(client: TestClient) -> None:
    first = client.get("/ui/icons.svg")
    assert first.headers["cache-control"] == "no-cache"
    again = client.get("/ui/icons.svg", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304


def test_every_manage_page_has_an_icon() -> None:
    manage = (WEB_DIR / "js/main.js").read_text().split("const MANAGE = [")[1].split("];")[0]
    pages = re.findall(r'id: "([^"]+)"', manage)
    icons = re.findall(r'<symbol id="([^"]+)"', (WEB_DIR / "icons.svg").read_text())
    assert pages
    assert set(pages) <= set(icons)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
