// Validate offline route and gate instructions in CI without requiring a browser.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const read = path => readFileSync(new URL("../" + path, import.meta.url), "utf8");
const results = JSON.parse(read("integrations/drf_orders/ledger/results.json"));
const timing = JSON.parse(read("integrations/drf_orders/ledger/timing.json"));
const state = { cacheStudy: "ledger" };
const create = runInNewContext(read("site/ledger.js") + "\ncreateLedgerStudy", {
  tr: (_, en) => en,
  icon: () => ""
});
const study = create({ results, timing }, state);
let count = 0;
for (const [key, changes] of Object.entries(results.policies)) {
  for (const [change, signals] of Object.entries(changes)) {
    for (const [signal, control] of Object.entries(signals)) {
      for (const equal of control.equal_prices ? [false, true] : [false]) {
        const row = equal ? control.equal_prices : control;
        for (const mode of ["full", "id", "hidden"]) {
          const route = new URLSearchParams({ study: "ledger", key, change, signal });
          if (equal) route.set("price", "equal");
          if (mode !== "full") route.set("evidence", mode);
          study.parse(route);
          const saved = new URLSearchParams();
          study.params(saved);
          assert.equal(saved.toString(), route.toString());
          const fail = row[mode + "_fail"], review = row[mode + "_review"];
          const exit = fail ? 1 : review ? 3 : 0;
          const commands = study.commands([]);
          const command = `python -IB integrations/drf_orders/ledger/run.py --case ${key} ${change} ${signal}`
            + ` --evidence ${mode}` + (equal ? " --equal" : "");
          assert.equal(commands[1][2], command);
          assert.ok(commands[1][1].includes(`exit ${exit}.`));
          assert.equal(commands[2][2], command + ` --verify ledger-${key}-${change}-${signal}.json`);
          const page = study.page(() => "");
          const metrics = [...page.matchAll(/<strong>(\d+)<small> \/ (\d+)<\/small><\/strong>/g)];
          const record = mode === "hidden" ? row.hidden_fail : row.record_fail;
          assert.deepEqual(metrics.map(m => Number(m[1])), [row.reply_fail, record, fail, review]);
          assert.ok(metrics.every(m => Number(m[2]) === row.requests));
          count++;
        }
      }
    }
  }
}
assert.equal(count, 378);
console.log(`Verified ${count} ledger selections, routes, metrics and replay instructions.`);
