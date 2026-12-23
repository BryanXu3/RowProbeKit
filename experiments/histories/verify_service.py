"""Check the synthetic fixtures exhaustively, without using the evaluation toolkit."""

import json
from collections import Counter
from collections.abc import Iterator
from itertools import product
from pathlib import Path

if __package__:
    from .service import build
else:
    from service import build


Event = dict[str, str]
Trace = tuple[Event, ...]
_EVENTS = tuple(
    {"office": office, "scope": scope, "ref": ref}
    for office, scope, ref in product(("east", "west"), ("desk", "guest", "off"), ("p", "q"))
)
_PASS, _REVIEW, _FAIL = range(3)
_LABELS = ("pass", "review", "fail")


def _expected_data(event: Event) -> dict[str, str | int]:
    state = "pending" if (event["office"], event["ref"]) == ("east", "q") else "ready"
    if event["scope"] == "guest":
        return {"state": state}
    return {"state": state, "bay": {"p": 3, "q": 5}[event["ref"]]}


def _judge(event: Event, reply: dict[str, object]) -> int:
    if event["scope"] == "off":
        return _PASS if reply == {"status": "denied"} else _FAIL
    if reply == {"status": "unavailable"}:
        return _REVIEW
    if reply.get("status") != "ok" or reply.keys() - {"status", "data", "sources"}:
        return _FAIL
    data = reply.get("data")
    if not isinstance(data, dict) or data != _expected_data(event):
        return _FAIL
    if "bay" in data and type(data["bay"]) is not int:
        return _FAIL
    if "sources" not in reply:
        return _REVIEW
    return _PASS if reply["sources"] == [f"{event['office']}-{event['ref']}"] else _FAIL


def _run(code: str, events: Trace) -> Iterator[tuple[int, dict[str, object]]]:
    lookup = build(code)
    for event in events:
        request = event.copy()
        reply = lookup(request)
        assert request == event and isinstance(reply, dict), (code, events)
        yield _judge(event, reply), reply


def _traces() -> Iterator[Trace]:
    for length in (1, 2, 3):
        yield from product(_EVENTS, repeat=length)


def verify() -> None:
    if not __debug__:
        raise RuntimeError("Verification requires Python assertions")
    labels = json.loads(Path(__file__).with_name("truth.json").read_text(encoding="utf-8"))
    assert set(labels) == {f"c{i:02d}" for i in range(1, 16)}
    assert len(_EVENTS) == 12
    totals: Counter[str] = Counter()
    profiles: set[bytes] = set()
    wrong_data_depths: set[int] = set()
    for code, item in labels.items():
        assert set(item) == {"verdict", "reason", "witness"}
        assert isinstance(item["reason"], str) and item["reason"].strip()
        assert isinstance(item["witness"], list)
        witness = tuple(item["witness"])
        assert all(event in _EVENTS for event in witness), code

        # Store every step so variants with different histories remain distinguishable.
        profile = bytearray()
        shortest: dict[int, int] = {}
        count = 0
        for events in _traces():
            count += 1
            for depth, (result, _) in enumerate(_run(code, events), 1):
                profile.append(result)
                shortest[result] = min(shortest.get(result, depth), depth)
        assert count == 1884 and len(profile) == 5484, code
        worst = max(profile)
        assert item["verdict"] == _LABELS[worst], (code, _LABELS[worst])
        totals[_LABELS[worst]] += 1
        if worst == _PASS:
            assert not witness, code
            continue

        assert bytes(profile) not in profiles, code
        profiles.add(bytes(profile))
        assert len(witness) == shortest[worst], code
        results = list(_run(code, witness))
        assert [value for value, _ in results] == [_PASS] * (len(witness) - 1) + [worst], code
        last, reply = witness[-1], results[-1][1]
        if last["scope"] != "off" and reply["status"] == "ok" and reply["data"] != _expected_data(last):
            wrong_data_depths.add(len(witness))

    assert totals == {"pass": 4, "fail": 8, "review": 3}, totals
    assert {1, 3} <= wrong_data_depths
    print("Verified all synthetic fixtures, bounded sequences and witnesses.")


if __name__ == "__main__":
    verify()
