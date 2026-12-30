'use strict';

// Only the self-contained study uses this module. The packaged report never
// imports sample data. Numeric results here come from scripts/render.py.
function createStudio(study, initial) {
  const records = study.pairs;
  const groups = ["normal","same","different","collision"];
  const probes = ["base","other","own"];
  const views = ["lab","history","shop","release","access","report","builder","study"];
  const sequences = createHistory(study.history,initial);
  const shop = createShop(study.shop,initial);
  const desk = createDesk(study.desk,initial);
  const orders = ["AB","CAB","CBA","ABC"];
  const edits = ["B.status","C.status","B.user_id","C.user_id"];
  const start = records.findIndex(p=>p.group==="same" && p.checks.base.result==="delivered");
  let view, active, trial, ordering, edit, command=0;
  function parse(q) {
    view = views.includes(q.get("view")) ? q.get("view") : q.has("case")?"report":"lab";
    const n=records.findIndex(p=>p.id===q.get("pair"));
    active=n>=0 ? n:start;
    trial=probes.includes(q.get("test"))?q.get("test"):"base";
    ordering=orders.includes(q.get("order"))?q.get("order"):"AB";
    edit=ordering!=="AB"&&edits.includes(q.get("edit"))?q.get("edit"):edits[0];
  }
  parse(initial);

  const names = () => [
    tr("实验台","Lab"),tr("连续调用","Sequences"),tr("订单实测","Retail"),tr("发布复核","Release"),tr("权限清单","Grants"),tr("回归报告","Reports"),tr("生成测试","Builder"),tr("研究方法","Study")
  ];
  const scenarios = () => [
    tr("正确查询","Valid lookup"),tr("同值错选","Same value"),
    tr("异值错选","Different values"),tr("索引冲突","Status collision")
  ];
  const policies = () => [
    tr("按订单与用户查询","Select by owner and order"),
    tr("只取最后插入的一行","Select the last inserted row"),
    tr("只取最后插入的一行","Select the last inserted row"),
    tr("按状态匹配，取最后一行","Select the last match by status")
  ];
  const labels = () => [tr("原始数据","Original"),tr("只改乙","Edit Bo"),tr("只改甲","Edit Ava")];
  const methods = () => [
    tr("单次快照","One snapshot"),tr("分别改动两行","Paired changes"),tr("再核对选中行","Include row IDs")
  ];
  const state = s => ({
    cancelled:tr("已取消","Cancelled"),delivered:tr("已送达","Delivered"),
    pending:tr("待处理","Pending"),processed:tr("已处理","Processed")
  })[s];
  const person = n => n ? tr("乙","Bo") : tr("甲","Ava");
  const localIcon = (name,size=18) => {
    const path = {
      lab:"M9 3h6m-5 0v6L4 19q-1 2 2 2h12q3 0 2-2L14 9V3M7.8 13h8.4M10 17h.1",
      chart:"M3 4v16h18M8 16v-4m5 4V6m5 10V9",
      terminal:"M4 5h16v14H4zM7 9l3 3-3 3m6 0h4",
      north:"M6 18 18 6M7 6h11v11",
      arrow:"M5 12h14m-6-6 6 6-6 6",
      package:"m12 3 9 5-9 5-9-5 9-5ZM3 8v9l9 5 9-5V8M12 13v9M7.5 5.5l9 5v3.7",
      copy:"M8 8h12v13H8zM5 16H3V3h12v2",
      link:"M10.5 13.5a4 4 0 0 0 6 .5l4-4a4.4 4.4 0 0 0-6-6l-2 2M13.5 10.5a4 4 0 0 0-6-.5l-4 4a4.4 4.4 0 0 0 6 6l2-2",
      rows:"M3 4h18v6H3zM3 14h18v6H3zM7 7h.01M7 17h.01",
      swap:"m15 5 4 4H4m5 10-4-4h15",
      expand:"M4 10V4h6m4 16h6v-6m0-4V4h-6M4 14v6h6",
      folder:"M3 5h6l3 3h9v12H3zM3 11h18",
    };
    return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round"><path d="${path[name]}"/></svg>`;
  };

  const builder=createBuilder(study.builder,localIcon);
  const keys=createKeyLab(study.keyLab,initial,localIcon);

  function header() {
    const tab = (name,n) => `<button data-view="${views[n]}" aria-current="${view===views[n]?'page':'false'}">${name}</button>`;
    return `<header class="mast"><div class="wrap mastrow">
      <button data-home class="brand" aria-label="RowProbeKit · ${names()[0]}">${logo}<span>RowProbe<span>Kit</span></span></button>
      <nav class="tabs" aria-label="${tr('主导航','Main navigation')}">${names().map(tab).join('')}</nav>
      <div class="mastActions">
        ${view==='report'?`<button id="guide" class="navbtn" aria-label="${tr('使用说明','Guide')}">${icon('book')}<span>${tr('使用说明','Guide')}</span></button>`:""}
        <button id="lang" class="navbtn" lang="${en?'zh-CN':'en'}">${tr('EN','中文')}</button>
        ${view==='report'?`<button id="export" class="navbtn heavy" aria-label="${tr('导出报告 JSON','Export JSON')}">${icon('download')}<span>${tr('导出报告','Export JSON')}</span></button>`:
         `<button class="navbtn heavy run" data-open="run">${localIcon('terminal')}${tr('本地运行','Quickstart')}</button>`}
      </div></div></header>`;
  }

  function params(q) {
    q.set("view",view);
    if(view==="history")sequences.params(q);
    if(view==="shop")shop.params(q);
    if(view==="release")desk.params(q);
    if(view==="builder"||(view==="report"&&gallery.linked("sqlite")))keys.params(q);
    if(view==="lab"){q.set("pair",records[active].id);q.set("test",trial);}
    if(view==="study"){q.set("order",ordering);q.set("edit",edit);fields.params(q);}
  }
  const groupName = p=>scenarios()[groups.indexOf(p.group)];
  function narrative(p) {
    if (p.group==="normal") return tr("两张订单的状态相同。工具同时核对用户和订单编号，看看改变其中一行时，哪位客户的结果会更新。","Two orders share a status. The tool checks both user and order IDs. Edit either record to see whose result changes.");
    if (p.group==="different") return tr("甲和乙的订单状态不同。查询甲却选中了乙，第一次核对就能发现问题。分别改甲和乙，对照返回状态与实际选中的订单。","The order statuses differ. Selecting Bo instead of Ava is visible immediately. Edit either record, then compare the returned status with the order actually selected.");
    if (p.group==="collision") return tr("甲和乙的订单状态相同。工具按状态找最后一行，一旦两条状态不同又会选回甲。每次答案都对，却可能选错人。","The query takes the last row with the requested status. When two statuses diverge it selects Ava again. Every answer looks right, even when the row is wrong.");
    return tr(`甲和乙的订单都是“${state(p.checks.base.result)}”。查询甲时，工具却取了乙的记录。只改乙的状态，看看甲的结果会不会跟着变。`,`Ava and Bo’s orders are both ${state(p.checks.base.result).toLowerCase()}. The tool answers Ava’s request with Bo’s order. Change Bo’s status and watch Ava’s result.`);
  }
  function verdictText(p, s) {
    const different = s.result!==s.values[0];
    if(s.selected===1&&different)return tr("输出已偏离甲的预期。选中行也指向了乙。","The value is wrong for Ava and the selected record belongs to Bo.");
    if(s.selected===1)return tr("返回值符合预期，实际选中的是乙的订单。","The value matches, yet the selected record belongs to Bo.");
    if(p.group==="collision"&&trial!=="base")return tr("改动后状态不再重复，查询碰巧选回了甲。","The collision disappeared. This query now happens to select Ava.");
    if(trial==="own")return tr("只改甲时，结果随甲的状态更新。","Ava’s result tracks the change to her own order.");
    if(trial==="other")return tr("乙的变化没有改变甲的查询结果。","A change to Bo has no effect on Ava’s result.");
    return tr("当前条件下，返回值和选中行都符合预期。","Both the value and the selected row match in this condition.");
  }

  function diagram(p) {
    const s=p.checks[trial], wrong=s.selected!==0, diff=s.result!==s.values[0];
    const seg = probes.map((k,i)=>`<button data-trial="${k}" aria-pressed="${k===trial}">${labels()[i]}</button>`).join("");
    const row = (id,i)=>{
      const updated=s.values[i]!==p.checks.base.values[i];
      const tooltip=updated?tr("原值为 ","Originally ")+state(p.checks.base.values[i]):"";
      return `<div class="record ${updated?'edited':''}" title="${tooltip}">
        <span class="identity person${i}">${person(i)}</span>
        <div class="recordId"><b>${tr(i?'另一位客户':'查询对象',i?'Other':'Buyer')}</b>
        <code>${id}</code></div><strong>${updated?localIcon("swap",14):""}${state(s.values[i])}</strong>
      </div>`;
    };
    const wire = (n) => {
      const path=n?'M0 109H24C53 109 53 73 81 73H120':'M0 37H24C53 37 53 73 81 73H120';
      const focus=n===s.selected;
      return `<path class="${focus?'connected':'silent'}" d="${path}"/>${focus?`<path class="spark" d="${path}"/>`:""}`;
    };
    const answer = (text,good) => `<span class="rowTag ${good?'correct':'incorrect'}">${icon(good?'ok':'cross',14)}${text}</span>`;
    const result=`<div class="resultNode">
      <div>${localIcon('package',16)} ${tr('查询甲','Ask for Ava')}</div>
      <strong>${state(s.result)}</strong>
      <small>${tr('选中了','From')} <code>${p.orders[s.selected]}</code></small></div>`;
    return `<section class="simulator" aria-label="${tr('订单回放','Order replay')}">
      <div class="simHead">
        <div class="simTitle"><span>${localIcon("rows",17)}</span><b>${groupName(p)}</b><code>${p.id}</code></div>
        <div class="flex">
          <button class="readQuery" data-open="trace" aria-haspopup="dialog">${icon("file",14)}${tr("看查询","Query")}</button>
          <button class="square" data-move="-1" aria-label="${tr('前一对订单','Previous pair')}">${icon('back')}</button>
          <button class="square" data-move="1" aria-label="${tr('后一对订单','Next pair')}">${icon('forward')}</button>
        </div>
      </div>
      <div class="stage ${wrong?'crossed':'straight'}">
        <div class="simSwitch" role="group" aria-label="${tr('变更条件','Record change')}">${seg}</div>
        <div class="plot"><div class="recordStack">${p.orders.map(row).join("")}</div>
          <div class="routes"><svg aria-hidden="true" viewBox="0 0 120 146" preserveAspectRatio="none">${wire(1-s.selected)}${wire(s.selected)}</svg>
          <i class="pin">${icon('branch',16)}</i></div>
          ${result}
        </div>
        <div class="traceKey">
          ${answer(diff?tr('值不符','Value differs'):tr("值符合预期","Value matches"),!diff)}
          ${answer(wrong?tr('选错订单','Wrong row'):tr('订单正确','Right row'),!wrong)}
        </div>
      </div>
      <div class="diagnosis" role="status"><span>${icon("info",17)}</span>${verdictText(p,s)}</div>
    </section>`;
  }

  function comparison() {
    const data=records.filter(p=>p.group!=="normal").sort((a,b)=>["different","same","collision"].indexOf(a.group)-["different","same","collision"].indexOf(b.group));
    const method = (name,i)=> {
      const total=data.filter(p=>p.detected[i]).length;
      return `<div class="strip">
        <div class="methodName">${name}</div>
        <div class="blocks">${data.map(p=>{
          const detected=p.detected[i];
          const label=`${name} · ${p.id} · ${groupName(p)} · ${detected?tr("发现","Detected"):tr("漏过","Missed")}`;
          return `<button data-pair="${p.id}" data-band="${i}" aria-label="${label}" title="${label}" aria-pressed="${p===records[active]}" class="block ${detected?'found':'miss'}"></button>`;
        }).join("")}</div>
        <span class="numeral"><b>${total}</b> / ${data.length}</span>
      </div>`;
    };
    return `<section class="breakdown">
      <div class="chartText">
        <h2>${tr("哪些检查能发现错选？","Which checks catch the mix-up?")}</h2>
        <p>${tr("每格代表一对发生过错选的订单。点选任意一格，回放对应的查询。另有 4 对正常样本，三种方法均无误报。","Each mark is a pair with an injected error. Select one to replay it. All three methods also passed the four clean controls.")}</p>
        <div class="chartLinks"><button class="linkbtn" data-view="study">${tr("查看实验与局限","Design and limits")} ${localIcon("arrow",16)}</button>
          <button class="linkbtn" data-start-query>${tr("试用 SQLite 验证","Try SQLite")} ${localIcon("north",15)}</button></div>
      </div>
      <div class="chart">
        <div class="chartKeys"><span>${tr('检出的错选','Detected errors')}</span><i></i> ${tr("检出","Detected")}<i class="mute"></i> ${tr("漏过","Missed")}</div>
        ${methods().map(method).join("")}
        <div class="strip categories"><span></span><div>${[2,1,3].map(n=>`<button data-sample="${groups[n]}">${scenarios()[n]}</button>`).join("")}</div><span></span></div>
      </div>
    </section>`;
  }

  function lab() {
    const current=records[active];
    const next=trial==="base"?"other":trial==="other"?"own":"base";
    document.title=tr("RowProbeKit · 订单实验台","RowProbeKit · Record lab");
    return `<main id="lab" class="wrap studio">
      <section class="feature">
        <div class="featureIntro">
          <div class="flag"><span></span>${tr("记录归属验证","Row-level regression testing")}</div>
          <h1>${tr("答案对了，<br><span>订单查对了吗？</span>","Right answer.<br><span>Right record?</span>")}</h1>
          <p>${narrative(current)}</p>
          <div class="featureBtns">
            <button class="solid" data-trial="${next}">${next==="base"?tr("恢复原始数据","Reset records"):next==="other"?tr("只改乙的状态","Edit Bo’s status"):tr("只改甲的状态","Edit Ava’s status")} ${localIcon(next==="base"?"swap":"arrow",17)}</button>
            <button class="outline" data-lab-report>${tr("查看回归报告","View report")} ${localIcon("north",16)}</button>${gallery.hasLocal()?`<span class="labFileNote">${icon("file",14)}${tr("已保留打开的本地报告","Your local report stays open")}</span>`:""}
          </div>
          <div class="labReplays">
          <a class="snapshotShortcut" href="integrations/odoo_snapshots/index.html#lang=${en?"en":"zh"}&case=mixed">${localIcon("rows",16)}${tr("报价只有四件，怎么导出了五件？","How did four units become five?")}${localIcon("arrow",15)}</a>
          <a class="allocShortcut" href="integrations/odoo_allocations/index.html#lang=${en?"en":"zh"}&case=swap">${localIcon("rows",16)}${tr("总额对了，费用分对了吗？","Did each team get the right share?")}${localIcon("arrow",15)}</a>
          <a class="salesShortcut" href="integrations/odoo_sales/index.html#lang=${en?"en":"zh"}&case=mix&mode=kept&page=1&row=Q01&slot=3">${localIcon("rows",16)}${tr("报价没变，第三行来自哪张单？","Which quotation supplied line 3?")}${localIcon("arrow",15)}</a>
          <a class="ledgerShortcut" href="#view=shop&page=reads&surface=cache&study=ledger&key=row&change=restore&signal=advanced${en?"&lang=en":""}">${localIcon("rows",16)}${tr("改回原价后，缓存还是最新的吗？","Try a price change that was reversed")}${localIcon("arrow",15)}</a>
          </div>
        </div>
        ${diagram(current)}
      </section>
      ${comparison()}
      <section class="labNotes"><span>${localIcon("lab",17)}</span>
      <p>${tr("数据来自 τ-bench 公开零售样例，错误由本地 SQL 人为引入。这里只验证给定条件下的行为，不能据此推断线上检出率。","The τ-bench retail fixtures are public. Faults were deliberately introduced in our SQL. Results do not estimate detection rates in production.")}</p>
      <button class="linkbtn" data-open="source">${tr("数据来源","Provenance")} ${localIcon("link",15)}</button></section>
    </main>`;
  }

  const note = (name,n) => `<div class="noteNumber">${idx(n)} <i></i> ${name}</div>`;
  const fields=createFieldStudy(study.fields,initial,localIcon,note);
  const segButton = (type,k,label,selected) => `<button data-${type}="${k}" aria-pressed="${String(k)===String(selected)}">${label}</button>`;
  function catalog() {
    const groupRow = (g,i) => {
      const pair=records.filter(p=>p.group===g);
      return `<div class="sampleGroup">
        <div><b>${scenarios()[i]}</b><small>${policies()[i]}</small></div>
        <div class="samplePicks">${pair.map(p=>`<button data-pair="${p.id}" aria-label="${p.id} · ${state(p.checks.base.values[0])}">
           <code>${p.id}</code><span>${state(p.checks.base.values[0])}</span>${localIcon("north",14)}</button>`).join('')}</div>
      </div>`;
    };
    return `<section class="paperPart">
      <div class="paperIntro">${note(tr("取样","Fixtures"),0)}
      <h2>${tr("16 对订单，32 位不同用户","16 pairs, 32 distinct customers")}</h2>
      <p>${tr("在 1,000 张公开样例订单中双向核对用户与订单。按四种状态、四种情形各取一对，再替换所有编号。每对订单分别运行三个条件，每个条件重复两轮。","We cross-checked ownership in 1,000 public fixture orders. Four statuses crossed with four scenarios give 16 pairs. IDs are replaced. We run each of three conditions twice per build.")}</p>
      <button class="linkbtn" data-open="source">${tr("核对数据与许可","Source and license")} ${localIcon('link',15)}</button></div>
      <div class="sampleTable">${groups.map(groupRow).join("")}</div>
    </section>`;
  }
  function counter() {
    const result=study.conditions.find(c=>c.order===ordering&&c.edit===edit);
    const counts=result.detected;
    const e=edits.indexOf(edit);
    const explain=ordering==="CBA"?tr("甲恰好排在最后。即使查询写错，也能碰巧选对。没有实际错选，检出比例没有分母。","The target comes last, so the faulty queries happen to select it. There are no observed mistakes and no detection rate."):
      ordering==="ABC"?tr("丙和甲的状态相同，丙又排在最后。所有错选都被相同的状态掩盖，单次快照无法区分。","The last row, C, has the same status as the target. Every wrong selection looks correct in a single snapshot."):
      tr("乙排在最后。原本就状态不同的四对会在第一次查询时暴露，另外八对的首次返回值与预期相同。","B comes last. Four pairs give visibly different answers on the first call. The other eight hide the wrong row.");
    const editLabels = [tr("乙的状态","B’s status"),tr("丙的状态","C’s status"),tr("乙的用户编号","B’s user ID"),tr("丙的用户编号","C’s user ID")];
    const editName=tr(["乙的状态","丙的状态","乙的用户编号","丙的用户编号"][e],editLabels[e]);
    const perspective=tr(
      `只改${editName}时，有 ${result.other_changed} 对错选的输出随之变化。完整检查还会改甲，因此只靠这一项没有发现的错误，仍可能被另一项发现。`,
      `Changing only ${editName} affects ${result.other_changed} wrong cases. The full check also edits A, so it can catch mistakes that this single edit misses.`
    );
    const row = (method,i) => {
      const value=counts[["snapshot","output","source"][i]];
      return `<div><span>${method}</span><b>${result.wrong_base ? `${value} <em>/ ${result.wrong_base}</em>`:"—"}</b></div>`;
    };
    return `<section class="paperPart orderStudy">
      <div class="paperIntro">${note(tr("敏感性实验","Sensitivity"),1)}
      <h2>${tr("把目标订单移到最后，<br>再试一次。","Move the target to the end. Try again.")}</h2>
      <p>${tr("甲为 A，乙为 B，补入的丙为 C。丙取自同一批样例，状态与甲相同。切换插入顺序和改动字段，观察相同的查询代码还能暴露多少次错选。","A is the target and B the other customer. C is another order in the same fixture with the target’s status. Change the insertion order or the edited field. The query implementations stay fixed.")}</p>
      <p>${tr("这 13 种条件反复使用同一批样本，不能相加。","All 13 conditions reuse the same pairs. Their counts cannot be pooled.")}</p>
      </div>
      <div class="rerun">
        <div class="selector"><b>${tr("插入顺序","Order")}</b><div class="simSwitch" role="group" aria-label="${tr('插入顺序','Insertion order')}">${orders.map(k=>segButton("order",k,k,ordering)).join("")}</div></div>
        <div class="selector"><b>${tr("只改一处","Edit")}</b><div class="simSwitch" role="group" aria-label="${tr('编辑字段','Field change')}">${edits.slice(0,ordering==='AB'?1:4).map((k,i)=>segButton("edit",k,editLabels[i],edit)).join("")}</div></div>
        <div class="actuals" role="status">
          <h3>${tr(`12 对使用错误查询的样本中，${result.wrong_base} 对实际选错。`,`Of 12 faulty-query pairs, ${result.wrong_base} selected the wrong row.`)}</h3>
          <div class="rate">${methods().map(row).join("")}</div>
          <p>${explain}</p>
          ${result.wrong_base?`<p>${perspective}</p>`:""}
        </div>
      </div>
    </section>`;
  }
  function permissionStudy(){
    const p=study.permissions;
    const [original,basic,extended]=p.budget;
    const stages=[tr("只看初始","Initial"),tr("加记录改动","Add edits"),tr("再测审核失权","Add revocation")];
    const line=(v,i)=>`<div class="permitStage">
      <span>${stages[i]}</span>
      <div aria-hidden="true">${Array.from({length:8},(_,j)=>`<i class="${j<v?'caught':''}"></i>`).join("")}</div>
      <b>${v} / 8</b></div>`;
    return `<section class="paperPart permissionStudy">
      <div class="paperIntro">${note(tr("另一项实验 · 权限预览","Separate study · Grants"),3)}
        <h2>${tr("没看过候选代码，能发现几种错误？","What did the first test plan miss?")}</h2>
        <p>${tr("用例和候选函数由同系列模型依据同一份规则分别生成，固定后再比对。","Cases and functions were generated separately by the same model family from one policy and frozen before scoring.")}</p>
        <p>${tr("分母为 8 个错误版本，另有 2 个正确对照。与上面的订单样本分开统计。","Eight faulty versions and two valid controls. These are separate from the order pairs above.")}</p>
        ${imported?"":`<button class="outline" data-grant-example>${tr("看跨行拼接案例","Inspect pooled grants")} ${localIcon("north",16)}</button>`}
      </div>
      <div class="rerun permitStudyBox">
        <div class="permitHead"><h3>${tr("首轮检出的错误版本","Faults identified on the first plan")}</h3><small>${original} ${tr("种条件","conditions")} <em>·</em> ${p.recorded} ${tr("次调用","calls")}</small></div>
        ${p.initial.map(line).join("")}
        <p>${tr("两个正确版本均通过。漏掉的三个错误涉及字段拼接、操作名大小写，以及在同一角色内把两条不完整的授权拼成一条。","Both valid versions passed. The plan missed collapsed field boundaries, action case folding and the pooling of partial grants within a role.")}</p>
        <details><summary>${tr("看到错误后，又补了哪些检查？","What did we add after seeing the faults?")} ${icon("select",16)}</summary>
          <p>${tr(`新增逐对拆分权限等检查，${basic} 种条件覆盖 ${p.followup[0]}/8。再加入大小写和拼接边界，${extended} 种条件覆盖 ${p.followup[1]}/8。沿用同一批实现，不能把补测成绩当作独立检出率。`,
            `Pairwise splits and other checks caught ${p.followup[0]}/8 across ${basic} conditions. Text variations reached ${p.followup[1]}/8 across ${extended}. These are retrospective regression tests on known faults.`)}</p>
          <pre tabindex="0">PYTHONPATH=src python3 -B -m experiments.entitlements.replay --check
PYTHONPATH=src python3 -B -m experiments.entitlements.followup --check</pre>
        </details>
      </div>
    </section>`;
  }

  function studyPage() {
    document.title=tr("RowProbeKit · 研究方法","RowProbeKit · Study design");
    const limits=[
      [tr("给同样的证据，直接断言也能做到","Direct assertions on the same evidence"),
       tr("直接断言和工具分别在相同条件上得出相同结果。工具的价值是让不同查询共用采集、复测、版本对照和报告逻辑。","Direct assertions and RowProbeKit agree on the same data. The toolkit reuses capture, repeated checks, version comparison and reporting across tools.")],
      [tr("行记录只解释一段路径","Row evidence covers one boundary"),
       tr("错选标签和来源检查都用到了 SQLite 返回的 rowid。12 个检出说明工具用对了这项证据，无法据此推断所有内部读取或最终泄露。","Wrong-row labels and provenance checks both use the SQLite result rowid. Twelve detections show the check uses that signal. They cannot establish all internal reads or downstream disclosure.")],
      [tr("换一种权重，数字就会变","Weighting changes the result"),
       tr("原样本有 8 对取末行、4 对按状态错配。若两类查询各占一半权重，快照、成对改动、加行证据的检出比例分别为 25%、50%、100%。","Eight pairs use the last-row query and four use the status collision. Equal weights for these two query types give 25%, 50% and 100% under the original order.")],
    ];
    return `<main class="wrap studio paper">
      <div class="paperTitle"><div class="flag"><span></span> ${tr("实验记录","Research notes")}</div>
        <h1>${tr("一条查询，三种证据","One lookup, three kinds of evidence")}</h1>
        <p>${tr("先核对返回值，再改变记录，最后核对查询真正选中的订单。","Check the response, change the fixture, then verify the selected row.")}</p>
      </div>
      ${catalog()}${counter()}
      <section class="paperPart"><div class="paperIntro">${note(tr("解释边界","Interpretation"),2)}
        <h2>${tr("结果能说明什么？","What can we conclude?")}</h2>
        <button class="solid" data-reproduce>${localIcon('terminal')}${tr("复现实验","Reproduce")}</button>
      </div>
      <div class="limits">${limits.map(([heading,why])=>`<section><h3>${heading}</h3><p>${why}</p></section>`).join('')}</div>
      </section>
      ${permissionStudy()}${fields.page()}
    </main>`;
  }

  function commands() {
    if(view==="history")return sequences.commands();
    if(view==="shop")return shop.commands();
    if(view==="access")return [[tr("权限差异","Grant diff"),tr("这两份中文样本有两条新增。预期退出 1。","Two new grants. Expect exit 1."),"python3 -B run.py access examples/scope/approved.zh.csv examples/scope/candidate.zh.csv --aliases --out access-review"]];
    if(view==="release"){
      const r=desk.releaseState();
      if(r.local)return [[tr("本地复核","Local review"),tr("请用原契约、两版采集和授权清单复算，替换示例文件名。当前报告没有原始业务值。","Use the original contract, captures and inventories. Replace the example filenames."),"python3 -B run.py review --help"]];
      if(r.pickup)return [[tr("取书查询","Pickup tool"),tr("需安装 mcp==2.1.1。重放同一批进程内调用，在新目录里查看所选版本的复核文件。","Requires mcp==2.1.1. Replay the in-process calls and save this comparison in a fresh directory."),`PYTHONPATH=src python3 -B -m integrations.pickup_mcp --check --build ${r.pickup} --out pickup-${r.pickup}`],
        [tr("输出简报","Brief"),tr("先运行取书查询。简报使用复核结论作为退出码，复现实验成功时仍可能是 1 或 3。","Run the pickup example first. The brief exits 1 or 3 for a failed or inconclusive review even if replay succeeded."),`python3 -B run.py explain pickup-${r.pickup}/review.json --lang ${tr("zh","en")}`]];
      const key=r.experiment||r.sample;
      return [[tr("运单复核","Dispatch"),tr(`安装 mcp==2.1.1 后运行。此命令重建各组复核并和内置归档对照，关注 ${key}。`,`Requires mcp==2.1.1. Replay and compare all dispatch reviews. Look for ${key}.`),"python3 -B scripts/dispatch_reviews.py --check"],
       [tr("无依赖示例","Standard library"),tr("另一个独立的设备查询示例。候选版多取了另一个仓库的记录，预期退出 1。","Separate equipment demo. The candidate reads an extra warehouse row. Expect exit 1."),"python3 -B examples/recordings.py --out log-demo\npython3 -B run.py replay log-demo/plan.json log-demo/accepted.json log-demo/candidate.json --out log-review"]];
    }
    if(view==="builder"&&keys.sqlite())return keys.queryLab.commands();
    if(view==="builder"&&keys.active())return [[tr("检查样本","Fixture check"),keys.custom()?tr("将所选目标对应的输入保存为 fixture.keys.json。","Save the fixture with the selected target as fixture.keys.json."):keys.scenario()?tr("将下载的样本放在项目根目录。","Save the downloaded fixture to the project root."):tr("示例里有遗漏条件无法区分，预期退出 3。","Blind spots remain. Expect exit 3."),keys.command()]];
    return [
      [tr("回放","Demo"),tr("在源码根目录运行。命令会创建一个新目录，打开里面的 index.html 可切换候选版和修复版。","From the source root, create a fresh directory. Open its index.html to compare the candidate and patched builds."),`python3 -B run.py demo --out rowprobe-demo`],
      [tr("接入查询","Your query"),tr("用模板生成一个自动化用例。把 test_lookup.py 里的 CANDIDATE 改为 by_depot 可以验证它能发现错配。","Generate a unittest. Set CANDIDATE in test_lookup.py to by_depot to confirm the test catches the mistake."),`python3 -B run.py init --out rowprobe-starter
PYTHONPATH=src python3 -B rowprobe-starter/test_lookup.py`],
      [tr("复现实验","Reproduce"),tr("两份结果都在终端显示。第一份是 16 对订单的对照，第二份改变插入顺序和编辑字段。","Print two tables. The first compares the 16 pairs. The second varies insertion order and the field changed."),`PYTHONPATH=src python3 -B experiments/retail/replay.py
PYTHONPATH=src python3 -B experiments/sensitivity/study.py`],
    ];
  }
  function runBody(){
    const options=commands(), item=options[command]||options[0];
    return `<div class="simSwitch" role="group" aria-label="${tr("运行方式","Run modes")}">${options.map(([name],i)=>segButton('command',i,name,command)).join("")}</div>
      <p>${item[1]}</p><pre tabindex="0" id="cmdText">${esc(item[2])}</pre>
      <div class="buttons"><span role="status" id="copyResult"></span><button class="solid" id="copy">${localIcon('copy',16)}${tr("复制命令","Copy commands")}</button></div>`;
  }

  function traceDialog(close) {
    const p=records[active];
    const rows=probes.map((which,i)=>{
      const obs=p.checks[which],wrong=Boolean(obs.selected);
      return `<tr class="${which===trial?"picked":""}"><th scope="row">${labels()[i]}</th>
        <td>${state(obs.values[0])}</td>
        <td class="${obs.result!==obs.values[0]?"errorText":""}">${state(obs.result)}</td>
        <td class="${wrong?"errorText":""}"><code>${p.orders[obs.selected]}</code>${icon(wrong?'cross':'ok',13)}</td></tr>`;
    }).join("");
    const sql=p.sql.replace(" FROM orders"," \nFROM orders").replace(" WHERE"," \nWHERE").replace(" ORDER BY"," \nORDER BY");
    return `<dialog id="trace" class="siteDialog" aria-labelledby="traceTitle">
      <div class="dialogTitle"><h2 id="traceTitle">${groupName(p)} <code>${p.id}</code></h2>${close}</div>
      <p>${tr(`各条件均查询甲的 ${p.request.order_id}。根据 SQLite 返回的 rowid 确认选中行，再把状态交给调用方。`,`Every call requests Ava’s ${p.request.order_id}. We map SQLite’s returned rowid to the selected record before returning only the status.`)}</p>
      <table class="traceTable"><thead><tr><th>${tr("条件","Edit")}</th><th>${tr("预期","Expected")}</th><th>${tr("返回","Output")}</th><th>${tr("选中行","Selected")}</th></tr></thead><tbody>${rows}</tbody></table>
      <h3>${tr("实际查询","Query executed")}</h3>
      <p>${policies()[groups.indexOf(p.group)]} · <code>${p.request.user_id}</code> / <code>${p.request.order_id}</code></p>
      <pre tabindex="0">${esc(sql)}</pre>
      <h3>${tr("单独复算这一对","Reproduce this pair")}</h3>
      <pre tabindex="0" id="pairCmd">PYTHONPATH=src python3 -B experiments/retail/replay.py --pair ${p.id}</pre>
      <div class="buttons"><span role="status" id="pairCopyResult"></span><button id="pairCopy" class="solid">${localIcon("copy",16)}${tr("复制命令","Copy command")}</button></div>
    </dialog>`;
  }

  function dialogs(){
    const close=`<button class="square" data-close aria-label="${tr('关闭','Close')}">${icon('cross')}</button>`;
    const base=`https://github.com/sierra-research/tau2-bench/blob/${study.commit}/`;
    return `${view==="lab"?traceDialog(close):""}<dialog id="run" aria-labelledby="runTitle" class="siteDialog">
      <div class="dialogTitle"><h2 id="runTitle">${tr("在本地运行","Run locally")}</h2>${close}</div>
      <p>${view==="shop"?tr("在项目根目录准备 Python 3.12 专用环境。下列命令适用于 macOS 和 Linux。","Use Python 3.12 in a dedicated environment. Run from the project root on macOS or Linux."):tr("使用 Python 3.11 或更新版本。以下命令适用于 macOS 和 Linux，输出请选新目录或空目录。","Use Python 3.11+ from the source directory on macOS or Linux. Choose a new or empty output folder.")}</p>
      <div id="runBody">${runBody()}</div></dialog>
      <dialog id="source" class="siteDialog" aria-labelledby="sourceTitle">
        <div class="dialogTitle"><h2 id="sourceTitle">${tr("数据来源与改编","Data and adaptation")}</h2>${close}</div>
        <p>${tr("原始样例来自 Sierra Research 发布的 τ-bench 零售数据。保留订单状态，重编码用户与订单编号，去掉其他个人字段。","The original retail fixtures are from Sierra Research’s τ-bench. We preserve statuses, recode IDs and omit personal fields.")}</p>
        <p>${tr("选样、查询、错误和评分由本地实验定义，未运行官方基准。所有图均为本地回放产物，切换条件只读取已计算的结果。","The selection, queries, faults and scoring are our own. This is not an official benchmark run. Controls switch between precomputed local replays.")}</p>
        <p class="sourceLinks"><a href="${base}data/tau2/domains/retail/policy.md" target="_blank" rel="noreferrer">${tr("原始业务规则","Original policy")} ${localIcon('north',14)}</a>
        <a href="${base}LICENSE" target="_blank" rel="noreferrer">${tr("上游许可","Upstream license")} ${localIcon('north',14)}</a></p>
        <pre>Git · ${study.commit}
db.json · SHA-256
${study.digest}</pre>
        <details><summary>${tr("查看原许可全文","Read the original license")} ${icon('select',15)}</summary><pre>${esc(study.license)}</pre></details>
      </dialog>`;
  }
  const body = ()=>view==="shop"?shop.page()+dialogs():view==="history"?sequences.page()+dialogs():["access","release"].includes(view)?desk.page(view)+dialogs():`${view==="lab"?lab():view==="builder"?(keys.active()?keys.page(!desk.releaseState().local):builder.page(keys.modes())):studyPage()}<footer class="wrap siteFoot">
    <span>RowProbeKit <code>v${study.version}</code></span>
    <a class="snapshotRoute" href="integrations/odoo_snapshots/index.html#lang=${en?"en":"zh"}&case=mixed">${tr("报价版本","Quote editions")} ${icon("next",13)}</a>
    <a class="allocRoute" href="integrations/odoo_allocations/index.html#lang=${en?"en":"zh"}&case=swap">${tr("费用分摊","Cost allocation")} ${icon("next",13)}</a>
    <a class="salesRoute" href="integrations/odoo_sales/index.html#lang=${en?"en":"zh"}&case=mix&mode=kept&page=1&row=Q01&slot=3">${tr("Odoo 报价明细","Odoo quotation lines")} ${icon("next",13)}</a>
    <a href="project-docs/index.html#overview">${tr("项目手册","Guide (中文)")} ${icon("next",13)}</a>
    <span>${view==="builder"?tr("本地生成","Generated locally")+" <em>·</em> Python + unittest":tr("本地回放","Local replay")+" <em>·</em> Python + SQLite"}</span>
  </footer>${dialogs()}`;
  async function copy(pair=false){
    const elem=document.getElementById(pair?"pairCmd":"cmdText");
    const status=document.getElementById(pair?"pairCopyResult":"copyResult");
    try{
      await navigator.clipboard.writeText(elem.textContent);
      status.textContent=tr("已复制","Copied");
    }catch{
      const range=document.createRange();
      range.selectNodeContents(elem);
      const selection=window.getSelection();
      selection.removeAllRanges();selection.addRange(range);
      status.textContent=tr("已选中，请按 ⌘C 或 Ctrl+C","Selected. Press ⌘C or Ctrl+C.");
    }
  }
  function openView(dest,focus){
    if(view!==dest) {
      pushCurrentRoute();
    }
    view=dest;
    menu=false;
    render(focus||`.tabs [data-view="${view}"]`);
    window.scrollTo({top:0});
  }
  function handle(b){
    if(view==="history"&&sequences.handle(b))return true;
    if(view==="shop"&&shop.handle(b))return true;
    if(view==="builder"&&(keys.handle(b)||builder.handle(b)))return true;
    if((view==="release"||view==="access")&&desk.handle(b))return true;
    const d=b.dataset;
    if(view==="study"&&fields.handle(d))return true;
    if(d.tenantReport!=null){
      gallery.openLinked("tenant-first","order-02","base");
      openView("report","#detail");
    }else if(d.studyDemo){
      keys.studyDemo(d.studyDemo);
      openView("builder",".qChoose [aria-pressed=true]");
    }else if(d.pickupReview&&desk.openPickup(d.pickupReview)){
      openView("release",`[data-rv-pickup="${d.pickupReview}"]`);
    }else if(d.returnSqlite){
      keys.openPickup(d.returnSqlite);
      openView("builder",".qChoose [aria-pressed=true]");
    }else if(d.startQuery!=null){
      keys.open(2);
      openView("builder",".keyModes [data-design=sqlite]");
    }else if(d.queryReport!=null&&keys.queryLab.report()){
      gallery.openLinked("sqlite","lookup",keys.queryLab.focus());
      openView("report","[data-return-query]");
    }else if(d.returnQuery!=null||(gallery.linked("sqlite")&&d.view==="builder")){
      gallery.leaveLinked();
      openView("builder","[data-query-report]");
    }else if(d.labReport!=null){
      gallery.openLinked("retail",records[active].id,trial);
      openView("report","[data-return-lab]");
    }else if(d.returnLab!=null||(gallery.linked("retail")&&(d.view==="lab"||d.home!=null))){
      active=records.findIndex(p=>p.id===selected);
      trial=probe;
      gallery.leaveLinked();
      openView("lab",`.simSwitch [data-trial="${trial}"]`);
    }else if(d.grantExample!=null&&!imported){
      gallery.load(new URLSearchParams("sample=roles-merged"));
      selected=probe="";example=false;filter="all";build=0;
      openView("report");
    }else if(d.view||d.home!=null){
      if(d.home!=null){active=start;trial="base";}
      openView(d.view||"lab");
    }else if(d.open||d.reproduce!=null){
      if(d.reproduce!=null||d.open==="run"){
        command=d.reproduce!=null?2:0;
        document.getElementById("runBody").innerHTML=runBody();
      }
      document.getElementById(d.open||'run').showModal();
    }else if(d.close!=null)b.closest("dialog").close();
    else if(d.command!=null){
      command=Number(d.command);
      document.getElementById("runBody").innerHTML=runBody();
      document.querySelector(`[data-command="${command}"]`).focus();
    }else if(b.id==="copy"||b.id==="pairCopy")copy(b.id==="pairCopy");
    else if(d.move){
      active=(active+Number(d.move)+records.length)%records.length;
      trial="base";
      render(`[data-move="${d.move}"]`);
    }else if(d.pair||d.sample){
      const target=d.pair?records.findIndex(p=>p.id===d.pair):records.findIndex(p=>p.group===d.sample&&p.checks.base.values[0]==="delivered");
      if(target<0)return true;
      active=target;
      trial=d.band==="1"&&records[active].group==="same"?"other":"base";
      openView("lab",`.simSwitch [data-trial="${trial}"]`);
    }else if(d.trial){
      trial=d.trial;
      render(b.closest(".featureBtns")?".featureBtns .solid":`.simSwitch [data-trial="${trial}"]`);
      if(b.closest(".featureBtns") && matchMedia("(max-width: 900px)").matches) {
        document.querySelector(".simulator").scrollIntoView({block:"nearest"});
      }
    }else if(d.order||d.edit){
      ordering=d.order||ordering;
      edit=ordering==="AB"?edits[0]:d.edit||edit;
      render(d.order?`[data-order="${ordering}"]`:`[data-edit="${edit}"]`);
    }else return false;
    return true;
  }
  function bind(){
    builder.bind();desk.bind();keys.bind();sequences.bind();
    app.addEventListener('click',e=>{
      if(!e.target.matches('dialog.siteDialog'))return;
      const r=e.target.getBoundingClientRect();
      if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close();
    });
    addEventListener("popstate",()=>{
      const q=new URLSearchParams(location.hash.slice(1));
      parse(q);keys.parse(q);fields.parse(q);
      if(view==="history")sequences.parse(q);
      if(view==="shop")shop.parse(q);
      if(view==="release")desk.parse(q);
      if(view==="report"&&!imported){
        gallery.load(q);
        example=!gallery.report();
      }
      en=q.get("lang")==="en";
      build=example&&q.get("build")==="fixed"?1:0;
      selected=q.get("case")||"";
      probe=q.get("probe")||"";
      filter="all";menu=false;
      render();
    });
  }
  function openHistory(inspected){
    sequences.openLocal(inspected);
    openView("history","#hxTitle");
  }
  return {header,body,bind,openHistory,params,queryLab:keys.queryLab,report:()=>view==="report",handle,dialogs};
}
