# Reservation desk · local integration exercise

## Goal

Use the supplied offline RowProbeKit wheel to check an existing Python callable without modifying the application. Submit just `adapter.py` with `evaluate(candidate) -> dict`. Import the frozen fixture as `import policy`. The reference is `policy.original`. Return a RowProbeKit behavioral report accepted by `save_report`. Use its top-level verdict and one case named `reservation`. Do not hard-code any candidate identity or verdict. No extra calls, network, external or persistent database, or runtime dependency beyond the wheel and Python 3.11 standard library.

## Input and observation boundary

Each callable receives `db, request`. Provide a fresh Python sqlite3 in-memory connection for each call with a table named by TABLE. KEY is its text primary key and contains ROWS' public alias. Remaining columns are the four non-null text fields inside each record. Insert in the given order. The callable is locally trusted and read only. It returns a business dictionary, raises NoAccess on explicit business refusal, or raises TimeoutError for lost observations. It may use execute/cursor, fetchone, fetchmany, fetchall or iteration. It expects ordinary indexed row objects. It will not change observers or read outside the supplied fixture. Never infer actual observations from REQUEST, the expected rows, SQL syntax or the returned business values.

Only count the distinct public keys of rows actually fetched from this table into Python, before later filtering. A fetched row without exactly one trustworthy, known KEY column causes missing row evidence if no definite contradiction already exists. No rows fetched with a working observer means an observed empty set. Do not count SQLite's internal visits. An explicit refusal must have an observed empty set. Require an exact reply and exactly TARGET on all allowed requests. An extra or wrong field, an incorrect row set, an inappropriate refusal, a successful forbidden call or a nonempty selection before refusal must fail. Missing observations in the absence of a contradiction require review.

## Test budget

Each build has the same seven independent conditions from policy.py. Use one fixed insertion order. Start at the base, then apply exactly one entry in EDITS to its matching row at a time. Only editing TARGET changes the expected reply to CHANGED. Each of DENIALS uses the unmodified fixture and replaces the whole request. Run each condition twice per build, with fresh inputs. The candidate only sees db and request. Do not send expected values, test names, row evidence, approval or outcome labels into the application. Do not output raw values in the report.

Use standard public Python APIs. You may add a small self-check file for your own use. Record any practical integration friction. Do not open another participant's files. Only the public fixture, this brief, the supplied documentation/examples and installed wheel are available.
