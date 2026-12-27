"""Dataset lab: validation, explainable detection, evaluation and what-if. No real system is touched."""
import io
import json
import random
from pathlib import Path

import pandas as pd

from nexus.masking import mask_text

DATA = Path(__file__).resolve().parent.parent / "datasets"
MAX_BYTES, MAX_ROWS = 2_000_000, 20_000


def load_upload(raw, name):
    """Validate CSV/JSON with timestamp and value columns; mask any text columns."""
    if len(raw) > MAX_BYTES:
        raise ValueError("File is larger than 2 MB.")
    try:
        if name.lower().endswith(".json"):
            frame = pd.DataFrame(json.loads(raw.decode("utf-8-sig")))
        else:
            frame = pd.read_csv(io.BytesIO(raw))
    except Exception:
        raise ValueError("File could not be read as CSV or JSON records.")
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    if not {"timestamp", "value"} <= set(frame.columns) or frame.columns.duplicated().any():
        raise ValueError("Unique 'timestamp' and 'value' columns are required.")
    if not 30 <= len(frame) <= MAX_ROWS:
        raise ValueError("Provide between 30 and {} rows.".format(MAX_ROWS))
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], errors="coerce", utc=True, format="mixed")
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce").replace([float("inf"), float("-inf")], None)
    bad = int(frame[["timestamp", "value"]].isna().any(axis=1).sum())
    if bad:
        raise ValueError("{} row(s) have an invalid timestamp or value.".format(bad))
    for column in frame.columns.difference(["timestamp", "value"]):
        frame[column] = frame[column].map(lambda v: mask_text(str(v))[0])
    frame = frame.rename(columns={c: mask_text(c)[0] for c in frame.columns})
    return frame.sort_values("timestamp").reset_index(drop=True)


def detect(frame, window=288, threshold=4.0):
    """Robust z-score against the previous `window` readings only (no look-ahead)."""
    past = frame["value"].shift(1).rolling(window, min_periods=30)
    median = past.median()
    spread = (past.quantile(0.75) - past.quantile(0.25)) / 1.349
    out = frame.assign(baseline=median, score=(frame["value"] - median).abs() / spread.where(spread > 0))
    out["flagged"] = out["score"] > threshold
    return out


def explain(result, limit=5):
    top = result[result["flagged"]].nlargest(limit, "score")
    return ["Row {}: {} value {:.3f} vs prior median {:.3f} (robust score {:.1f}).".format(
        i, r["timestamp"], r["value"], r["baseline"], r["score"]) for i, r in top.iterrows()]


def evaluate(result, windows):
    """Computed from labelled (start, end) windows. None where a metric is undefined."""
    stamps = result["timestamp"]
    truth = pd.Series(False, index=result.index)
    detected = 0
    for start, end in windows:
        inside = stamps.between(pd.to_datetime(start, utc=True), pd.to_datetime(end, utc=True))
        truth |= inside
        detected += bool((inside & result["flagged"]).any())
    tp = int((truth & result["flagged"]).sum())
    flagged, positives = int(result["flagged"].sum()), int(truth.sum())
    precision = tp / flagged if flagged else None
    recall = tp / positives if positives else None
    f1 = 2 * tp / (flagged + positives) if flagged + positives else None
    return {"rows": len(result), "flagged": flagged, "point_precision": precision, "point_recall": recall,
            "point_f1": f1, "windows_detected": "{}/{}".format(detected, len(windows))}


def real_dataset():
    """Numenta Anomaly Benchmark (MIT): EC2 request latency with a known system failure."""
    raw = (DATA / "nab_ec2_request_latency.csv").read_bytes()
    return load_upload(raw, "nab.csv"), json.loads((DATA / "nab_labels.json").read_text())


def synthetic_dataset(seed=7):
    """SYNTHETIC: noisy latency with three injected faults."""
    rng = random.Random(seed)
    stamps = pd.date_range("2026-01-01", periods=2000, freq="5min", tz="UTC")
    values = [rng.gauss(45, 2) for _ in stamps]
    windows = []
    for start in (500, 1100, 1700):
        values[start:start + 40] = [v + 30 for v in values[start:start + 40]]
        windows.append([str(stamps[start]), str(stamps[start + 39])])
    return pd.DataFrame({"timestamp": stamps, "value": values}), windows


def what_if(dependencies, failed):
    """SIMULATED: everything that directly or indirectly depends on `failed`.
    `dependencies` is a list of (downstream, upstream)."""
    hit, todo = {failed: 0}, [failed]
    while todo:
        node = todo.pop(0)
        for down, up in dependencies:
            if up == node and down not in hit:
                hit[down] = hit[node] + 1
                todo.append(down)
    assets = sorted({a for pair in dependencies for a in pair} | {failed})
    return pd.DataFrame([{"asset": a, "before": "Healthy (assumed)",
                          "after": "Failed" if a == failed else "At risk" if a in hit else "No path",
                          "hops": hit.get(a)} for a in assets])
