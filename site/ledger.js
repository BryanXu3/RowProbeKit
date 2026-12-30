'use strict';

// All measurements and the A/B examples are checked when the offline page is built.
function createLedgerStudy(archive,state){
  const {results,timing}=archive;
  const keys=["cutoff","grant","ledger","both","row","version","direct"];
  const changes=["append","backfill","correct","restore","cancel","empty","narrow","repeat"];
  const choices={ledgerKey:keys,ledgerChange:changes,ledgerSignal:["advanced","held"],
    ledgerEvidence:["full","id","hidden"],ledgerPrice:["all","equal"]};
  const active=()=>state.cacheStudy==="ledger";
  const full=(key=state.ledgerKey)=>results.policies[key][state.ledgerChange][state.ledgerSignal];
  const row=(key=state.ledgerKey)=>state.ledgerPrice==="equal"?full(key).equal_prices:full(key);
  const failures=r=>r[state.ledgerEvidence+"_fail"];
  const reviews=r=>r[state.ledgerEvidence+"_review"];
  const code=r=>failures(r)?1:reviews(r)?3:0;
  const filename=()=>`ledger-${state.ledgerKey}-${state.ledgerChange}-${state.ledgerSignal}.json`;
  const money=p=>"£"+(p/100).toFixed(2);
  const names=()=>({
    cutoff:tr("截止时间","Cutoff"),grant:tr("授权版本","Grant"),ledger:tr("账本版本","Ledger"),
    both:tr("双版本","Both clocks"),row:tr("最新单号","Latest ID"),
    version:tr("单号和行版本","ID + version"),direct:tr("不缓存","Direct")
  });
  const events=()=>({
    append:tr("新增订单","New order"),backfill:tr("补录旧单","Backfill"),correct:tr("纠正金额","Correct price"),
    restore:tr("改回原价","Restore price"),cancel:tr("撤销新单","Cancel latest"),empty:tr("撤销唯一单","Cancel last"),
    narrow:tr("收窄权限","Narrow grant"),repeat:tr("原样复查","Repeat")
  });
  function parse(q){
    const take=(key,param,base)=>active()&&choices[key].includes(q.get(param))?q.get(param):base;
    state.ledgerKey=take("ledgerKey","key","row");
    state.ledgerChange=take("ledgerChange","change","restore");
    state.ledgerSignal=take("ledgerSignal","signal","advanced");
    state.ledgerEvidence=take("ledgerEvidence","evidence","full");
    state.ledgerPrice=state.ledgerChange==="append"?take("ledgerPrice","price","all"):"all";
  }
  function params(q){
    q.set("study","ledger");q.set("key",state.ledgerKey);q.set("change",state.ledgerChange);
    q.set("signal",state.ledgerSignal);
    if(state.ledgerPrice==="equal")q.set("price","equal");
    if(state.ledgerEvidence!=="full")q.set("evidence",state.ledgerEvidence);
  }
  function handle(button){
    const {os:key,val}=button.dataset;
    if(key==="saveLedger"){
      const status=document.getElementById("ledgerExport");
      try{
        const data={key:state.ledgerKey,change:state.ledgerChange,signal:state.ledgerSignal,result:full()};
        const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)+"\n"],{type:"application/json"}));
        const link=document.createElement("a");
        link.download=filename();link.href=url;document.body.append(link);link.click();link.remove();
        setTimeout(()=>URL.revokeObjectURL(url),1500);
        status.textContent=tr("已请求下载整组计数、示例和三种评分。","Requested the full counts, example and three scores.");
      }catch{status.textContent=tr("下载不可用，可用本地命令复算。","Download unavailable. Use the local replay command.")}
      return true;
    }
    if(!Object.hasOwn(choices,key))return false;
    if(!choices[key].includes(val)||state[key]===val)return true;
    if(key==="ledgerChange"||key==="ledgerKey")pushCurrentRoute();
    state[key]=val;
    if(state.ledgerChange!=="append")state.ledgerPrice="all";
    render(`[data-os="${key}"][data-val="${val}"]`);
    return true;
  }
  function intervention(r){
    const p=r.example.warm.pence;
    return {
      append:tr("先查 A，再新增稍晚的 B。两单都在原授权内。","B arrives after A. Both orders fit the original grant."),
      backfill:tr("补录较早的 A，最新可见订单仍是 B。","An earlier order A is added. B is still the latest."),
      correct:tr("将 B 的金额调高 1 便士，行版本从 v1 变为 v2。","Raise B by one penny. Its revision moves from v1 to v2."),
      restore:tr(`B 先涨 1 便士，再改回原价。${money(p)} → ${money(p+1)} → ${money(p)}。`,
        `Two committed edits to B. ${money(p)} → ${money(p+1)} → ${money(p)}.`),
      cancel:tr("撤销最新订单 B，上一单 A 成为最新有效订单。","Cancel B. The previous order A becomes the latest active order."),
      empty:tr("撤销授权内唯一的订单 B。再次查单应返回 404。","Cancel B, the only order in scope. The next lookup should return 404."),
      narrow:tr("只改授权，截止时间从 B 收窄到 A。账本不变。","Move the cutoff from B to A without touching the ledger."),
      repeat:tr("订单和权限都不变。可以单独推进账本版本，观察额外读取。","Keep the orders and grant fixed. Advance only the ledger clock to test an unnecessary refresh.")
    }[state.ledgerChange];
  }
  function example(r){
    const {warm,expected,observed}=r.example;
    const masked=r.hits&&state.ledgerEvidence!=="full";
    const withoutId=masked&&state.ledgerEvidence==="hidden";
    const outcome=failures(r)?"wrong":reviews(r)?"unseen":"right";
    function card(title,item,kind=""){
      const alias=kind&&withoutId?"?":item?.row;
      const rev=kind&&masked?"?":item?.version;
      return `<div class="ledgerCard ${kind}"><span>${title}</span>
        <strong>${item?money(item.pence):"404"}</strong>
        <code>${item?alias+" · v"+rev:tr("无有效订单","No order")}</code></div>`;
    }
    const origin=r.hits?tr("缓存命中","Cache hit"):state.ledgerKey==="direct"?tr("直接查询","Direct read"):tr("复查响应","New reply");
    return `<div class="ledgerSample">
      <div class="ledgerEdit"><b>${names()[state.ledgerKey]}</b><span>${intervention(r)}</span></div>
      <div class="ledgerCards">${card(tr("预热","Warm-up"),warm)}${card(tr("应当返回","Expected"),expected)}${card(origin,observed,outcome)}</div>
    </div>`;
  }
  function finding(r){
    const e=state.ledgerChange;
    if(reviews(r)&&failures(r))return [
      tr("部分金额不同，同价回复缺少来源","Unequal totals fail. Equal totals still need review."),
      tr(`有 ${reviews(r)} 次回复与预期相同，隐藏命中来源后无法确定实际订单。`,
         `In ${reviews(r)} probes the totals match. No order can be identified from a matching amount.`)];
    if(reviews(r))return state.ledgerEvidence==="id"?[
      tr("单号和金额一致，行版本待核","The ID and amount match. The revision is unknown."),
      tr("只保留了命中的订单号。严格核对还需要该次缓存写入时记录的行版本。",
        "The order ID was retained. The strict contract also needs the row revision captured at the original fill.")]:[
      tr("回复相同，缺少命中来源","The reply matches. The origin is unknown."),
      tr("仅凭金额无法认定命中了当前订单的最新版本。","A matching total cannot establish the order or its revision.")];
    if(failures(r)){
      if(e==="empty")return [tr("本应无单，仍返回了金额","An amount survives the last cancellation"),
        tr("当前范围已无有效订单。即使隐藏命中来源，HTTP 200 仍与预期的 404 冲突。",
          "No active order remains in scope. HTTP 200 contradicts the expected 404 even without a source.")];
      if(e==="restore")return [tr("单号、金额都对，取到的仍是 v1","Right order and price, old revision"),
        tr("若只要求订单和金额正确，这组通过。要求取自最新版本时，缓存的 v1 与独立账本的 v3 不符。",
          "An ID-and-price contract passes. A current-revision contract fails because the fill used v1 and the ledger now has v3.")];
      if(e==="correct")return [tr("同一单，金额已过期","Same order, obsolete price"),
        tr("纠正金额没有改变单号，复查仍返回少 1 便士的旧金额。","The correction kept the ID. The stale reply is one penny short.")];
      if(e==="narrow")return [tr("命中已不可见的 B","B is outside the new grant"),
        tr("当前只能查到 A 及更早的订单。即使账本未变，授权收窄也影响可返回的记录。",
          "The grant now ends at A. A fixed ledger does not guarantee a fixed set of visible records.")];
      if(e==="cancel")return [tr("撤单后仍返回 B","The cancelled order is served"),
        tr("B 已撤销，最新有效订单变为 A。两次同价的情况只看金额无法区分。","A replaces B after cancellation. Two equal totals hide the change from a reply-only check.")];
      return [tr("A 仍可见，最新订单已是 B","A remains visible, but B is newer"),
        tr("只看授权无法发现新单。四对同价订单中，只有实际写入缓存的订单号能区分两次回复。",
          "The grant alone cannot reveal a new order. In four equal-price pairs the original fill ID distinguishes the replies.")];
    }
    if(e==="empty")return [tr("正确返回 404","Correctly returned 404"),
      tr("没有有效订单时，按状态码和完整响应核对，无需虚构订单来源。","With no current order, the status and exact body establish the expected absence.")];
    if(e==="repeat"||e==="backfill")return [
      r.hits?tr("最新一单没变，缓存可复用","The cached order is still current"):tr("重新读到了同一笔订单","The same order was read again"),
      e==="backfill"?tr("较早的 A 没有替代 B。比较各策略的查询次数，查看更新账本版本的代价。","The backfill does not replace B. Compare the query counts for the different keys."):
        tr("复查不需要新金额。即使命中缓存，检查版本也可能需要查库。","No new amount is needed. Revalidating a cache hit can still cost a query.")];
    return [tr("复查取到了当前版本","The probe read the current revision"),
      tr("回复、当前订单和行版本均与独立账本一致。可切换到其他策略，查看少读一次的代价。","The reply, order and row revision agree with the independent ledger. Compare this with the cheaper reads.")];
  }
  function compare(menu,r){
    const key=state.ledgerKey,narrow=state.ledgerChange==="narrow";
    const desc={
      cutoff:tr("使用实际可见截止时间。它能反映范围变化，无法反映范围内的写入。","The actual cutoff tracks scope changes, but says nothing about writes inside the grant."),
      grant:tr("授权版本由服务端提供。同一范围内的订单变动不会更新它。","The server supplies the grant revision. Order writes leave this value unchanged."),
      ledger:tr("每次查买家的账本版本。单独收窄权限时，这个数不变。","Read the buyer’s ledger clock on every request. Narrowing the grant leaves that clock unchanged."),
      both:tr("组合授权与账本版本，任一更新都会换键。漏更时可能复用过期结果。","Use both clocks. Either can invalidate the entry. A missed update can leave an obsolete entry reachable."),
      row:tr("每次先查当前可见的最新有效单号。同一单改价时，单号不变。","Query the latest visible active ID on each request. A price correction leaves that ID unchanged."),
      version:tr("每次查当前可见的最新单号和行版本。依赖每次改价都推进该行版本。","Read the visible head ID and revision. This assumes every price edit advances the row revision."),
      direct:tr("跳过缓存，直接查最新可见的有效订单，作为同一场景的基线。","Bypass the cache and fetch the latest visible active order directly.")
    };
    const label=narrow?tr("复查时的授权版本","Grant revision on the probe"):tr("复查时的账本版本","Ledger clock on the probe");
    return `<aside class="osPanel latestSettings ledgerCompare">
      <h2>${tr("同一次变动，换一种查法","Compare seven strategies")}</h2>
      <div class="ledgerClock"><b>${label}</b>${menu("ledgerSignal",[["advanced",tr("同步推进","Advance")],["held",tr("保持原值","Hold")]],label)}</div>
      <table><thead><tr>${[tr("选择策略","Choose key"),tr("命中","Hits"),"SELECT",tr("失败","Fails"),tr("待核","Review")].map(x=>`<th scope="col">${x}</th>`).join("")}</tr></thead>
      <tbody>${keys.map(k=>{
        const x=row(k),picked=k===key;
        return `<tr class="${picked?"picked":""}"><th scope="row"><button type="button" data-os="ledgerKey" data-val="${k}" aria-pressed="${picked}">${names()[k]}</button></th>
          <td>${x.hits}</td><td>${x.meta_selects+x.amount_selects}</td><td class="${failures(x)?"warn":""}">${failures(x)}</td><td class="${reviews(x)?"pending":""}">${reviews(x)}</td></tr>`;
      }).join("")}</tbody></table>
      <div class="ledgerReads">
        <h3>${names()[key]}<span>${r.meta_selects+r.amount_selects} SELECT</span></h3>
        ${[[tr("查版本或单号","Clock or ID"),r.meta_selects],[tr("查订单金额","Amount query"),r.amount_selects]].map(([label,n])=>`<div><span>${label}</span><i aria-hidden="true"><b style="width:${100*n/r.requests}%"></b></i><strong>${n}</strong></div>`).join("")}
        <p>${desc[key]}</p>
      </div>
      <p>${tr("所有策略都先鉴权，缓存按买家隔离。只统计复查，查询次数包括查版本和查金额。",
        "Every strategy checks access first. Keys include the buyer. SELECT counts cover metadata and amount queries on probes only.")}</p>
    </aside>`;
  }
  function timings(){
    const controls=["repeat","backfill","correct"],policies=["both","version","direct"];
    const values=timing.cases;
    const largest=Math.max(...controls.flatMap(e=>Object.values(values[e].median_per_get_ns)));
    return `<section class="osPanel ledgerTiming">
      <div class="osHead"><h2>${tr("多查一次，实际慢多少？","What does revalidation cost?")}</h2>
        <small>${tr("另测三组 · 微秒 / 次","Separate timing runs · µs per GET")}</small></div>
      <div class="ledgerCharts">${controls.map(e=>`<div>
        <h3>${events()[e]} <small>${values[e].signal==="held"?tr("账本版本不变","Clock held"):tr("账本版本推进","Clock advanced")}</small></h3>
        ${policies.map(k=>{
          const ns=values[e].median_per_get_ns[k];
          return `<div class="ledgerBar"><span>${names()[k]}</span><i aria-hidden="true"><b style="width:${100*ns/largest}%"></b></i><strong>${Math.round(ns/1000)}</strong></div>`;
        }).join("")}
      </div>`).join("")}</div>
      <p>${tr("三种策略在这三组都返回正确结果。补录旧单时，核对单号和行版本后可以复用金额。改价时还要再查一次金额，本机直查反而更快。",
        "All three strategies returned correct results here. After a backfill, checking the ID and version lets the cache reuse the amount. A correction needs another query, so direct reads were faster on this machine.")}</p>
      <details><summary>${tr("计时方法与适用范围","Timing method and scope")}</summary>
        <p>${tr("本机 Python 3.12、内存 SQLite，关闭追踪。每批 176 位买家各计一次 DRF 测试客户端 GET。三种策略按六种顺序各跑一轮，展示每批平均值的中位数。写入、预热、登录态准备和网络不计时。这里的耗时随环境变化。",
          "Local Python 3.12, in-memory SQLite, tracing off. Each batch times one DRF test-client GET per buyer. We used all six strategy orders and report the median of six batch means for 176 buyers. Writes, warm-ups, authentication setup and network time are excluded. Times vary by machine.")}</p>
      </details>
    </section>`;
  }
  function page(menu){
    const r=row(),[title,why]=finding(r),fail=failures(r),review=reviews(r);
    const totals=[[tr("回复错误","Reply fails"),r.reply_fail],
      [tr("订单核对失败","ID + reply fails"),state.ledgerEvidence==="hidden"?r.hidden_fail:r.record_fail],
      [tr("严格核对失败","Strict fails"),fail],[tr("严格待核","Strict review"),review]];
    return `<div class="latestStudy ledgerStudy">
      <section class="osPanel ledgerProbe">
        <div class="osHead"><h2>${tr("两次查询之间发生了什么？","Between the two requests")}</h2><code>GET /billing/</code></div>
        ${menu("ledgerChange",changes.map(k=>[k,events()[k]]),tr("变动类型","Change"),"ledgerChanges")}
        ${state.ledgerChange==="append"?menu("ledgerPrice",[["all",tr("全部相邻单","All pairs")],["equal",tr("仅同价","Equal totals")]],tr("新单样本","Append sample"),"ledgerSubset"):""}
        ${example(r)}
        <div class="ledgerChoice"><span>${tr("命中时保留","Evidence on hits")}</span>
          ${menu("ledgerEvidence",[["full",tr("单号与行版本","ID + version")],["id",tr("仅单号","ID only")],["hidden",tr("都隐藏","Neither")]],tr("命中来源","Cache hit evidence"))}</div>
        <div role="status">
          <div class="latestMetrics ledgerMetrics">${totals.map(([label,n])=>`<div><span>${label}</span><strong>${n}<small> / ${r.requests}</small></strong></div>`).join("")}</div>
          <div class="drfFinding ${fail?"fail":review?"review":""}"><b>${title}</b><p>${why}</p></div>
        </div>
        <p class="ledgerHint">${tr("订单核对检查回复和最新有效单号。严格核对再查行版本。各列使用相同请求，不能相加。",
          "The ID check adds the latest active order to the reply check. Strict scoring also requires its current revision. Counts overlap.")}</p>
        <div class="drfActions"><button class="osAction" data-open="run">${icon("file",15)}${tr("本地复现","Replay locally")}</button>
        <button class="osAction" data-os="saveLedger">${icon("download",15)}${tr("导出整组证据","Export control")}</button></div>
        <p role="status" id="ledgerExport"></p>
      </section>
      ${compare(menu,r)}
      ${timings()}
      <section class="osPanel ledgerNotes"><h2>${tr("如何复核这份证据","How to read the evidence")}</h2>
        <p>${tr(`按 ${results.buyers} 位买家排列 ${results.orders} 笔公开订单。新单测试覆盖 ${results.adjacent} 对相邻订单，含 ${results.equal} 对同价。其他场景每人各一次。首例显示每组第一条实测记录，A 早于 B，v 表示行版本。`,
          `The ${results.orders} public orders form ${results.buyers} histories. Appends cover ${results.adjacent} adjacent pairs, including ${results.equal} equal totals. Other scenarios use one probe per buyer. Each example is the first observed pair in its group. A precedes B and v marks the row revision.`)}</p>
        <p>${tr("本页读取已保存的本地 DRF 结果。订单改动和授权由实验设定。写入缓存时记录序列化字段实际读取的订单和版本，命中时随金额取回。隐藏证据只改变评分，导出仍含整组结果。未测试并发、跨进程失效或后续改写。",
          "These are saved DRF replays with staged writes and grants. The traced cache retains the serializer’s actual order and revision. Evidence filters change scoring only. Exports retain the full control. Concurrency, distributed invalidation and later rewrites are outside this test.")}</p>
      </section>
    </div>`;
  }
  function commands(setup){
    const dir="integrations/drf_orders/ledger/",run="python -IB "+dir+"run.py";
    const selection=[state.ledgerKey,state.ledgerChange,state.ledgerSignal].join(" ");
    const cmd=run+" --case "+selection+" --evidence "+state.ledgerEvidence+(state.ledgerPrice==="equal"?" --equal":"");
    const exit=code(row());
    return [setup,
      [tr("当前对照","Selected control"),tr(`按选中样本和证据退出 ${exit}，打印整组数据。`,`Score the selection with exit ${exit}. Print the whole control.`),cmd],
      [tr("核对导出","Verify export"),tr("将下载文件放入仓库根目录。内容不符退出 2。","Save the file at the checkout root. A mismatch exits 2."),cmd+" --verify "+filename()],
      [tr("独立复算","Audit"),tr("标准库检查汇总、首例和计时算术。","Check counts, examples and timing arithmetic without Django."),"python3 -ISB "+dir+"audit.py --check"],
      [tr("重跑全部","Replay all"),tr("用临时数据库复查全部 112 组。","Replay all 112 controls on disposable SQLite."),run+" --check"],
      [tr("本机计时","Time locally"),tr("单独记录六种运行顺序的耗时。","Measure all six strategy orders separately."),"python -IB "+dir+"timing.py --json"]];
  }
  return {active,parse,params,handle,page,commands};
}
