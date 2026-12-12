"""The built website served by FastAPI (Docker): reloading a page works, real 404s stay 404s."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.main import WebApp


def test_page_reload_returns_the_app_and_real_404_stay(tmp_path):
    (tmp_path / "index.html").write_text("<div id='root'></div>", encoding="utf-8")
    (tmp_path / "app.js").write_text("1", encoding="utf-8")
    web = FastAPI()
    web.mount("/", WebApp(directory=tmp_path, html=True))
    client = TestClient(web)
    for page in ("/", "/deviations", "/calendar"):
        r = client.get(page)
        assert r.status_code == 200 and "root" in r.text
    assert client.get("/app.js").status_code == 200
    assert client.get("/assets/missing.js").status_code == 404
    assert client.get("/api/unknown").status_code == 404
