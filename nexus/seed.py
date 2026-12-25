"""Synthetic demo data for NEXUS AI.

Every record is fictional and labelled synthetic. Nothing here is a real FedEx
incident, and the investigation code does not read this module to choose an answer.
"""

from pathlib import Path

from nexus.scenarios import scenario_rows
from nexus.config import load_settings
from nexus.db import SCHEMA, connect_read_write

SYNTHETIC_NOTE = "SYNTHETIC DEMO DATA — NOT REAL PRODUCTION DATA"


def seed_database(path):
    """Rebuild the SQLite file so every demo run starts from the same evidence."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        destination.unlink()
    connection = connect_read_write(destination)
    try:
        connection.executescript(SCHEMA)
        _insert(connection, "assets", _assets())
        _insert(connection, "dependencies", _dependencies())
        _insert(connection, "logs", _logs())
        _insert(connection, "events", _events())
        _insert(connection, "metric_samples", _metrics())
        _insert(connection, "change_records", _changes())
        _insert(connection, "maintenance_windows", _maintenance())
        _insert(connection, "demo_signals", _signals())
        _add_scenarios(connection)
        connection.commit()
    finally:
        connection.close()
    return destination


def ensure_database(path):
    """Seed the synthetic database when it is missing or incomplete."""
    destination = Path(path)
    if destination.exists():
        connection = connect_read_write(destination)
        try:
            names = {
                row[0]
                for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }
        finally:
            connection.close()
        if {"demo_signals", "investigation_cases", "logs"} <= names:
            connection = connect_read_write(destination)
            try:
                _add_scenarios(connection)
                connection.commit()
            finally:
                connection.close()
            return destination
    return seed_database(destination)


def _add_scenarios(connection):
    """Add any missing scenario rows without touching saved cases or approvals."""
    for table, rows in scenario_rows().items():
        for row in rows:
            connection.execute(
                "INSERT OR IGNORE INTO {t} ({c}) VALUES ({m})".format(
                    t=table, c=", ".join(row), m=", ".join("?" * len(row))),
                tuple(row.values()),
            )


def _insert(connection, table, rows):
    if not rows:
        return
    columns = list(rows[0].keys())
    marks = ", ".join("?" for _ in columns)
    sql = "INSERT INTO {table} ({columns}) VALUES ({marks})".format(
        table=table,
        columns=", ".join(columns),
        marks=marks,
    )
    connection.executemany(sql, [tuple(row[column] for column in columns) for row in rows])


def _assets():
    return [
        _asset("SITE-HARBORLINE", "Harborline Sort Center", "site", None),
        _asset("CONV-12", "Conveyor 12", "equipment", "SITE-HARBORLINE"),
        _asset("DOCK-02", "Dock door 02", "equipment", "SITE-HARBORLINE"),
        _asset("TEMP-07", "Dock 02 temperature sensor", "sensing", "DOCK-02"),
        _asset("SCAN-14", "Scanner 14", "equipment", "SITE-HARBORLINE"),
        _asset("WMS-API", "Warehouse API", "application", "SITE-HARBORLINE"),
        _asset("DB-01", "Inventory database", "data_store", "SITE-HARBORLINE"),
        _asset("EDGE-NET", "Edge network device", "network", "SITE-HARBORLINE"),
        _asset("BADGE-09", "Badge gateway", "application", "SITE-HARBORLINE"),
    ]


def _asset(asset_id, name, domain, parent):
    return {
        "asset_id": asset_id,
        "name": name,
        "domain": domain,
        "parent_asset_id": parent,
        "synthetic": 1,
        "description": SYNTHETIC_NOTE,
    }


def _dependencies():
    return [
        _dependency("dep-scan-wms", "SCAN-14", "WMS-API", "calls"),
        _dependency("dep-scan-edge", "SCAN-14", "EDGE-NET", "traverses"),
        _dependency("dep-wms-db", "WMS-API", "DB-01", "queries"),
    ]


def _dependency(dependency_id, downstream, upstream, relationship):
    return {
        "dependency_id": dependency_id,
        "downstream_asset_id": downstream,
        "upstream_asset_id": upstream,
        "relationship": relationship,
        "synthetic": 1,
    }


def _logs():
    return [
        _log(
            "log-db-info-backup",
            "2026-06-15T10:00:00Z",
            "DB-01",
            "INFO",
            "maintenance_job",
            "Nightly backup completed.",
        ),
        _log(
            "log-db-pool",
            "2026-06-15T10:06:00Z",
            "DB-01",
            "ERROR",
            "connection_pool",
            "too many connections; pool exhausted",
        ),
        _log(
            "log-wms-timeout",
            "2026-06-15T10:08:00Z",
            "WMS-API",
            "ERROR",
            "db_client",
            "upstream timeout calling DB-01; debug credential "
            "api_key=sk-synthetic-DEMOONLY-9f3a2c for user alex.rivera@example.test "
            "phone +1-555-014-2219 contact_name=Alex Rivera",
        ),
        _log(
            "log-scan-upstream",
            "2026-06-15T10:12:00Z",
            "SCAN-14",
            "ERROR",
            "scanner_gateway",
            "upstream unavailable from WMS-API while scanning",
        ),
        _log(
            "log-badge-secret",
            "2026-06-15T10:08:30Z",
            "BADGE-09",
            "ERROR",
            "sync",
            "badge sync api_key=sk-synthetic-UNRELATED-000111 "
            "contact_name=Sam Lee sam.lee@example.test phone +1-555-010-9999",
        ),
        _log(
            "log-conv-planned",
            "2026-06-15T02:10:00Z",
            "CONV-12",
            "INFO",
            "motion",
            "planned maintenance in progress; motion inhibited",
        ),
        _log(
            "log-temp-stable",
            "2026-06-15T10:50:00Z",
            "TEMP-07",
            "INFO",
            "sensor",
            "reading unchanged across recent samples",
        ),
        _log(
            "log-db-checkpoint",
            "2026-06-15T16:34:00Z",
            "DB-01",
            "INFO",
            "storage",
            "checkpoint complete",
        ),
        _log(
            "log-wms-exception",
            "2026-06-15T16:31:00Z",
            "WMS-API",
            "ERROR",
            "release",
            "unhandled exception after startup in routing module",
        ),
        _log(
            "log-wms-handler",
            "2026-06-15T16:36:00Z",
            "WMS-API",
            "ERROR",
            "http",
            "failed request handler returned 500 to clients",
        ),
        _log(
            "log-edge-counter",
            "2026-06-15T17:50:00Z",
            "EDGE-NET",
            "INFO",
            "interface",
            "interface counter incremented",
        ),
    ]


def _log(log_id, ts, asset_id, severity, component, message):
    return {
        "log_id": log_id,
        "ts": ts,
        "asset_id": asset_id,
        "severity": severity,
        "component": component,
        "message": message,
        "synthetic": 1,
    }


def _events():
    return [
        {
            "event_id": "evt-conv-stop",
            "ts": "2026-06-15T02:05:00Z",
            "asset_id": "CONV-12",
            "event_type": "planned_stop",
            "message": "scheduled stop for belt inspection",
            "synthetic": 1,
        }
    ]


def _metrics():
    rows = [
        ("met-db-early", "2026-06-15T09:40:00Z", "DB-01", "db_connections", 40, 100),
        ("met-db-sat-1005", "2026-06-15T10:05:00Z", "DB-01", "db_connections", 98, 100),
        ("met-db-sat-1010", "2026-06-15T10:10:00Z", "DB-01", "db_connections", 99, 100),
        ("met-conv-0200", "2026-06-15T02:00:00Z", "CONV-12", "throughput_packages", 0, None),
        ("met-conv-0210", "2026-06-15T02:10:00Z", "CONV-12", "throughput_packages", 0, None),
        ("met-conv-0220", "2026-06-15T02:20:00Z", "CONV-12", "throughput_packages", 0, None),
        ("met-temp-1040", "2026-06-15T10:40:00Z", "TEMP-07", "dock_temperature_c", 125, None),
        ("met-temp-1045", "2026-06-15T10:45:00Z", "TEMP-07", "dock_temperature_c", 125, None),
        ("met-temp-1050", "2026-06-15T10:50:00Z", "TEMP-07", "dock_temperature_c", 125, None),
        ("met-temp-1055", "2026-06-15T10:55:00Z", "TEMP-07", "dock_temperature_c", 125, None),
        ("met-temp-1100", "2026-06-15T11:00:00Z", "TEMP-07", "dock_temperature_c", 125, None),
        ("met-dock-1040", "2026-06-15T10:40:00Z", "DOCK-02", "throughput_packages", 1210, None),
        ("met-dock-1050", "2026-06-15T10:50:00Z", "DOCK-02", "throughput_packages", 1195, None),
        ("met-dock-1100", "2026-06-15T11:00:00Z", "DOCK-02", "throughput_packages", 1205, None),
        ("met-db-deploy", "2026-06-15T16:35:00Z", "DB-01", "db_connections", 22, 100),
        ("met-wms-err-1639", "2026-06-15T16:39:00Z", "WMS-API", "api_error_rate", 0.31, None),
        ("met-edge-1740", "2026-06-15T17:40:00Z", "EDGE-NET", "packet_loss_ratio", 0.02, None),
        ("met-edge-1750", "2026-06-15T17:50:00Z", "EDGE-NET", "packet_loss_ratio", 0.05, None),
        ("met-edge-1800", "2026-06-15T18:00:00Z", "EDGE-NET", "packet_loss_ratio", 0.08, None),
    ]
    return [
        {
            "sample_id": sample_id,
            "ts": ts,
            "asset_id": asset_id,
            "metric": metric,
            "value": value,
            "capacity": capacity,
            "synthetic": 1,
        }
        for sample_id, ts, asset_id, metric, value, capacity in rows
    ]


def _changes():
    return [
        {
            "change_id": "chg-db-old",
            "ts": "2026-06-13T10:00:00Z",
            "asset_id": "DB-01",
            "change_type": "config",
            "message": "Synthetic parameter edit two days before the scanner signal.",
            "synthetic": 1,
        },
        {
            "change_id": "chg-wms-deploy",
            "ts": "2026-06-15T16:22:00Z",
            "asset_id": "WMS-API",
            "change_type": "deploy",
            "message": "Synthetic release 4.2.9-demo started.",
            "synthetic": 1,
        },
    ]


def _maintenance():
    return [
        {
            "window_id": "mnt-conv-12",
            "asset_id": "CONV-12",
            "starts_at": "2026-06-15T02:00:00Z",
            "ends_at": "2026-06-15T03:00:00Z",
            "reason": "Synthetic planned belt inspection.",
            "synthetic": 1,
        }
    ]


def _signals():
    return [
        _signal(
            "SYN-SIG-POOL",
            "SCAN-14",
            "scan_failure_rate",
            0.42,
            0.03,
            "ratio",
            "2026-06-15T10:15:00Z",
            "SYNTHETIC DEMO. Scan failures rose on scanner SCAN-14.",
        ),
        _signal(
            "SYN-SIG-MAINT",
            "CONV-12",
            "throughput_packages",
            0,
            1200,
            "count",
            "2026-06-15T02:20:00Z",
            "SYNTHETIC DEMO. Conveyor throughput dropped to zero.",
        ),
        _signal(
            "SYN-SIG-SENSOR",
            "TEMP-07",
            "dock_temperature_c",
            125,
            27,
            "celsius",
            "2026-06-15T11:00:00Z",
            "SYNTHETIC DEMO. Dock temperature reading jumped.",
        ),
        _signal(
            "SYN-SIG-DEPLOY",
            "WMS-API",
            "api_error_rate",
            0.31,
            0.02,
            "ratio",
            "2026-06-15T16:40:00Z",
            "SYNTHETIC DEMO. API error rate rose on the warehouse API.",
        ),
        _signal(
            "SYN-SIG-WEAK",
            "EDGE-NET",
            "packet_loss_ratio",
            0.08,
            0.01,
            "ratio",
            "2026-06-15T18:00:00Z",
            "SYNTHETIC DEMO. Packet loss increased on the edge network device.",
        ),
    ]


def _signal(signal_id, asset_id, metric, observed, baseline, unit, ts, description):
    return {
        "signal_id": signal_id,
        "asset_id": asset_id,
        "metric": metric,
        "observed_value": observed,
        "baseline_value": baseline,
        "unit": unit,
        "ts": ts,
        "description": description,
        "synthetic": 1,
    }


def main():
    settings = load_settings()
    destination = seed_database(settings.db_path)
    print("Seeded synthetic database at {path}".format(path=destination))


if __name__ == "__main__":
    main()
