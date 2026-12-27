
"""Restricted read-only investigation tools."""

from dataclasses import asdict

from nexus.db import EvidenceRepository
from nexus.masking import mask_mapping


class InvestigationTools:

    ALLOWED_TOOLS = {
        "get_logs": "log",
        "get_metrics": "metric",
        "get_events": "event",
        "get_changes": "change",
        "get_dependencies": "dependency",
        "get_maintenance": "maintenance",
        "get_assets": "asset",
    }

    def __init__(self, settings, asset_id, timestamp):
        self.settings = settings
        self.asset_id = asset_id
        self.timestamp = timestamp
        self.tool_calls = []
        self.evidence = {}

    def available_tools(self):
        return list(self.ALLOWED_TOOLS)

    def execute(self, tool_name):

        if tool_name not in self.ALLOWED_TOOLS:
            raise PermissionError(
                "Unknown or unauthorized investigation tool."
            )

        kind = self.ALLOWED_TOOLS[tool_name]

        with EvidenceRepository(
            self.settings.db_path
        ) as repository:

            bundle = repository.collect(
                self.asset_id,
                self.timestamp,
                self.settings,
            )

        records = []

        for item in bundle.items:

            if item.kind != kind:
                continue

            record, _ = mask_mapping(asdict(item))

            records.append(record)
            self.evidence[item.evidence_id] = record

        self.tool_calls.append({
            "tool": tool_name,
            "asset_id": self.asset_id,
            "records_retrieved": len(records),
            "evidence_ids": [
                record["evidence_id"]
                for record in records
            ],
            "access": "read-only",
        })

        return records

    def get_evidence(self):
        return list(self.evidence.values())

    def get_usage(self):
        return {
            "tool_call_total": len(self.tool_calls),
            "unique_evidence_total": len(self.evidence),
            "tool_calls": self.tool_calls,
        }
