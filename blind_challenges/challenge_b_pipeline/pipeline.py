import json
from datetime import datetime
from typing import Any, Dict, List


def parse_event_time(ts_str: str) -> datetime:
    """Parses ISO timestamp string robustly supporting fractional seconds, Z suffix, and offsets."""
    if ts_str.endswith("Z"):
        ts_str = ts_str[:-1] + "+00:00"
    return datetime.fromisoformat(ts_str)


def process_events(file_path: str) -> Dict[str, Any]:
    with open(file_path, "r", encoding="utf-8") as f:
        events: List[Dict[str, Any]] = json.load(f)

    valid_temps = []
    processed_count = 0

    for ev in events:
        ts = parse_event_time(ev["timestamp"])
        processed_count += 1

        measurements = ev.get("measurements")
        if measurements is not None:
            temp = measurements.get("temp_c")
            if temp is not None:
                valid_temps.append(temp)

    avg_temp = round(sum(valid_temps) / len(valid_temps), 2) if valid_temps else 0.0

    return {
        "processed_records": processed_count,
        "valid_temperatures": len(valid_temps),
        "average_temp": avg_temp,
        "min_temp": min(valid_temps) if valid_temps else None,
        "max_temp": max(valid_temps) if valid_temps else None,
    }
