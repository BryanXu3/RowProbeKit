"use strict";

const el = id => document.getElementById(id);
const faults = Object.keys(studyData.counts.faults).sort();
const check = '<svg aria-hidden="true" viewBox="0 0 20 20"><path d="M4 10l4 4 8-9" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.3"/></svg>';
let zh, equal, sample, fixture, arm, pos, at;
const t = (en, cn) => zh ? cn : en;
const suite = i => t('Suite ', '套件 ') + 'AB'[i];
const codeLink = "https://github.com/BryanXu3/RowProbeKit/blob/main/integrations/oscar_orders/variants.py";
const names = {
  v01: ["Rank-only cache", "仅以顺位缓存"],
  v04: ["Reversed order", "反向选取订单"],
  v05: ["Resume after denial", "拒绝后恢复旧内容"],
  v06: ["Stale rank list", "顺位列表与记录错位"],
  v08: ["Buyer-only cache", "仅以顾客缓存"],
  v10: ["Customer switch", "切换顾客后读到旧面板"],
  v11: ["Latest order only", "始终返回最新订单"],
  v13: ["Previous selection", "沿用上次选中的顺位"],
  v14: ["Stale order detail", "订单详情残留"]
};
const mismatch = e => e.expected !== e.actual;

function openExample() {
  zh = location.hash.endsWith("-zh");
  equal = location.hash.startsWith("#equal-count");
  sample = equal ? studyData.equal_count : studyData.example;
  fixture = sample.version;
  arm = 1;
  focusDifference();
  translate();
  render();
}

function chooseExample(next, lang) {
  const nextHash = "#" + (next ? "equal-count" : "first") + (lang ? "-zh" : "");
  if (nextHash !== location.hash) {
    history.replaceState(null, "", nextHash);
    if (equal !== next) return openExample();
    zh = lang;
    translate();
    render();
  }
}

function translate() {
  document.documentElement.lang = zh ? "zh-CN" : "en";
  el("lab").href = "../../index.html#view=shop&lang=" + (zh ? "zh" : "en");
  el("lang").lang = zh ? "en" : "zh-CN";
  el("cases").setAttribute("aria-label", t("Experiment", "对照实验"));
  el("arms").setAttribute("aria-label", t("Test suite", "测试套件"));
  const text = {
    crumb: t("Research", "研究"),
    lang: t("中文", "English"),
    label: t("Session boundaries", "会话边界实验"),
    title: equal ? t("Same coverage, different misses", "覆盖率相同，漏掉的错误却不同")
      : t("One swap exposes a stale order", "交换最后一次请求，旧订单就暴露了"),
    intro: equal
      ? t("Each suite covers all 64 adjacent pairs and detects seven of nine faults. Which two verdicts changed?",
          "两套测试都覆盖全部 64 种相邻请求，也都查出 9 个预置错误中的 7 个。哪两项判定变了？")
      : t("Both suites cover all 64 adjacent pairs. Moving one final request to a different session reveals an older invoice.",
          "两套测试都覆盖 64 种相邻请求。把末尾请求换到另一段历史之后，系统取回了一张旧订单。"),
    equal: t("Same score", "得分相同"),
    first: t("First difference", "首个差异"),
    "matrix-title": t("Which faults were detected?", "查出了哪些错误？"),
    cost: t("82 calls per pass", "每轮 82 次调用"),
    "paths-title": t("Exchanged requests", "交换前后的请求"),
    a: suite(0), b: suite(1),
    guide: t("Select a call to inspect its order. A / B identify buyers, 1 / 2 are latest / previous, F allows a lookup and D blocks it. The tinted tails move together.",
      "点一次请求，查看它实际读取的订单。A、B 代表两位顾客，1、2 分别是最新、上一笔订单。F 允许读取，D 拒绝读取。末尾有底色的请求整段交换。"),
    "study-title": t("What stayed fixed?", "哪些条件保持不变？"),
    scope: t("Each suite runs eight cold checks and ten fresh sessions. At each step, the two suites have the same count of each request type. Every adjacent pair occurs exactly once. Only the sessions shown above change.",
      "每套测试都运行 8 次单步检查和 10 个独立会话。两套测试中，每一位置上的各类请求次数相同，每种相邻请求都出现一次。只有上面展示的两个会话发生了变化。"),
    "count-title": t("How often did it matter?", "有多少次交换改变了结果？"),
    show: t("Inspect all ten sessions and the cold controls", "展开全部 10 个会话及单步检查"),
    method: t("Study protocol", "实验设计"),
    handlers: t("Fixture code", "样例代码"),
    results: t("Results JSON", "结果 JSON"),
    data: t("Relabelled invoices from", "重编号发票来源")
  };
  Object.entries(text).forEach(([key, value]) => { el(key).textContent = value; });
  document.title = text.title + " · RowProbeKit";
  const n = studyData.counts.swaps_changing_any_fault;
  const total = studyData.matched_swaps.toLocaleString("en");
  el("count").textContent = t(
    "Across " + total + " matched swaps, " + n + " changed at least one verdict. The seeded lookup cases share histories. This count applies only to the tested designs.",
    total + " 次受约束交换中，有 " + n + " 次改变了至少一个判定。样例来自同一组预置的查询错误，彼此相关。这个比例只描述测试设计，不能估计 Django Oscar 的故障率。");
  el("legend").innerHTML = [t("Detected", "已检出"), t("Missed", "漏检"), t("Changed verdict", "判定变化")].map(s=>"<span>"+s+"</span>").join("");
}

