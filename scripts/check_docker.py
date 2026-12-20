"""Проверка запущенного контейнера product-category-api через HTTP."""

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import httpx

CONTAINER = "product-category-api"
URL = "http://127.0.0.1:8001"
REPORT = Path(__file__).resolve().parents[1] / "artifacts" / "docker" / "smoke.json"


def container_info():
    raw = subprocess.check_output(["docker", "container", "inspect", CONTAINER])
    info = json.loads(raw)[0]
    ports = info["NetworkSettings"]["Ports"] or {}
    binding = {"HostIp": "127.0.0.1", "HostPort": "8001"}
    if not info["State"]["Running"] or binding not in (ports.get("8000/tcp") or []):
        raise RuntimeError(f"Проверьте запуск {CONTAINER} и привязку порта 8001.")
    return {
        "container": CONTAINER,
        "container_id": info["Id"],
        "image": info["Config"]["Image"],
        "image_id": info["Image"],
    }


def check_api():
    cases = [
        ("health", "/health", None, 200),
        ("version", "/version", None, 200),
        ("predict", "/predict", {"title": "Сухой корм для кошек 2 кг"}, 200),
        ("empty_title", "/predict", {"title": ""}, 422),
    ]
    results = {}
    with httpx.Client(base_url=URL, timeout=10, trust_env=False) as client:
        for name, path, payload, expected in cases:
            if payload is None:
                response = client.get(path)
            else:
                response = client.post(path, json=payload)
            print(f"{name}: HTTP {response.status_code}")
            if response.status_code != expected:
                raise RuntimeError(f"{name}: ожидался HTTP {expected}")
            body = response.json()
            rid = response.headers.get("x-request-id")
            if payload is not None and (not rid or body.get("request_id") != rid):
                raise RuntimeError(f"{name}: проверьте request_id в заголовке и теле")
            results[name] = {"status": response.status_code, "body": body, "request_id": rid}

    version = results["version"]["body"]
    prediction = results["predict"]["body"]
    if results["health"]["body"].get("status") != "ok":
        raise RuntimeError("Сервис не подтвердил готовность")
    if version.get("variant") != "candidate" or not version.get("model_version"):
        raise RuntimeError("Ожидалась опубликованная версия candidate")
    if prediction.get("model_version") != version["model_version"]:
        raise RuntimeError("Версии в /predict и /version различаются")
    if prediction.get("category") != "pet" or not 0 <= prediction["confidence"] <= 1:
        raise RuntimeError(f"Проверьте ответ модели: {prediction}")
    if "category" in results["empty_title"]["body"]:
        raise RuntimeError("Сервис присвоил категорию пустой строке")
    print("model_version:", version["model_version"])
    print("category:", prediction["category"], "confidence:", round(prediction["confidence"], 4))
    return results


def main():
    report = container_info()
    report["checked_at_utc"] = datetime.now(timezone.utc).isoformat()
    report["url"] = URL
    report["checks"] = check_api()
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("OK: 4/4 -> artifacts/docker/smoke.json")


if __name__ == "__main__":
    main()
