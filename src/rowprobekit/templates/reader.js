'use strict';

// Inspect structural reports only. The browser never runs a capture, trusts a
// file name, persists file contents, or accepts open-ended strings as markup.
function assertReport(r) {
  const check = value=>{if(!value)throw new Error("Invalid structural report");};
  const shape = (x,names)=>{
    check(x!==null && typeof x==="object" && !Array.isArray(x));
    const list=Array.isArray(names)?names:names.split(" ");
    check(Object.keys(x).length===list.length && list.every(n=>Object.hasOwn(x,n)));
  };
  const choices=(v,list)=>check(list.includes(v));
  const id=v=>check(typeof v==="string"&&/^[A-Za-z][A-Za-z0-9_-]{0,47}$/.test(v));
  const integer=n=>check(Number.isSafeInteger(n)&&n>=0);
  const same=(a,b)=>{
    shape(a,Object.keys(b));
    for(const key of Object.keys(b)) {
      if(typeof b[key]==="object")same(a[key],b[key]);else check(a[key]===b[key]);
    }
  };
  const worst=values=>values.includes("fail")?"fail":values.includes("review")?"review":"pass";
  const uncertain=["MISSING_CALL","UNAVAILABLE","UNSTABLE","SOURCE_MISSING"];
  const errors=["SOURCE_MISMATCH","VALUE_MISMATCH","EXTRA_FIELDS","MISSING_FIELDS","INVARIANT_CHANGED",
    "RESPONSIVE_STUCK","UNEXPECTED_DENIAL","DENIAL_NOT_ENFORCED"];
  const empty=()=>({match:0,mismatch:0,unknown:0});
  const totals=()=>({eligible:empty(),denials:empty(),rows:empty()});
  // Keep the structural checks in sync with wire.py. These comparisons only
  // cover known outputs judged against the same expectation.
  const checkComparison=(a,b,change)=>{
    if(change==="same"){
      check(a.status===b.status&&a.value===b.value);
      for(const code of ["EXTRA_FIELDS","MISSING_FIELDS"])check(a.codes.includes(code)===b.codes.includes(code));
    }else if(a.status===b.status){
      check(a.status==="ok"&&!(a.value==="match"&&b.value==="match"));
    }
  };
  // Mirror fetches.assess and validate_slots using only the redacted counts.
  const maxFetches=65536;
  const checkFetches=(w,expectedRows,has)=>{
    const denial=w.kind==="deny",needed=denial?0:expectedRows;
    check(!denial||w.expect_no_rows===true);
    check(Array.isArray(w.fetches)&&w.fetches.length===2);
    const statuses=[];
    let missing=false,wrong=false,uncertainRows=false;
    // A lost attempt, an unobserved attempt and an observed zero are distinct.
    for(const item of w.fetches){
      if(item===null){uncertainRows=true;continue;}
      const observed=Object.hasOwn(item,"count");
      shape(item,observed?"status count unknown matched other complete":"status");
      choices(item.status,["ok","denied","unavailable"]);
      statuses.push(item.status);
      if(!observed){missing=true;continue;}
      const {count,unknown,matched,other,complete}=item;
      for(const n of [count,unknown,matched,other]){integer(n);check(n<=maxFetches);}
      check(typeof complete==="boolean"&&matched<=needed);
      const known=count-unknown,distinct=matched+other;
      check(known>=distinct&&(known>0)===(distinct>0));
      if(!complete)missing=true;
      if(denial){
        if(count>0)wrong=true;
      }else{
        if(unknown)missing=true;
        if(other>0)wrong=true;
        if(item.status==="ok"){
          if(complete&&matched+unknown<needed)wrong=true;
        }else if(matched<needed)uncertainRows=true;
      }
    }
    check(has("SOURCE_MISSING")===missing&&has("SOURCE_MISMATCH")===wrong);
    check(w.source===(wrong?"different":missing||uncertainRows?"unknown":"match"));
    check(statuses.length===w.calls&&statuses.includes("unavailable")===has("UNAVAILABLE"));
    if(w.status!=="unknown")check(statuses.length===2&&statuses.every(s=>s===w.status));
    const ok=statuses.includes("ok");
    check(!has("UNSTABLE")||ok);
    if(denial)check(ok===has("DENIAL_NOT_ENFORCED"));
    else{
      check(statuses.includes("denied")===has("UNEXPECTED_DENIAL"));
      check(ok||!(has("EXTRA_FIELDS")||has("VALUE_MISMATCH")));
    }
  };
  const checkObservation=(w,base,needs,noRows,expectedRows)=>{
    const has=code=>w.codes.includes(code);
    const missing=w.calls<2,unavailable=has("UNAVAILABLE"),unstable=has("UNSTABLE");
    const maxVisible=w.calls-Number(unavailable);
    check(maxVisible>=0&&missing===has("MISSING_CALL"));
    check(!unstable||!(missing||unavailable));
    const unknown=missing||unavailable||unstable;
    check(unknown===(w.status==="unknown"));

    const denial=w.kind==="deny";
    if(expectedRows!==undefined)checkFetches(w,expectedRows,has);
    else{
      const verify=noRows||(needs&&!denial&&w.status!=="denied");
      const rowIssues=Number(has("SOURCE_MISSING"))+Number(has("SOURCE_MISMATCH"));
      check(!rowIssues||verify);
      check(rowIssues+Number(has("UNEXPECTED_DENIAL"))<=maxVisible);
      const source=has("SOURCE_MISMATCH")?"different":unknown||rowIssues?"unknown":"match";
      check(w.source===(verify?source:"off"));
    }

    const issues=w.codes.filter(code=>!uncertain.includes(code)&&code!=="SOURCE_MISMATCH");
    const wrong=issues.length>0;
    check(w.value===(wrong?"mismatch":unknown?"unknown":"match"));
    check(!wrong||maxVisible>0);
    check(!unstable||wrong);
    if(denial){
      check(issues.every(code=>code==="DENIAL_NOT_ENFORCED"));
      check(unknown||(w.status==="ok")===wrong);
    }else if(w.status==="denied"){
      check(issues.length===1&&has("UNEXPECTED_DENIAL"));
    }else if(unknown){
      check(issues.every(code=>["UNEXPECTED_DENIAL","EXTRA_FIELDS","VALUE_MISMATCH"].includes(code)));
      check(issues.length<=maxVisible&&!(has("EXTRA_FIELDS")&&has("VALUE_MISMATCH")));
    }else if(wrong){
      const expected=issues.filter(code=>["EXTRA_FIELDS","MISSING_FIELDS"].includes(code));
      if(w.kind==="invariant"&&w.relation==="changed")expected.push("INVARIANT_CHANGED");
      else if(w.kind==="responsive"&&w.relation==="same")expected.push("RESPONSIVE_STUCK");
      else if(!expected.length)expected.push("VALUE_MISMATCH");
      check(issues.length===expected.length&&expected.every(has));
    }

    check((w.relation==="none")===(w.kind==="base"||denial));
    if(w.kind==="invariant"||w.kind==="responsive"){
      const known=base.status==="ok"&&w.status==="ok";
      check((w.relation!=="unknown")===known);
      if(known&&w.kind==="invariant")checkComparison(base,w,w.relation);
      else if(w.relation==="same")check(!(base.value==="match"&&w.value==="match"));
    }
  };
  const parseSide=(side,counters,c)=>{
    const {requires_sources:needs,expected_rows:expectedRows}=c;
    shape(side,"verdict incomplete worlds findings");
    check(Array.isArray(side.worlds)&&side.worlds.length>=3&&side.worlds.length<=1024);
    check(Array.isArray(side.findings));
    const keys=new Set(),kinds=new Set();
    let calls=0, issues=0, holes=false;
    for(const [i,w] of side.worlds.entries()){
      const noRows=Object.hasOwn(w,"expect_no_rows");
      shape(w,"id kind calls status value source relation verdict codes"+
        (noRows?" expect_no_rows":"")+(expectedRows!==undefined?" fetches":""));
      if(noRows)check(needs&&w.kind==="deny"&&w.expect_no_rows===true);
      id(w.id);check(!keys.has(w.id));keys.add(w.id);
      check((i===0)===(w.id==="base")&&(i===0)===(w.kind==="base"));
      choices(w.kind,["base","invariant","responsive","deny"]);kinds.add(w.kind);
      choices(w.status,["ok","denied","unknown"]);
      choices(w.value,["match","mismatch","unknown"]);
      choices(w.source,["off","match","different","unknown"]);
      choices(w.relation,["same","changed","unknown","none"]);
      integer(w.calls);check(w.calls<=2);calls+=w.calls;
      check(Array.isArray(w.codes)&&w.codes.length<=12&&new Set(w.codes).size===w.codes.length);
      for(const code of w.codes){
        choices(code,[...uncertain,...errors]);
        if(uncertain.includes(code))holes=true;
        same(side.findings[issues++],{probe:w.id,code});
      }
      check(w.verdict===worst(w.codes.map(k=>uncertain.includes(k)?"review":"fail")));
      checkObservation(w,side.worlds[0],needs,noRows,expectedRows);
      const denial=w.kind==="deny",traced=needs&&!denial;
      counters[denial?"denials":"eligible"][w.value]++;
      if(noRows){
        counters.refusal_rows??=empty();
        counters.refusal_rows[w.source==="different"?"mismatch":w.source==="match"?"match":"unknown"]++;
      }
      if(traced)counters.rows[w.source==="different"?"mismatch":w.source==="match"?"match":"unknown"]++;
    }
    check(kinds.has("invariant")&&kinds.has("responsive")&&issues===side.findings.length);
    check(side.incomplete===holes&&side.verdict===worst(side.worlds.map(w=>w.verdict)));
    return calls;
  };
  shape(r,"format suite contract_sha256 before after verdict summary cases");
  [r.suite,r.before,r.after].forEach(id);check(r.before!==r.after);
  check(typeof r.contract_sha256==="string"&&/^[0-9a-f]{64}$/.test(r.contract_sha256));
  check(Array.isArray(r.cases)&&r.cases.length>0&&r.cases.length<=341);
  const stats={
    cases:r.cases.length,baseline_calls:0,candidate_calls:0,expected_calls_per_build:0,
    transitions:{stable:0,regression:0,persistent:0,fixed:0,unresolved:0},candidate:{pass:0,fail:0,review:0},
    evidence:{before:totals(),after:totals()}
  };
  const cases=new Set();
  let tracked=false;
  for(const c of r.cases){
    const detailed=c?.expected_rows!==undefined;
    shape(c,"id tool requires_sources before after transition gate output_delta"+(detailed?" expected_rows":""));
    id(c.id);id(c.tool);check(typeof c.requires_sources==="boolean"&&!cases.has(c.id));cases.add(c.id);
    if(detailed){
      integer(c.expected_rows);
      check(c.requires_sources&&c.expected_rows>0&&c.expected_rows<=maxFetches);
      tracked=true;
    }
    stats.baseline_calls+=parseSide(c.before,stats.evidence.before,c);
    stats.candidate_calls+=parseSide(c.after,stats.evidence.after,c);
    const aw=c.before.worlds,bw=c.after.worlds;
    check(aw.length===bw.length&&aw.every((w,i)=>w.id===bw[i].id&&w.kind===bw[i].kind&&w.expect_no_rows===bw[i].expect_no_rows));
    shape(c.output_delta,aw.map(w=>w.id));
    for (const [i,a] of aw.entries()){
      const b=bw[i],change=c.output_delta[a.id];
      choices(change,["same","changed","unknown"]);
      check((change==="unknown")===(a.status==="unknown"||b.status==="unknown"));
      if(change!=="unknown"){
        checkComparison(a,b,change);
        // Three equal edges between two probes across two builds imply the fourth.
        const edges=[a.relation,b.relation,c.output_delta.base,change];
        check(edges.filter(edge=>edge==="same").length!==3);
      }
    }
    stats.expected_calls_per_build+=aw.length*2;
    check(stats.expected_calls_per_build<=2048);
    const left=c.before.verdict,right=c.after.verdict;
    const t=(c.before.incomplete||c.after.incomplete)?"unresolved":
      left==="pass"?(right==="pass"?"stable":"regression"):(right==="pass"?"fixed":"persistent");
    check(c.transition===t&&c.gate===worst([right,c.before.incomplete?"review":"pass"]));
    stats.transitions[t]++;stats.candidate[right]++;
  }
  const format=tracked?"rowprobekit/report-v3":
    stats.evidence.before.refusal_rows?"rowprobekit/report-v2":"rowprobekit/report-v1";
  check(r.format===format);
  same(r.summary,stats);
  check(r.verdict===worst(r.cases.map(c=>c.gate)));
}

