import hashlib
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from app.storage import ImmutableCollisionError, MediaStorage
from tests.conftest import make_synthetic_jpeg


def test_capture_upload_immutability_and_rebuildable_thumbs(
    client: TestClient, test_env: dict
) -> None:
    person_id = client.post("/api/v1/people", json={"display_name": "Sam Test"}).json()["id"]
    spot_id = client.post(
        f"/api/v1/people/{person_id}/spots",
        json={"label": "Upper back spot", "body_side": "back", "map_x": 0.5, "map_y": 0.3},
    ).json()["id"]

    raw_bytes = make_synthetic_jpeg((160, 110, 90), size=(320, 240))
    expected_sha = hashlib.sha256(raw_bytes).hexdigest()

    # Upload closeup with matching client SHA-256
    res = client.post(
        f"/api/v1/spots/{spot_id}/captures",
        data={
            "shot_type": "closeup",
            "user_notes": "Good daylight",
            "client_sha256": expected_sha,
        },
        files={"file": ("capture.jpg", raw_bytes, "image/jpeg")},
    )
    assert res.status_code == 201
    cap = res.json()
    assert cap["sha256"] == expected_sha
    assert cap["raw_path"] == f"raw/{person_id}/{spot_id}/{cap['id']}.jpg"

    storage_root: Path = test_env["storage_root"]
    raw_file = storage_root / cap["raw_path"]
    assert raw_file.is_file()
    # Exact untouched original bytes preserved
    assert raw_file.read_bytes() == raw_bytes

    # Attempting to overwrite the same immutable raw file must fail
    storage = MediaStorage(storage_root)
    try:
        storage.save_spot_capture(person_id, spot_id, cap["id"], raw_bytes)
        raise AssertionError("Expected ImmutableCollisionError")
    except ImmutableCollisionError:
        pass

    # Delete derived/ completely and confirm thumbnail rebuilds transparently from raw/
    shutil.rmtree(storage_root / "derived")
    assert not (storage_root / "derived").exists()

    thumb_res = client.get(cap["thumb_url"])
    assert thumb_res.status_code == 200
    assert thumb_res.headers["content-type"] == "image/jpeg"
    assert thumb_res.headers["cloudflare-cdn-cache-control"] == "no-store"

    raw_res = client.get(cap["raw_url"])
    assert raw_res.status_code == 200
    assert raw_res.content == raw_bytes

    # Edit capture notes and non-destructively archive (immutable raw/ stays untouched!)
    patched = client.patch(
        f"/api/v1/captures/{cap['id']}",
        json={"user_notes": "Updated lighting note", "is_archived": True},
    )
    assert patched.status_code == 200
    assert patched.json()["user_notes"] == "Updated lighting note"
    assert patched.json()["is_archived"] is True
    assert client.get(f"/api/v1/spots/{spot_id}/captures").json() == []
    assert (
        len(
            client.get(
                f"/api/v1/spots/{spot_id}/captures", params={"include_archived": "true"}
            ).json()
        )
        == 1
    )
    assert raw_file.is_file() and raw_file.read_bytes() == raw_bytes
    assert client.patch("/api/v1/captures/missing", json={"is_archived": True}).status_code == 404


def test_capture_rejects_bad_sha_and_non_jpeg(client: TestClient, test_env: dict) -> None:
    person_id = client.post("/api/v1/people", json={"display_name": "Jordan Test"}).json()["id"]
    spot_id = client.post(
        f"/api/v1/people/{person_id}/spots",
        json={"label": "Forearm spot", "body_side": "left", "map_x": 0.4, "map_y": 0.5},
    ).json()["id"]

    raw_bytes = make_synthetic_jpeg()
    bad_sha_res = client.post(
        f"/api/v1/spots/{spot_id}/captures",
        data={"shot_type": "overview", "client_sha256": "0" * 64},
        files={"file": ("capture.jpg", raw_bytes, "image/jpeg")},
    )
    assert bad_sha_res.status_code == 422

    # Ensure rejected upload left no orphaned raw files
    raw_dir: Path = test_env["storage_root"] / "raw"
    assert list(raw_dir.rglob("*.jpg")) == []

    not_jpeg_res = client.post(
        f"/api/v1/spots/{spot_id}/captures",
        data={"shot_type": "overview"},
        files={"file": ("fake.jpg", b"not-a-jpeg", "image/jpeg")},
    )
    assert not_jpeg_res.status_code == 422
