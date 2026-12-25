"""Load existing Research Lab reports and persistent Manager decision history."""

from collections import deque
import json
from pathlib import Path


def _find_project_root():
    """Locate the tradingbot root independently of whether research_lab_latest.json exists."""
    current = Path(__file__).resolve()

    for parent in current.parents:
        if (
            (parent / "manager" / "system_manager.py").is_file()
            or (parent / "manager" / "decision_history.jsonl").is_file()
            or (parent / "manager" / "modules" / "research_lab").is_dir()
        ):
            return parent

    for parent in current.parents:
        report_path = (
            parent
            / "manager"
            / "modules"
            / "research_lab"
            / "reports"
            / "research_lab_latest.json"
        )
        if report_path.is_file():
            return parent

    return None


def _load_json(path):
    try:
        with path.open("r", encoding="utf-8") as file:
            return json.load(file)
    except (OSError, json.JSONDecodeError):
        return None


def _load_jsonl(path, max_records=100, max_bytes=2 * 1024 * 1024):
    """Tail append-only JSONL history without loading multi-megabyte files in full."""
    records = deque(maxlen=max_records if max_records and max_records > 0 else None)

    try:
        size = path.stat().st_size
        with path.open("rb") as file:
            if max_bytes and size > max_bytes:
                file.seek(size - max_bytes)
                file.readline()  # discard partial first line
            raw = file.read().decode("utf-8", errors="replace")
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                # Ignore a damaged line; retain all other valid history.
                continue
            if isinstance(value, dict):
                records.append(value)
    except OSError:
        return None

    return list(records)


def _find_manager_log(root):
    """Prefer the new persistent JSONL history; retain legacy JSON fallback."""
    jsonl_path = root / "manager" / "decision_history.jsonl"

    if jsonl_path.is_file():
        records = _load_jsonl(jsonl_path)
        if records is not None:
            return records, str(jsonl_path)

    candidates = [
        root / "manager" / "manager_decision_log.json",
        root / "manager" / "decision_log.json",
        root / "manager" / "system_manager_decision_log.json",
        root / "manager" / "logs" / "manager_decision_log.json",
        root / "manager" / "reports" / "manager_decision_log.json",
    ]

    for path in candidates:
        if path.is_file():
            data = _load_json(path)
            if data is not None:
                return data, str(path)

    return None, None


def get_latest_reports():
    root = _find_project_root()

    if root is None:
        return {
            "connected": False,
            "reports": [],
            "research": None,
            "evaluations": [],
            "manager_log": None,
            "manager_log_path": None,
            "message": "Tradingbot project root not found.",
        }

    # Load manager decision log independently so it stays visible even if
    # research_lab_latest.json has not been generated yet.
    manager_log, manager_log_path = _find_manager_log(root)

    report_path = (
        root
        / "manager"
        / "modules"
        / "research_lab"
        / "reports"
        / "research_lab_latest.json"
    )

    if not report_path.is_file():
        return {
            "connected": False,
            "reports": [],
            "research": None,
            "evaluations": [],
            "manager_log": manager_log,
            "manager_log_path": manager_log_path,
            "message": "Research Lab report JSON not found.",
        }

    research = _load_json(report_path)

    if not isinstance(research, dict):
        return {
            "connected": False,
            "reports": [],
            "research": None,
            "evaluations": [],
            "manager_log": manager_log,
            "manager_log_path": manager_log_path,
            "message": "Research Lab report could not be read.",
        }

    report_data = research.get("reports", {})
    if not isinstance(report_data, dict):
        report_data = {}

    reports = []
    for module_name, report in report_data.items():
        if isinstance(report, dict):
            entry = dict(report)
            entry.setdefault("module", module_name)
            entry["module_key"] = module_name
        else:
            entry = {"module": module_name, "module_key": module_name, "result": report}
        reports.append(entry)

    evaluations = research.get("evaluations", [])
    if isinstance(evaluations, dict):
        eval_list = []
        for name, item in evaluations.items():
            if isinstance(item, dict):
                entry = dict(item)
                entry.setdefault("source_module", name)
                entry["module_key"] = name
            else:
                entry = {"module": name, "source_module": name, "module_key": name, "result": item}
            eval_list.append(entry)
        evaluations = eval_list
    elif not isinstance(evaluations, list):
        evaluations = []

    return {
        "connected": True,
        "reports": reports,
        "research": research,
        "evaluations": evaluations,
        "manager_log": manager_log,
        "manager_log_path": manager_log_path,
        "message": "Research Lab report loaded.",
    }
