"""Layered schemas (core -> family -> type fields), the field dictionary, and the versioned registry.

The schema agent writes drafts only. Code decides publication (publish_rules). A model never publishes.
"""
import json
from pathlib import Path

import yaml

from .db import conn

FAMILIES = ["judgment", "case_summary", "statute", "notice", "contract", "filing"]
TEMPLATES_PATH = Path(__file__).parent / "data" / "family_templates.yaml"


def templates() -> dict:
    """Hand-written core + family templates (conqr/data/family_templates.yaml)."""
    return yaml.safe_load(TEMPLATES_PATH.read_text())


def type_schema_id(kind: str) -> str:
    return "type:" + kind


def family_of_kind(kind: str) -> str:
    k = (kind or "").lower()
    if "case law summary" in k:
        return "case_summary"
    if any(s in k for s in ("judgment", "court", "opinion package", "slip opinion", "bound volume",
                            "case law", "written case")):
        return "judgment"
    if any(s in k for s in ("notification", "circular", "federal register", "gpo publication")) or k == "india code order":
        return "notice"
    if k.startswith("sec exhibit"):
        if any(s in k for s in ("exhibit 10:", "exhibit 1:", "exhibit 2:", "exhibit 9:", "exhibit 4:")):
            return "contract"
        return "filing"
    return "statute"                       # acts, SIs, rules, regulations, ordinances, codes, EU law


# Core layer: every document. Written by hand (family_templates.yaml); every family extends it.
CORE = {"schema_id": "core", "layer": "core", "fields": templates()["core"]}

# Canonical field names and formats. The agent must reuse a name when its meaning matches,
# so values line up across families (and with downstream SQL in route 1).
FIELD_DICTIONARY = {
    "cnr_number": "Indian eCourts Case Number Record, 16 characters: 4 letters + 12 digits, e.g. MHHC010012342019.",
    "case_number": "Case number as printed by the court, e.g. 'W.P.(C) No. 1234 of 2019', 'Civil Appeal No. 55/2020'.",
    "order_date": "Date of an Indian court judgment or order, ISO YYYY-MM-DD.",
    "decision_date": "Date a case was decided (case summaries, judgments), ISO YYYY-MM-DD.",
    "case_id": "UK Supreme Court case ID in the form 'UKSC YYYY/NNNN', e.g. 'UKSC 2019/0001'.",
    "neutral_citation": "Neutral citation, e.g. '[2024] UKSC 12'.",
    "docket_number": "US federal court docket number in the form 'N:YY-tt-NNNNN', e.g. '0:23-cv-02092'.",
    "court": "Name of the court.",
    "judges": "Judges or justices on the bench (list).",
    "parties": "Parties to the case or the agreement (list).",
    "year": "Year of the legislation's number (4 digits), e.g. '2006' for Regulation 1855/2006 or S.I. 2010/3023.",
    "number": "Number of the legislation within its year/series, digits only, e.g. '1855', '3023'.",
    "legislation_type": ("Type of UK/EU legislation, exactly one of: UK Public General Act, UK Statutory Instrument, "
                         "Scottish Statutory Instrument, Welsh Statutory Instrument, Northern Ireland Statutory Rule, "
                         "Act of the Scottish Parliament, EU Regulation, EU Decision, EU Directive; otherwise leave empty."),
    "enactment_date": "Date the legislation was enacted, made or adopted, ISO YYYY-MM-DD.",
    "commencement_date": "Date the legislation comes into force, ISO YYYY-MM-DD.",
    "form_type": "SEC form of the filing this exhibit belongs to, e.g. 8-K, 10-K, 10-Q, S-1, S-4-A, 20-F.",
    "exhibit_number": "SEC exhibit number as printed, e.g. '10.1', '99.2', '23'.",
    "company_name": "Registrant / company name.",
    "effective_date": "Date an agreement or rule takes effect, ISO YYYY-MM-DD.",
    "termination_date": "Date an agreement ends or expires, ISO YYYY-MM-DD.",
    "governing_law": "Law governing a contract, e.g. 'State of New York'.",
    "amount": "Principal monetary amount with currency, e.g. 'USD 25,000,000'.",
    "notification_number": "Gazette or notification number, e.g. 'S.O. 2520(E)', 'G.S.R. 123(E)'.",
    "ministry": "Issuing ministry or department.",
    "subject": "One-line subject of the notice or notification.",
}

DATE_PAIRS = [("effective_date", "termination_date"), ("enactment_date", "commencement_date")]


def latest(schema_id: str, status: str = "published") -> dict | None:
    with conn() as c:
        r = c.execute("SELECT * FROM schemas WHERE schema_id=%s AND status=%s ORDER BY version DESC LIMIT 1",
                      (schema_id, status)).fetchone()
    return r


