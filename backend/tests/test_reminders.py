"""End-to-end checks for shared arrival reminders.

These run against a live PostgreSQL and the FastAPI app in-process.  Point
``DATABASE_URL`` at a scratch database before running::

    DATABASE_URL=postgresql://wangxu@127.0.0.1:18109/wangxu pytest -q tests
"""
import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("DATABASE_URL", "postgresql://wangxu@127.0.0.1:18109/wangxu")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")
os.environ.setdefault("PROJECT_ID", "wangxu-0030")
os.environ.setdefault("JWT_SECRET", "local-demo-change-this-jwt-key-at-deployment")
os.environ.setdefault("SEED_DEMO", "false")

import main  # noqa: E402
from core.db import transaction  # noqa: E402

TABLES = (
    "reminder_orders", "reminder_arrivals", "reminder_batch_groups",
    "reminder_batches", "gate_entries", "relinquishments", "seat_transfers",
    "admission_comparisons", "admission_passes", "attendees", "show_groups",
)


@pytest.fixture(scope="module")
def client():
    main.migrate()
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture()
def auth(client):
    def login(username, password):
        response = client.post("/auth/login", json={"username": username, "password": password})
        assert response.status_code == 200, response.text
        return {"Authorization": "Bearer " + response.json()["access_token"]}

    return {
        "admin": login("admin", "admin-wangxu-demo"),
        "operator": login("operator", "operator-wangxu-demo"),
        "viewer": login("viewer", "viewer-wangxu-demo"),
    }


def _session(conn, code, gate, starts_at, people):
    conn.execute(
        "INSERT INTO show_groups(code,programme,gate,starts_at,capacity) "
        "VALUES (%s,'history',%s,%s,20)",
        (code, gate, starts_at),
    )
    for index, (name, origin, scan_offset) in enumerate(people):
        escort = f"{code}-E{index}"
        holder = f"{code}-H{index}"
        conn.execute(
            "INSERT INTO attendees(code,show_group,name,origin,contact_suffix) "
            "VALUES (%s,%s,%s,%s,'0001')",
            (escort, code, name, origin),
        )
        conn.execute(
            "INSERT INTO attendees(code,show_group,name,origin,contact_suffix,escort) "
            "VALUES (%s,%s,%s,%s,'0001',%s)",
            (holder, code, f"Party {index}", origin, escort),
        )
        conn.execute(
            "INSERT INTO admission_passes(code,show_group,holder) VALUES (%s,%s,%s)",
            (f"{code}-P{index}", code, escort),
        )
        if scan_offset is not None:
            conn.execute(
                "INSERT INTO gate_entries(pass,attendee,gate,scanned_at,scanner) "
                "VALUES (%s,%s,%s,%s,'seed')",
                (f"{code}-P{index}", escort, gate, starts_at + timedelta(minutes=scan_offset)),
            )


@pytest.fixture()
def world(client, auth):
    now = datetime.now(timezone.utc)
    with transaction() as conn:
        for table in TABLES:
            conn.execute(f"DELETE FROM {table}")
        conn.execute(
            "INSERT INTO show_groups(code,programme,gate,starts_at,capacity) VALUES "
            "('GRP-RED','Paper bridges','GATE-EAST',%s,10),"
            "('GRP-BLUE','Instruments','GATE-WEST',%s,10)",
            (now + timedelta(hours=1), now + timedelta(hours=2)),
        )
        for code, group, name, origin in (
            ("ESC-A", "GRP-RED", "Late Larry", "Late Studio"),
            ("ESC-B", "GRP-RED", "Early Erin", "Early Studio"),
            ("ESC-C", "GRP-BLUE", "Late Lola", "Late Studio"),
        ):
            conn.execute(
                "INSERT INTO attendees(code,show_group,name,origin,contact_suffix) "
                "VALUES (%s,%s,%s,%s,'0001')",
                (code, group, name, origin),
            )
        for index, companion in enumerate(("ESC-A", "ESC-B", "ESC-C")):
            group = "GRP-RED" if index < 2 else "GRP-BLUE"
            conn.execute(
                "INSERT INTO attendees(code,show_group,name,origin,contact_suffix,escort) "
                "VALUES (%s,%s,'Party','x','0001',%s)",
                (f"PAY-{index}", group, companion),
            )
            conn.execute(
                "INSERT INTO admission_passes(code,show_group,holder) VALUES (%s,%s,%s)",
                (f"PASS-{index}", group, companion),
            )
        for offset in range(3):
            _session(
                conn, f"PAST-{offset}", "GATE-EAST",
                now - timedelta(days=10 - offset),
                (
                    ("Late Larry", "Late Studio", 40),
                    ("Early Erin", "Early Studio", -5),
                    ("Late Lola", "Late Studio", None),
                ),
            )
    return now


