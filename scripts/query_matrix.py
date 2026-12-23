"""Check every stored route against fresh SQLite calls, without a server."""

from __future__ import annotations

import hashlib
from pathlib import Path

from rowprobekit import QueryExample, canonical
from rowprobekit.query import METHODS, SAMPLES, pickup_fixture

ROOT = Path(__file__).resolve().parents[1]


def matrix(page):
    """Test the same browser module used by the controls with independent Python oracles."""
    page.goto("about:blank")
    page.goto((ROOT / "index.html").as_uri() + "#view=builder&mode=sqlite")
    # Trigger the normal download handler but capture its Blob in memory.
    # Revoke and restore in a finally block, before normal browser tests resume.
    rows = page.evaluate("""async () => {
      const created=URL.createObjectURL, click=HTMLAnchorElement.prototype.click;
      const routes=bundle.study.keyLab.query.index;
      let pending;
      const entries=[];
      try {
        URL.createObjectURL=blob=>{pending=blob;return "blob:rowprobe-test";};
        HTMLAnchorElement.prototype.click=()=>{};
        for(const route of Object.keys(routes)) {
          const [fixture,mask,method,presence,extension]=route.split("/");
          const omit=["site","account","ticket"].filter((_,j)=>(1<<j)&mask).join(".");
          const q=new URLSearchParams({view:"builder",mode:"sqlite",fixture,omit,method,presence,missing:extension?"1":"0"});
          const lab=createKeyLab(bundle.study.keyLab,q,()=>"");
          const panel=lab.queryLab, r=panel.report(), focused=panel.focus();
          const root=document.createElement("template");
          root.innerHTML=lab.page();
          pending=null;
          panel.handle({dataset:{},id:"queryTest"});
          const text=await pending.text();
          const sql=root.content.querySelector("#qStatement").textContent.replaceAll("\\n"," ");
          const output=root.content.querySelector(".qMarks .value");
          const source=root.content.querySelector(".qMarks .source");
          const w=r.cases[0].after.worlds.find(w=>w.id===focused);
          if(!output.classList.contains(evidenceState(w.value))||!source.classList.contains(evidenceState(w.source)))
            throw Error("Incorrect evidence marks for "+route);
          const displayed=root.content.querySelectorAll(".qFetched>span").length;
          if(displayed!==Math.min(w.fetches[0].count,3))throw Error("Row path length for "+route);
          entries.push({route,sql,text,focused,r});
        }
      } finally {
        URL.createObjectURL=created;
        HTMLAnchorElement.prototype.click=click;
      }
      return entries;
    }""")
    missing = {
        f"{sample}/{mask}/{method}/{presence}{suffix}"
        for sample in SAMPLES
        for mask in range(8)
        for method in METHODS
        for presence in (0, 1)
        for suffix in ("", "/absent")
    }
    outcomes = set()
    for item in rows:
        route = item["route"]
        missing.remove(route)
        name, mask, method, presence, *ext = route.split("/")
        plan = pickup_fixture(name)
        plan["omit"] = [f for n, f in enumerate(plan["match"]) if int(mask) & (1 << n)]
        example = QueryExample(plan, method=method, presence=presence == "1", no_match=bool(ext))
        if example.sql != item["sql"] or item["text"] != example.test_script():
            raise AssertionError(f"Wrong SQLite statement or Python test for {route}")
        report = example.compare()
        if canonical(report) != canonical(item["r"]):
            raise AssertionError(f"Wrong replay for {route}")
        worlds = report["cases"][0]["after"]["worlds"]
        expected = "revoked" if method == "late" else "base"
        if method == "companion":
            expected = next((w["id"] for w in worlds if w["verdict"] == "fail"), "base")
        if ext and method in ("first", "filter", "exact"):
            n = next((i for i, k in enumerate(plan["match"], 1) if k in plan["omit"]), 1)
            expected = f"absent-{1 if method == 'exact' else n:02d}"
        if item["focused"] != expected:
            raise AssertionError(f"Incorrect condition selected for {route}")
        outcomes.add(hashlib.sha256(canonical(report)).hexdigest())
    if missing:
        raise AssertionError(f"Missing {len(missing)} SQLite settings")
    print(f"  SQLite · {len(rows)} routes, {len(outcomes)} distinct reports, SQL and Python matched")