function firstMismatch(id) {
  for (const [a,variant] of sample.arms.entries()) {
    for (const [p,records] of variant.trace[id].entries()) {
      const step = records.findIndex(mismatch);
      if (step >= 0) return [a,p,step];
    }
  }
  throw new Error("Changed verdict has no failure trace");
}

function focusDifference() {
  [arm,pos,at] = firstMismatch(fixture);
}

function matrix() {
  const [before, after] = sample.arms;
  const labels = sample.arms.map((_,i)=>'<span><span class="wide">'+t("Suite ", "套件 ")+'</span>'+"AB"[i]+"</span>");
  const start = '<div class="column"><span>'+t("Fixture","样例")+'</span>'+labels.join("")+'</div>';
  const columns = faults.map(id => {
    const diff = before.verdicts[id] !== after.verdicts[id];
    const rendered = sample.arms.map((a,i) => {
      const hit = a.verdicts[id] === "fail";
      const state = suite(i) + " " + (hit ? t("detected","已检出") : t("missed","漏检"));
      const html = '<span aria-hidden="true" class="tile'+ (hit?" hit":"") +'">'+(hit?check:"–")+'</span>';
      return {state,html};
    });
    const title = id + " · " + t(...names[id]) + " · " + rendered.map(x=>x.state).join(" / ");
    const attrs = ' class="column" aria-label="'+title+'" title="'+title+'"';
    const tag = diff ? '<button data-fixture="'+id+'" aria-pressed="'+(fixture === id)+'"' + attrs + '>' : '<div role="img"' + attrs + '>';
    return tag+'<span>'+id+'</span>'+rendered.map(x=>x.html).join("")+(diff ? "</button>" : "</div>");
  });
  const totals = sample.arms.map(a => '<span>'+faults.filter(f=>a.verdicts[f]==="fail").length+'/9</span>');
  el("matrix").innerHTML = start+columns.join("")+'<div class="column"><span>'+t("Found","合计")+'</span>'+totals.join("")+'</div>';
}

function paths() {
  const picked = sample.arms[arm];
  el("paths").innerHTML = sample.paths.map((idx,p) => {
    const steps = picked.suite[idx];
    const cells = steps.map((call,i) => {
      const bad = mismatch(picked.trace[fixture][p][i]);
      const classes = [call.endsWith("D")?"block":"",i>sample.joint?"tail":"",bad?"bad":""].join(" ");
      const hover = t("Session ","会话 ")+(idx+1)+t(", call ","，请求 ")+(i+1)+" · "+call+(bad?t(" · wrong order"," · 错单"):"");
      return '<button class="'+classes+'" data-pos="'+p+'" data-at="'+i+'" aria-pressed="'+(pos===p&&at===i)+'" aria-label="'+hover+'" title="'+hover+'">'+call+'</button>';
    });
    return '<div class="path" style="--length:'+steps.length+'"><span>'+String(idx+1).padStart(2,"0")+'</span>'+cells.join("")+'</div>';
  }).join("");
  el("allpaths").innerHTML = sample.arms.map((a,i) => {
    const rows = a.suite.map((path,n) => '<code class="'+(sample.paths.includes(n)?"diff":"")+'">'+String(n+1).padStart(2,"0")+"   "+path.join(" ")+"</code>");
    return '<div><b>'+suite(i)+'</b>'+rows.join("")+'<b>'+t("Cold controls · one call each","单步检查 · 每次重置")+'</b><code>A1F A1D A2F A2D B1F B1D B2F B2D</code></div>';
  }).join("");
}

