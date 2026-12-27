"""SQLite evidence access. Investigation queries are SELECT-only."""

import sqlite3
from pathlib import Path
from urllib.parse import quote

from nexus.config import Settings
from nexus.models import AssetRecord, EvidenceBundle, EvidenceItem
from nexus.timeutil import shift_timestamp

EVIDENCE_TABLES = (
    "assets",
    "dependencies",
    "logs",
    "events",
    "metric_samples",
    "change_records",
    "maintenance_windows",
    "demo_signals",
)

SCHEMA = """
CREATE TABLE assets (
    asset_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    domain TEXT NOT NULL,
    parent_asset_id TEXT,
    synthetic INTEGER NOT NULL DEFAULT 1,
    description TEXT NOT NULL
);
CREATE TABLE dependencies (
    dependency_id TEXT PRIMARY KEY,
    downstream_asset_id TEXT NOT NULL,
    upstream_asset_id TEXT NOT NULL,
    relationship TEXT NOT NULL,
    synthetic INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE logs (
    log_id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    severity TEXT NOT NULL,
    component TEXT NOT NULL,
    message TEXT NOT NULL,
    synthetic INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE events (
    event_id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    message TEXT NOT NULL,
    synthetic INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE metric_samples (
    sample_id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    metric TEXT NOT NULL,
    value REAL NOT NULL,
    capacity REAL,
    synthetic INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE change_records (
    change_id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    change_type TEXT NOT NULL,
    message TEXT NOT NULL,
    synthetic INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE maintenance_windows (
    window_id TEXT PRIMARY KEY,
    asset_id TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    synthetic INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE demo_signals (
    signal_id TEXT PRIMARY KEY,
    asset_id TEXT NOT NULL,
    metric TEXT NOT NULL,
    observed_value REAL NOT NULL,
    baseline_value REAL,
    unit TEXT NOT NULL,
    ts TEXT NOT NULL,
    description TEXT NOT NULL,
    synthetic INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE investigation_cases (
    case_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    signal_json TEXT NOT NULL,
    report_json TEXT,
    report_markdown TEXT
);
CREATE INDEX idx_logs_asset_ts ON logs (asset_id, ts);
CREATE INDEX idx_events_asset_ts ON events (asset_id, ts);
CREATE INDEX idx_metrics_asset_ts ON metric_samples (asset_id, ts);
CREATE INDEX idx_changes_asset_ts ON change_records (asset_id, ts);
"""

_READ_ACTIONS = {
    getattr(sqlite3, "SQLITE_READ", 20),
    getattr(sqlite3, "SQLITE_SELECT", 21),
    getattr(sqlite3, "SQLITE_FUNCTION", 31),
    getattr(sqlite3, "SQLITE_TRANSACTION", 22),
    getattr(sqlite3, "SQLITE_RECURSIVE", 33),
}


class ReadOnlyInvestigationError(PermissionError):
    """Raised when investigation code attempts to change operational evidence."""


def read_only_uri(path):
    posix = Path(path).resolve().as_posix()
    return "file:///" + quote(posix, safe="/:") + "?mode=ro"


