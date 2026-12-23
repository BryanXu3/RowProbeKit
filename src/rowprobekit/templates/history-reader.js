'use strict';

// Mirror history_spec.check_paths and history_report.validate_history. These
// checks establish internal consistency. Only the producer has the private runs.
function assertHistory(report) {
  const check = ok => { if (!ok) throw new Error("Invalid history report"); };
  // Also accept an already decoded receipt. Reject accessors before reading fields.
  const dataField = (value, key) => {
    const field = Object.getOwnPropertyDescriptor(value, key);
    return field?.enumerable && Object.hasOwn(field, "value");
  };
  const shape = (value, fields) => {
    check(value !== null && typeof value === "object" && !Array.isArray(value));
    check(Reflect.ownKeys(value).length === fields.length && fields.every(k => dataField(value, k)));
  };
  const list = (value, min, max = min) => {
    check(Array.isArray(value) && value.length >= min && value.length <= max);
    check(Reflect.ownKeys(value).length === value.length + 1); // indices plus length
    for (let i = 0; i < value.length; i++) check(dataField(value, i));
  };
  const sameTotals = (actual, expected) => {
    const fields = Object.keys(expected);
    shape(actual, fields);
    for (const k of fields) {
      if (typeof expected[k] === "number") check(actual[k] === expected[k]);
      else sameTotals(actual[k], expected[k]);
    }
  };
  const id = value => typeof value === "string" && /^[A-Za-z][A-Za-z0-9_-]{0,47}$/.test(value);
  const worst = (a, b) => a === "fail" || b === "fail" ? "fail" :
    a === "review" || b === "review" ? "review" : "pass";

  shape(report, ["format", "suite", "plan_sha256", "before", "after", "outputs_only",
    "steps", "paths", "summary", "verdict"]);
  check(report.format === "rowprobekit/history-report-v1");
  check(typeof report.plan_sha256 === "string" && /^[0-9a-f]{64}$/.test(report.plan_sha256));
  check(id(report.suite) && id(report.before) && id(report.after) && report.before !== report.after);
  check(typeof report.outputs_only === "boolean");
  list(report.steps, 1, 32);
  const steps = new Map();
  for (const step of report.steps) {
    shape(step, ["id", "kind", "trace"]);
    check(id(step.id) && !steps.has(step.id));
    check(["read", "deny"].includes(step.kind) && typeof step.trace === "boolean");
    check(!step.trace || step.kind === "read");
    steps.set(step.id, step);
  }

  const reads = ["match", "different", "extra", "missing_fields", "fields_changed"];
  const unknown = ["unavailable", "missing_call", "skipped"];
  const replies = {read: [...reads, "unexpected_denial"], deny: ["denied", "unexpected_reply"]};
  const checkSide = (path, rows, totals) => {
    list(rows, 2);
    let status = "pass", uncertain = false;
    for (const row of rows) {
      list(row, path.length);
      let stopped = false;
      for (const [i, cell] of row.entries()) {
        shape(cell, ["reply", "origin"]);
        const {reply, origin} = cell, step = steps.get(path[i]);
        check((reply === "skipped") === stopped);
        stopped = unknown.includes(reply);
        check(stopped || replies[step.kind].includes(reply));
        const traced = !report.outputs_only && step.trace && reads.includes(reply);
        check(traced ? ["match", "different", "missing"].includes(origin) : origin === "off");
        if (reply !== "missing_call" && reply !== "skipped") totals.calls++;

        // A discrepancy wins even when the same cell or another pass lacks evidence.
        const gap = stopped || origin === "missing";
        const wrong = !stopped && (!["match", "denied"].includes(reply) || origin === "different");
        uncertain ||= gap;
        status = worst(status, wrong ? "fail" : gap ? "review" : "pass");
      }
    }
    totals.all[status]++;
    if (path.length === 1) totals.cold[status]++;
    return {status, uncertain};
  };

  const counts = () => ({pass: 0, fail: 0, review: 0});
  const side = () => ({calls: 0, cold: counts(), all: counts()});
  const paths = report.paths, seen = new Set();
  list(paths, steps.size, 2048);
  const summary = {paths: paths.length, scheduled: 0, before: side(), after: side()};
  let verdict = "pass";
  for (const [index, item] of paths.entries()) {
    shape(item, ["path", "before", "after", "gate"]);
    const path = item.path;
    list(path, 1, 8);
    if (index < steps.size) check(path.length === 1 && path[0] === report.steps[index].id);
    else check(path.length >= 2);
    for (const alias of path) check(steps.has(alias));
    const key = path.join("/"); // Public identifiers cannot contain a slash.
    check(!seen.has(key));
    seen.add(key);
    summary.scheduled += path.length * 2;
    check(summary.scheduled <= 6144 * 2);

    const before = checkSide(path, item.before, summary.before);
    const after = checkSide(path, item.after, summary.after);
    // A known failure may be fixed. A reference gap still needs review.
    const gate = after.status === "pass" && before.uncertain ? "review" : after.status;
    check(item.gate === gate);
    verdict = worst(verdict, gate);
  }
  sameTotals(report.summary, summary);
  check(report.verdict === verdict);
  return report;
}

function parseHistory(text) {
  const limit = 8 * 1024 * 1024;
  try {
    if (typeof text !== "string" || text.length > limit || new TextEncoder().encode(text).length > limit)
      throw new Error();
    // reader.js checks nesting and integer syntax before JSON.parse can round
    // exponents or decimals. Duplicate keys reduce the number of members.
    const count = memberCount(text);
    const loneSurrogate = /[\uD800-\uDFFF]/u;
    const report = JSON.parse(text, (key, value) => {
      if (loneSurrogate.test(key) || (typeof value === "string" && loneSurrogate.test(value)))
        throw new Error();
      if (typeof value === "number" && !Number.isSafeInteger(value)) throw new Error();
      return value;
    });
    assertHistory(report);
    if (memberCount(JSON.stringify(report)) !== count) throw new Error();
    return report;
  } catch {
    // Native syntax errors may include excerpts from a private file.
    throw new Error("Invalid history report");
  }
}

// Mirror history_coverage() for a validated receipt. A later occurrence is
// not a cold prefix. Evidence must come from a single path, not a union.
function prefixCoverage(report){
  const groups={};
  for(const key of ["reuse","switch","repeat","return","revoke","restore"]){
    groups[key]={total:0,scheduled:0,observed:0,missing:null,uncertain:null};
  }
  const scheduled=new Set(), measured=new Set();
  const gap=c=>["unavailable","missing_call","skipped"].includes(c.reply)||c.origin==="missing";
  for(const p of report.paths){
    for(let n=2;n<=3&&n<=p.path.length;n++){
      const code=p.path.slice(0,n).join(".");
      scheduled.add(code);
      if(![...p.before,...p.after].some(row=>row.slice(0,n).some(gap)))measured.add(code);
    }
  }
  function account(name,path){
    const group=groups[name], k=path.join(".");
    group.total++;
    if(!scheduled.has(k)){group.missing??=path;return;}
    group.scheduled++;
    if(measured.has(k))group.observed++;
    else group.uncertain??=path;
  }
  for(const a of report.steps)for(const b of report.steps){
    const x=a.id,y=b.id;
    if(a.kind==="read"&&b.kind==="read"){
      if(x===y)account("reuse",[x,x]);
      else{
        account("switch",[x,y]);
        account("repeat",[x,x,y]);
        account("return",[x,y,x]);
      }
    }else if(a.kind==="read")account("revoke",[x,y]);
    else if(b.kind==="read")account("restore",[x,y]);
  }
  return groups;
}
