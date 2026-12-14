from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from tests.conftest import make_synthetic_jpeg


def test_episodes_treatments_and_photos(client: TestClient) -> None:
    person_id = client.post("/api/v1/people", json={"display_name": "Taylor Test"}).json()["id"]

    ep_res = client.post(
        f"/api/v1/people/{person_id}/episodes",
        json={
            "body_region": "Right inner forearm",
            "symptoms": "Red itchy patches",
            "suspected_triggers": "New laundry detergent",
            "treatments_json": [
                {
                    "name": "Hydrocortisone 1% cream",
                    "dosage": "Twice daily",
                    "outcome": "Reduced itching within 48h",
                }
            ],
        },
    )
    assert ep_res.status_code == 201
    episode = ep_res.json()
    episode_id = episode["id"]
    assert len(episode["treatments_json"]) == 1

    # Upload an in-app episode photo
    photo_bytes = make_synthetic_jpeg((200, 140, 130))
    photo_res = client.post(
        f"/api/v1/episodes/{episode_id}/photos",
        data={"caption": "Day 1 flare"},
        files={"file": ("rash.jpg", photo_bytes, "image/jpeg")},
    )
    assert photo_res.status_code == 201
    updated = photo_res.json()
    assert len(updated["photo_paths"]) == 1
    photo = updated["photo_paths"][0]
    assert photo["caption"] == "Day 1 flare"

    # Fetch episode photo raw & thumb
    assert client.get(photo["raw_url"]).content == photo_bytes
    assert client.get(photo["thumb_url"]).status_code == 200

    # Mark resolved
    resolve_res = client.patch(
        f"/api/v1/episodes/{episode_id}",
        json={"resolved_at": datetime.now(UTC).isoformat()},
    )
    assert resolve_res.status_code == 200
    assert resolve_res.json()["resolved_at"] is not None


def test_due_reminders_and_ics_and_calibration_card(client: TestClient) -> None:
    person_id = client.post("/api/v1/people", json={"display_name": "Casey Test"}).json()["id"]
    spot_old = client.post(
        f"/api/v1/people/{person_id}/spots",
        json={"label": "Old check spot", "body_side": "front", "map_x": 0.45, "map_y": 0.4},
    ).json()["id"]
    spot_recent = client.post(
        f"/api/v1/people/{person_id}/spots",
        json={"label": "Fresh check spot", "body_side": "back", "map_x": 0.55, "map_y": 0.4},
    ).json()["id"]

    # Old capture 200 days ago -> due under 180-day cadence
    old_ts = (datetime.now(UTC) - timedelta(days=200)).isoformat()
    client.post(
        f"/api/v1/spots/{spot_old}/captures",
        data={"shot_type": "closeup", "captured_at": old_ts},
        files={"file": ("old.jpg", make_synthetic_jpeg(), "image/jpeg")},
    )
    # Recent capture today -> not due under 180-day cadence
    client.post(
        f"/api/v1/spots/{spot_recent}/captures",
        data={"shot_type": "closeup"},
        files={"file": ("new.jpg", make_synthetic_jpeg(), "image/jpeg")},
    )

    due_res = client.get("/api/v1/reminders/due", params={"days": 180})
    assert due_res.status_code == 200
    due = due_res.json()
    assert len(due) == 1
    assert due[0]["spot_id"] == spot_old
    assert due[0]["days_overdue"] >= 19

    ics_res = client.get("/api/v1/reminders/due.ics", params={"days": 180})
    assert ics_res.status_code == 200
    assert "BEGIN:VCALENDAR" in ics_res.text
    assert "Old check spot" in ics_res.text

    svg_res = client.get("/api/v1/calibration-card.svg")
    assert svg_res.status_code == 200
    assert "image/svg+xml" in svg_res.headers["content-type"]
    assert "aruco-4x4-50-id-0" in svg_res.text
    assert 'width="180.0mm"' in svg_res.text
    assert "50.0 mm" in svg_res.text
