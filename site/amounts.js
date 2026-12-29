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

function showOscarSources({synthetic,aggregate},state,menu){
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
