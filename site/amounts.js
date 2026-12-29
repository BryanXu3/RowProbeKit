'use strict';

// An amount row is relative to the selected synthetic page. The retail run
// below it has aggregate counts only, with no buyer or order identifiers.
function oscarAmountRow({synthetic},sheet,value){
  const limit=synthetic.rows.find(row=>String(row.page)===sheet).rows;
  return /^[1-9]\d*$/.test(value)&&Number(value)<=limit?Number(value):1;
}

function inspectOscarAmount(button,state,data){
  const fromList=button.closest(".srcSlots");
  const {val,step}=button.dataset;
  state.amountRow=oscarAmountRow(data,state.sheet,val);
  const focus=step?`[data-os="amountRow"][data-step="${step}"]`:`.srcFlows [data-slot="${state.amountRow}"]`;
  render(fromList?".srcInspection":focus);
  if(!step)document.querySelector(".srcInspection").scrollIntoView({block:"nearest"});
  return true;
}

function oscarSourceTabs(targets,menu){
  const tabs=menu("study",[["rows",tr("逐行核对","Inspect rows")],["coverage",tr("最少查几行？","Minimum checks")]],
    tr("金额来源实验","Price source studies"),"srcStudy");
  return `<div class="srcRoute">${targets}${tabs}</div>`;
}

function showOscarSources(data,state,menu){
  return state.study==="coverage"?showOscarCoverage(data.coverage,state,menu):showOscarRows(data,state,menu);
}

