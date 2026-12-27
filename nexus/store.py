"""Level 2 tables. Additive migration: existing tables and rows are kept."""
import json

from nexus.db import connect_read_write
from nexus.timeutil import now_timestamp

REF = "case_id TEXT NOT NULL REFERENCES incidents(case_id)"
STAMP = "created_at TEXT NOT NULL, updated_at TEXT NOT NULL"
TABLES = {
    "incidents": "case_id TEXT PRIMARY KEY, asset_id TEXT, verdict TEXT, severity TEXT",
    "evidence": REF + ", evidence_id TEXT, kind TEXT, detail TEXT, UNIQUE(case_id, evidence_id)",
    "root_cause_results": REF + " UNIQUE, hypothesis_id TEXT, confidence REAL, body TEXT",
    "remediation_recommendations": REF + ", priority INTEGER, body TEXT, UNIQUE(case_id, priority)",
    "risk_assessments": REF + ", priority INTEGER, body TEXT, UNIQUE(case_id, priority)",
    "impact_assessments": REF + " UNIQUE, body TEXT",
    "validation_plans": REF + ", step INTEGER, text TEXT, done INTEGER DEFAULT 0, done_by TEXT, UNIQUE(case_id, step)",
    "rollback_plans": REF + " UNIQUE, body TEXT",
    "generated_reports": REF + ", name TEXT, format TEXT",
    "audit_logs": "case_id TEXT, action TEXT, actor TEXT, detail TEXT",
}


def run(path, sql, params=()):
    connection = connect_read_write(path)
    try:
        with connection:
            connection.execute("PRAGMA foreign_keys = ON")
            return [dict(r) for r in connection.execute(sql, params).fetchall()]
    finally:
        connection.close()


def migrate(path):
    for name, columns in TABLES.items():
        run(path, "CREATE TABLE IF NOT EXISTS {} (id INTEGER PRIMARY KEY, {}, {})".format(
            name, STAMP, columns) if name != "incidents" else
            "CREATE TABLE IF NOT EXISTS incidents ({}, {})".format(columns, STAMP))
    run(path, "CREATE TABLE IF NOT EXISTS approval_records (id INTEGER PRIMARY KEY AUTOINCREMENT, "
              "case_id TEXT NOT NULL, status TEXT NOT NULL, reviewer TEXT NOT NULL, comment TEXT NOT NULL, "
              "created_at TEXT NOT NULL)")
    if "checklist" not in [c["name"] for c in run(path, "PRAGMA table_info(approval_records)")]:
        run(path, "ALTER TABLE approval_records ADD COLUMN checklist TEXT NOT NULL DEFAULT '[]'")
    if "package_version" not in [c["name"] for c in run(path, "PRAGMA table_info(approval_records)")]:
        run(path, "ALTER TABLE approval_records ADD COLUMN package_version TEXT NOT NULL DEFAULT ''")
    run(path, "CREATE TABLE IF NOT EXISTS approval_snapshots (id INTEGER PRIMARY KEY AUTOINCREMENT, "
              "case_id TEXT NOT NULL, version TEXT NOT NULL, body TEXT NOT NULL)")
    for table in ("approval_records", "audit_logs", "approval_snapshots"):
        for verb in ("UPDATE", "DELETE"):
            run(path, "CREATE TRIGGER IF NOT EXISTS keep_{0}_{1} BEFORE {1} ON {0} "
                      "BEGIN SELECT RAISE(ABORT, 'history is append-only'); END".format(table, verb))


def put(path, table, **values):
    values.update(created_at=now_timestamp(), updated_at=now_timestamp())
    run(path, "INSERT OR IGNORE INTO {} ({}) VALUES ({})".format(
        table, ", ".join(values), ", ".join("?" * len(values))), tuple(values.values()))


def audit(path, case_id, action, actor="system", detail=""):
    put(path, "audit_logs", case_id=case_id, action=action, actor=actor, detail=detail)


def sync(path):
    """Copy any stored case that is not yet in the Level 2 tables."""
    from nexus.level2 import build_plan

    migrate(path)
    missing = run(path, "SELECT report_json FROM investigation_cases WHERE case_id NOT IN "
                        "(SELECT case_id FROM rollback_plans)")
    for row in missing:
        r = json.loads(row["report_json"])
        if "root_cause" not in r:
            continue
        plan, cid = build_plan(r), r["case_id"]
        put(path, "incidents", case_id=cid, asset_id=r["signal"]["asset_id"], verdict=r["verdict"],
            severity=r["severity"])
        for e in r["evidence"]:
            put(path, "evidence", case_id=cid, evidence_id=e["evidence_id"], kind=e["kind"], detail=e["detail"])
        put(path, "root_cause_results", case_id=cid, hypothesis_id=r["root_cause"]["hypothesis_id"],
            confidence=r["confidence"]["score"], body=json.dumps(r["root_cause"]))
        for rec, risk in zip(plan["recommendations"], plan["option_risks"]):
            put(path, "remediation_recommendations", case_id=cid, priority=rec["priority"], body=json.dumps(rec))
            put(path, "risk_assessments", case_id=cid, priority=rec["priority"], body=json.dumps(risk))
        put(path, "impact_assessments", case_id=cid, body=json.dumps(plan["impact"]))
        for i, text in enumerate(plan["validation"]):
            put(path, "validation_plans", case_id=cid, step=i, text=text)
        put(path, "rollback_plans", case_id=cid, body=json.dumps(plan["rollback_groups"]))


def set_step(path, case_id, step, done, who):
    who = who.strip() or "unnamed (self-declared)"
    run(path, "UPDATE validation_plans SET done = ?, done_by = ?, updated_at = ? WHERE case_id = ? AND step = ?",
        (int(done), who, now_timestamp(), case_id, step))
    audit(path, case_id, "validation step {} {}".format(step, "ticked" if done else "cleared"), who)


def steps(path, case_id):
    return run(path, "SELECT step, text, done, done_by, updated_at FROM validation_plans "
                     "WHERE case_id = ? ORDER BY step", (case_id,))
