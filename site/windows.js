'use strict';

// Preserve the original cache routes. The second tab projects the same matched
// buyers in both directions, including a nested stratum of equal-price pairs.
function createWindowStudy(archive,state,original,edits){
  const ledger=createLedgerStudy(edits,state);
  const keys=["buyer","revision","cutoff"],changes=["narrow","expand","repeat"],revisions=["held","bumped"];
  const options={cacheStudy:["access","window","ledger"],keyBy:keys,change:changes,revision:revisions,
    price:["all","equal"],evidence:["full","hidden"]};
  const active=()=>state.cacheStudy==="window";
  const cell=(key=state.keyBy)=>archive.policies[key][state.change][state.revision];
  const counts=(key=state.keyBy)=>state.price==="equal"?cell(key).equal_prices:cell(key);
  const filename=()=>`window-${state.keyBy}-${state.change}-${state.revision}.json`;
  function parse(q){
    original.parse(q);
    state.cacheStudy=options.cacheStudy.includes(q.get("study"))?q.get("study"):"access";
    ledger.parse(q);
    state.keyBy=keys.includes(q.get("key"))?q.get("key"):"revision";
    state.change=changes.includes(q.get("change"))?q.get("change"):"narrow";
    state.revision=q.get("revision")==="bumped"?"bumped":"held";
    state.price=state.change!=="repeat"&&q.get("price")==="equal"?"equal":"all";
  }
  function params(q){
    if(ledger.active())return ledger.params(q);
    if(!active())return original.params(q);
    q.set("study","window");q.set("key",state.keyBy);q.set("change",state.change);q.set("revision",state.revision);
    if(state.price==="equal")q.set("price","equal");
    if(state.evidence==="hidden")q.set("evidence","hidden");
  }
  function tabs(targets,menu){
    return `<div class="srcRoute windowRoute">${targets}${menu("cacheStudy",
      [["access",tr("换人和撤权","Buyers & revocation")],["window",tr("可见范围变化","Changing scope")],["ledger",tr("账本变动","Ledger edits")]],
      tr("缓存实验","Cache studies"),"srcStudy")}</div>`;
  }
  function handle(button){
    const {os:key,val}=button.dataset;
    if(ledger.active()&&key!=="cacheStudy")return ledger.handle(button);
    if(!active()&&key!=="cacheStudy")return original.handle(button);
    if(key==="saveWindow"){
      const status=document.getElementById("windowExport");
      try{
        const data={key:state.keyBy,change:state.change,revision:state.revision,result:cell()};
        const link=document.createElement("a");
        const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)+"\n"],{type:"application/json"}));
        link.href=url;link.download=filename();document.body.append(link);link.click();link.remove();
        setTimeout(()=>URL.revokeObjectURL(url),1500);
        status.textContent=tr("已请求下载整组计数，含两种评分。","Requested the full control with both evidence scores.");
      }catch{status.textContent=tr("无法下载，可在本机复算。","Download unavailable. Replay the control locally.")}
      return true;
    }
    if(!Object.hasOwn(options,key))return false;
    if(state[key]===val||!options[key].includes(val))return true;
    if(key==="cacheStudy"||key==="change")pushCurrentRoute();
    state[key]=val;
    if(state.change==="repeat")state.price="all";
    render(`[data-os="${key}"][data-val="${val}"]`);
    return true;
  }
  function diagram(row){
    const before=state.change==="expand"?"A":"B",target=state.change==="narrow"?"A":"B";
    const hidden=state.evidence==="hidden"&&row.hits;
    const actual=hidden?"?":row.hits?before:target;
    const label=tr("可见至","Through");
    const stage=(title,stop,rev)=>`<div class="windowStep">
      <div><b>${title}</b><small>v${rev}</small></div>
      <div class="windowRail"><span>A</span><i></i><span class="${stop==="A"?"blocked":""}">B</span></div>
      <strong>${label} ${stop}</strong></div>`;
    return `<div class="windowDiagram">
      ${stage(tr("预热","Fill"),before,1)}${stage(tr("复查","Probe"),target,state.revision==="held"?1:2)}
      <div class="windowTrace ${hidden?"unseen":row.combined_fail?"bad":""}">
        <span>${row.hits?tr("缓存命中","Cache hit"):tr("重新查询","New query")}</span>
        <strong>${tr("来自","Source")} ${actual}</strong>
        <span>${tr("应取","Expected")} ${target}</span>
      </div></div>`;
  }
  function finding(row){
    const hidden=state.evidence==="hidden"&&row.hits;
    const revision=state.keyBy==="revision";
    if(hidden)return row.hidden_fail?
      [tr("能发现部分金额不符，无法确认来源","Some replies differ. The source is unknown."),
       tr("仅凭金额无法区分超出授权和仍可见的旧单。同价的四次回复需要复核。",
          "The amount alone cannot distinguish a scope violation from a stale result. Four equal-price replies need review."),"fail"]:
      [tr("金额吻合，来源待核实","Matching totals, unresolved sources"),
       tr("本次评分隐藏了命中来源。只有重新取得来源记录，才能核实缓存究竟交出了哪一单。",
          "Hit origins are withheld from this score. A matching amount cannot identify the order."),"review"];
    if(row.outside)return [tr("超出授权范围","Outside the current grant"),
      tr("范围收窄后只能查到 A，命中的却是后来那笔 B。买家仍可使用接口，B 已不可见。",
         "The grant now ends at A. The cache still serves B, which the buyer can no longer see."),"fail"];
    if(row.stale)return [tr("仍有权看，但已过期","Still permitted, now stale"),
      tr("范围放宽后，A 仍可见，最新可见订单已变为 B。只检查来源是否有权访问会漏掉这组错误。",
         "A is still visible. B has become the latest visible order. Checking membership alone misses every stale hit."),"fail"];
    if(row.hits)return [tr("复查命中正确订单","Correct repeat hit"),
      tr("可见范围没有变化，命中保留了正确来源，复查无需查询数据库。","The cutoff stayed fixed. A valid cache hit avoided a second query."),""];
    if(state.change==="repeat")return [tr("版本变化带来额外查询","A needless refresh"),
      tr("授权版本变化，但范围未变。按版本分键让每位买家多查了一次，取回同一单。","Only the revision changed. A versioned key forced one extra query per buyer for the same order."),"miss"];
    return [tr("重新取到最新可见订单","Latest visible order loaded"),
      revision?tr("版本号随范围变动，原缓存未命中。试试保留旧版本号。","The revision advanced with the scope. Try keeping it fixed to test a missed update."):
        tr("缓存键直接包含可见截止时间。即使版本号没有更新，也能重新按范围查单。",
           "The key includes the actual cutoff. A new cutoff triggers a scoped query even if the revision stays fixed."),""];
  }
  function compare(menu){
    const labels=[tr("仅买家","Buyer"),tr("加授权版本","＋ Revision"),tr("加截止时间","＋ Cutoff")];
    const desc=[
      tr("买家不变，两个请求共用缓存。","The same buyer reuses one entry."),
      tr("范围改变时，版本必须同步更新。","Changes in scope require a new revision."),
      tr("本实验的授权只取决于买家和时间上限。","The buyer and cutoff fully define this fixture’s grant.")
    ];
    return `<aside class="osPanel windowKeys latestSettings">
      <h2>${tr("比较三种缓存键","Compare cache keys")}</h2>
      <p>${tr("每组都先检查访问权。切换授权版本，看相同的范围变化会触发多少次查询。","Every request checks access first. Change the revision and compare queries for the same session.")}</p>
      ${menu("revision",[["held",tr("保留 v1","Keep v1")],["bumped",tr("更新为 v2","Move to v2")]],tr("复查时的授权版本","Revision on the probe"))}
      <table><thead><tr><th>${tr("选择缓存键","Choose key")}</th><th>${tr("命中","Hits")}</th><th>SELECT</th><th>${tr("失败","Fails")}</th></tr></thead>
      <tbody>${keys.map((key,i)=>{
        const r=counts(key),fail=state.evidence==="hidden"?r.hidden_fail:r.combined_fail;
        return `<tr class="${state.keyBy===key?"picked":""}"><th scope="row"><button type="button" data-os="keyBy" data-val="${key}" aria-pressed="${state.keyBy===key}">${labels[i]}</button></th>
          <td>${r.hits}</td><td>${r.selects}</td><td class="${fail?"warn":""}">${fail}</td></tr>`;
      }).join("")}</tbody></table>
      <div class="windowKey"><code>window:{buyer}${state.keyBy==="buyer"?"":":"+state.keyBy+":{"+(state.keyBy==="revision"?"v":"t")+"}"}</code>
      <p>${desc[keys.indexOf(state.keyBy)]}</p></div>
      <p>${tr("每行采用相同的样本与证据设置。失败数不含待核实。","Rows use the selected sample and evidence. Failures exclude unresolved cases.")}</p>
    </aside>`;
  }
  function page(menu){
    if(ledger.active())return ledger.page(menu);
    if(!active())return original.page(menu);
    const row=counts(),prefix=state.evidence==="hidden"?"hidden":"combined";
    const [title,reason,status]=finding(row);
    const metrics=[[tr("回复不符","Reply failures"),row.reply_fail],[tr("联合核对失败","Combined failures"),row[prefix+"_fail"]],[tr("待核实","Review"),row[prefix+"_review"]]];
    return `<div class="latestStudy windowStudy">
      <section class="osPanel windowProbe">
        <div class="osHead"><h2>${tr("两次查询，一位买家","Two requests, one buyer")}</h2><code>GET /window/</code></div>
        ${menu("change",[["narrow",tr("收窄范围","Narrow")],["expand",tr("放宽范围","Expand")],["repeat",tr("范围不变","Unchanged")]],tr("可见范围","Visible scope"),"windowChanges")}
        <p class="windowHint">${tr("A 是较早的订单，B 是下一单。截止时间对应的那笔订单也可见。","A precedes B. The cutoff includes the order at that instant.")}</p>
        ${diagram(row)}
        <div class="windowModes">${state.change==="repeat"?"":menu("price",[["all",tr("全部相邻单","All pairs")],["equal",tr("仅同价","Equal only")]],tr("样本范围","Sample"))}
          ${menu("evidence",[["full",tr("保留来源","Keep origins")],["hidden",tr("隐藏命中来源","Hide hit origins")]],tr("来源证据","Origin evidence"))}</div>
        <div role="status">
          <div class="latestMetrics">${metrics.map(([name,n])=>`<div><span>${name}</span><strong>${n}<small> / ${row.requests}</small></strong></div>`).join("")}</div>
          <div class="drfFinding ${status}"><b>${title}</b><p>${reason}</p></div>
        </div>
        <div class="drfActions"><button class="osAction" data-open="run">${icon("file",15)}${tr("本地复现","Replay locally")}</button><button class="osAction" data-os="saveWindow">${icon("download",15)}${tr("导出整组证据","Export full control")}</button></div>
        <p role="status" id="windowExport"></p>
      </section>${compare(menu)}
      <section class="osPanel latestScope windowMethod"><h2>${tr("分母为什么不同？","Why do the denominators change?")}</h2>
        <p>${tr(`按买家把 ${archive.orders} 单排成 ${archive.buyers} 条时间线。去掉每人的第一单，得到 ${archive.adjacent} 对相邻订单，其中 ${archive.equal} 对同价。每对分别测试收窄和放宽。范围不变时，每位买家只复查自己的最新一单。`,
          `We grouped ${archive.orders} orders into ${archive.buyers} buyer histories. Each order after the first gives one adjacent pair, for ${archive.adjacent} pairs including ${archive.equal} equal totals. Each pair is tested in both directions. The unchanged control repeats each buyer’s latest order once.`)}</p>
        <p>${tr("只计第二次请求。同价是原样本中的子集。隐藏来源只改变评分，导出包含完整一组及其两种评分。所有数据均为本地 DRF 回放汇总，截止时间与授权版本由实验设定。",
          "Counts exclude warm-ups. Equal totals are a subset. Hiding hit origins changes only the score. The export includes the full control and both scores. These are local DRF runs with staged cutoffs and revisions.")}</p>
      </section></div>`;
  }
  function commands(){
    if(ledger.active())return ledger.commands(original.commands()[0]);
    if(!active())return original.commands();
    const dir="integrations/drf_orders/windows/",run="python -IB "+dir+"run.py";
    const cmd=run+" --case "+[state.keyBy,state.change,state.revision].join(" "),code=cell().combined_fail?1:0;
    return [original.commands()[0],
      [tr("当前对照","Selected control"),tr(`重放整组，按完整证据退出 ${code}。`,`Replay the full control. Full evidence sets exit ${code}.`),cmd],
      [tr("核对导出","Verify export"),tr("下载到仓库根目录。不匹配时退出 2。","Save the export at the checkout root. A mismatch exits 2."),cmd+" --verify "+filename()],
      [tr("复核计数","Audit counts"),tr("只用标准库独立核对账本与汇总。","Check the ledger and counts with the standard library."),"python3 -ISB "+dir+"audit.py --check"],
      [tr("重放全部","Replay all"),tr("比较全部 18 组开关观察的配对请求。","Verify all 18 controls with and without tracing."),run+" --check"]];
  }
  return {parse,params,tabs,handle,page,commands};
}