// JSON.parse accepts duplicate names and silently drops earlier members.
// Count separators outside strings before and after parsing to reject any loss.
// JSON syntax itself is left to the browser.
function memberCount(text,maxDepth=24){
  let count=0, quoted=false, depth=0;
  for(let i=0;i<text.length;i++){
    const c=text[i];
    if(c==='"')quoted=!quoted;
    else if(quoted){if(c==='\\')i++;}
    else if(c===':')count++;
    else if(c==='{'||c==='['){if(++depth>maxDepth)throw new Error("Report too deep");}
    else if(c==='}'||c===']')depth--;
    else if(c==="."||((c==="e"||c==="E")&&/[0-9]/.test(text[i-1])))throw new Error("Expected integers");
  }
  return count;
}

function parseReport(text){
  const members=memberCount(text);
  const value=JSON.parse(text);
  if(value?.format==="rowprobekit/capture-v1"||value?.format==="rowprobekit/v1")return null;
  assertReport(value);
  if(memberCount(JSON.stringify(value))!==members)throw new Error("Duplicate field");
  return value;
}

function readDialog(){
  return `<dialog id="reader" aria-labelledby="readerTitle">
    <div class="dialogTitle"><h2 id="readerTitle">${tr("打开本地报告","Open a local report")}</h2><button class="square" id="closeReader" aria-label="${tr('关闭','Close')}">${icon('cross')}</button></div>
    <p>${studio?tr("打开 report.json 或连续调用的 history.json。文件只在当前页面读取，刷新后清除。","Choose report.json or a sequence history.json. Files stay on this page and clear on reload."):tr("选择命令行或页面导出的 report.json。文件只在当前页面读取，刷新后恢复原报告。","Choose a report.json from the CLI or an exported report. The file stays in this page. Refresh to restore the original report.")}</p>
    <div id="drop" class="dropArea">
      ${icon('file',27)}
      <b>${tr("拖放一份报告到这里","Drop one report here")}</b>
      <small>rowprobekit/report-v1 / v2 / v3${studio?" · history-report-v1":""} · JSON · ≤ 8 MiB</small>
      <button id="choose" class="navbtn heavy">${tr("选择文件","Choose file")}</button>
      <input type="file" accept=".json,application/json" id="reportfile" hidden>
    </div>
    <p role="alert" id="readError"></p>
    <p>${tr("页面核对格式、判定与汇总。确认数据来源仍需查看原始测试。请勿上传或分享采集文件。","The viewer checks structure and totals, not authenticity. Verify the original test run. Keep captures private.")}</p>
  </dialog>`;
}