function showOscarRows({synthetic,aggregate},state,menu){
  const current=synthetic.rows.find(r=>String(r.page)===state.sheet&&r.mode===state.binding);
  const choices={
    native:[tr("原生页面","Native page"),tr("每一行的顺序、金额和来源都与账本相符。","Every order appears in the expected position with its own total.")],
    exchange:[tr("同价交换","Equal swap"),tr("前两单都是 £42.00。只交换金额来源，页面上的编号和价格一字不变。","Both orders cost £42.00. Swapping their price sources leaves every order number and total unchanged.")],
    reorder:[tr("整行调序","Move rows"),tr("前两行连同编号和金额一起移动。每笔金额仍属于页面上那一单，错的是顺序。","The first two rows traded places. Each price still belongs to the order beside it, but the list is out of order.")],
    detached:[tr("同号副本","Copied order"),tr("第一行用了同号同价的副本。仅凭编号和价格无法确认它就是本次取回的对象。","A copy supplied the first price. An identical order number and price cannot establish object identity.")],
    input_only:[tr("替换输入","Input swap"),tr("第一行的货币过滤器收到了另一个金额对象。价格相等，来源仍有疑问。","The first currency filter received a different amount object with the same value.")],
    missing_event:[tr("漏记一次","Lost event"),tr("只有第一行缺少金额渲染记录。其余行的证据仍然完整。","Only the first row lost a price event. The remaining rows can still be verified.")],
    missing_receipt:[tr("缺少取行凭证","No receipt"),tr("缺少本页的数据库取行凭证。整页都无法确认来源，即使画面与账本一致。","The database receipt for this page is missing. No price source can be confirmed, even though the table matches the ledger.")],
    different:[tr("借用异价单","Other total"),tr("第一行借用第三单的 £57.00。订单编号没变，页面金额和实际来源都不符。","The first row uses £57.00 from the third order. Its label stayed in place, but both its price and source changed.")]
  };
  const verdict={pass:tr("核对通过","Matched"),fail:tr("发现偏差","Mismatch"),unknown:tr("证据不足","Unknown")};
  const first=20*(current.page-1);
  const order=slot=>'R'+String(first+slot).padStart(3,"0");
  const amount=slot=>first+slot===3?'£57.00':'£42.00';
  const sourceTitle=i=>i===null?tr("待核实","Unknown"):order(i);
  const sourceCaption=i=>i===null?tr("来源待核实","Source unknown"):tr("金额来自 ","Source ")+order(i);
  const rowTitle=i=>tr(`第 ${i} 行`,`Row ${i}`);

  // Reconstruct the visible cells from the documented 22-order controls.
  // Never infer identity from equal prices. Only source_slots names a source.
  // Each validated control introduces at most one issue type.
  const [problem]=Object.keys(current.issues);
  const rows=current.source_slots.map((source,k)=>{
    const slot=k+1;
    const label=current.mode==="reorder"&&slot<=2?3-slot:slot;
    const price=amount(current.mode==="different"&&slot===1?3:slot);
    const matches=slot===label&&price===amount(slot);
    const status=source===null?"unknown":source===slot?"pass":"fail";
    const issue=status==="pass"?"bound":problem;
    return {slot,label,price,source,matches,status,issue};
  });
  const selected=rows[state.amountRow-1];
  const {slot,label,price,source,issue}=selected;
  const reason={
    bound:()=>tr(`编号和金额都来自本次取回的 ${order(label)}，行序也正确。`,`The label and price both resolve to the loaded ${order(label)} in its expected position.`),
    wrong_source:()=>tr(`模板显示 ${order(label)} 的编号，却用了 ${order(source)} 的金额。`,`The template shows ${order(label)} but takes its price from ${order(source)}.`),
    row_order:()=>tr(`${order(label)} 的金额跟着编号一起移动了。账本在这个位置应为 ${order(slot)}。`,`${order(label)} moved with its own price. The ledger expects ${order(slot)} here.`),
    unbound_object:()=>tr("副本与原订单同号同价，但无法绑定到本次取回的原对象。","The copy has the same number and price, but cannot be tied to the loaded order."),
    filter_input:()=>tr("货币过滤器收到另一个同价金额对象，无法确认它属于这笔订单。","The filter input is a different object from the loaded amount. Its source is unconfirmed."),
    event_count:()=>tr("这一格缺少金额渲染记录，无法确认模板用了哪一单。","The price event for this cell is missing. Its source cannot be confirmed."),
    receipt:()=>tr("没有本页取行凭证，无法把这一格绑定到数据库交付的订单。","Without the page receipt, this cell cannot be tied to an order delivered by the database.")
  };
  const size=current.mode==="different"?3:2;
  const start=Math.min(Math.floor((slot-1)/size)*size,current.rows-size);
  const sample=rows.slice(start,start+size);
  const h=sample.length*66;
  const lines=sample.map(r=>{
    const y=33+(r.slot-start-1)*66,other=33+(r.source-start-1)*66;
    const path=r.source===null?`M65 ${y} H100`:`M0 ${other} C49 ${other} 51 ${y} 100 ${y}`;
    return `<path d="${path}" class="${r.status}" data-active="${r.slot===slot}" vector-effect="non-scaling-stroke"/>`;
  }).join("");
  const rowButton=i=>`type="button" data-os="amountRow" data-val="${i}" aria-pressed="${i===slot}" aria-controls="srcInspection"`;
  const excerpt=sample.map(r=>`<button ${rowButton(r.slot)} class="sourceBox ${r.status}" data-slot="${r.slot}" data-origin="${r.source??''}"
    aria-label="${rowTitle(r.slot)} · ${order(r.label)} · ${r.price} · ${sourceCaption(r.source)}" ${r.slot===slot?'aria-describedby="srcReason"':''}>
    <span>${order(r.label)}</span><b>${r.price}</b><small data-mismatch="${r.source!==null&&r.source!==r.label}">${sourceCaption(r.source)}</small></button>`).join("");
  const step=(by,name,arrow)=>`<button type="button" data-os="amountRow" data-val="${1+(slot-1+by+current.rows)%current.rows}"
    data-step="${by}" aria-label="${name}" aria-controls="srcInspection" aria-describedby="srcReason">${icon(arrow,16)}</button>`;
  const gap={
    unbound_object:tr("同号副本","Copy"),
    filter_input:tr("输入冲突","Input conflict"),
    event_count:tr("漏记事件","Lost event"),
    receipt:tr("缺少凭证","No receipt")
  };
  const value=(id,total)=>`<code>${order(id)}</code><span>${total}</span>`;
  const flag=(kind,text)=>`<strong class="srcFlag ${kind}">${icon({pass:"ok",fail:"cross",unknown:"help"}[kind],14)}${text}</strong>`;
  const screen=selected.matches?flag("pass",tr("显示一致","Matches")):
    flag("fail",slot!==label?tr("顺序不符","Moved"):tr("金额不符","Wrong total"));
  const origin=source===null?flag("unknown",tr("证据不足","Unknown")):
    source===label?flag("pass",tr("同一订单","Same order")):flag("fail",tr("取错订单","Wrong order"));
  const stat=(k,n)=>`<div><dt>${k}</dt><dd>${Number(n).toLocaleString("en-GB")}</dd></div>`;
  const proof=aggregate.arms;
  const armLabels={native:tr("原生页面","Native"),equal_swap:tr("同价交换","Equal swap"),different_swap:tr("异价交换","Unequal swap")};
  const arms=Object.entries(armLabels).map(([id,name])=>{
    const a=proof[id];
    return `<tr data-amount-arm="${id}"><th scope="row">${name}</th><td>${a.pages_matching_ledger} / ${a.pages}</td>
      <td>${a.expected_rows}</td><td>${a.confirmed_swapped_cells}</td>
      <td>${a.sql.plain_selects.toLocaleString('en-GB')} → ${a.sql.observed_selects.toLocaleString('en-GB')}</td></tr>`;
  }).join('');
  return `<div class="srcGrid" data-observation="${current.verdict}">
    <section class="osPanel srcExample" aria-label="${tr("合成订单页","Synthetic orders")}">
      <div class="osHead"><h2>${tr("逐行核对金额","Inspect a total")}</h2>
        ${menu("sheet",[["1",tr("第 1 页","Page 1")],["2",tr("第 2 页","Page 2")]],tr("选择模拟页面","Test page"))}</div>
      <p class="srcNote">${tr(`合成订单 ${first+start+1}–${first+start+size} / 22 · 点选右侧行核对来源`,
        `Synthetic orders ${first+start+1}–${first+start+size} of 22. Select a row on the right.`)}</p>
      <div class="srcDiagram">
        <div class="srcCap"><b>${current.mode==="missing_receipt"?tr("账本预期","Ledger"):tr("取回的订单","Loaded orders")}</b><b>${tr("页面显示","On screen")}</b></div>
        <div class="srcFlows">
          <div>${sample.map(r=>`<div class="sourceBox left" data-active="${r.slot===source}"><span>${order(r.slot)}</span><b>${amount(r.slot)}</b></div>`).join("")}</div>
          <svg aria-hidden="true" preserveAspectRatio="none" viewBox="0 0 100 ${h}" style="height:${h}px">${lines}</svg>
          <div>${excerpt}</div>
        </div>
      </div>
      <section class="srcInspection" id="srcInspection" tabindex="-1" aria-label="${tr("本行证据","Row evidence")}" data-row="${slot}" data-issue="${issue}">
        <table aria-label="${tr("对照账本和实际来源","Compare the ledger and source")}"><tbody>
          <tr><th scope="row">${rowTitle(slot)}</th><td>${value(label,price)}</td>
            <td><div class="srcPager">${step(-1,tr("上一行","Previous row"),"back")}${step(1,tr("下一行","Next row"),"forward")}</div></td></tr>
          <tr data-check="screen"><th scope="row">${tr("对照账本","Ledger")}</th><td>${value(slot,amount(slot))}</td><td>${screen}</td></tr>
          <tr data-check="source"><th scope="row">${tr("核对来源","Source")}</th><td>${source===null?gap[issue]:value(source,amount(source))}</td><td>${origin}</td></tr>
        </tbody></table>
        <p id="srcReason" class="srcReason ${selected.status}">${reason[issue]()}</p>
      </section>
      <details class="srcSlots"><summary>${tr(`查看本页全部 ${current.rows} 行`,`Inspect all ${current.rows} rows`)}${icon("select",16)}</summary>
        <p class="srcNote">${tr("左侧是页面行和订单号，右侧是金额来源。来源位置按取回顺序从 1 计，null 表示无法确认。","Each screen row links to its price source. Slots count from 1 in load order. A null slot means the source is unknown.")}</p>
        <div class="srcRecord"><code>source_slots = [${current.source_slots.map(i=>i??'null').join(', ')}]</code></div>
        <ol>${rows.map(r=>`<li data-source-slot="${r.source??''}"><button ${rowButton(r.slot)}>
          <span>${rowTitle(r.slot)} · ${order(r.label)}</span><b class="${r.status}">${sourceTitle(r.source)}</b>${icon("forward",15)}</button></li>`).join('')}</ol>
      </details>
    </section>
    <aside class="osPanel srcConditions">
      <h2>${tr("切换渲染条件","Compare renderings")}</h2>
      <p class="srcNote">${tr("采用 Oscar 原生模板，其余条件为本地实验对照。","Uses the installed Oscar template. All changes are local controls.")}</p>
      ${menu("binding",Object.entries(choices).filter(([k])=>current.page===1||k!=='different').map(([k,[name]])=>[k,name]),tr("模板对照","Rendering control"),"srcChoices")}
      <div class="srcOutcome ${current.verdict}" role="status"><b>${verdict[current.verdict]}</b><p>${choices[current.mode][1]}</p></div>
      <dl class="srcStats">${stat(tr('本页行数','Page rows'),current.rows)}${stat(tr('通过','Pass'),current.counts.pass||0)}
        ${stat(tr('不符','Failed'),current.counts.fail||0)}${stat(tr('待核实','Unknown'),current.counts.unknown||0)}</dl>
      <dl class="srcChecks">
        <div><dt>${tr("表格与账本","Table vs ledger")}</dt><dd data-visible="${current.visible_match}">${current.visible_match?tr("一致","Matches"):tr("不一致","Differs")}</dd></div>
        <div><dt>${tr("整页核验","Page check")}</dt><dd>${verdict[current.verdict]}</dd></div>
        <div><dt>SELECT · ${tr("观察前后","Off / on")}</dt><dd>${current.plain_selects} → ${current.observed_selects}</dd></div>
      </dl>
      <button class="osAction" data-open="run">${tr("在本机复现本页","Reproduce this page")}</button>
    </aside></div>
    <section class="osPanel srcLedger" aria-labelledby="ledgerHeading">
      <h2 id="ledgerHeading">${tr("换成公开零售账本，能发现几处错位？","What did the retail ledger show?")}</h2>
      <p class="srcNote">${tr("另用 176 位买家的 926 笔订单。页内共有 7 对同价订单，分布在 6 页。每页只交换第一对的金额来源，6 页表格仍与账本一致，12 个错位金额均被识别。","A separate run covers 926 orders from 176 buyers. Seven equal pairs occur on six pages. Swapping the first eligible pair on each page left six correct-looking tables. The check located all 12 misplaced totals.")}</p>
      <table><thead><tr><th scope="col">${tr("条件","Condition")}</th><th scope="col">${tr("表格一致 / 页","Tables OK")}</th>
        <th scope="col">${tr("行数","Rows")}</th><th scope="col">${tr("定位错位","Located")}</th>
        <th scope="col">${tr("SELECT · 观察前后","SELECTs · Off → on")}</th></tr></thead><tbody>${arms}</tbody></table>
      <p class="srcNote">${tr("三组分别统计。页面与订单各计一次，查询数累计两轮。两侧都保留游标记录。查询数相同不能说明耗时相同。错位由实验注入，未在原生页面发现这类错误。","Each arm is counted separately. Pages and orders count once. SELECTs span two passes with cursor logging on both sides. Equal query counts do not imply equal latency. Swaps were injected only in the controls.")}</p>
      <a href="https://github.com/BryanXu3/RowProbeKit/tree/main/integrations/oscar_page/amounts" target="_blank" rel="noreferrer">${tr("选择规则与复现脚本","Selection rules and scripts")} ↗</a>
    </section>`;
}

