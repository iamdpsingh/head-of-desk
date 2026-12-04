"""Host-authorized DAG coordination with cost reservations and fenced leases."""

from datetime import datetime, timedelta

from .common import digest, integer, obj, rows, stamp, text
from .runtime import Runtime


def moment(v):
    return datetime.fromisoformat(stamp(v).replace("Z", "+00:00"))


class Desk(Runtime):
    COMPONENT = 40
    SHORT = "desk"
    INITIAL = {"plans": {}}
    OPTIONS = ["plan_id", "tasks", "workers", "budget", "deadline", "task_id", "fence", "result"]

    def authorize(self, r):
        if self.principal == "owner":
            return
        state = self.store.snapshot()["state"]
        if (
            r["action"] not in {"claim", "complete"}
            or r.get("plan_id") not in state["plans"]
            or self.principal not in state["plans"][r["plan_id"]]["workers"]
        ):
            raise ValueError("Desk principal not authorized")

    def transition(self, state, c):
        action = c["action"]
        identity = text(c["plan_id"])
        if action == "create":
            obj(
                c,
                ["action", "id", "plan_id", "tasks", "workers", "budget", "deadline"],
                ["expected_revision"],
            )
            if self.principal != "owner" or identity in state["plans"]:
                raise ValueError("Owner creates immutable plans")
            workers = {}
            for w in rows(c["workers"], 100):
                obj(w, ["id", "capabilities"])
                name = text(w["id"])
                if name in workers:
                    raise ValueError("Duplicate worker")
                workers[name] = [text(v) for v in rows(w["capabilities"], 20)]
            tasks = {}
            for t in rows(c["tasks"], 100):
                obj(
                    t,
                    [
                        "id",
                        "capability",
                        "dependencies",
                        "cost_limit",
                        "lease_seconds",
                        "max_attempts",
                    ],
                )
                name = text(t["id"])
                if name in tasks:
                    raise ValueError("Duplicate task")
                tasks[name] = {
                    "capability": text(t["capability"]),
                    "dependencies": [text(v) for v in rows(t["dependencies"], 100, empty=True)],
                    "cost_limit": integer(t["cost_limit"], 1, 1000),
                    "lease_seconds": integer(t["lease_seconds"], 1, 3600),
                    "max_attempts": integer(t["max_attempts"], 1, 10),
                    "status": "pending",
                    "attempts": 0,
                    "fence": 0,
                    "worker": None,
                    "expires_at": None,
                    "result": None,
                }
            resolved = set()
            while len(resolved) < len(tasks):
                ready = {
                    name
                    for name, t in tasks.items()
                    if name not in resolved and set(t["dependencies"]) <= resolved
                }
                if not ready:
                    raise ValueError("Unknown dependency or cyclic plan")
                resolved |= ready
            deadline = stamp(c["deadline"])
            if not 0 < (moment(deadline) - moment(self.now())).total_seconds() <= 86400:
                raise ValueError("Bounded future deadline required")
            state["plans"][identity] = {
                "workers": workers,
                "tasks": tasks,
                "budget": integer(c["budget"], 1, 1000000),
                "spent": 0,
                "deadline": deadline,
            }
            return {"plan_id": identity, "plan_sha256": digest(c)}
        plan = state["plans"][identity]
        if self.principal not in plan["workers"]:
            raise ValueError("Configured worker required")
        task = plan["tasks"][c["task_id"]]
        if task["capability"] not in plan["workers"][self.principal]:
            raise ValueError("Worker capability denied")
        if action == "claim":
            obj(c, ["action", "id", "plan_id", "task_id"], ["expected_revision"])
            if moment(self.now()) >= moment(plan["deadline"]):
                raise ValueError("Plan deadline expired")
            if task["status"] == "running" and moment(self.now()) >= moment(task["expires_at"]):
                # Unknown timed-out work conservatively consumes its whole reservation.
                plan["spent"] += task["cost_limit"]
                task["status"] = "pending"
            reserved = sum(
                t["cost_limit"] for t in plan["tasks"].values() if t["status"] == "running"
            )
            if (
                task["status"] != "pending"
                or task["attempts"] >= task["max_attempts"]
                or any(plan["tasks"][d]["status"] != "succeeded" for d in task["dependencies"])
                or plan["spent"] + reserved + task["cost_limit"] > plan["budget"]
            ):
                raise ValueError("No eligible budgeted task")
            task["attempts"] += 1
            task["fence"] += 1
            task["worker"] = self.principal
            task["status"] = "running"
            task["expires_at"] = stamp(
                (moment(self.now()) + timedelta(seconds=task["lease_seconds"])).isoformat()
            )
            return {
                "task_id": c["task_id"],
                "fence": task["fence"],
                "expires_at": task["expires_at"],
                "cost_limit": task["cost_limit"],
            }
        obj(c, ["action", "id", "plan_id", "task_id", "fence", "result"], ["expected_revision"])
        if action != "complete":
            raise ValueError("Unsupported desk action")
        result = obj(c["result"], ["status", "artifact_sha256", "evidence_ids", "cost"])
        if result["status"] not in {"succeeded", "failed"}:
            raise ValueError("Typed terminal result required")
        sha = text(result["artifact_sha256"], 64)
        if len(sha) != 64 or any(v not in "0123456789abcdef" for v in sha):
            raise ValueError("Artifact hash required")
        for v in rows(result["evidence_ids"], 100):
            text(v)
        cost = integer(result["cost"], 0, task["cost_limit"])
        if task["fence"] != integer(c["fence"], 1, 1000000) or task["worker"] != self.principal:
            raise ValueError("Stale worker fence")
        if task["status"] == "succeeded":
            if task["result"] != result:
                raise ValueError("Conflicting accepted result")
            return {"duplicate_result": True}
        if (
            task["status"] != "running"
            or moment(self.now()) >= moment(task["expires_at"])
            or moment(self.now()) >= moment(plan["deadline"])
        ):
            raise ValueError("Expired or non-running task")
        task["result"] = result
        plan["spent"] += cost
        task["status"] = (
            "succeeded"
            if result["status"] == "succeeded"
            else "pending"
            if task["attempts"] < task["max_attempts"]
            else "failed"
        )
        return {
            "task_id": c["task_id"],
            "status": task["status"],
            "spent": plan["spent"],
            "evidence_ids": result["evidence_ids"],
        }


def analyze(request):
    return Desk().handle(request)
