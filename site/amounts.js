'use strict';

// The interactive rows belong to the 22-order synthetic fixture only.
// The separate ledger check deliberately retains counts without buyer or order keys.
function showOscarSources({synthetic,aggregate},state,menu){
  const current=synthetic.rows.find(r=>String(r.page)===state.sheet&&r.mode===state.binding);
  const choices={
    native:[tr("原生页面","Native page"),tr("订单编号、金额和币种都能绑定到本页对应的同一个对象。","The label, amount and currency resolve to the same loaded order in every row.")],
    exchange:[tr("同价交换","Equal swap"),tr("前两行仍各显示 £42。编号和链接也没变，但两个金额对象正好互换，单看页面会漏掉。","Both totals still show £42. Order labels and links also agree with the ledger. The template used the other order for each price.")],
    reorder:[tr("整行调序","Move rows"),tr("前两行连同订单编号一起移动。每行内部的金额来源仍匹配该订单，列表顺序已经变了。","Labels moved with their prices. Each row keeps its own total, but the list no longer follows the expected order.")],
    detached:[tr("同号副本","Copied order"),tr("第一行使用了同号同价的副本。观察器没有证据把它认作数据库本次交付的原对象。","The first row uses a copy with the same number and price. Its identity cannot be tied to the loaded instance.")],
    input_only:[tr("金额替换","Filter input"),tr("第一行价格过滤器收到的金额与所选对象的原始金额对象不一致。仅凭数值相等无法核实来源。","The first currency filter took a different amount object. The numeric value alone cannot establish its source.")],
    missing_event:[tr("漏记一次","Lost event"),tr("第一行缺少模板事件。这行留待核实，其他证据完整的行仍可独立判断。","One template event is absent. The first row remains unresolved. Other rows retain their evidence.")],
    missing_receipt:[tr("缺少取行记录","Missing rows"),tr("本页没有可信的取行凭证，整页的来源都无法确认。","Without the cursor receipt, the observer cannot confirm any of the displayed sources.")],
    different:[tr("借用异价单","Different total"),tr("第一行借用了第三行的 £57。编号没变，金额和来源都已经改变。","The first row uses £57 from order three. The label remained unchanged while both the amount and the source changed.")]
  };
  const verdict={pass:tr("核对通过","Matched"),fail:tr("发现偏差","Mismatch"),unknown:tr("证据不足","Unknown")};
  const first=20*(current.page-1);
  const order=slot=>'R'+String(first+slot).padStart(3,"0");
  const visible=i=>current.mode==='reorder'&&i<3?3-i:i;
  const amount=slot=>first+slot===3?'£57.00':'£42.00';
  const sourceTitle=i=>i===null?tr("待核实","Unknown"):order(i);
  const sample=current.source_slots.slice(0,current.mode==='different'?3:2);
  const rowClass=(i,s)=>s===null?'unknown':s!==i?'fail':'pass';
  const h=sample.length*66;
  const lines=sample.map((s,k)=>{
    const y=33+k*66,other=s?33+(s-1)*66:y;
    const path=s?`M0 ${other} C49 ${other} 51 ${y} 100 ${y}`:`M65 ${y} H100`;
    return `<path d="${path}" class="${rowClass(k+1,s)}" vector-effect="non-scaling-stroke"/>`;
  }).join("");
  const excerpt=sample.map((s,k)=>`<div class="sourceBox ${rowClass(k+1,s)}" data-slot="${k+1}" data-origin="${s??''}">
    <span>${order(visible(k+1))}</span><b>${amount(s??k+1)}</b><small>${tr('金额来自','Source')} ${sourceTitle(s)}</small></div>`).join("");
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
      <div class="osHead"><h2>${tr("从取回订单到显示金额","From loaded order to price")}</h2>
        ${menu("sheet",[["1",tr("第 1 页","Page 1")],["2",tr("第 2 页","Page 2")]],tr("选择模拟页面","Test page"))}</div>
      <p class="srcNote">${tr("22 笔合成订单，每页最多 20 笔。","22 synthetic orders, up to 20 per page.")}
        ${current.page===1?tr(`图中展示前 ${sample.length} 行。`,`Showing the first ${sample.length} rows.`):tr("图中展示第 21、22 笔。","Showing orders 21 and 22.")}</p>
      <div class="srcDiagram">
        <div class="srcCap"><b>${tr("数据库对象","Loaded object")}</b><b>${tr("模板输出","Rendered row")}</b></div>
        <div class="srcFlows">
          <div>${sample.map((_,i)=>`<div class="sourceBox left"><span>${order(i+1)}</span><b>${amount(i+1)}</b></div>`).join("")}</div>
          <svg aria-hidden="true" preserveAspectRatio="none" viewBox="0 0 100 ${h}" style="height:${h}px">${lines}</svg>
          <div>${excerpt}</div>
        </div>
      </div>
      <div class="srcOutcome ${current.verdict}" role="status"><b>${verdict[current.verdict]}</b><p>${choices[current.mode][1]}</p></div>
      <dl class="srcStats">${stat(tr('本页行数','Page rows'),current.rows)}${stat(tr('通过','Pass'),current.counts.pass||0)}
        ${stat(tr('不符','Failed'),current.counts.fail||0)}${stat(tr('待核实','Unknown'),current.counts.unknown||0)}</dl>
      <details class="srcSlots"><summary>${tr("查看本页每行来源","Inspect all source slots")}</summary>
        <ol>${current.source_slots.map((s,k)=>`<li data-source-slot="${s??''}"><span>${tr('第 '+(k+1)+' 行','Row '+(k+1))} · ${order(visible(k+1))}</span><b>${sourceTitle(s)}</b></li>`).join('')}</ol>
      </details>
    </section>
    <aside class="osPanel srcConditions">
      <h2>${tr("替换一次渲染条件","Change one render")}</h2>
      <p class="srcNote">${tr("使用已安装的 Oscar 模板。除原生页面外均为本地测试对照。","Uses the installed Oscar template. All variations are local test controls.")}</p>
      ${menu("binding",Object.entries(choices).filter(([k])=>current.page===1||k!=='different').map(([k,[name]])=>[k,name]),tr("模板对照","Rendering control"),"srcChoices")}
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
