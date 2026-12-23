'use strict';

// The export contains only this structural viewer. The studio supplies the
// independent example module and synthetic captions on its own page.
function createHistory(data, initial, receipt=null) {
  const lab=data?createHistoryLab(data):null;
  let local=null, previous=null, showReceipt=false, selection=0, round=0, filterBy='all', keyword="", ticket=0;
  const pageSize=7;
  const current=()=>local||receipt||lab.report();
  const unavailable=c=>["skipped","missing_call","unavailable"].includes(c.reply);
  const status=c=>unavailable(c)?"review":
    !["match","denied"].includes(c.reply)||c.origin==="different"?"fail":c.origin==="missing"?"review":"pass";
  const pathStatus=cells=>{
    const states=cells.flat().map(status);
    return states.includes("fail")?"fail":states.includes("review")?"review":"pass";
  };
  const filepath=p=>p.path.join(" → ");
  const isReceipt=()=>Boolean(receipt||local||showReceipt);
  const home=()=>Boolean(lab&&!isReceipt());
  const incomplete=c=>unavailable(c)||c.origin==="missing";
  function mark(p,pass){
    const candidate=pathStatus([p.after[pass]]);
    return candidate==="pass"&&p.before[pass].some(incomplete)?"review":candidate;
  }
  function decisive(p){
    if(!p||p.gate==="pass")return {step:Infinity,pass:0};
    let step=Infinity, pass=0;
    for(const run of [0,1]){
      if(mark(p,run)!==p.gate)continue;
      const n=p.after[run].findIndex((c,i)=>status(c)===p.gate||
          (p.gate==="review"&&incomplete(p.before[run][i])));
      if(n>=0&&n<step){step=n;pass=run;}
    }
    return {step,pass};
  }
  function initialChoice(r){
    let at=-1, shortest=Infinity;
    r.paths.forEach((p,i)=>{
      if(p.gate!==r.verdict)return;
      if(r.verdict==="pass"){
        if(at===-1||r.paths[at].path.length<p.path.length)at=i;
      }else{
        const n=decisive(p).step;
        if(n<shortest){at=i;shortest=n;}
      }
    });
    return at<0?0:at;
  }
  function reset(r,at){
    keyword="";filterBy="all";
    selection=Number.isInteger(at)&&at>=0&&at<r.paths.length?at:initialChoice(r);
    round=decisive(r.paths[selection]).pass;
  }
  function parse(q) {
    ticket++;
    if(local)return;
    lab?.parse(q);
    showReceipt=q.get("detail")==="1";
    if(!isReceipt())return;
    const r=current(), target=q.get("sequence");
    reset(r,target===null?(lab?.studyKey()?lab.preferred():null):Number(target)-1);
    if(["1","2"].includes(q.get("round")))round=Number(q.get("round"))-1;
  }
  if(receipt)assertHistory(receipt);
  parse(initial);
  function params(q) {
    if(local)return;
    if(lab)lab.params(q);
    if(!isReceipt())return;
    if(lab)q.set('detail','1');
    if(selection>=0)q.set('sequence',selection+1);
    if(round||decisive(current().paths[selection]).pass)q.set('round',String(round+1));
  }
  function download(blob,name) {
    const url=URL.createObjectURL(blob), a=document.createElement('a');
    a.href=url;a.download=name;a.click();
    setTimeout(()=>URL.revokeObjectURL(url),3000);
  }
  function tools(includeTest=false) {
    return `<div class="hxActions">
      ${includeTest?`<button data-hx="test" class="hxBtn hxMain">${icon("download",16)}${tr("下载测试","Download test")}</button>`:""}
      ${isReceipt()?`<button data-hx="save" class="hxBtn hxMain">${icon("download",16)}${tr("导出 JSON","Export JSON")}</button>`:""}
      <button class="hxBtn" data-hx="open">${icon("file",16)}${tr("打开报告","Open receipt")}</button>
      <input hidden type="file" id="hxFile" accept=".json,application/json" aria-label="history.json">
    </div>`;
  }
  const problem=()=>'<p class="hxWarning" id="hxWarning" role="alert" hidden></p>';
  function reason(cell) {
    return ({
      match:tr("回复符合预期","Reply matched"),
      different:tr("返回值不符","Value mismatch"),
      extra:tr("多返回了字段或列表项","Extra fields or items"),
      missing_fields:tr("少返回了字段或列表项","Missing fields or items"),
      fields_changed:tr("有字段或列表项增减","Field set changed"),
      unexpected_denial:tr("应允许却被拒绝","Unexpected refusal"),
      denied:tr("已按要求拒绝","Correct refusal"),
      unexpected_reply:tr("应拒绝却返回了内容","Reply despite required refusal"),
      unavailable:tr("无法取得回复","Reply unavailable"),
      missing_call:tr("缺少调用记录","No call recorded"),
      skipped:tr("前一步中断，未执行","Skipped after interruption")
    })[cell.reply];
  }
  const origin=c=>({
    match:tr("来源一致","Origin matched"), different:tr("来源不符","Origin mismatch"),
    missing:tr("缺少来源证据","Origin missing"),off:tr("来源未核对","Origin unchecked")
  })[c.origin];
  function evidence(c) {
    const kind=status(c), reply=status({...c,origin:"off"});
    return `<div class="hxCell hx-${kind}"><span class="hx-${reply}">${icon(reply==="pass"?"ok":reply==="fail"?"cross":"help",15)}
      ${reason(c)}</span>${c.origin==="off"&&["denied","unexpected_reply","unexpected_denial","missing_call","unavailable","skipped"].includes(c.reply)?"":`<small>${origin(c)}</small>`}</div>`;
  }
  function results(r){
    const key=keyword.trim().toLowerCase();
    return r.paths.map((p,i)=>({i,p})).filter(({p})=>
      (filterBy==="all"||filterBy===p.gate)&&(!key||p.path.some(s=>s.toLowerCase().includes(key))));
  }
  function list(r,visible) {
    const active=visible.findIndex(({i})=>i===selection);
    const page=Math.max(0,Math.floor(active/pageSize));
    return `<div class="hxListHead"><b>${tr("调用路径","Sequences")}</b><span>${visible.length}</span></div>
      <div class="hxFind"><input type="search" maxlength="48" id="hxFind" placeholder="${tr("搜索步骤别名","Find step alias")}" aria-label="${tr("搜索步骤别名","Find step alias")}" value="${esc(keyword)}">
      <select id="hxFilter" aria-label="${tr("按结论筛选","Filter by verdict")}">${['all','fail','review','pass'].map(v=>`<option value="${v}" ${v===filterBy?'selected':''}>${v==="all"?tr("全部","All"):word(v)}</option>`).join('')}</select></div>
      <div class="hxListRows">${visible.slice(page*pageSize,(page+1)*pageSize).map(({p,i})=>`<button data-hx-row="${i}" aria-current="${i===selection}"><span>${esc(filepath(p))}</span>
        <span class="hxMark hx-${p.gate}" aria-label="${word(p.gate)}" title="${word(p.gate)}" role="img">${icon(p.gate==="pass"?"ok":p.gate==="fail"?"cross":"help",15)}</span></button>`).join("")}</div>
      ${visible.length>pageSize?`<div class="hxPager"><button class="square" data-hx-page="-1" aria-label="${tr("上一页","Previous page")}" ${page===0?"disabled":""}>${icon('back')}</button>
        <span>${page+1} / ${Math.ceil(visible.length/pageSize)}</span>
        <button class="square" data-hx-page="1" aria-label="${tr("下一页","Next page")}" ${(page+1)*pageSize>=visible.length?"disabled":""}>${icon("forward")}</button></div>`:""}`;
  }
  function detail(r) {
    const p=r.paths[selection];
    if(!p)return `<div class="hxEmpty">${tr("没有符合条件的路径。试试其他别名或清空筛选。","No matching sequences. Change the alias or clear the filter.")}<button data-hx="clear">${tr("清空筛选","Clear filter")}</button></div>`;
    const final=p.path.at(-1), single=r.paths.findIndex(s=>s.path.length===1&&s.path[0]===final);
    const cold=pathStatus(r.paths[single].after);
    const title=pathStatus(p.after)==="pass"&&p.gate==="review"?
      tr("候选符合预期，基准证据不足。","The candidate matched. Reference evidence is incomplete."):
      tr("结论合并两轮，下面按轮展示。","The decision combines both runs. Inspect each below.");
    const labels=p.path.map(k=>r.steps.find(s=>s.id===k));
    const decision=pass=>mark(p,pass);
    return `<div class="hxDetailTitle"><div><h2>${esc(filepath(p))}</h2><p>${title}</p></div>${pill(p.gate)}</div>
      <div class="hxRound"><div class="hxSwitch" role="group" aria-label="${tr("查看轮次","Inspect run")}">${[0,1].map(pass=>`<button data-hx-round="${pass}" aria-pressed="${pass===round}" aria-label="${tr(`第 ${pass+1} 轮`,`Run ${pass+1}`)} · ${word(decision(pass))}">
          ${tr(`第 ${pass+1} 轮`,`Run ${pass+1}`)} <i class="hx-${decision(pass)}">${icon(decision(pass)==="pass"?"ok":decision(pass)==="review"?"help":"cross",14)}</i></button>`).join("")}</div>
        <span>${tr("本轮结论含基准缺证情况","Run decisions include reference gaps")}</span></div>
      <div class="hxEvidence">
        <div class="hxEvidenceHead"><b>${tr("预期","Expectation")}</b>
        <span>${tr("基准","Reference")} · ${esc(r.before)}</span><span>${tr("候选","Candidate")} · ${esc(r.after)}</span></div>
        ${labels.map((s,n)=>`<section class="hxStep"><div><h3><small>${idx(n)}</small>${esc(s.id)}</h3>
          <p>${s.kind==="deny"?tr("拒绝","Deny"):s.trace&&!r.outputs_only?tr("回复与来源","Reply + origin"):tr("核对回复","Reply")}</p></div>
          <div><span class="hxCol">${tr("基准","Reference")}</span>${evidence(p.before[round][n])}</div>
          <div><span class="hxCol">${tr("候选","Candidate")}</span>${evidence(p.after[round][n])}</div></section>`).join("")}
      </div>
      ${p.path.length>1?`<div class="hxCold"><span>${tr("单独执行末步","Final step in isolation")} · <code>${esc(final)}</code> · ${word(cold)}</span>
        <button class="hxLink" data-hx-cold="${single}">${tr("看单步对照","See cold control")} ${icon("next",15)}</button></div>`:""}`;
  }

  function coveragePanel(r){
    const labels={
      reuse:["AA","重复原请求","Read again"],
      switch:["AB","换请求","Switch request"],
      repeat:["AAB","连查后切换","Repeat, then switch"],
      return:["ABA","切换后返回","Switch and return"],
      revoke:["AD","允许后拒绝","Allow, then deny"],
      restore:["DA","拒绝后允许","Deny, then allow"]
    };
    const groups=Object.entries(prefixCoverage(r)).filter(([,g])=>g.total>0);
    if(!groups.length)return "";
    function sample(g){
      if(g.uncertain){
        const visited=r.paths.findIndex(p=>g.uncertain.every((id,i)=>p.path[i]===id));
        const item=r.paths[visited];
        const gapPass=[0,1].find(pass=>[item.before[pass],item.after[pass]].some(row=>row.slice(0,g.uncertain.length).some(incomplete)));
        return `<button class="hxLink" data-hx-gap="${visited}" data-hx-gap-pass="${gapPass}">${tr("查缺证","Check gap")} · ${esc(g.uncertain.join(" → "))} ${icon("next",14)}</button>`;
      }
      return "";
    }
    return `<details class="hxPane hxCoverage">
      <summary>${icon("list",18)}<span>${tr("哪些顺序还没测？","Which sequences are still missing?")}</span>${icon("select",16)}</summary>
      <div class="hxCoverageBody">
        <p>${tr("A、B 代表不同的允许请求，D 代表应拒绝的请求。每次从空实例开始，遇到 A → B → A，只统计开头的 AB 和 ABA。","A and B are different allowed requests. D requires refusal. Only prefixes from a fresh instance count. A → B → A covers AB and ABA.")}</p>
        <div class="hxGroups">${groups.map(([key,g])=>{
          const [pattern,zh,eng]=labels[key];
          return `<section data-hx-group="${key}"><h3><code>${pattern}</code>${tr(zh,eng)}</h3>
            <p>${tr(`${g.total} 种可能 · 已安排 ${g.scheduled} · 证据完整 ${g.observed}`,`${g.total} possible · ${g.scheduled} planned · ${g.observed} observed`)}</p>
            ${g.missing?`<div>${tr("未测示例","One gap")} · <b>${esc(g.missing.join(" → "))}</b></div>
              <small>${tr(`单独补这条，两版两轮最多多 ${4*g.missing.length} 次调用`,`Up to ${4*g.missing.length} additional calls across both builds and runs`)}</small>`:
              `<div>${tr("已安排全部组合","All combinations scheduled")}</div>`}
            ${sample(g)}</section>`;
        }).join("")}</div>
        <p>${tr("同一路径的两版两轮都能判断这个前缀，才算证据完整。失败也计入。组合按别名枚举，先排除跨快照等不可能的顺序。未测不代表存在缺陷。",
        "Observed prefixes need sufficient evidence from both builds and runs on one path. Failures count. Check feasibility before testing across snapshots. A missing test does not imply a defect.")}</p>
      </div></details>`;
  }
  function reportPage(r) {
    const a=r.summary.after, v=a.all, visible=results(r), traced=r.steps.filter(s=>s.trace).length;
    const label=r.outputs_only||!traced?tr("仅核对回复","Replies only"):
      tr(`${traced} 个读取步骤需核对来源`,`Origin required on ${traced} read steps`);
    const study=!local&&lab?.studyKey();
    const button=local?tr("关闭本地报告","Close local receipt"):study?tr("回到补测对照","Back to follow-up"):tr("回到查询场景","Back to exercise");
    return `<main class="wrap hx hxReceipt" id="hxMain">
      <div class="hxHeading">
        <div class="hxIntro"><div class="hxLabel">${local||receipt?tr("连续调用 · 本地报告","Sequences · Local receipt"):tr("连续调用 · 示例报告","Sequences · Example receipt")}</div>
        <h1 tabindex="-1" id="hxTitle">${esc(r.suite)} ${pill(r.verdict)}</h1>
        <p><code>${esc(r.before)} → ${esc(r.after)}</code> <em>·</em> ${label}</p></div>
        <div>${tools()}${local||!receipt?`<button data-hx="back" class="hxLink hxBack">${icon("back",15)}${button}</button>`:""}</div>
      </div>${problem()}
      ${study?lab.caseStrip():""}
      <div class="hxMetrics">${[
        [tr("实际调用 · 候选","Candidate calls"),a.calls+" / "+r.summary.scheduled],
        [tr("单独执行通过","Cold controls passed"),a.cold.pass+" / "+r.steps.length],
        [tr("全部路径通过","All paths passed"),v.pass+" / "+r.summary.paths],
        [tr("候选失败","Candidate failures"),v.fail],
        [tr("候选待核实","Candidate reviews"),v.review]
      ].map(([name,value])=>`<div><span>${name}</span><strong>${value}</strong></div>`).join('')}</div>
      <div class="hxLayout">
        <aside class="hxPane" id="hxList" aria-label="${tr("筛选与定位","Filter and find")}">${list(r,visible)}</aside>
        <article id="hxDetail" tabindex="-1" class="hxPane">${detail(r)}</article>
      </div>
      ${coveragePanel(r)}
      <div class="hxMeta"><span>${tr("已核对结构与总数。请用原计划和两份私有记录复算来源。","Structure and totals checked. Verify with the original plan and both private logs.")}</span>
        <code>Plan SHA-256 · ${esc(r.plan_sha256)}</code></div>
    </main>`;
  }
  function page() {
    document.title="RowProbeKit · "+(isReceipt()?current().suite:tr("连续调用","Sequence lab"));
    return isReceipt()?reportPage(current()):lab.page(tools(true),problem());
  }
  function standalone() {
    return `<header><div class="wrap top"><div class="brand">${logo}<span>RowProbe<span>Kit</span></span></div>
      <button id="lang" class="navbtn" lang="${en?'zh-CN':'en'}">${tr('EN','中文')}</button></div></header>`+page();
  }
  function commands(){
    if(local)return [[tr("私有记录","Private logs"),tr("替换示例文件名，用生成报告时的计划和两份本地记录重新评估。","Use your plan and both local logs. Replace the example filenames."),
      "python3 -B run.py history plan.json before.json after.json"+(local.outputs_only?" --outputs-only":"")+" --expect-plan "+local.plan_sha256+" --verify history.json"]];
    return lab.commands();
  }
  function handle(b){
    const d=b.dataset, op=d.hx;
    if(home()&&lab.handle(b,download))return true;
    if(op==="open"){document.getElementById("hxFile").click();return true;}
    if(op==="test"&&home()){
      download(new Blob([lab.test()],{type:"text/plain;charset=utf-8"}),"test_rowprobe_history.py");
    } else if(op==="save"){
      const r=current();
      const blob=new Blob([JSON.stringify(r,null,2)+"\n"],{type:"application/json"});
      download(blob.size<=8388608?blob:new Blob([JSON.stringify(r)],{type:"application/json"}),`history-${r.suite}-${r.after}.json`);
    } else if((op==="report"&&home())||(d.hxStudy&&lab&&!local)){
      pushCurrentRoute();showReceipt=true;
      lab.showStudy(d.hxStudy);
      reset(current(),lab.preferred());
      render("#hxTitle");window.scrollTo({top:0});
    } else if(op==="back"){
      ticket++;
      if(local){
        local=null;
        ({selection,round,filterBy,keyword}=previous);
        previous=null;
      }
      else {
        pushCurrentRoute();showReceipt=false;
        if(lab?.studyKey()){
          const selector=`[data-hx-study="${lab.studyKey()}"]`;
          lab.showStudy(null);
          render(selector);
          document.querySelector(selector).scrollIntoView({block:"center"});
          return true;
        }
      }
      render("#hxTitle");window.scrollTo({top:0});
    } else if(d.hxGap!=null){
      const r=current();
      reset(r,Number(d.hxGap));
      round=Number(d.hxGapPass);
      render("#hxDetail");
      document.getElementById("hxDetail").scrollIntoView({block:"start"});
    } else if(d.hxRound!=null){
      round=Number(d.hxRound);render(`[data-hx-round="${round}"]`);
    } else if(op==="clear"){
      reset(current());render("#hxFind");
    } else if(d.hxRow!=null||d.hxCold!=null||d.hxPage!=null){
      if(d.hxCold!=null)reset(current(),Number(d.hxCold));
      else if(d.hxRow!=null)selection=Number(d.hxRow);
      else{
        const matches=results(current()), at=matches.findIndex(({i})=>i===selection);
        selection=matches[(Math.floor(at/pageSize)+Number(d.hxPage))*pageSize].i;
      }
      round=decisive(current().paths[selection]).pass;
      render(`[data-hx-row="${selection}"]`);
      if(d.hxPage==null&&matchMedia("(max-width:780px)").matches){
        document.getElementById("hxDetail").focus({preventScroll:true});
        document.getElementById("hxDetail").scrollIntoView({block:"start"});
      }
    } else return false;
    return true;
  }
  function openLocal(inspected){
    ticket++;
    if(!local)previous={selection,round,filterBy,keyword};
    local=inspected;
    reset(local);
  }
  async function read(file,input) {
    const id=++ticket;
    try{
      if(!file||file.size>8388608)throw new Error();
      const bytes=await file.arrayBuffer();
      if(id!==ticket||!input.isConnected)return;
      const text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bytes);
      openLocal(parseHistory(text));
      render("#hxTitle");window.scrollTo({top:0});
    }catch{
      if(id!==ticket||!input.isConnected)return;
      const warn=document.getElementById("hxWarning");
      warn.hidden=false;
      warn.textContent=tr("未打开该文件。请选择 8 MiB 以内、结构完整的 history.json。请勿导入私有日志。","Unable to open. Select a valid history.json up to 8 MiB. Keep private logs out of the viewer.");
    }
  }
  function updateList(r){
    const matches=results(r);
    selection=matches[0]?.i??-1;
    round=decisive(r.paths[selection]).pass;
    const node=document.getElementById("hxList");
    const tmp=document.createElement("div");
    tmp.innerHTML=list(r,matches);
    node.querySelector(".hxListHead span").textContent=matches.length;
    node.querySelector(".hxListRows").replaceWith(tmp.querySelector(".hxListRows"));
    node.querySelector(".hxPager")?.remove();
    const pager=tmp.querySelector(".hxPager");
    if(pager)node.append(pager);
    document.getElementById("hxDetail").innerHTML=detail(r);
    writeHash();
  }
  function bind(){
    app.addEventListener("input",event=>{
      if(event.target.id!=="hxFind")return;
      keyword=event.target.value;updateList(current());
    });
    app.addEventListener("change",event=>{
      const node=event.target;
      if(node.id==="hxFile"){
        const [file]=node.files;node.value="";
        if(file)read(file,node);
      }else if(node.id==="hxFilter"){
        filterBy=node.value;updateList(current());
      }else if(home())lab.change(node);
    });
  }
  return {page,standalone,openLocal,commands,parse,params,handle,bind};
}