let reading=0;
async function openFile(files) {
  const token=++reading;
  const dialog=document.getElementById("reader"), error=dialog.querySelector("#readError");
  error.textContent="";
  if(files.length!==1||!files[0].size||files[0].size>8*1024*1024) {
    error.textContent=tr("请选择一份非空且不超过 8 MiB 的 JSON 报告。","Choose a single non-empty JSON report up to 8 MiB.");
    return;
  }
  try{
    const data=await files[0].arrayBuffer();
    if(!dialog.open||reading!==token)return;
    const text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(data);
    const format=JSON.parse(text)?.format;
    if(studio&&format==="rowprobekit/history-report-v1"){
      const inspected=parseHistory(text);
      dialog.close();
      studio.openHistory(inspected);
      return;
    }
    const directions={
      "rowprobekit/history-report-v1":tr("请在实验台的“连续调用”中打开 history.json，或打开报告目录里的 index.html。","Open history.json under Sequences in the workbench, or open the adjacent index.html."),
      "rowprobekit/history-log-v1":tr("这是私有调用日志。请用 history 生成可读的 history.json。","This is a private log. Use history to produce a history.json receipt."),
      "rowprobekit/history-plan-v1":tr("这是测试计划。请先用 history 生成 history.json。","This is a test plan. Generate history.json with history first."),
      "rowprobekit/keys-v1":tr("这是查询样本。请在实验台的“生成测试 → 样本检查”里导入。","This is a fixture. Import it in the workbench under Builder → Fixture check."),
      "rowprobekit/key-audit-v1":tr("这是样本检查摘要。运行查询验证后，选择生成的 report.json。","This is a fixture summary. Run a SQLite check and choose its report.json."),
      "rowprobekit/review-v1":tr("这是发布复核文件。请在“发布复核”里打开 review.json。","Open this review.json in Release."),
      "rowprobekit/access-diff-v1":tr("这是权限差异。请打开同目录的 index.html 查看。","This is a grant diff. Open the index.html beside it.")
    };
    if(typeof format==="string"&&Object.hasOwn(directions,format)){error.textContent=directions[format];return;}
    const value=parseReport(text);
    if(!value){
      error.textContent=tr("这是采集或契约文件。请先用 check 生成 report.json。","This is a capture or contract. Generate report.json with check first.");return;
    }
    dialog.close();
    changeReport(value);
  }catch{
    error.textContent=tr("无法读取这份报告。请核对格式、字段和汇总，或从工具重新导出。","Cannot read this report. Check its fields and totals or export it again.");
  }
}

function bindReader() {
  app.addEventListener("change",e=>{
    if(e.target.id==="reportfile"){
      const files=Array.from(e.target.files);
      e.target.value="";
      openFile(files);
    }
  });
  for(const event of ["dragover","dragleave","drop"]){
    app.addEventListener(event,e=>{
      const zone=e.target.closest("#drop");
      if(!zone)return;
      e.preventDefault();
      zone.classList.toggle("over",event==="dragover");
      if(event==="drop"&&e.dataTransfer)openFile(Array.from(e.dataTransfer.files));
    });
  }
}
