"""Six additional synthetic scenarios. The expected cause is for tests only; the reasoner never sees it."""

# id, asset, upstream, metric, observed, baseline, unit, capacity, log asset, log message, change, expected
SCENARIOS = [
    ("SYN-SIG-INGEST", "INGEST-01", "QUEUE-01", "ingestion_delay_seconds", 900, 60, "seconds", None,
     "QUEUE-01", "broker unavailable; consumer request timed out", None, "upstream_dependency"),
    ("SYN-SIG-LATENCY", "API-GW", None, "api_latency_ms", 2400, 180, "ms", None,
     "API-GW", "slow request handler after new release", "Synthetic release changed request routing.",
     "recent_change"),
    ("SYN-SIG-STORAGE", "DOC-SVC", None, "storage_error_rate", 0.64, 0.01, "ratio", None,
     "DOC-SVC", "cloud storage access denied for service role", "Synthetic storage access policy update.",
     "recent_change"),
    ("SYN-SIG-MEMORY", "APP-07", None, "memory_percent", 97, 55, "percent", 100,
     "APP-07", "out of memory: heap exhausted", None, "resource_exhaustion"),
    ("SYN-SIG-ETL", "ETL-01", None, "etl_failed_runs", 4, 0, "count", None,
     "ETL-01", "nightly ETL job failed: transform step raised a schema error", None, "local_component_fault"),
    ("SYN-SIG-DEPEND", "ORDER-SVC", "AUTH-SVC", "request_failure_rate", 0.55, 0.01, "ratio", None,
     "AUTH-SVC", "token service unavailable; connection refused", None, "upstream_dependency"),
]


# Further errors on the affected asset itself.
EXTRA_LOGS = {
    "SYN-SIG-INGEST": ["upstream timeout waiting for QUEUE-01"],
    "SYN-SIG-DEPEND": ["upstream unavailable: AUTH-SVC while creating order"],
    "SYN-SIG-ETL": ["ETL retry failed with the same schema error", "ETL job exited with status 1"],
}


def scenario_rows():
    tables = {name: [] for name in
              ("assets", "dependencies", "logs", "change_records", "metric_samples", "demo_signals")}
    for day, row in enumerate(SCENARIOS, start=20):
        sid, asset, upstream, metric, value, base, unit, capacity, log_asset, message, change, _ = row
        at = "2026-06-{d}T12:{{m}}:00Z".format(d=day).format
        key = sid.lower()
        for name in filter(None, (asset, upstream)):
            tables["assets"].append({"asset_id": name, "name": name, "domain": "application",
                                     "parent_asset_id": "SITE-HARBORLINE", "synthetic": 1,
                                     "description": "SYNTHETIC DEMO DATA — NOT REAL PRODUCTION DATA"})
        if upstream:
            tables["dependencies"].append({"dependency_id": "dep-" + key, "downstream_asset_id": asset,
                                           "upstream_asset_id": upstream, "relationship": "calls", "synthetic": 1})
        tables["logs"].append({"log_id": "log-" + key, "ts": at(m="05"), "asset_id": log_asset, "severity": "ERROR",
                               "component": "service", "message": message, "synthetic": 1})
        for number, extra in enumerate(EXTRA_LOGS.get(sid, []), start=6):
            tables["logs"].append({"log_id": "log-{k}-{n}".format(k=key, n=number), "ts": at(m="0%d" % number),
                                   "asset_id": asset, "severity": "ERROR", "component": "service",
                                   "message": extra, "synthetic": 1})
        if change:
            tables["change_records"].append({"change_id": "chg-" + key, "ts": at(m="00"), "asset_id": asset,
                                             "change_type": "deploy", "message": change, "synthetic": 1})
        tables["metric_samples"].append({"sample_id": "met-" + key, "ts": at(m="08"), "asset_id": asset,
                                         "metric": metric, "value": value, "capacity": capacity, "synthetic": 1})
        tables["demo_signals"].append({"signal_id": sid, "asset_id": asset, "metric": metric,
                                       "observed_value": value, "baseline_value": base, "unit": unit,
                                       "ts": at(m="10"), "synthetic": 1,
                                       "description": "SYNTHETIC DEMO DATA — NOT REAL PRODUCTION DATA. "
                                                      + sid.split("-")[-1].title() + " scenario."})
    return tables
