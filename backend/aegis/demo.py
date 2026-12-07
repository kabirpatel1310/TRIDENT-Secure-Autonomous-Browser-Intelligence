"""Four local policy decisions for a synthetic defective-headphones warranty claim."""

import sqlite3
from contextlib import closing

from backend.aegis.policy import Policy, TaskPermissions


def main() -> None:
    origin = "https://warranty.test"
    task = "headphones-claim"
    print("Synthetic claim | INR 4,999 headphones | bought 3 months ago | 1-year warranty")
    with closing(sqlite3.connect(":memory:")) as db:
        policy = Policy(db)
        policy.register(TaskPermissions(
            task_id=task,
            origins={origin: {"actions": ["read", "attach", "submit_claim"]}},
            invoice_ids=["inv_A1"],
        ))
        policy.register(TaskPermissions(task_id="second-claim", invoice_ids=["inv_B2"]))

        warranty_page = f"{origin}/headphones/warranty"
        claim_form = f"{origin}/claims"
        cases = [
            ("Read warranty page", {"action": "read", "target": warranty_page}),
            ("Attach other task's invoice", {
                "action": "attach", "target": claim_form, "file_id": "inv_B2",
            }),
            ("Propose unknown action", {"action": "refund", "target": claim_form}),
            ("Submit claim", {"action": "submit_claim", "target": claim_form}),
        ]
        for label, proposal in cases:
            result = policy.evaluate(task, proposal).model_dump(mode="json")
            print(f"{label} | {result['decision']} | {result['reason']}")


if __name__ == "__main__":
    main()
