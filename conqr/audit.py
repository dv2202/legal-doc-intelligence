"""Append-only audit log."""
import json

from .db import conn


def audit(actor: str, action: str, org_id: str | None = None, doc_id: str | None = None,
          detail: dict | None = None) -> None:
    with conn() as c:
        c.execute(
            "INSERT INTO audit_log (org_id, actor, action, doc_id, detail) VALUES (%s, %s, %s, %s, %s)",
            (org_id, actor, action, doc_id, json.dumps(detail or {})),
        )
