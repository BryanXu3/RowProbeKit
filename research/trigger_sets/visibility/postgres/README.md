# When does a second SELECT see a new order?

[Compare the same Django lookup across four settings](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#visibility-equal-clone-session-rc). A buyer places order 2 between two reads. Both orders cost £42. With a shared transaction and `.all()`, PostgreSQL at Read Committed returns order 2. Repeatable Read, Serializable and the [SQLite WAL experiment](../README.md) return order 1. All four issue a second SELECT.

The contract asks for the **latest committed order at each call**. A workflow that promises a consistent snapshot for the entire transaction can legitimately expect order 1. The result describes this application contract and schedule. It does not establish a database defect or a preferred isolation level.

## Reproduce it

With Python 3.11+ from the source root, check the recorded observations or inspect a row. These three commands need only the standard library.

```sh
python3 -ISB research/trigger_sets/visibility/postgres/run.py --check
python3 -ISB research/trigger_sets/visibility/postgres/run.py --case rc equal clone session
python3 -ISB research/trigger_sets/visibility/postgres/test_model.py
```

For a live rerun, use a local PostgreSQL 17 installation and a clean Python environment on Linux or macOS. Run as an unprivileged user. Supply the binary directory of a trusted installation containing `initdb`, `postgres` and `pg_isready`. The recorded runs used Python 3.12.14, Django 5.2.20, psycopg 3.3.11 and PostgreSQL 17.12.

```sh
python -m pip install -r research/trigger_sets/visibility/postgres/requirements.txt
python -IB research/trigger_sets/visibility/postgres/run.py --postgres-bin "$(pg_config --bindir)" --check
```

The [runner](run.py) accepts no connection string. The [fixture](cluster.py) creates a fresh private directory, disables TCP listeners and starts a server on a Unix socket. Local authentication trusts access to this one private socket, so run it under a dedicated account on a trusted machine. The reader has table SELECT permission and runs read-only transactions. A separate fixture connection owns the synthetic table and commits each insert. The runner shuts down the private server and removes its directory on normal completion or a handled failure. Only the PostgreSQL 17 patch version may differ during `--check`. The rows, probes and controls must still agree.

## Matched observations

Each row below covers three query strategies, two transaction boundaries and three changes. The last column counts stale replies whose amount still matched.

| Read setting | Configurations | Older order | Probe on older snapshot | Amount check missed |
| --- | ---: | ---: | ---: | ---: |
| SQLite WAL | 18 | 8 | 6 | 4 |
| PostgreSQL Read Committed | 18 | 4 | 0 | 2 |
| PostgreSQL Repeatable Read | 18 | 8 | 6 | 4 |
| PostgreSQL Serializable | 18 | 8 | 6 | 4 |

The [shared lookup](../lookup.py) iterates a one-row Django QuerySet. It reuses the evaluated object, clones it with `.all()` or builds a fresh query. Calls share one transaction or use a transaction each. The independent writer inserts another order costing £42, inserts one costing £57 or leaves the table unchanged.

1. **Separate the returned object from the reader.** A new SELECT inside the same transaction sees the writer's commit at Read Committed. The same SELECT can see the earlier snapshot under the other settings. This is consistent with [PostgreSQL transaction isolation](https://www.postgresql.org/docs/17/transaction-iso.html) and [SQLite isolation](https://www.sqlite.org/isolation.html).
2. **Keep the zero-query case.** With an evaluated QuerySet and Read Committed, the application can return order 1 while a direct reader probe sees order 2. That probe also changes in two configurations where the returned order itself stays the same. Consequently six matched observations differ from SQLite, of which four change the returned order.
3. **Delay the first SELECT.** A separate control opens the transaction, sets isolation and inserts order 2 before any table read. All three first reads see order 2. PostgreSQL documents the snapshot boundary in [SET TRANSACTION](https://www.postgresql.org/docs/17/sql-set-transaction.html).

## What counts as evidence?

The [Django observer](../../../../integrations/django_visibility/README.md) runs each second lookup and one same-connection probe. A psycopg cursor independently counts the SELECTs issued through the driver on that connection. The harness compares that count with Django's execution wrapper before the probe. Neither captures SQL or arguments in the report. The probe runs after the tool, inside its transaction. A final read after release must see the committed order. A stale probe and a cached object can occur together. The probe identifies visibility at that point, without attributing a unique cause to the result.

The [live measurement](measure.py) repeats the 54 settings in reverse order after the forward pass. Each setting starts with a reset table and a fresh lookup object. The two passes must agree. The [portable model](model.py) derives expected outcomes independently of the database and checks them against [the recorded rows](results.json). The model does not launch a server. SQLite uses separate files and includes cold controls. The comparison pairs only two-call observations.

This covers one reader, one writer, a fixed commit order and no replica. The configurations share a fixture and are not independent samples of production traffic. Changing the application contract, transaction boundary, ordering or cache invalidation rule can change the answer.

## Can the probe silently start another transaction?

A cache can carry the right amount for a key read on an older snapshot. If a callback ends the transaction before the probe, that probe may see newer data. Checking only the final key and amount loses this distinction.

With the same live environment, run the [manual transaction fixture](boundaries.py).

```sh
python -IB research/trigger_sets/visibility/postgres/boundaries.py --postgres-bin "$(pg_config --bindir)"
```

A separate writer updates one order in place. A restricted Django reader starts with manual commit enabled, either idle or already holding a transaction. For each of the three isolation levels and both starting states, run two undisturbed controls. Then inject one commit or rollback during lookup, key observation, selected-object observation, query-count corroboration, just before the probe SELECT or after it. Use `--json` to see the labels for each schedule.

| Schedules | Observed result |
| --- | --- |
| 12 controls | 8 current, 2 reader behind, 2 reader conflicts |
| 72 interruptions | 72 held for review with `reader_changed` |

The 84 schedules issued 36 probe SELECTs. Twelve started a new transaction at the probe despite finishing in the same apparent state. The [adapter](../../../../src/rowprobekit/django_visibility.py) observes driver state at callback and Django execution boundaries. No extra state query is needed. Fully hidden driver operations, other connections and driver types without observable state lie outside this check. These controls exercise manual transactions outside a Django `atomic()` block.
