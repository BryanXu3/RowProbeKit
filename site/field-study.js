'use strict';

// Counts and subset outcomes are actual replays. Do not extrapolate the
// frequency of any of these deliberately constructed changes.
function createFieldStudy(data,initial,glyph,note){
  let method,order,mask;
  function parse(q){
    method=q.get("take")==="filter"?"filter":"first";
    order=q.get("place")==="back"?"back":"front";
    mask=/^[0-7]$/.test(q.get("peers")||"")?Number(q.get("peers")):7;
  }
  parse(initial);
  function params(q){
    if(method!=="first")q.set("take",method);
    if(order!=="front")q.set("place",order);
    if(mask!==7)q.set("peers",mask);
  }
  const segment=(title,key,selected,list)=>`<div class="dSelect"><b>${title}</b>
    <div class="simSwitch" role="group" aria-label="${title}">${list.map(([v,n])=>
      `<button data-${key}="${v}" aria-pressed="${v===selected}">${n}</button>`).join("")}</div></div>`;
  function omission(){
    const id=method+"_target_"+order;
    const r=data.omissions.rowprobekit_two_passes[id],simple=data.omissions.sqlite_two_passes[id];
    const lines=[
      [tr("正常请求已发现","Found with valid keys"),r.normal,"normal"],
      [tr("未命中请求补出","Added by missing keys"),r.added,"new"],
      [tr("仍未发现","Still hidden"),r.undetected,"unseen"]
    ];
    const text=r.undetected>r.constant_only?
      tr(`目标排在第一行。即使条件漏写，正常查询仍会取到它。增加未命中请求后，还剩 ${r.undetected} 种无法区分，包含 ${r.constant_only} 种只漏掉常量列的情形。`,
      `The target comes first, so even a broad lookup fetches it. Missing-key tests leave ${r.undetected} undetected, including ${r.constant_only} omissions of constant columns alone.`):
      tr(`剩下的 ${r.constant_only} 种只漏了常量列。整列取值都相同，又只用列中已有的值发起请求，删掉这个条件不会改变取行结果。`,
      `The ${r.constant_only} remaining cases drop only constant columns. With existing values only, that cannot change the fetched set.`);
    return `<section class="paperPart" id="fieldStudy">
      <div class="paperIntro">${note(tr("条件遗漏","Missing filters"),4)}
        <h2>${tr("每次都查得到，测试就够了吗？","What if the request has no match?")}</h2>
        <p>${tr("校区和取书号已能定位一张单。漏查账号时，用正确的账号测试，查询仍会选对。只换账号，原本不该存在的组合就能暴露问题。","Campus and ticket already locate a record. A test with the correct account can miss an omitted account filter. Change just the account to form a missing key.")}</p>
        <p>${tr("实验穷举三个二值字段的组合。每个样本含固定目标行，每种查询各试七种非空遗漏。","This separate study uses three binary fields. Each fixture contains a fixed target and each query has seven possible nonempty omissions.")}</p>
        <div class="fieldActions"><button class="outline" data-study-demo="account">${tr("试一次换账号","Try the account check")} ${glyph("north",16)}</button>
          <button class="linkbtn" data-tenant-report>${tr("看跨租户同号订单","Same ID, two tenants")} ${glyph("north",16)}</button></div>
      </div>
      <div class="rerun fieldCard">
        ${segment(tr("取数方法","Fetch"),"take",method,[["first",tr("取首行","First row")],["filter",tr("全取再过滤","Fetch all, filter")]])}
        ${segment(tr("目标位置","Target"),"place",order,[["front",tr("排在最前","First")],["back",tr("排在最后","Last")]])}
        <div class="fieldResult" role="status">
          <div class="fieldLine"><span>${tr("合并后能发现的遗漏","Omissions exposed")}</span>
            <b>${r.combined} <small>/ ${r.omissions}</small></b></div>
          <div class="fieldBar" aria-hidden="true">${lines.filter(([,n])=>n).map(([,n,c])=>`<i class="${c}" style="flex:${n}"></i>`).join("")}</div>
          <div class="fieldLegend">${lines.map(([label,n,c])=>`<span><i class="${c}"></i>${label}<b>${n}</b></span>`).join("")}</div>
          <p>${text}</p>
        </div>
        <details><summary>${tr("分母和对照怎么来的？","What is counted?")} ${icon("select",15)}</summary>
          <p>${tr(`127 份多行样本 × 7 种遗漏，每组 ${r.omissions} 项。102 份样本能用同列的已有值构造无匹配请求。各列重复值不计第二次。另有 ${r.controls} 个保留全部条件的正常对照，误报 ${r.false_alarms} 个。`,
            `127 multi-row fixtures × 7 omissions gives ${r.omissions} cases per setting. 102 fixtures have a usable single-field change. Of ${r.controls} complete-filter controls, ${r.false_alarms} were flagged.`)}</p>
          <p>${tr(`直接调用 SQLite 还测了一份单行样本，合计 ${simple.combined}/${simple.omissions}。同一批数据换序复用，不能相加。这些计数仅描述三列合成数据。`,`Direct SQLite also covers one single-row fixture, giving ${simple.combined}/${simple.omissions}. Settings reuse data. Counts describe this binary grid only.`)}</p>
          <pre tabindex="0">PYTHONPATH=src python3 -B -m experiments.omissions.study --sqlite --check</pre>
        </details>
      </div>
    </section>`;
  }
  function dependency(){
    const {original,presence,subsets}=data.removal;
    const {before,after}=data.adapters;
    const result=subsets.outcomes.find(o=>o.present.reduce((a,k)=>a|(1<<(Number(k)-1)),0)===mask);
    const denied=result.c20==="denied";
    const row=(name,state)=>`<div class="fieldLine"><span>${name}</span>${pill(state==="denied"?"fail":"pass",state==="denied"?tr("误拒","Wrong refusal"):tr("正确返回","Correct reply"))}</div>`;
    return `<section class="paperPart" id="peerStudy">
      <div class="paperIntro">${note(tr("预约查询 · 事后分析","Reservation follow-up"),5)}
        <h2>${tr("没取回那一行，也会依赖它吗？","Can an unfetched row matter?")}</h2>
        <p>${tr("预约查询 c20 先用 EXISTS 确认同一会员还有别的预约。那一行不会交给 Python。改变它的状态也不会影响存在性。","In c20, EXISTS checks for a second reservation. The peer never reaches Python, and editing its status does not remove it.")}</p>
        <p>${tr("保留目标行，按下按钮移除或放回其他预约。八种组合都已逐一复算。","Keep the target. Toggle its peers to inspect the eight recorded combinations.")}</p>
        <button class="outline" data-study-demo="peer">${tr("试同类取书查询","Try the pickup analogue")} ${glyph("north",16)}</button>
      </div>
      <div class="rerun fieldCard">
        <div class="peerHeader"><b>${tr("保留哪些其他预约","Keep these peers")}</b><span>${tr("目标始终存在","Target always present")}</span></div>
        <div class="peerRows">${[1,2,3].map(k=>`<button data-peer="${k}" aria-pressed="${Boolean(mask&(1<<(k-1)))}">${icon(mask&(1<<(k-1))?"ok":"cross",15)} #0${k}</button>`).join("")}</div>
        <div class="fieldResult" role="status">
          ${row(tr("正确对照","Control"),result.control)}${row(tr("依赖其他预约的 c20","With EXISTS · c20"),result.c20)}
          <p>${denied?tr("01 不在了，查询拒绝返回。即使另外两行都在，也无法替代同一会员的预约。","Without 01, the query refuses. Neither of the other rows is a reservation for this member."):tr("01 是本组唯一满足子查询条件的预约。移除它再看，目标本人和权限均未变化。","Only 01 satisfies the subquery on this fixture. Remove it while leaving the target and access unchanged.")}</p>
        </div>
        <details><summary>${tr("为什么这个例子要单列？","Why count this separately?")} ${icon("select",15)}</summary>
          <p>${tr(`两种接法由同系列模型分别生成。在 ${before.eligible} 个首轮计分版本上，各得到 ${before.correct} 个正确判定。接入代码分别是 ${before.lines} 行和 ${after.lines} 行，后者复用了库内采集逻辑。不能据此推断人类开发用时。`,
            `Both model-generated adapters correctly classified ${before.correct}/${before.eligible} scored builds. They used ${before.lines} and ${after.lines} lines. Reusing library code does not measure human effort.`)}</p>
          <p>${tr(`c20 在首轮计分范围之外。事后每版从 ${original.calls_per_build} 次扩到 ${presence.calls_per_build} 次调用，移除 01 和只留目标都观察到误拒。再逐个核对 ${subsets.conditions} 种组合，${subsets.c20_denials} 次误拒。`,
            `c20 was unscored. A later check raised calls per build from ${original.calls_per_build} to ${presence.calls_per_build}. Removing 01 and isolating the target exposed the refusal. A separate ${subsets.conditions}-subset check found ${subsets.c20_denials} wrong refusals.`)}</p>
          <pre tabindex="0">PYTHONPATH=src python3 -B -m experiments.dropin.presence --check</pre>
        </details>
      </div>
    </section>`;
  }
  function handle(d){
    if(d.take){method=d.take;render(`[data-take="${method}"]`);}
    else if(d.place){order=d.place;render(`[data-place="${order}"]`);}
    else if(d.peer){mask^=1<<(Number(d.peer)-1);render(`[data-peer="${d.peer}"]`);}
    else return false;
    return true;
  }
  return {parse,params,handle,page:()=>omission()+dependency()};
}