function details() {
  const current = sample.arms[arm];
  const session = sample.paths[pos];
  const call = current.suite[session][at];
  const evidence = current.trace[fixture][pos][at];
  const bad = mismatch(evidence);
  const denied = call.endsWith("D");
  const target = t("Buyer ","顾客 ")+call[0]+(call[1]==="1"?t(" · latest order"," · 最新订单"):t(" · previous order"," · 上一笔订单"));
  const verdict = denied?t("Denied","已拒绝"):bad?t("Wrong order","读到错单"):t("Match","一致");
  const hint = denied?t("This request is blocked. It leaves the cached display unchanged in this fixture.",
    "这次请求被拒绝。当前样例保留了原来的面板状态。")
    : bad?t("The recorded order ID differs from the independent ledger for this request.",
    "本次返回的订单编号与独立账本里应当读取的编号不同。")
    : t("The order ID matches this request. Check the next call or compare the other suite.",
    "本次返回的订单编号与预期相同。可以继续看下一次请求，也可以切换套件比较。");
  const explanation = fixture==="v10"?
    t("In suite B, buyer B returns after A. The cache has B's order, but the display still shows A's. The final lookup returns A’s order to B.",
      "套件 B 中，顾客 A 查询后切回了顾客 B。缓存里有 B 的订单，面板却还显示 A 的记录，最后一次请求把 A 的订单返回给了 B。")
    : equal?
      t("In suite A, B opens the previous order, then returns to the latest. The cached detail takes precedence. Suite B no longer makes that sequence.",
        "套件 A 中，顾客 B 查看上一笔订单后返回最新一笔，旧详情覆盖了正确记录。套件 B 拆散了这一段请求，因此漏掉了它。")
      : t("In suite B, A returns to the latest order after viewing the previous one. Denied calls leave the old detail intact, so the lookup returns the previous order.",
        "套件 B 中，顾客 A 查看上一笔后又回到最新订单。期间被拒绝的请求没有清空旧详情，最终取回了上一笔。");
  const position = suite(arm)+" · "+t("Session ","会话 ")+(session+1)+" / "+t("Call ","第 ")+(at+1)+t(""," 步");
  const value = id => id || t("No row","无记录");
  const [failArm, failPos, failStep] = firstMismatch(fixture);
  const selectedError = arm===failArm && pos===failPos && at===failStep;
  el("compact").textContent = call + "  ·  " + (denied ? verdict : t("Expected ", "预期 ") + value(evidence.expected) + t("  /  got ", "  /  返回 ") + value(evidence.actual));
  el("compact").classList.toggle("bad", bad);
  el("detail").innerHTML =
    '<div class="result-title"><span>'+position+'</span><strong class="'+(bad?"bad":"")+'">'+verdict+'</strong></div>'+
    '<div><h2>'+target+'</h2><p>'+hint+'</p></div>'+
    '<div class="records"><div><span>'+t("Expected","预期记录")+'</span><b>'+value(evidence.expected)+'</b></div>'+
    '<div class="'+(bad?"bad":"")+'"><span>'+t("Observed","实际返回")+'</span><b>'+value(evidence.actual)+'</b></div></div>'+
    '<div class="note"><h3>'+fixture+' · '+t(...names[fixture])+'</h3><p>'+explanation+'</p></div>'+
    '<div class="bottom"><button class="action" id="jump">'+(selectedError?t("Compare with ","对照 ")+suite(1-arm):t("Show wrong order","定位错单"))+' ↗</button>'+
    '<a href="'+codeLink+'">'+t("View handler","查看实现")+'</a></div>';
  el("jump").onclick = () => {
    focusDifference();
    if(selectedError)arm = 1 - arm;
    render();
    el("jump").focus({preventScroll:true});
  };
}

function render() {
  el("a").setAttribute("aria-pressed",String(arm===0));
  el("b").setAttribute("aria-pressed",String(arm===1));
  el("equal").setAttribute("aria-pressed",String(equal));
  el("first").setAttribute("aria-pressed",String(!equal));
  matrix();
  paths();
  details();
}

el("lang").onclick = () => chooseExample(equal,!zh);
el("equal").onclick = () => chooseExample(true,zh);
el("first").onclick = () => chooseExample(false,zh);
el("a").onclick = () => { arm=0; render(); };
el("b").onclick = () => { arm=1; render(); };
el("matrix").addEventListener("click",e=>{
  const button=e.target.closest("[data-fixture]");
  if (!button) return;
  fixture=button.dataset.fixture;
  focusDifference();
  render();
  el("matrix").querySelector('[data-fixture="'+fixture+'"]').focus({preventScroll:true});
});
el("paths").addEventListener("click",e=>{
  const button=e.target.closest("[data-pos]");
  if (!button) return;
  pos=Number(button.dataset.pos);
  at=Number(button.dataset.at);
  render();
  el("paths").querySelector('[aria-pressed="true"]').focus({preventScroll:true});
});
window.addEventListener("hashchange",openExample);
openExample();