// Only the coverage branch has these options. Retain the original row links verbatim.
function oscarCoverageOptions(model){
  return {study:["rows","coverage"],model:["permutation","reuse"],loss:["none","one"],
    scope:["group","first","all"],pattern:model==="reuse"?["borrow","single","both"]:["single","both"]};
}
function readOscarCoverage(state,q){
  const options=oscarCoverageOptions(q.get("model"));
  for(const [key,choices] of Object.entries(options)){
    state[key]=choices.includes(q.get(key))?q.get(key):choices[0];
  }
}
function writeOscarCoverage(state,q){
  for(const [key,choices] of Object.entries(oscarCoverageOptions(state.model))){
    if(state[key]!==choices[0])q.set(key,state[key]);
  }
}
function changeOscarCoverage(button,state){
  const {os:key,val}=button.dataset,options=oscarCoverageOptions(state.model);
  if(!Object.hasOwn(options,key))return false;
  if(!options[key].includes(val)||state[key]===val)return true;
  if(key==="study")pushCurrentRoute();
  if(key==="model")state.pattern=oscarCoverageOptions(val).pattern[0];
  state[key]=val;
  render(`[data-os="${key}"][data-val="${val}"]`);
  return true;
}
function oscarCoverageCommands(){
  const path="integrations/oscar_page/amounts/";
  return [
    [tr("独立复算","Audit"),tr("仅用标准库穷举两种模型各 16,384 种选行方案，核对每个预算的上限。","Enumerate 16,384 monitoring sets per model using the standard library. Check the best result at every budget."),
      "python -ISB "+path+"coverage_audit.py --check"],
    [tr("模板重放","Oscar replay"),tr("重放 181 个原页和 30 个变体，再从模板记录中逐条移除金额事件。","Render 181 native pages and 30 controls, then remove recorded price events one at a time."),
      "python -IB "+path+"coverage_study.py --check"]
  ];
}