def _authorize(action, arg1, arg2, db_name, source):
    del arg1, arg2, db_name, source
    if action in _READ_ACTIONS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def connect_read_only(path):
    connection = sqlite3.connect(read_only_uri(path), uri=True, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.set_authorizer(_authorize)
    return connection


def connect_read_write(path):
    connection = sqlite3.connect(str(path), check_same_thread=False)
    connection.row_factory = sqlite3.Row
    return connection


class EvidenceRepository:
    """Read-only view of assets, telemetry, logs, and demo signal presets."""

    def __init__(self, db_path):
        self.db_path = Path(db_path)
        self._connection = connect_read_only(self.db_path)

    def close(self):
        self._connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def list_assets(self):
        rows = self.execute_read(
            "SELECT asset_id, name, domain, parent_asset_id FROM assets ORDER BY asset_id"
        ).fetchall()
        return [dict(row) for row in rows]

    def execute_read(self, sql, params=()):
        statement = " ".join(sql.split()).strip().rstrip(";")
        lowered = statement.lower()
        if not lowered.startswith("select"):
            raise ReadOnlyInvestigationError("Investigation queries must be SELECT statements.")
        if ";" in statement:
            raise ReadOnlyInvestigationError("Multiple SQL statements are not allowed.")
        for table in EVIDENCE_TABLES:
            if any(word in lowered for word in ("insert", "update", "delete", "drop", "alter")):
                raise ReadOnlyInvestigationError("Evidence tables cannot be modified.")
        return self._connection.execute(statement, params)

    def list_demo_signals(self):
        rows = self.execute_read(
            """
            SELECT signal_id, asset_id, metric, observed_value, baseline_value,
                   unit, ts, description, synthetic
            FROM demo_signals
            ORDER BY ts
            """
        ).fetchall()
        return [dict(row) for row in rows]

    def get_demo_signal(self, signal_id):
        row = self.execute_read(
            """
            SELECT signal_id, asset_id, metric, observed_value, baseline_value,
                   unit, ts, description, synthetic
            FROM demo_signals
            WHERE signal_id = ?
            """,
            (signal_id,),
        ).fetchone()
        return dict(row) if row else None

    def count_rows(self, table):
        if table not in EVIDENCE_TABLES:
            raise ReadOnlyInvestigationError("Unknown evidence table.")
        row = self.execute_read("SELECT COUNT(*) AS n FROM " + table).fetchone()
        return int(row["n"])

    def collect(self, asset_id, timestamp, settings: Settings):
        assets = self._load_assets()
        dependencies = self._load_dependencies()
        scope = _evidence_scope(asset_id, assets, dependencies)
        start = shift_timestamp(timestamp, -settings.evidence_lookback_minutes)
        end = shift_timestamp(timestamp, settings.evidence_lookahead_minutes)
        change_start = shift_timestamp(timestamp, -settings.change_lookback_minutes)
        items = []
        items.extend(_asset_items(scope, assets))
        items.extend(_dependency_items(scope, dependencies))
        items.extend(self._logs(scope, start, end))
        items.extend(self._events(scope, start, end))
        items.extend(self._metrics(scope, start, end))
        items.extend(self._changes(scope, change_start, timestamp))
        items.extend(self._maintenance(scope, timestamp))
        return EvidenceBundle(items=items, assets={key: assets[key] for key in scope if key in assets})

    def _load_assets(self):
        rows = self.execute_read(
            "SELECT asset_id, name, domain, parent_asset_id, description FROM assets"
        ).fetchall()
        return {
            row["asset_id"]: AssetRecord(
                asset_id=row["asset_id"],
                name=row["name"],
                domain=row["domain"],
                parent_asset_id=row["parent_asset_id"],
            )
            for row in rows
        }

    def _load_dependencies(self):
        rows = self.execute_read(
            """
            SELECT dependency_id, downstream_asset_id, upstream_asset_id, relationship
            FROM dependencies
            """
        ).fetchall()
        return [dict(row) for row in rows]

    def _in_scope(self, table_sql, scope, params):
        if not scope:
            return []
        marks = ",".join("?" for _ in scope)
        statement = table_sql.format(marks=marks)
        return self.execute_read(statement, tuple(scope) + tuple(params)).fetchall()

    def _logs(self, scope, start, end):
        rows = self._in_scope(
            """
            SELECT log_id, ts, asset_id, severity, component, message
            FROM logs
            WHERE asset_id IN ({marks}) AND ts >= ? AND ts <= ?
            ORDER BY ts
            """,
            scope,
            (start, end),
        )
        return [
            EvidenceItem(
                evidence_id=row["log_id"],
                kind="log",
                timestamp=row["ts"],
                asset_id=row["asset_id"],
                detail=row["message"],
                attributes={"severity": row["severity"], "component": row["component"]},
            )
            for row in rows
        ]

    def _events(self, scope, start, end):
        rows = self._in_scope(
            """
            SELECT event_id, ts, asset_id, event_type, message
            FROM events
            WHERE asset_id IN ({marks}) AND ts >= ? AND ts <= ?
            ORDER BY ts
            """,
            scope,
            (start, end),
        )
        return [
            EvidenceItem(
                evidence_id=row["event_id"],
                kind="event",
                timestamp=row["ts"],
                asset_id=row["asset_id"],
                detail=row["message"],
                attributes={"event_type": row["event_type"]},
            )
            for row in rows
        ]

    def _metrics(self, scope, start, end):
        rows = self._in_scope(
            """
            SELECT sample_id, ts, asset_id, metric, value, capacity
            FROM metric_samples
            WHERE asset_id IN ({marks}) AND ts >= ? AND ts <= ?
            ORDER BY ts
            """,
            scope,
            (start, end),
        )
        return [
            EvidenceItem(
                evidence_id=row["sample_id"],
                kind="metric",
                timestamp=row["ts"],
                asset_id=row["asset_id"],
                detail="{metric}={value}".format(metric=row["metric"], value=row["value"]),
                attributes={
                    "metric": row["metric"],
                    "value": row["value"],
                    "capacity": row["capacity"],
                },
            )
            for row in rows
        ]

    def _changes(self, scope, start, end):
        rows = self._in_scope(
            """
            SELECT change_id, ts, asset_id, change_type, message
            FROM change_records
            WHERE asset_id IN ({marks}) AND ts >= ? AND ts <= ?
            ORDER BY ts
            """,
            scope,
            (start, end),
        )
        return [
            EvidenceItem(
                evidence_id=row["change_id"],
                kind="change",
                timestamp=row["ts"],
                asset_id=row["asset_id"],
                detail=row["message"],
                attributes={"change_type": row["change_type"]},
            )
            for row in rows
        ]

    def _maintenance(self, scope, timestamp):
        if not scope:
            return []
        marks = ",".join("?" for _ in scope)
        rows = self.execute_read(
            f"""
            SELECT window_id, asset_id, starts_at, ends_at, reason
            FROM maintenance_windows
            WHERE asset_id IN ({marks}) AND starts_at <= ? AND ends_at >= ?
            ORDER BY starts_at
            """,
            tuple(scope) + (timestamp, timestamp),
        ).fetchall()
        return [
            EvidenceItem(
                evidence_id=row["window_id"],
                kind="maintenance",
                timestamp=row["starts_at"],
                asset_id=row["asset_id"],
                detail=row["reason"],
                attributes={"starts_at": row["starts_at"], "ends_at": row["ends_at"]},
            )
            for row in rows
        ]


class CaseLog:
    """Writes the agent's own case file. It cannot update evidence tables."""

    def __init__(self, db_path):
        self.db_path = Path(db_path)
        self._connection = connect_read_write(self.db_path)

    def close(self):
        self._connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def list_cases(self, limit=50):
        rows = self._execute(
            """
            SELECT case_id, created_at, signal_json, report_json, report_markdown
            FROM investigation_cases
            ORDER BY created_at DESC, case_id DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_case(self, case_id):
        row = self._execute(
            """
            SELECT case_id, created_at, signal_json, report_json, report_markdown
            FROM investigation_cases
            WHERE case_id = ?
            """,
            (case_id,),
        ).fetchone()
        return dict(row) if row else None

    def save(self, case_id, created_at, signal_json, report_json, report_markdown):
        self._execute(
            """
            INSERT INTO investigation_cases (
                case_id, created_at, signal_json, report_json, report_markdown
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (case_id, created_at, signal_json, report_json, report_markdown),
        )
        self._connection.commit()

    def _execute(self, sql, params=()):
        statement = " ".join(sql.split()).strip()
        upper = statement.upper()
        if not (
            upper.startswith("INSERT INTO INVESTIGATION_CASES ")
            or upper.startswith("SELECT ")
        ):
            raise ReadOnlyInvestigationError("The case log can only insert investigation cases.")
        for table in EVIDENCE_TABLES:
            if table.upper() in upper:
                raise ReadOnlyInvestigationError("The case log cannot modify evidence tables.")
        return self._connection.execute(statement, params)


def _evidence_scope(origin, assets, dependencies):
    """Origin, non-site parents, and dependency neighbors within two upstream hops."""
    if origin not in assets:
        return {origin}
    scope = {origin}
    parent = assets[origin].parent_asset_id
    depth = 0
    while parent and depth < 3:
        record = assets.get(parent)
        if record is None or record.domain == "site":
            break
        scope.add(parent)
        parent = record.parent_asset_id
        depth += 1
    upstream = {origin}
    for _ in range(2):
        nxt = set()
        for link in dependencies:
            if link["downstream_asset_id"] in upstream:
                nxt.add(link["upstream_asset_id"])
        upstream |= nxt
    downstream = {origin}
    for link in dependencies:
        if link["upstream_asset_id"] in upstream or link["upstream_asset_id"] == origin:
            if link["downstream_asset_id"] in assets:
                downstream.add(link["downstream_asset_id"])
    scope |= upstream
    scope |= {asset_id for asset_id in downstream if asset_id in assets}
    return {asset_id for asset_id in scope if asset_id == origin or asset_id in assets}


def _asset_items(scope, assets):
    items = []
    for asset_id in sorted(scope):
        record = assets.get(asset_id)
        if record is None:
            continue
        items.append(
            EvidenceItem(
                evidence_id="ast-" + asset_id.lower(),
                kind="asset",
                timestamp="",
                asset_id=asset_id,
                detail=record.name,
                attributes={"domain": record.domain, "parent_asset_id": record.parent_asset_id or ""},
            )
        )
    return items


def _dependency_items(scope, dependencies):
    items = []
    for link in dependencies:
        if link["downstream_asset_id"] in scope and link["upstream_asset_id"] in scope:
            items.append(
                EvidenceItem(
                    evidence_id=link["dependency_id"],
                    kind="dependency",
                    timestamp="",
                    asset_id=link["downstream_asset_id"],
                    detail="{downstream} depends on {upstream} ({relationship})".format(
                        downstream=link["downstream_asset_id"],
                        upstream=link["upstream_asset_id"],
                        relationship=link["relationship"],
                    ),
                    attributes={
                        "upstream_asset_id": link["upstream_asset_id"],
                        "downstream_asset_id": link["downstream_asset_id"],
                        "relationship": link["relationship"],
                    },
                )
            )
    return items
