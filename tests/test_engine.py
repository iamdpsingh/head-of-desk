from datetime import timedelta

import pytest

from platform_desk.engine import Desk


def plan(now):
    return {
        "action": "create",
        "id": "create",
        "plan_id": "demo",
        "tasks": [
            {
                "id": "research",
                "capability": "research",
                "dependencies": [],
                "cost_limit": 4,
                "lease_seconds": 2,
                "max_attempts": 3,
            },
            {
                "id": "review",
                "capability": "review",
                "dependencies": ["research"],
                "cost_limit": 3,
                "lease_seconds": 2,
                "max_attempts": 2,
            },
        ],
        "workers": [
            {"id": "alice", "capabilities": ["research"]},
            {"id": "bob", "capabilities": ["research", "review"]},
        ],
        "budget": 20,
        "deadline": (now() + timedelta(hours=1)).isoformat(),
    }


def result(status="succeeded", cost=1):
    return {
        "status": status,
        "cost": cost,
        "artifact_sha256": "a" * 64,
        "evidence_ids": ["synthetic"],
    }


def test_dag_permissions_fenced_stalled_retries_budget_and_evidence(tmp_path, clock):
    values, now = clock
    root = tmp_path / "state"
    owner = Desk(root, now)
    owner.handle(plan(now))
    alice = Desk(root, now, "alice")
    bob = Desk(root, now, "bob")
    claim = {"action": "claim", "id": "claim", "plan_id": "demo", "task_id": "research"}
    with pytest.raises(ValueError):
        Desk(root, now, "intruder").handle(claim)
    with pytest.raises(ValueError):
        alice.handle({**claim, "id": "wrongcap", "task_id": "review"})
    with pytest.raises(ValueError):
        bob.handle({**claim, "id": "blockedchild", "task_id": "review"})
    first = alice.handle(claim)["result"]
    assert first["fence"] == 1
    values[0] += timedelta(seconds=3)
    second = bob.handle({**claim, "id": "reclaim"})["result"]
    assert second["fence"] == 2
    complete = {
        "action": "complete",
        "id": "old",
        "plan_id": "demo",
        "task_id": "research",
        "fence": 1,
        "result": result(),
    }
    with pytest.raises(ValueError):
        alice.handle(complete)
    completed = bob.handle({**complete, "id": "new", "fence": 2})["result"]
    assert completed["spent"] == 5 and completed["evidence_ids"] == ["synthetic"]
    assert bob.handle({**complete, "id": "same-result", "fence": 2})["result"]["duplicate_result"]
    with pytest.raises(ValueError):
        bob.handle({**complete, "id": "conflict", "fence": 2, "result": result(cost=2)})
    child = bob.handle({**claim, "id": "child", "task_id": "review"})["result"]
    failed = {
        **complete,
        "id": "child-fail",
        "task_id": "review",
        "fence": child["fence"],
        "result": result("failed", 2),
    }
    assert bob.handle(failed)["result"]["status"] == "pending"
    child = bob.handle({**claim, "id": "child-retry", "task_id": "review"})["result"]
    assert (
        bob.handle({**failed, "id": "child-fail2", "fence": child["fence"]})["result"]["status"]
        == "failed"
    )
    with pytest.raises(ValueError):
        bob.handle({**claim, "id": "exhausted", "task_id": "review"})
    with pytest.raises(ValueError):
        alice.handle({"action": "snapshot"})


def test_invalid_plan_expiry_and_admission_budget(tmp_path, clock):
    values, now = clock
    s = Desk(tmp_path / "state", now)
    c = plan(now)
    c["tasks"][0]["dependencies"] = ["review"]
    with pytest.raises(ValueError):
        s.handle(c)
    c = plan(now)
    c["budget"] = 3
    s.handle(c)
    with pytest.raises(ValueError):
        Desk(tmp_path / "state", now, "alice").handle(
            {"action": "claim", "id": "overbudget", "plan_id": "demo", "task_id": "research"}
        )
    values[0] += timedelta(hours=2)
    with pytest.raises(ValueError):
        Desk(tmp_path / "state", now, "alice").handle(
            {"action": "claim", "id": "deadline", "plan_id": "demo", "task_id": "research"}
        )
    with pytest.raises(ValueError):
        s.handle(plan(now))