function oscarCoverageExample(state,menu){
  // An invented page, unrelated to any buyer. Ground truth stays separate from the visible evidence.
  const {scope,pattern,loss,model}=state, letters="ABCD";
  const mapping={borrow:"ABCC",single:"ABDC",both:"BADC"}[pattern];
  const watched={first:"A",group:"AC",all:letters}[scope];
  const wrong=[...watched].filter(k=>mapping[letters.indexOf(k)]!==k);
  const lost=loss==="one"?(wrong[0]||watched[0]):null;
  const found=wrong.filter(k=>k!==lost);
  const choices={borrow:tr("D 借用 C","D borrows C"),single:tr("交换 C、D","Swap C/D"),both:tr("两对都换","Swap both")};
  const rows=[...letters].map((k,i)=>{
    const src=mapping[i],changed=src!==k;
    const status=!watched.includes(k)?"skipped":k===lost?"lost":changed?"wrong":"ok";
    const mark={
      skipped:tr("未查","Unchecked"),lost:tr("未知","Unknown"),
      wrong:tr(`取错 · ${src}`,`Wrong · ${src}`),ok:tr(`符合 · ${src}`,`OK · ${src}`)
    };
    return `<tr data-evidence="${status}"><th scope="row">${k} <span>£${i<2?"10":"20"}</span></th>
      <td data-changed="${changed}">${src}</td><td>${mark[status]}</td></tr>`;
  }).join("");
  const result=found.length?tr(`发现错位 · ${found.join("、")}`,`Mismatch · ${found.join(", ")}`):
    lost?tr("证据不足","Unknown"):tr("未发现错位","No mismatch observed");
  const why=lost?tr(`${lost} 行丢失了金额记录，来源未知。${found.length?"其余证据仍能确认有错。":"剩余证据无法证明这一页正确。"}`,
    `Row ${lost} lost its event. Its source stays unknown. ${found.length?"Another row still proves a mismatch.":"The remaining checks cannot clear this page."}`):
    found.length?tr("只有核对到来源不同的行才能直接定位。金额一栏始终不变。","Only checked rows with a different source are located. The visible prices never change."):
    tr("取错金额的行都没有被查到。只看已查行，这一页与正确页面无法区分。","Every wrong cell is outside the plan. The checked rows look exactly as they would on a correct page.");
  return `<section class="osPanel covExample" aria-labelledby="covExampleTitle">
    <h2 id="covExampleTitle">${tr("试一张合成订单页","Try a synthetic page")}</h2>
    <p class="srcNote">${tr("A、B 同价，C、D 同价。中列揭示实验安排，右列只用所选证据。","A and B share a price, as do C and D. Compare the injected sources with what the checks can see.")}</p>
    ${menu("pattern",oscarCoverageOptions(model).pattern.map(key=>[key,choices[key]]),tr("注入的错位","Injected fault"),"covPattern")}
    <table aria-label="${tr("合成错位与实际可查证据","Injected sources and available evidence")}">
      <thead><tr><th scope="col">${tr("页面显示","Display")}</th><th scope="col">${tr("注入来源","Injected")}</th><th scope="col">${tr("核验结果","Evidence")}</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <div class="srcOutcome ${found.length?"fail":"unknown"}" role="status">
      <b>${result}</b><p>${why}</p>
    </div>
  </section>`;
}

