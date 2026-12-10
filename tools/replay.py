import argparse
import asyncio
import json
import uuid
from pathlib import Path
from typing import Any

import httpx


FIELDS = (
    "error",
    "decision",
    "reason_codes",
    "matched_rules",
    "actions",
    "balance_after",
    "facts",
)
MISSING = object()


async def replay(base_url: str, fixture_path: Path) -> int:
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    deliveries = fixture["deliveries"]
    session_id = f"S-{uuid.uuid4().hex}"
    base_url = base_url.rstrip("/")
    wave_order = _wave_order(fixture.get("waves", []))
    results: list[tuple[dict[str, Any], int, Any, str | None]] = []

    async with httpx.AsyncClient(timeout=7.8) as client:
        index = 0
        while index < len(deliveries):
            delivery = deliveries[index]
            if delivery.get("wave") != "ooo":
                results.append(await _send(client, base_url, delivery, session_id, 0))
                index += 1
                continue

            block = delivery.get("block")
            group: list[dict[str, Any]] = []
            while (
                index < len(deliveries)
                and deliveries[index].get("wave") == "ooo"
                and deliveries[index].get("block") == block
            ):
                group.append(deliveries[index])
                index += 1
            group.sort(
                key=lambda item: wave_order.get(
                    item["event"]["seq"], len(wave_order) + item["event"]["seq"]
                )
            )
            results.extend(
                await asyncio.gather(
                    *(
                        _send(client, base_url, item, session_id, offset * 0.05)
                        for offset, item in enumerate(group)
                    )
                )
            )

    passed = 0
    for delivery, status, body, error in results:
        expected_status = delivery["status"]
        expected_body = delivery["body"]
        diffs = _compare(expected_status, expected_body, status, body)
        if error:
            diffs.append(f"request error: {error}")
        sequence = delivery["event"]["seq"]
        if diffs:
            print(f"FAIL seq={sequence}: " + "; ".join(diffs))
        else:
            passed += 1
            print(f"PASS seq={sequence}")
    print(f"Summary: {passed}/{len(results)} passed, {len(results) - passed} failed")
    return 0 if passed == len(results) else 1


async def _send(
    client: httpx.AsyncClient,
    base_url: str,
    delivery: dict[str, Any],
    session_id: str,
    delay: float,
) -> tuple[dict[str, Any], int, Any, str | None]:
    if delay:
        await asyncio.sleep(delay)
    event = dict(delivery["event"])
    event["session_id"] = session_id
    try:
        response = await client.post(f"{base_url}/decide", json=event)
    except httpx.HTTPError as error:
        return delivery, 0, None, str(error)
    try:
        body = response.json()
    except ValueError:
        body = None
    return delivery, response.status_code, body, None


def _compare(
    expected_status: int, expected: dict[str, Any], actual_status: int, actual: Any
) -> list[str]:
    differences: list[str] = []
    if expected_status != actual_status:
        differences.append(f"status expected {expected_status}, got {actual_status}")
    if not isinstance(actual, dict):
        differences.append(f"body expected object, got {actual!r}")
        return differences
    for field in FIELDS:
        expected_value = expected.get(field, MISSING)
        actual_value = actual.get(field, MISSING)
        if expected_value != actual_value:
            expected_text = "<missing>" if expected_value is MISSING else repr(expected_value)
            actual_text = "<missing>" if actual_value is MISSING else repr(actual_value)
            differences.append(
                f"{field} expected {expected_text}, got {actual_text}"
            )
    return differences


def _wave_order(waves: list[dict[str, Any]]) -> dict[int, int]:
    order: dict[int, int] = {}
    for wave in waves:
        if wave.get("kind") == "ooo":
            order.update({seq: index for index, seq in enumerate(wave["order"])})
    return order


def main() -> int:
    parser = argparse.ArgumentParser(description="Replay and compare a Night Watch fixture.")
    parser.add_argument("base_url")
    parser.add_argument("fixture", type=Path)
    args = parser.parse_args()
    return asyncio.run(replay(args.base_url, args.fixture))


if __name__ == "__main__":
    raise SystemExit(main())
