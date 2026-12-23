"""Check the offline sequence composer against fresh Python results, including its downloads."""

from itertools import product

from query_browser import URL

from rowprobekit import HistoryTrial, LookupSequence, canonical
from rowprobekit.history_cli import HistoryExample
from rowprobekit.history_demo import METHODS, expense_factory, expense_plan
from rowprobekit.lookup_sequence import IMPLEMENTATIONS
from rowprobekit.query import SAMPLES, pickup_fixture


def _sequences(page):
    plan = expense_plan()
    aliases = [step["id"] for step in plan["steps"]]
    # Split into modest batches. Every browser resolves its own order and bill labels.
    count = 0
    for length in (2, 3):
        orders = list(product(aliases, repeat=length))
        for method in METHODS:
            cases = page.evaluate(
                """({orders,method})=>{
              const panel=createHistoryLab(bundle.study.history),out=[];
              for(const order of orders)for(const replies of ['0','1']){
                const q=new URLSearchParams({
                  steps:order.join('.'),scenario:method==='safe'?'shared':method,
                  fix:method==='safe'?'1':'0',replies
                });
                panel.parse(q);
                const result=panel.report(), root=document.createElement('template');
                root.innerHTML=panel.page('','');
                const pill=root.content.querySelector('.sxResult .pill');
                if(!pill.classList.contains(result.verdict))throw Error('Decision mismatch');
                const keys=s=>root.content.querySelector(s+' .sxSource code')?.textContent||null;
                out.push({report:result,script:panel.test(),cold:keys('.cold'),warm:keys('.warm')});
              }
              return out;
            }""",
                {"orders": orders, "method": method},
            )
            if len(cases) != 2 * len(orders):
                raise AssertionError("Missing browser exercise")
            for i, order in enumerate(orders):
                trial = HistoryTrial({**plan, "paths": [list(order)]})
                reference = trial.capture("control", expense_factory("control"))
                candidate = trial.capture(method, expense_factory(method))
                for flag in (False, True):
                    expected = trial.assess(reference, candidate, outputs_only=flag)
                    script = HistoryExample(trial, method, flag).test_script()
                    case = cases[2 * i + int(flag)]
                    if canonical(case["report"]) != canonical(expected) or case["script"] != script:
                        raise AssertionError(f"Different report or starter for {method}, {order}, {flag}")
                    for mode, position in (("cold", aliases.index(order[-1])), ("warm", len(aliases))):
                        result = candidate["runs"][position]["results"][-1]
                        if case[mode] != next(iter(result.get("sources", [])), None):
                            raise AssertionError(f"Wrong {mode} origin for {method}, {order}, {flag}")
                    count += 1
    return count


def _builder(page):
    # Put the rendered controls in a temporary node. The browser's own code
    # produces the script. No dynamically generated code executes in this sweep.
    scripts = page.evaluate("""()=>{
      const entries=[],root=document.createElement('div');
      document.body.append(root);
      try{
        const lab=bundle.study.keyLab;
        for(const item of lab.scenarios)for(let mask=0;mask<8;mask++){
          const omit=lab.example.match.filter((f,i)=>(1<<i)&mask).join('.');
          const q=new URLSearchParams({view:'builder',mode:'sqlite',fixture:item.id,omit});
          const view=createKeyLab(lab,q,()=>'');
          const host=document.createElement('template');host.innerHTML=view.page();
          root.replaceChildren(host.content.querySelector('#qSeq'));
          const prime=root.querySelector('#qSeqFirst'), method=root.querySelector('#qSeqMethod');
          const proposed=prime.value;
          const original={create:URL.createObjectURL,click:HTMLAnchorElement.prototype.click};
          for(const option of prime.options)for(const kind of method.options){
            prime.value=option.value;method.value=kind.value;
            let payload=null;
            try{
              URL.createObjectURL=blob=>{payload=blob;return "blob:sequence-test";};
              HTMLAnchorElement.prototype.click=()=>{};
              view.queryLab.handle({dataset:{},id:'qSeqTest'});
            }finally{
              URL.createObjectURL=original.create;
              HTMLAnchorElement.prototype.click=original.click;
            }
            entries.push(payload.text().then(text=>({sample:item.id,mask,position:Number(option.value),
              method:kind.value,text,proposed:Number(proposed)})));
          }
        }
        return Promise.all(entries);
      }finally{root.remove();}
    }""")
    records = {}
    for name in SAMPLES:
        for mask in range(8):
            plan = pickup_fixture(name)
            plan["omit"] = [k for i, k in enumerate(plan["match"]) if (1 << i) & mask]
            target = plan["records"][plan["target"]]
            priming = [k for k in plan["records"] if k != plan["target"]]
            possible = [
                k
                for k in priming
                if all(target[f] == plan["records"][k][f] for f in plan["match"] if f not in plan["omit"])
            ]
            preferred = LookupSequence(plan).prime if possible else priming[0]
            for item in priming:
                for method in IMPLEMENTATIONS:
                    example = LookupSequence(plan, prime=item, method=method)
                    records[name, mask, list(plan["records"]).index(item), method] = (
                        example.test_script(),
                        list(plan["records"]).index(preferred),
                    )
    for case in scripts:
        key = case["sample"], case["mask"], case["position"], case["method"]
        if records.pop(key) != (case["text"], case["proposed"]):
            raise AssertionError(f"Builder sequence choice differs from Python for {key}")
    if records:
        raise AssertionError("Uncovered sequence generator options")
    return len(scripts)


def history_matrix(page):
    page.goto("about:blank")
    page.goto(URL + "#view=history")
    receipts = _sequences(page)
    scripts = _builder(page)
    print(f"  Sequences · {receipts} reports and scripts, {scripts} fixture downloads matched")