function showOscarCoverage(data,state,menu){
  const {model,loss,scope}=state, study=data.models[model], reuse=model==="reuse", missing=loss==="one";
  const selected=study.plans[scope], total=study.variants, score=missing?selected.robust:selected.detected;
  const curve=missing?study.best_after_loss:study.best, best=curve[selected.rows];
  const minimum=curve.indexOf(total), proof=data.replay;
  const planNames={first:tr("每页首对查一行","First pair · one"),group:tr("每对查一端","One per pair"),all:tr("同价行全查","Both per pair")};
  const label=tr("同预算最优","Best at this budget");
  const explanation=missing?
    (reuse?tr("单行借用只留下一个错格。丢掉这一条后，即使全查也不能保证发现。","Borrowing can change a single cell. Losing that one event can defeat even a complete check."):
      tr("一次交换至少错两行。两端都查，少一条仍能确认有错，但缺证那行仍未知。","A swap changes at least two rows. Check both to retain proof of a fault after either event is lost. The lost source stays unknown.")):
    (reuse?tr("只要漏查一行，这一行就可以单独借用另一笔同价金额。","Any unchecked row can borrow its partner’s price without changing the checked row."):
      tr("交换会同时改动两端。每对任选一端就能报警，另一端的具体来源仍未直接核实。","A swap changes both ends. Checking either end detects it. The other source has not been directly verified."));
  const cases=reuse?tr("30 种包含 8 种交换，另外 22 种会重复使用来源。","The 30 cases include 8 permutations and 22 mappings with repeated sources."):
    tr("共 8 种。7 种只交换一对，另 1 种在同一页同时交换两对。","Of 8 variants, 7 swap one pair each and 1 swaps two pairs on the same page.");
  const better=missing?
    tr("查完含两对的那一页共 4 行，再查另一页的一整对。若还有名额则任选一行。","Check all four on the two-pair page and both ends of another pair. Any remaining check can go elsewhere."):
    tr("在有两对同价订单的页面每对查一行，剩下四行分给不同页面。","Check one row in each pair on the two-pair page. Spend the other four checks on four separate pages.");
  const scoreLabel=missing?tr("任失一条仍可发现","Guaranteed after one loss"):tr("能发现的错位","Detected variants");
  const note=missing?tr(`${selected.loss_trials} 次逐条删证中，${selected.loss_unknown} 次无法定论。只有任意删一条仍能确认有错，才算可靠发现。`,
      `${selected.loss_unknown} of ${selected.loss_trials} deletions left the decision unknown. A variant counts only if every deletion leaves a mismatch.`):
    tr(`直接定位 ${selected.located_cells} / ${study.wrong_cells} 个错格。发现一处即可报警。`,`${selected.located_cells} of ${study.wrong_cells} wrong cells located directly. One is enough to flag a variant.`);
  const columns=curve.map((v,i)=>`<div data-picked="${i===selected.rows}"><b>${v}</b>
    <i style="height:${Math.max(2,100*v/total)}%"></i><span>${i}</span></div>`).join("");
  return `<div class="covStudy">
    <section class="osPanel covPlan" aria-labelledby="covPlanTitle">
      <div class="osHead"><h2 id="covPlanTitle">${tr("整份账本查哪些行？","Which rows should we check?")}</h2></div>
      <div class="covMenus">
        ${menu("model",[["permutation",tr("只允许交换","Swaps only")],["reuse",tr("允许复用","Allow reuse")]],tr("来源规则","Source rule"))}
        ${menu("loss",[["none",tr("证据完整","Intact")],["one",tr("缺一条","Lose one")]],tr("证据是否完整","Event loss"))}
      </div>
      <p class="srcNote">${cases}</p>
      <div class="covPicks" role="group" aria-label="${tr("整份账本的观察行数","Rows monitored across the ledger")}">
        ${Object.entries(study.plans).map(([key,row])=>`<button type="button" data-os="scope" data-val="${key}" aria-pressed="${key===scope}">
          <b>${row.rows} ${tr("行","rows")}</b><span>${planNames[key]}</span></button>`).join("")}
      </div>
      <div class="covResults" role="status"><div><span>${scoreLabel}</span><b data-coverage-score>${score} <small>/ ${total}</small></b></div>
        <div><span>${label}</span><b data-coverage-best>${best} <small>/ ${total}</small></b></div>
      </div>
      <p class="srcNote covDetails">${note}</p>
      <div class="covConclusion"><b>${minimum<0?tr("全查也可能漏检","Full detection is impossible"):tr(`保证全部发现至少要查 ${minimum} 行`,`Full detection requires at least ${minimum} rows`)}</b>
        <p>${explanation}</p></div>
    </section>
    ${oscarCoverageExample(state,menu)}
    <section class="osPanel covBounds" aria-labelledby="covBudgetTitle">
      <h2 id="covBudgetTitle">${tr("把同样的观察次数用在别处呢？","Could a different allocation do better?")}</h2>
      <p class="srcNote">${tr("横轴是整份账本选定的行数，上方数字是该预算最多能发现的变体数。深色列对应当前预算。","Each bar shows the most variants detectable for that many rows across the ledger. The dark bar marks your budget.")}</p>
      <div class="covChart" role="img" aria-label="${tr("按预算从 0 到 14 行的最优结果","Best scores from 0 to 14 rows")} · ${curve.join(", ")}">${columns}</div>
      <p class="srcNote">${best>score?tr(`重新分配这 ${selected.rows} 行，最多还能多发现 ${best-score} 种。${better}`,
        `Reallocating these ${selected.rows} checks can expose ${best-score} more variants. ${better}`):
        tr("当前方案已达到同预算上限。每个预算独立选行，最优方案不一定沿用前一组观察点。","This plan reaches the budget’s upper bound. Each budget is optimized separately and can select different rows.")}</p>
    </section>
    <section class="osPanel covMethod" aria-labelledby="covMethodTitle">
      <h2 id="covMethodTitle">${tr("怎样核对这些数字？","How were the counts checked?")}</h2>
      <p class="srcNote">${tr(`Oscar 原生模板重放 ${data.ledger.pages} 个原页和 30 个变体，${proof.tables_matching_ledger} 张表均与账本相符。逐次移除 ${proof.single_event_erasures} 条金额事件，每次只有缺证行变为未知。`,
        `Oscar rendered ${data.ledger.pages} native pages and 30 variants. All ${proof.tables_matching_ledger} tables matched the ledger. Each of ${proof.single_event_erasures} single-event deletions left just that row unknown.`)}</p>
      <p class="srcNote">${tr("整页取行凭证始终保留。只对已采集的证据选行，未测采集提速。独立复算检查了全部 16,384 种选行方案。","The page receipt stays intact. Selecting evidence from a full trace measures coverage, not speed. A separate audit checked all 16,384 monitoring sets.")}</p>
      <div class="osBottom"><button class="osAction" data-open="run">${tr("在本机复现","Run locally")}</button>
        <a href="https://github.com/BryanXu3/RowProbeKit/blob/main/integrations/oscar_page/amounts/COVERAGE.md" target="_blank" rel="noreferrer">${tr("实验设计和边界","Methods and limits")} ↗</a></div>
    </section>
  </div>`;
}
