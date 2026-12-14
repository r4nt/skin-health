import os
import stat
from pathlib import Path

from fastapi.testclient import TestClient

from app.archive_ops import rebuild_derived, verify_archive
from app.database import get_session_factory
from app.storage import MediaStorage
from tests.conftest import make_synthetic_jpeg


def test_archive_verify_and_rebuild_derived(client: TestClient, test_env: dict) -> None:
    person_id = client.post("/api/v1/people", json={"display_name": "Audit Test"}).json()["id"]
    spot_id = client.post(
        f"/api/v1/people/{person_id}/spots",
        json={"label": "Shoulder mole", "body_side": "front", "map_x": 0.4, "map_y": 0.3},
    ).json()["id"]

    cap_jpg = make_synthetic_jpeg((140, 120, 100), size=(240, 200))
    cap = client.post(
        f"/api/v1/spots/{spot_id}/captures",
        data={"shot_type": "closeup"},
        files={"file": ("c1.jpg", cap_jpg, "image/jpeg")},
    ).json()

    ep = client.post(
        f"/api/v1/people/{person_id}/episodes",
        json={"body_region": "Forearm", "symptoms": "Mild rash"},
    ).json()
    client.post(
        f"/api/v1/episodes/{ep['id']}/photos",
        data={"caption": "Day 1"},
        files={"file": ("e1.jpg", make_synthetic_jpeg((170, 130, 120)), "image/jpeg")},
    )

    storage = MediaStorage(test_env["storage_root"])

    # Clean audit passes with zero issues
    with get_session_factory()() as db:
        audit_ok = verify_archive(db, storage)
        assert audit_ok.ok is True
        assert audit_ok.captures_checked == 1
        assert audit_ok.episode_photos_checked == 1
        assert audit_ok.orphan_raw_files == []

    # Purge & rebuild derived/ from immutable raw/
    with get_session_factory()() as db:
        rebuilt = rebuild_derived(db, storage, purge_first=True)
        assert rebuilt.captures_rebuilt == 1
        assert rebuilt.episode_thumbs_rebuilt == 1
        assert rebuilt.missing_raw_files == []

    # Plant an untracked orphan file -> detected cleanly
    orphan = storage.raw_dir / person_id / "orphan.jpg"
    orphan.write_bytes(make_synthetic_jpeg())
    with get_session_factory()() as db:
        audit_orphan = verify_archive(db, storage)
        assert audit_orphan.ok is True
        assert len(audit_orphan.orphan_raw_files) == 1

    # Tamper with a raw file -> SHA mismatch detected
    raw_file: Path = test_env["storage_root"] / cap["raw_path"]
    os.chmod(raw_file, stat.S_IRUSR | stat.S_IWUSR)
    raw_file.write_bytes(make_synthetic_jpeg((10, 20, 30)))
    with get_session_factory()() as db:
        audit_tampered = verify_archive(db, storage)
        assert audit_tampered.ok is False
        assert len(audit_tampered.sha_mismatches) == 1

    # Delete the raw file -> missing file detected
    raw_file.unlink()
    with get_session_factory()() as db:
        audit_missing = verify_archive(db, storage)
        assert audit_missing.ok is False
        assert len(audit_missing.missing_files) == 1


def test_annual_person_dermatology_pdf_export(client: TestClient) -> None:
    assert client.get("/api/v1/people/missing/export.pdf").status_code == 404

    person_id = client.post(
        "/api/v1/people",
        json={"display_name": "Annual Demo", "birth_year": 1984, "skin_type_fitz": 2},
    ).json()["id"]

    # Empty person annual PDF still builds cleanly
    empty_pdf = client.get(f"/api/v1/people/{person_id}/export.pdf")
    assert empty_pdf.status_code == 200
    assert empty_pdf.content.startswith(b"%PDF-")

    # Add two spots: one with 2 closeups (baseline vs latest), one with 1 closeup
    s1 = client.post(
        f"/api/v1/people/{person_id}/spots",
        json={"label": "Upper back mole", "body_side": "back", "map_x": 0.5, "map_y": 0.25},
    ).json()["id"]
    s2 = client.post(
        f"/api/v1/people/{person_id}/spots",
        json={"label": "Right shin spot", "body_side": "front", "map_x": 0.6, "map_y": 0.8},
    ).json()["id"]

    for name in ("t0.jpg", "t1.jpg"):
        s1_jpg = make_synthetic_jpeg((150, 120, 100), size=(240, 200))
        client.post(
            f"/api/v1/spots/{s1}/captures",
            data={"shot_type": "closeup"},
            files={"file": (name, s1_jpg, "image/jpeg")},
        )
    s2_jpg = make_synthetic_jpeg((160, 125, 110), size=(240, 200))
    client.post(
        f"/api/v1/spots/{s2}/captures",
        data={"shot_type": "closeup"},
        files={"file": ("s2.jpg", s2_jpg, "image/jpeg")},
    )

    annual_pdf = client.get(f"/api/v1/people/{person_id}/export.pdf")
    assert annual_pdf.status_code == 200
    assert annual_pdf.headers["content-type"] == "application/pdf"
    assert annual_pdf.headers["cloudflare-cdn-cache-control"] == "no-store"
    assert annual_pdf.content.startswith(b"%PDF-")
    assert len(annual_pdf.content) > 2500
