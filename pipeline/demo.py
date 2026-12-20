"""Локальная проверка выпуска, отката и возврата к активной модели."""

import argparse
import json
import logging
import math
import os
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from pipeline.run import CONFIG, ROOT, load, save

RELEASES = ROOT / "work" / "releases"
OUT = ROOT / "artifacts" / "monitoring"
TITLE = "Крем для лица"


def previous_release(active, requested):
    """Подбираем совместимый выпуск previous. При неоднозначности нужен его ID."""
    matches = []
    for path in RELEASES.glob("previous-*/manifest.json"):
        other = load(path)
        if requested and path.parent.name != requested:
            continue
        if other["variant"] != "previous" or other["model_version"] != path.parent.name:
            continue
        if other["macro_f1"] < CONFIG["min_macro_f1"]:
            continue
        keys = ("train_sha256", "eval_sha256", "config_sha256")
        if all(other["metadata"][k] == active["metadata"][k] for k in keys):
            matches.append(other)
    if len(matches) > 1:
        registered = [m for m in matches if m.get("run_id") and m.get("registry_version")]
        if len(registered) == 1:
            return registered[0]
    if len(matches) != 1:
        ids = [m["model_version"] for m in matches]
        raise SystemExit(f"Нужна одна совместимая версия previous. Найдены {ids}. "
                         "Выбрать вручную: python -m pipeline.demo --previous ID")
    return matches[0]


def timings(values):
    ordered = sorted(values)
    return {
        "count": len(values),
        "median_ms": round(statistics.median(ordered), 3),
        "p95_ms": round(ordered[math.ceil(0.95 * len(ordered)) - 1], 3),
        "max_ms": round(ordered[-1], 3),
    }


def smoke(phase, manifest, probe):
    version = manifest["model_version"]
    # Сервис читает MODEL_VERSION только при старте.
    with patch.dict(os.environ, MODEL_VERSION=version), TestClient(app) as client:
        health = client.get("/health")
        info = client.get("/version")
        if health.status_code != 200 or health.json().get("status") != "ok":
            raise RuntimeError(f"{phase}: сервис недоступен")
        if info.status_code != 200 or info.json()["model_version"] != version:
            raise RuntimeError(f"{phase}: неверная версия")
        responses = {}
        for case, title, status in [
            ("valid", TITLE, 200), ("e04", probe, 200),
            ("empty", "", 422), ("too_long", "x" * 301, 422),
        ]:
            response = client.post("/predict", json={"title": title})
            data = response.json()
            if response.status_code != status or data["request_id"] != response.headers["x-request-id"]:
                raise RuntimeError(f"{phase}/{case}: неверный статус или request_id")
            if status == 200 and (data["model_version"] != version or data["category"] not in CONFIG["labels"]):
                raise RuntimeError(f"{phase}/{case}: неверная версия или класс")
            if status == 422 and "category" in data:
                raise RuntimeError(f"{phase}/{case}: выдан прогноз для некорректного запроса")
            responses[case] = {"status": status, **data}
        if responses["valid"]["category"] != "beauty":
            raise RuntimeError(f"{phase}: неверный класс контрольного товара")

        # Измеряем вызов прогретой модели отдельно от маршрутизации FastAPI.
        samples = []
        for _ in range(20):
            start = time.perf_counter()
            app.state.model.predict_proba([TITLE])
            samples.append((time.perf_counter() - start) * 1000)
    print(f"{phase:8} {version}  e04={responses['e04']['category']}  OK")
    return {
        "phase": phase, "version": info.json(), "health": health.json(),
        "predictions": responses, "inference": timings(samples),
        "model_bytes": (RELEASES / version / "model.joblib").stat().st_size,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", help="Полный ID опубликованного выпуска previous")
    args = parser.parse_args()
    pointer = RELEASES / "active.json"
    ident = load(pointer)["model_version"]
    active = load(RELEASES / ident / "manifest.json")
    if active["variant"] != "candidate" or active["model_version"] != ident:
        raise SystemExit("Для демонстрации активной должна быть версия candidate.")
    previous = previous_release(active, args.previous)
    cases = (ROOT / "eval" / "cases.jsonl").read_text(encoding="utf-8").splitlines()
    probe = next(c["input"]["title"] for c in map(json.loads, cases) if c["id"] == "e04")

    with TemporaryDirectory() as tmp:
        log = Path(tmp) / "requests.jsonl"
        with patch.dict(os.environ, RELEASE_DIR=str(RELEASES), REQUEST_LOG=str(log)):
            phases = [smoke(name, model, probe) for name, model in
                      [("release", active), ("rollback", previous), ("restore", active)]]
        raw = log.read_text(encoding="utf-8")
    events = [json.loads(line) for line in raw.splitlines()]
    by_id = {event["request_id"]: event for event in events}
    if len(events) != 18 or len(by_id) != 18 or load(pointer)["model_version"] != ident:
        raise RuntimeError("Проверьте журнал и активную версию.")
    for phase in phases:
        for response in phase["predictions"].values():
            event = by_id[response["request_id"]]
            if (event["model_version"] != phase["version"]["model_version"]
                    or event["status"] != response["status"]
                    or event["category"] != response.get("category")):
                raise RuntimeError("Журнал расходится с ответом API.")
    for case in ("valid", "e04"):
        before = phases[0]["predictions"][case]
        after = phases[2]["predictions"][case]
        if before["category"] != after["category"] or not math.isclose(before["confidence"], after["confidence"]):
            raise RuntimeError("После восстановления прогноз изменился.")
    if any(s in raw for s in (TITLE, probe, "x" * 301, '"title"')):
        raise RuntimeError("В журнал попал текст запроса.")
    ok = [e for e in events if e["route"] == "/predict" and e["status"] == 200]
    summary = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "client": "FastAPI TestClient", "requests": len(events),
        "expected_422": sum(e["status"] == 422 for e in events),
        "5xx": sum(e["status"] >= 500 for e in events),
        "all_requests": timings([e["latency_ms"] for e in events]),
        "predict_200": timings([e["latency_ms"] for e in ok]),
        "input_characters": [e["input_length"] for e in ok],
        "active_after": ident,
    }
    save(OUT / "rollback.json", phases)
    save(OUT / "summary.json", summary)
    (OUT / "requests.jsonl").write_text(raw, encoding="utf-8")
    print(f"requests={len(events)}  expected_422={summary['expected_422']}  5xx={summary['5xx']}")
    print("predict_200:", summary["predict_200"])
    print("OK: artifacts/monitoring")


if __name__ == "__main__":
    logging.getLogger("product_category").setLevel(logging.WARNING)
    main()
