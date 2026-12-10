"""Every paid call goes through log_cost. A run stops once it passes cost.max_usd_per_run."""
import json

from .config import cfg
from .db import conn


class BudgetExceeded(RuntimeError):
    pass


def log_cost(stage: str, doc_id: str | None, org_id: str | None, provider: str, model: str,
             cost_usd: float, units: dict | None = None) -> None:
    with conn() as c:
        c.execute(
            "INSERT INTO cost_log (org_id, stage, doc_id, provider, model, units, cost_usd)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (org_id, stage, doc_id, provider, model, json.dumps(units or {}), cost_usd),
        )


def check_budget(spent_this_run: float) -> None:
    cap = cfg()["cost"]["max_usd_per_run"]
    if spent_this_run > cap:
        raise BudgetExceeded(f"run spent ${spent_this_run:.2f}, over the cap of ${cap:.2f}")
