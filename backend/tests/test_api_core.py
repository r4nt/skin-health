from fastapi.testclient import TestClient


def test_health_and_privacy_headers(client: TestClient) -> None:
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["storage_writable"] is True
    assert body["cf_access_enabled"] is False
    assert "no-store" in res.headers["cache-control"]
    assert res.headers["cloudflare-cdn-cache-control"] == "no-store"
    assert res.headers["cdn-cache-control"] == "no-store"


def test_people_and_spots_crud(client: TestClient) -> None:
    # Create synthetic family member
    p_res = client.post(
        "/api/v1/people",
        json={"display_name": "Alex Demo", "birth_year": 1990, "skin_type_fitz": 3},
    )
    assert p_res.status_code == 201
    person = p_res.json()
    person_id = person["id"]
    assert person["display_name"] == "Alex Demo"
    assert person["skin_type_fitz"] == 3

    # Update person
    u_res = client.patch(f"/api/v1/people/{person_id}", json={"skin_type_fitz": 4})
    assert u_res.status_code == 200
    assert u_res.json()["skin_type_fitz"] == 4

    # Create spot on front body map
    s_res = client.post(
        f"/api/v1/people/{person_id}/spots",
        json={
            "label": "Left shoulder freckle",
            "body_side": "front",
            "map_x": 0.35,
            "map_y": 0.24,
            "status": "active",
            "derm_notes": "Baseline noted during annual check.",
        },
    )
    assert s_res.status_code == 201
    spot = s_res.json()
    spot_id = spot["id"]
    assert spot["capture_count"] == 0
    assert spot["map_x"] == 0.35

    # Reject out-of-bounds map coordinates
    bad_spot = client.post(
        f"/api/v1/people/{person_id}/spots",
        json={
            "label": "Invalid coord",
            "body_side": "front",
            "map_x": 1.5,
            "map_y": 0.2,
        },
    )
    assert bad_spot.status_code == 422

    # List filtered by body_side
    list_res = client.get(f"/api/v1/people/{person_id}/spots", params={"body_side": "front"})
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1

    # Patch spot status & notes
    patch_res = client.patch(
        f"/api/v1/spots/{spot_id}",
        json={"status": "monitoring", "derm_notes": "Re-check in 3 months."},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["status"] == "monitoring"