def test_risk_ranking_and_quota(client, auth, world):
    created = client.post(
        "/reminder-batches",
        json={"code": "BATCH-1", "slots": 1, "groups": ["GRP-RED", "GRP-BLUE"]},
        headers=auth["operator"],
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["counts"]["pending"] == 1
    assert body["counts"]["available"] == 0
    winner = body["orders"][0]
    assert winner["companion"] in {"ESC-A", "ESC-C"}
    assert winner["risk"] > 0.5

    blocked = client.post(
        "/reminder-batches/BATCH-1/claims",
        json={"companion": "ESC-B", "gate": "GATE-EAST"}, headers=auth["operator"],
    )
    assert blocked.status_code == 409


def test_claim_retry_returns_original_order(client, auth, world):
    client.post(
        "/reminder-batches",
        json={"code": "BATCH-1", "slots": 1, "groups": ["GRP-RED", "GRP-BLUE"]},
        headers=auth["operator"],
    )
    body = client.get("/reminder-batches/BATCH-1", headers=auth["viewer"]).json()
    companion = body["orders"][0]["companion"]
    gate = "GATE-WEST" if companion == "ESC-C" else "GATE-EAST"

    first = client.post(
        "/reminder-batches/BATCH-1/claims",
        json={"companion": companion, "gate": gate}, headers=auth["operator"],
    )
    retry = client.post(
        "/reminder-batches/BATCH-1/claims",
        json={"companion": companion, "gate": gate}, headers=auth["operator"],
    )
    by_order = client.post(
        f"/reminder-batches/orders/{first.json()['id']}/claim",
        json={"gate": gate}, headers=auth["operator"],
    )
    assert first.status_code == retry.status_code == by_order.status_code == 201
    assert first.json()["id"] == retry.json()["id"] == by_order.json()["id"]

    listing = client.get("/reminder-batches/BATCH-1", headers=auth["viewer"]).json()
    assert listing["counts"]["claimed"] == 1
    assert listing["counts"]["available"] == 0


def test_claimed_order_keeps_slot_on_arrival(client, auth, world):
    client.post(
        "/reminder-batches",
        json={"code": "BATCH-1", "slots": 1, "groups": ["GRP-RED", "GRP-BLUE"]},
        headers=auth["operator"],
    )
    body = client.get("/reminder-batches/BATCH-1", headers=auth["viewer"]).json()
    companion = body["orders"][0]["companion"]
    gate = "GATE-WEST" if companion == "ESC-C" else "GATE-EAST"
    client.post(
        "/reminder-batches/BATCH-1/claims",
        json={"companion": companion, "gate": gate}, headers=auth["operator"],
    )
    client.post(
        "/reminder-batches/BATCH-1/arrivals",
        json={"companion": companion, "scanned_at": world.isoformat()},
        headers=auth["operator"],
    )
    listing = client.get("/reminder-batches/BATCH-1", headers=auth["viewer"]).json()
    assert listing["counts"]["claimed"] == 1
    assert listing["counts"]["available"] == 0


def test_pending_order_withdrawn_on_arrival_and_reassigned(client, auth, world):
    client.post(
        "/reminder-batches",
        json={"code": "BATCH-2", "slots": 2, "groups": ["GRP-RED", "GRP-BLUE"]},
        headers=auth["operator"],
    )
    listing = client.get("/reminder-batches/BATCH-2", headers=auth["viewer"]).json()
    pending = [row for row in listing["orders"] if row["status"] == "pending"]
    assert len(pending) == 2
    before = {row["companion"] for row in pending}

    leaver = next(row["companion"] for row in pending if row["companion"] != "ESC-B")
    arrived = client.post(
        "/reminder-batches/BATCH-2/arrivals",
        json={"companion": leaver, "scanned_at": world.isoformat()},
        headers=auth["operator"],
    )
    assert [row["companion"] for row in arrived.json()["withdrawn"]] == [leaver]

    # The freed slot is offered to the next companion in the ranking, so the
    # batch stays full and the withdrawn companion holds nothing.
    listing = client.get("/reminder-batches/BATCH-2", headers=auth["viewer"]).json()
    statuses = {row["companion"]: row["status"] for row in listing["orders"]}
    assert statuses[leaver] == "withdrawn"
    assert listing["counts"]["pending"] == 2
    assert listing["counts"]["available"] == 0
    assert {"ESC-A", "ESC-B", "ESC-C"} <= set(statuses)

    gone = client.post(
        "/reminder-batches/BATCH-2/claims",
        json={"companion": leaver, "gate": "GATE-EAST"}, headers=auth["operator"],
    )
    assert gone.status_code == 409


def test_gate_scan_releases_pending_order(client, auth, world):
    client.post(
        "/reminder-batches",
        json={"code": "BATCH-3", "slots": 2, "groups": ["GRP-RED", "GRP-BLUE"]},
        headers=auth["operator"],
    )
    listing = client.get("/reminder-batches/BATCH-3", headers=auth["viewer"]).json()
    target = next(row for row in listing["orders"] if row["status"] == "pending")
    holder = target["companion"]
    pass_code = {"ESC-A": "PASS-0", "ESC-C": "PASS-2"}[holder]
    blue = target["show_group"] == "GRP-BLUE"
    scan_at = world + timedelta(hours=2 if blue else 1) - timedelta(minutes=5)

    scan = client.post(
        f"/passes/{pass_code}/entry",
        json={
            "holder": holder,
            "gate": "GATE-WEST" if blue else "GATE-EAST",
            "scanned_at": scan_at.isoformat(),
        },
        headers=auth["operator"],
    )
    assert scan.status_code == 201, scan.text
    listing = client.get("/reminder-batches/BATCH-3", headers=auth["viewer"]).json()
    withdrawn = [row for row in listing["orders"] if row["companion"] == holder]
    assert withdrawn and withdrawn[0]["status"] == "withdrawn"
    assert withdrawn[0]["withdraw_reason"] == "arrival"


def test_order_status_is_readable_by_any_role(client, auth, world):
    created = client.post(
        "/reminder-batches",
        json={"code": "BATCH-4", "slots": 1, "groups": ["GRP-RED"]},
        headers=auth["operator"],
    )
    order_id = created.json()["orders"][0]["id"]
    assert client.get(f"/reminder-batches/orders/{order_id}", headers=auth["viewer"]).status_code == 200
    denied = client.post(
        "/reminder-batches/BATCH-4/claims",
        json={"companion": "ESC-A", "gate": "GATE-EAST"}, headers=auth["viewer"],
    )
    assert denied.status_code == 403
