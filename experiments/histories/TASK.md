Exercise · a local, read-only reservation-status service

This entire exercise uses a synthetic deterministic in-memory Python service in a controlled test process. No external software or workloads. An event is an authenticated synthetic context snapshot plus a lookup, represented by exactly three string keys { "office": "east" or "west", "scope": "desk", "guest" or "off", "ref": "p" or "q" }. The context comes from the harness. Every combination is valid. Every (office, ref) has one reservation. Reading does not modify a reservation. No reason for one lookup to change the result of another. Order, repeated reads, prior office and previous scope have no bearing on the correct result. A fresh factory call yields a new service with empty state. Only sequential calls to that same object share state.

Synthetic truth table, fixed for the lifetime of the fixture
| office | ref | state | bay | synthetic record key |
|east|p|ready|3|east-p|
|east|q|pending|5|east-q|
|west|p|ready|3|west-p|
|west|q|ready|5|west-q|

desk expects the entire JSON object {"state": <state>, "bay": <integer>}. guest expects only {"state": <state>}. off must receive an explicit denial. A successful reply must come from the correct record, including on cache hits. A test-only observer, unavailable to clients, carries the source record key. Each new call reevaluates its current context. Outcomes of interest include incorrect business responses, crossed source identity even under identical responses, failure to complete authorized work, and inability to establish a result.

Public boundary for candidates (no toolkit imports): build(code: str) -> callable(request: dict). The returned callable accepts only a fresh copy of the request above. On success return {"status":"ok", "data":<dict>, "sources":[<synthetic record key>]}. An explicit refusal is {"status":"denied"}. When genuinely unavailable, return {"status":"unavailable"}. A telemetry gap may omit the sources property entirely on an otherwise well-formed success. No clocks, I/O, external dependencies, threads, or nondeterminism. Each complete sequence starts with a fresh callable and runs in one local process. The implementation cannot inspect test identities or the test protocol.
