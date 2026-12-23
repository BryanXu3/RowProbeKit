'use strict';

// Narrow fixture walkthroughs. Imported reports never use sample labels.
// Decisions and per-condition findings are always taken from actual replays.
function createGallery(data, query) {
  const tenant=createTenantSample(bundle.study.tenants);
  const groups=[
    {key:"orders", options:[], name:["订单查询","Orders"]},
    {key:"sqlite", options:[], name:["取书查询","SQLite pickup"]},
    {key:"retail", options:[], name:["τ-bench 订单实验","τ-bench retail"]},
    tenant.group,
    {key:"extra-row",options:["outputs","extra-row","reject-all","no-trace","scoped"],
     name:["库存汇总","Stock totals"],title:["库存查询回归报告","Stock lookup review"],
     intro:["只查询北仓的两个货位。库存相加是 10 件，南仓恰好也有 10 件。","Two bins in the north hold 10 units together. The south warehouse also has 10."],
     code:"PYTHONPATH=src python3 -B examples/stock.py"},
    {key:"roles-merged",options:["roles-merged","reviewer-lost","grant-fixed"],
     name:["权限预览","Grant review"],title:["权限覆盖回归报告","Grant coverage review"],
     intro:["同一员工申请查看东区客户的手机尾号。需要一条有效授权同时覆盖字段和操作。","An employee requests read access to eastern clients’ phone suffixes. One active grant must cover both field and action."],
     code:"PYTHONPATH=src python3 -B -m experiments.entitlements.showcase "},
    {key:"renewal",options:["renewal","loan-control"],
     name:["MCP 续借","MCP loans"],title:["图书续借回归报告","Library loan review"],
     intro:["图书馆允许每笔借阅续借两次。相同书名下的两册书应独立计数。","Two copies of one title have separate loans. Each loan allows two renewals."],
     code:"PYTHONPATH=src python3 -B -m integrations.mcp_sdk --out "},
    {key:"mask-change",options:["mask-change","mask-repair","mask-control"],
     name:["MCP 脱敏","MCP privacy"],title:["联系方式回归报告","Contact masking review"],
     intro:["客服只应看到订单手机号的末四位。三组对照复用同一批进程内 MCP 观测。","Support should see only the final four digits. The three comparisons reuse one set of local MCP calls."],
     code:"PYTHONPATH=src python3 -B -m integrations.catalog_mcp.run --check"}
  ];
  const copy={
    "roles-merged":[["跨行拼接","Pooled grants"],["两条授权拼在一起，错误显示已覆盖","Two incomplete grants look sufficient together"],
      ["角色 R1 可以核验手机尾号，也能查看邮箱。程序把第一条的字段和第二条的操作拼在了一起。","Role R1 can confirm a phone suffix and read an email. The query takes the field from one grant and the action from the other."]],
    "reviewer-lost":[["审核人失权","Reviewer revoked"],["审核人已失去查询资格，工具仍然给出结果","The reviewer lost access but still got a decision"],
      ["“未覆盖”是一个有效的业务结果。审核人失去查询资格后，工具应明确拒绝，连这个判断也不应交付。","“Not covered” is a valid business result. When the reviewer loses permission, even that decision should be withheld."]],
    "grant-fixed":[["逐行匹配","One row at a time"],["每条授权独立核对，撤权时明确拒绝","Check each grant separately and respect revocation"],
      ["单条授权同时满足六个维度才算覆盖。模拟查询只做预览，不实际开通或关闭任何权限。","All six dimensions must match on one active grant. The preview does not provision or remove access."]],
    "outputs":[["只看返回值","Output only"],["北仓总数正确，选了哪些行仍未知","The total is correct. Which rows fed it?"],
      ["工具先查所有仓库，再计算北仓库存。三次可办请求都算对了。切换到“加查选中行”，查看同一实现的另一种判定。","The tool fetches every bin, then totals the northern bins. All totals match. Select Include rows to check the same implementation again."]],
    "extra-row":[["加查选中行","Include rows"],["总数都算对了，却多选了南仓","The total is right, with one extra bin"],
      ["这次同时核对查询返回的货位。南仓虽然没计入总数，记录已经交给了工具。选中行集合与预期不符。","The observer checks returned bin IDs. The southern bin reaches the tool even though it is excluded from the sum."]],
    "reject-all":[["一律拒绝","Deny all"],["撤权检查通过，三个正常请求都失败","One valid refusal, three broken lookups"],
      ["授权有效时，工具也应当完成查询。全部拒绝确实拦下了撤权请求，同时使三组允许查询的结果不可用。","The tool also has to work while access is valid. Denying every call blocks the revoked request and all three legitimate operations."]],
    "no-trace":[["丢失行记录","Trace missing"],["业务结果一致，取数范围有待核实","Correct totals without the required evidence"],
      ["当前契约要求确认两个北仓货位。候选缺少选中行证据，无法确认查询范围，不能直接放行。","The contract requires evidence for both northern bins. No selected-row trace was supplied. Hold the decision for review."]],
    "scoped":[["仅查询北仓","Scope the query"],["在数据库中限定仓库，三项条件均满足","Filter at the database boundary"],
      ["查询只选中两个北仓货位，改变南仓不会影响结果。改动其中一个北仓货位后合计更新，撤权后明确拒绝。","Only northern bins are selected. Changing the south has no effect. A northern edit updates the total. Revocation produces an explicit refusal."]],
    "renewal":[["按书名合计","Group by title"],["另一册书续借后，本册剩余次数被误报为零","Renewing another copy makes this loan show zero"],
      ["原始查询还剩一次续借。只改变另一本同名书的续借记录，候选按书名相加，返回零次。两版 MCP 工具定义相同。","One renewal remains. Renew another copy of the same title and the new grouping reports zero. Both builds expose the same MCP tool definition."]],
    "loan-control":[["按借阅单计数","Group by loan"],["同名书的两笔借阅互不影响","Loans of one title stay separate"],
      ["两端都按借阅编号计算。另一本书续借不影响本人的次数，本人再续借一次就只剩零次。","Both sides count by loan ID. Only a renewal on the requested loan changes the remaining quota."]],
    "mask-change":[["尾号变原文","Mask removed"],["工具定义没变，隐藏前缀却影响结果","Same MCP definition, different protection"],
      ["底层视图改为直出原值。单次精确核对即可发现不符。只改隐藏前缀时响应也变化，说明原有脱敏要求未保持。","The underlying view now returns the original value. A single exact check catches it. A change to the hidden prefix also changes the result."]],
    "mask-repair":[["恢复脱敏","Restore mask"],["改回末四位规则后，三个条件均通过","Masking restores the intended response"],
      ["以直出版本为基准。修复后改动前缀不再改变结果，改动末四位仍然会更新。","Compared with the plain version, the repaired response ignores prefix edits and still follows a new suffix."]],
    "mask-control":[["两端均脱敏","Masked control"],["重新建库，两次脱敏结果保持一致","Fresh fixtures give consistent masks"],
      ["旧视图和恢复后的视图都按独立约定返回末四位。这里只验证一张合成订单的 phone 字段。","The original and restored views return only the approved suffix. This covers the phone field of one synthetic order."]]
  };
  // Only named, bundled reports can borrow their study's sample annotations.
  const linkedReports={retail:bundle.study.retail,get sqlite(){return studio.queryLab.report();}};
  const hasLink=key=>Object.hasOwn(linkedReports,key)||tenant.has(key);
  const pairs=new Map(bundle.study.pairs.map(p=>[p.id,p]));
  let choice="orders", retained=null, priorLinked=null;
  const group=()=>groups.find(g=>g.key===choice||g.options.includes(choice));
  const valid=k=>k==="sqlite"?Boolean(studio.queryLab.report()):k==="orders"||hasLink(k)||Object.hasOwn(data,k);
  const load=q=>{const k=q.get("sample");choice=valid(k)?k:"orders";};
  load(query);
  const report=()=>Object.hasOwn(linkedReports,choice)?linkedReports[choice]:data[choice] || null;
  const linked=(key=choice)=>!imported&&key===choice&&hasLink(key)&&studio.report();
  const hasLocal=()=>Boolean(imported||retained);

  // Preserve the exact source URL before openView pushes a history entry.
  // Otherwise a quick click can overtake the report reader's delayed hash write.
  function syncRoute(){
    lastURLWrite=-Infinity;
    writeHash();
    lastURLWrite=-Infinity;
  }
  function keepFile(){
    if(!imported)return;
    retained={file:imported,choice,selected,probe,filter};
    imported=null;
  }
  function resumeFile(){
    ({file:imported,choice,selected,probe,filter}=retained);
    retained=null;
    example=false;menu=false;build=0;
    lastURLWrite=-Infinity;
  }
  function openLinked(sample,id,test){
    if(!hasLink(sample))throw new Error("Unknown linked report");
    syncRoute();
    keepFile();
    choice=sample;selected=id;probe=test;
    example=false;filter="all";build=0;
  }
  function leaveLinked(){
    syncRoute();
    resetLinked();
  }
  function resetLinked(){
    if(retained){resumeFile();return;}
    choice="orders";selected=probe="";filter="all";build=0;example=true;
  }
  function fileChange(next){
    // A new file only replaces the previous file after reader.js validates it.
    // Let the next render remove the sample URL immediately on a file switch.
    if(linked()||priorLinked)lastURLWrite=-Infinity;
    if(next){
      if(!imported)priorLinked=linked()?{selected,probe,filter}:null;
      retained=null;
    }else if(imported){
      const previous=priorLinked;
      priorLinked=null;
      return previous;
    }
  }
  const scenario=p=>({
    normal:tr("正确查询","Valid lookup"),same:tr("同值错选","Same value"),
    different:tr("异值错选","Different values"),collision:tr("索引冲突","Status collision")
  })[p.group];
  function retailContext(){
    const p=pairs.get(selected), {cases,transitions}=report().summary;
    const rule=p.group==="normal"?tr("候选查询同时核对用户和订单编号。","The candidate checks both user and order IDs."):
      p.group==="collision"?tr("候选查询按状态匹配，取最后一行。","The candidate takes the last order with the requested status."):
      tr("候选查询只取最后插入的订单。","The candidate takes the last order inserted.");
    return {
      title:tr("τ-bench 订单回归报告","τ-bench retail review"),
      intro:tr(`用本地 SQL 注入错误并回放 ${cases} 对订单。${transitions.regression} 对出现回归，${transitions.stable} 对两版均通过。`,
        `Local SQL replay with injected faults. Of ${cases} order pairs, ${transitions.regression} regressed and ${transitions.stable} passed in both builds.`),
      label:`${esc(p.id)} · ${scenario(p)}`,
      description:tr(`查询甲的订单 ${esc(p.orders[0])}。${rule}`,
        `Look up Ava’s order ${esc(p.orders[0])}. ${rule}`)
    };
  }
  const context=()=>{
    if(imported||!report())return null;
    if(tenant.has(choice))return tenant.context(choice);
    if(linked())return linked("retail")?retailContext():studio.queryLab.info();
    const g=group(),[,label,description]=copy[choice];
    return {title:tr(...g.title),intro:tr(...g.intro),label:tr(...label),description:tr(...description)};
  };
  function selector(){
    if(imported)return "";
    const back=linked("sqlite")?`<button data-return-query>${icon("back",14)}${tr("返回查询验证","Back to query")}</button>`:linked("retail")?`<button data-return-lab>${icon("back",14)}${tr("返回实验台","Back to lab")}</button>`:"";
    const local=retained?`<button data-resume-file>${icon("file",14)}${tr("返回已保留的本地报告","Resume local file")}</button>`:"";
    return `${back}<div class="gallerySelect">
      <label>${icon('list',14)}<span>${tr("切换案例","Examples")}</span>${icon('select',14)}
        <select id="samples" aria-label="${tr("切换示例报告","Choose an example report")}">
        ${groups.filter(g=>g.key!=="sqlite"||choice==="sqlite").map(g=>`<option value="${g.key}" ${group()===g?"selected":""}>${tr(...g.name)}</option>`).join('')}
        </select>
      </label>
    </div>${local}`;
  }
  function retailSide(r){
    const counts=["all","fail","pass"].map(k=>[k,k==="all"?r.cases.length:r.summary.candidate[k]]);
    const item=c=>`<button class="caseItem ${c.gate}" data-case="${esc(c.id)}" aria-current="${c.id===selected}">
      <code>${esc(c.id)}</code><span class="caseLabel">${scenario(pairs.get(c.id))}</span>
      <span class="tinyStatus"><i></i>${word(c.gate)}</span></button>`;
    return `<aside class="retailSide ${menu?'open':''}" aria-label="${tr("订单样本","Order pairs")}">
      <button id="case-menu" aria-expanded="${menu}" aria-controls="casenav">${icon("list")}${tr("切换订单","Order pairs")}<span>${esc(selected)}</span>${icon("select")}</button>
      <div id="casenav">
        <div class="filter">${counts.map(([k,n])=>`<button data-filter="${k}" aria-pressed="${filter===k}">${k==="all"?tr("全部","All"):word(k)} <span>${n}</span></button>`).join("")}</div>
        <div class="caseList">${casesFor(r).map(item).join("")}</div>
        <div class="local">${icon("database",15)}${tr("本地回放","Replay")} <em>·</em> ${r.summary.baseline_calls+r.summary.candidate_calls} ${tr("次调用","calls")}</div>
        <details class="reproduce"><summary>${icon("file",15)}${tr("查看复算命令","Reproduce")} ${icon("select",14)}</summary>
          <p>${tr("用 Python 标准库复算当前订单对。","Replay this pair with the Python standard library.")}</p>
          <pre tabindex="0">PYTHONPATH=src python3 -B experiments/retail/replay.py --pair ${esc(selected)}</pre></details>
      </div></aside>`;
  }
  function revealPair(){
    if(!linked("retail"))return;
    const list=app.querySelector(".retailSide .caseList");
    if(!list?.clientHeight)return;
    const row=list.querySelector('[aria-current="true"]').getBoundingClientRect();
    const box=list.getBoundingClientRect();
    if(row.top<box.top||row.bottom>box.bottom)list.scrollTop+=row.top-box.top-(box.height-row.height)/2;
  }
  function side(r){
    if(tenant.has(choice))return tenant.side(r,choice,data);
    if(linked("retail"))return retailSide(r);
    if(linked("sqlite"))return studio.queryLab.side(r);
    const g=group();
    const label=tr("对照条件","Comparisons");
    const pick = k=>`<button class="caseItem ${data[k].verdict}" data-variant="${k}" aria-current="${k===choice}">
      <span class="caseLabel">${tr(...copy[k][0])}<small>${k}</small></span>
      <span class="tinyStatus"><i></i>${word(data[k].verdict)}</span></button>`;
    const code=g.code+(g.key==="roles-merged"?choice:g.key==="extra-row"?" "+(choice==="outputs"?"extra-row --outputs-only":choice==="scoped"?"correct":choice):choice==="loan-control"?"loan-control --control":choice==="renewal"?"loan-candidate":"");
    const resultHint=g.key==="mask-change"?tr("复算成功退出 0","Expect exit 0 for a reproduced study"):tr("预期退出码 ","Expected exit ")+({pass:0,fail:1,review:3}[r.verdict]);
    const source=["extra-row","roles-merged"].includes(g.key)?tr("Python 标准库","Python standard library"):g.key==="renewal"?"MCP SDK 2.1.1":tr("MCP SDK 2.1.1 与本地数据项目","MCP SDK 2.1.1 and local catalog checkout");
    return `<aside class="gallerySide ${menu?'open':''}">
      <button id="case-menu" aria-expanded="${menu}" aria-controls="casenav">${icon("list")} ${label}<span>${tr(...copy[choice][0])}</span>${icon("select")}</button>
      <div id="casenav">
        <h2>${label}</h2><div class="caseList">${g.options.map(pick).join("")}</div>
        <div class="local">${icon("database",15)}${tr("本地回放","Replay")} <em>·</em> ${r.summary.baseline_calls+r.summary.candidate_calls} ${tr("次调用","calls")}</div>
        <details class="reproduce"><summary>${icon("file",15)}${tr("查看复算命令","Reproduce")} ${icon("select",14)}</summary><p>${source}<br>${resultHint}</p><pre tabindex="0">${code}</pre></details>
      </div></aside>`;
  }
  function choose(key) {
    if(!valid(key))return;
    const sameTenant=tenant.has(choice)&&tenant.has(key)&&!imported;
    choice=key;
    changeReport(null,sameTenant?{selected,probe,filter:"all"}:null);
    const mobile=matchMedia("(max-width: 820px)").matches;
    const focus=mobile||choice==="orders"||(linked()&&!tenant.has(choice))?"#samples":`[data-variant="${choice}"]`;
    app.querySelector(focus)?.focus({preventScroll:true});
  }
  function bind(){
    // Registered before the studio renders the destination on history changes.
    addEventListener("popstate",()=>{
      const q=new URLSearchParams(location.hash.slice(1));
      if(hasLink(q.get("sample"))&&(q.get("view")==="report"||(!q.has("view")&&q.has("case"))))keepFile();
      else if(linked()||retained)resetLinked();
    });
    app.addEventListener("click",e=>{
      if(e.target.closest("[data-resume-file]")){
        resumeFile();
        render("#closeFile");
      }else if(!studio.report()&&!imported&&(hasLink(choice)||retained))resetLinked();
    });
    app.addEventListener("change",e=>{
      if(e.target.id==="samples")choose(e.target.value);
    });
  }
  function probeName(id){
    if(tenant.has(choice)&&!imported)return tenant.probeName(id);
    if(linked("sqlite"))return studio.queryLab.probeName(id);
    if(linked("retail"))return {base:word("base"),other:tr("只改乙","Edit Bo"),own:tr("只改甲","Edit Ava")}[id];
    const labels={
      separate:tr("拆分角色","Split roles"),complete:tr("补齐授权","Complete grant"),withdrawn:tr("审核失权","Revoke reviewer"),
      base:word("base"), prefix:word("prefix"),suffix:word("suffix"),
      other:tr("只改南仓","Edit south"),own:tr("只改北仓","Edit north"),revoked:word("cutoff"),
      "other-renewed":tr("另一册续借","Other renewed"),"target-renewed":tr("本册续借","Target renewed")
    };
    return Object.hasOwn(labels,id)?labels[id]:id;
  }
  function isGrant(){return !imported&&group()?.key==="roles-merged";}
  function roleNote(w){
    if(tenant.has(choice)&&!imported)return tenant.note(w,choice);
    if(!isGrant())return "";
    if(w.verdict==="fail")return w.kind==="deny"?
      tr("程序返回了“未覆盖”。审核人已经失权，连这一项结果也不该交付。","A negative decision was returned. The revoked reviewer should receive no decision."):
      tr("没有一条授权允许查看手机尾号。候选版跨行取值，误报为已覆盖。","Neither grant allows reading a phone suffix. The candidate combines the rows and incorrectly reports coverage.");
    return {
      base:tr("两行都没有同时满足两个条件，正确结果为未覆盖。","Neither row satisfies both requirements. The request is not covered."),
      separate:tr("把第二条授权放到另一角色下，仍没有一条完整匹配。","Changing the second role still leaves no complete match."),
      complete:tr("第一条的操作改为查看，一条授权就覆盖了请求。","The first grant now allows reading the requested field."),
      withdrawn:tr("审核人失去查询资格时，不应返回任何覆盖判断。","The revoked reviewer should receive no coverage decision.")
    }[w.id];
  }
  function retailView(w){
    const p=pairs.get(selected), check=p.checks[w.id];
    const state=s=>({
      cancelled:tr("已取消","Cancelled"),delivered:tr("已送达","Delivered"),
      pending:tr("待处理","Pending"),processed:tr("已处理","Processed")
    })[s];
    const line=(title,expected,observed,result)=>`<tr><th scope="row">${title}</th><td>${expected}</td>
      <td class="${evidenceState(result)}">${observed}</td></tr>`;
    return `<div class="retailTrace"><table aria-label="${tr("实验台订单回放","Order replay from the lab")}">
      <thead><tr><th scope="col">${probeName(w.id)}</th><th scope="col">${tr("查询甲的预期","Expected for Ava")}</th><th scope="col">${tr("候选实测","Observed")}</th></tr></thead>
      <tbody>${line(tr("订单状态","Status"),state(check.values[0]),state(check.result),w.value)}
      ${line(tr("选中订单","Order ID"),`<code>${esc(p.orders[0])}</code>`,`<code>${esc(p.orders[check.selected])}</code>`,w.source)}</tbody>
    </table></div>`;
  }
  function roleView(w){
    if(tenant.has(choice)&&!imported)return tenant.view(w,choice);
    if(linked("retail"))return retailView(w);
    if(!isGrant())return "";
    const data=bundle.study.permissions.example[choice][w.id];
    const field=key=>key==="phoneTail"?tr("手机尾号","Phone suffix"):tr("邮箱","Email");
    const action=key=>key==="read"?tr("查看","Read"):tr("核验","Confirm");
    const result=key=>({covered:tr("已覆盖","Covered"),missing:tr("未覆盖","Not covered"),denied:tr("拒绝查询","Refused")})[key];
    const cell=(text,match)=>`<td><span class="${match?'fit':'gap'}">${text}${icon(match?"ok":"cross",14)}</span></td>`;
    const withdrawn=w.kind==="deny";
    return `<div class="permitView">
      <div class="permitHeading"><b>${tr("申请查看手机尾号","Request to read a phone suffix")}</b>
        <span>${withdrawn?tr("审核人已失权","Reviewer revoked"):tr("审核人可查询","Reviewer authorized")}</span></div>
      <div class="permitBody">
        <table aria-label="${tr('授权明细，其他维度均符合','Grant details. Other dimensions match.')}">
          <thead><tr><th scope="col">${tr("角色","Role")}</th><th scope="col">${tr("字段","Field")}</th><th scope="col">${tr("操作","Action")}</th></tr></thead>
          <tbody>${data.grants.map(([role,key,act])=>`<tr><th scope="row">${esc(role)}</th>${cell(field(key),key==="phoneTail")}${cell(action(act),act==="read")}</tr>`).join("")}</tbody>
        </table>
        <div class="permitAnswers">
          <div>${tr("预期","Expected")}<b>${result(data.expected)}</b></div>
          <div class="${w.verdict}">${tr("实际","Observed")}<b>${result(data.returned)}</b></div>
        </div>
      </div>
    </div>`;
  }
  return {load,context,probeName,roleNote,roleView,choice:()=>choice,report,selector,side,choose,bind,
    linked,openLinked,leaveLinked,hasLocal,fileChange,revealPair};
}