def all_latest() -> list[dict]:
    with conn() as c:
        return c.execute("""SELECT DISTINCT ON (schema_id) * FROM schemas
                            ORDER BY schema_id, version DESC""").fetchall()


def save_draft(schema_id: str, layer: str, fields: list[dict], meta: dict) -> int:
    with conn() as c:
        v = c.execute("SELECT coalesce(max(version), 0) + 1 AS v FROM schemas WHERE schema_id=%s",
                      (schema_id,)).fetchone()["v"]
        c.execute("""INSERT INTO schemas (schema_id, version, layer, parent_id, fields, status)
                     VALUES (%s, %s, %s, %s, %s, 'draft')""",
                  (schema_id, v, layer, "core" if layer == "family" else None,
                   json.dumps({"fields": fields, "meta": meta})))
    return v


def save_type_draft(kind: str, add: list[dict], drop: list[str], meta: dict) -> int:
    """A type schema stores only its differences from the family template."""
    sid = type_schema_id(kind)
    with conn() as c:
        v = c.execute("SELECT coalesce(max(version), 0) + 1 AS v FROM schemas WHERE schema_id=%s",
                      (sid,)).fetchone()["v"]
        c.execute("""INSERT INTO schemas (schema_id, version, layer, parent_id, fields, status)
                     VALUES (%s, %s, 'type', %s, %s, 'draft')""",
                  (sid, v, family_of_kind(kind), json.dumps({"add": add, "drop": drop, "meta": meta})))
    return v


def publish(schema_id: str, version: int, approved_by: str) -> None:
    with conn() as c:
        c.execute("UPDATE schemas SET status='retired' WHERE schema_id=%s AND status='published'", (schema_id,))
        c.execute("UPDATE schemas SET status='published', approved_by=%s WHERE schema_id=%s AND version=%s",
                  (approved_by, schema_id, version))


def ensure_core() -> None:
    if not latest("core"):
        with conn() as c:
            c.execute("""INSERT INTO schemas (schema_id, version, layer, fields, status, approved_by)
                         VALUES ('core', 1, 'core', %s, 'published', 'hand-written baseline')
                         ON CONFLICT DO NOTHING""", (json.dumps({"fields": CORE["fields"], "meta": {}}),))


def publish_rules(schema_id: str, test: dict | None, cfg_rules: dict) -> list[str]:
    """Reasons a person must approve this draft. Empty list = code may publish it automatically."""
    reasons = []
    if not latest(schema_id):
        reasons.append("brand-new schema (no published version yet)")
    if not test:
        reasons.append("never tested")
        return reasons
    for f, s in test.get("per_field", {}).items():
        if s.get("required") and s["fill_rate"] < cfg_rules["min_required_fill"]:
            reasons.append(f"required field {f} filled on only {s['fill_rate']:.0%} of test files")
    if test.get("quote_found_rate", 1) < cfg_rules["min_quote_found"]:
        reasons.append(f"quotes found for only {test['quote_found_rate']:.0%} of values")
    return reasons


def _fields_of(row) -> dict:
    return row["fields"] if isinstance(row["fields"], dict) else json.loads(row["fields"])


def install_templates(approved_by: str = "hand-written template") -> list[str]:
    """Publish the YAML core + family templates as new versions when they differ from the live ones."""
    t = templates()
    done = []
    wanted = {"core": ("core", t["core"], {})}
    for fam, spec in t["families"].items():
        wanted[fam] = ("family", spec["fields"], {"template": True, "description": spec.get("description", ""),
                                                  "publisher_fields": spec.get("publisher_fields", [])})
    for sid, (layer, fields, meta) in wanted.items():
        cur = latest(sid)
        if cur and _fields_of(cur)["fields"] == fields:
            continue
        v = save_draft(sid, layer, fields, meta)
        publish(sid, v, approved_by)
        done.append(f"{sid} v{v}")
    return done


def fields_for(kind: str) -> tuple[list[dict], str]:
    """Core + family + type fields for a kind (latest published versions), and the schema version label.

    The type layer stores only differences from its family: {"add": [fields], "drop": [names]}.
    """
    fam = family_of_kind(kind)
    core = latest("core")
    fields = list(_fields_of(core)["fields"])
    label = "core-v%d" % core["version"]
    famrow = latest(fam)
    if famrow:
        names = {f["name"] for f in fields}
        for f in _fields_of(famrow)["fields"]:
            applies = f.get("applies_to") or ["*"]
            if f["name"] not in names and ("*" in applies or kind in applies):
                fields.append(f)
        label = f"{fam}-v{famrow['version']}"
    trow = latest(type_schema_id(kind))
    if trow:
        t = _fields_of(trow)
        drop = set(t.get("drop", []))
        fields = [f for f in fields if f["name"] not in drop]
        names = {f["name"] for f in fields}
        fields += [f for f in t.get("add", []) if f["name"] not in names]
        label += f"+type-v{trow['version']}"
    return fields, label
