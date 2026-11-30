from datetime import date

from fastapi.testclient import TestClient

from app.seed_demo import DEMO_EMAIL, DEMO_PASSWORD, seed


def test_seed_is_idempotent_and_drives_every_page(session, client: TestClient) -> None:
    seed(session, today=date(2026, 11, 30))
    seed(session, today=date(2026, 11, 30))  # re-run must not duplicate or fail
    tok = client.post("/api/v1/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD}).json()
    h = {"Authorization": f"Bearer {tok['access_token']}"}
    prods = client.get("/api/v1/products", headers=h).json()
    assert len(prods) == 2 and all(p["name"].startswith("[ДЕМО]") for p in prods)
    st = client.get("/api/v1/seller/status", headers=h).json()
    assert st["connected"] and st["is_demo"]
    s = client.get("/api/v1/store/summary?start=2026-09-01&end=2026-11-30", headers=h).json()
    assert s["is_demo"] and s["total"]["revenue"] > 0 and len(s["lines"]) == 5
    assert s["unallocated"]["penalties"] == 150_000 and s["skus_without_cost"] == []
    e = client.get(f"/api/v1/products/{prods[0]['id']}/estimate?start=2026-11-01&end=2026-11-29", headers=h).json()
    assert e["method"] == "rating_count_growth" and e["units_high"] > e["units_low"] > 0
    # Demo accounts never call WB
    assert client.post("/api/v1/seller/sync", headers=h).status_code == 409
