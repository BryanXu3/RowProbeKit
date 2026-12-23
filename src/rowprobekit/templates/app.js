'use strict';
const bundle = JSON.parse(document.getElementById('data').textContent);
let example = Boolean(bundle.sample), imported=null;
const app = document.getElementById('app');
const query = new URLSearchParams(location.hash.slice(1));
let en = query.get("lang")==="en";
let build = example && query.get("build")==="fixed" ? 1:0;
let selected = query.get("case") || "";
let probe = query.get("probe") || "";
let filter = "all",menu = false;
const desk = bundle.desk ? createDesk(bundle.desk,query,true) : null;
const sequenceReceipt = bundle.history ? createHistory(null,query,bundle.history) : null;
const studio = bundle.study ? createStudio(bundle.study,query) : null;
const gallery = studio ? createGallery(bundle.study.catalog,query) : null;
if(gallery?.report()){example=false;build=0;}
const tr = (zh,eng) => en?eng:zh;
const esc = v => String(v).replace(/[<>&'"]/g, x=>({"<":"&lt;",">":"&gt;","&":"&amp;","'":"&#39;",'"':"&quot;"}[x]));
const pathData = {
  book:'M4 4h6q2 0 2 2v14q0-2-2-2H3V4h1m16 0h-6q-2 0-2 2v14q0-2 2-2h7V4h-1',
  download:'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',
  back:'m15 6-6 6 6 6',forward:'m9 6 6 6-6 6',
  next:'M4 12h16m-6-6 6 6-6 6', ok:'M5 12l4 4L19 6', cross:'M6 6l12 12M6 18 18 6',
  database:'M20 6a8 3 0 1 1-16 0 8 3 0 1 1 16 0 M4 6v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0',
  branch:'M6 3v12m-3 3a3 3 0 1 0 6 0 3 3 0 1 0-6 0M9 17q9 0 9-8m-3-3a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
  eye:'M2 12Q6 5 12 5t10 7q-4 7-10 7T2 12M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  list:'M4 5h16M4 12h16M4 19h16',
  info:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 16v-5m0-3h.01',
  select:'m6 9 6 6 6-6',file:'M5 3h9l5 5v13H5zM14 3v6h5M8 13h8m-8 4h5',
  stop:'M19 5a9.9 9.9 0 1 1-14 14A9.9 9.9 0 0 1 19 5M5 5l14 14',
  help:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M9 9a3 3 0 1 1 4 3c-1 .5-1 1-1 2m0 2h.01',
};
function icon(name,s=17){return `<svg aria-hidden="true" width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${pathData[name]}"/></svg>`;}
const logo=`<svg width="32" height="32" aria-hidden="true" viewBox="0 0 32 32"><rect width="32" height="32" rx="9" fill="#184e42"/><path d="M7.5 8h12a4 4 0 0 1 4 4v1.7H14a3 3 0 0 0-3 3V24H7.5z" fill="#f3faef"/><path d="M14.5 17h6l4.5 7h-6l-4.5-7Z" fill="#a8e2c0"/><circle cx="24" cy="7.8" r="2.6" fill="#f6b473"/></svg>`;
const idx = n => String(n+1).padStart(2,"0");
function pill(verdict,label) {
  return `<span class="pill ${verdict}">${icon(verdict==="pass"?"ok":verdict==="review"?"help":"stop",14)}${esc(label||word(verdict))}</span>`;
}
function getReport(){return imported||gallery?.report()||bundle.reports[build];}
function changeReport(report,preserve=null){
  const position=gallery?.fileChange(report)||preserve;
  imported=report;
  example=!report&&!gallery?.report()&&Boolean(bundle.sample);
  selected=probe="";
  build=0;filter="all";menu=false;
  if(position)({selected,probe,filter}=position);
  render("#openFile");
  document.getElementById("evidence").open=!example;
  window.scrollTo({top:0});
}
// Coalesce quick changes. WebKit limits how frequently a document can write history.
let pendingURL=0, pendingCommit=null, lastURLWrite=-Infinity;
function pushCurrentRoute(){
  // Flush the previous view, including its latest selection, before navigation.
  clearTimeout(pendingURL);
  if(pendingCommit)pendingCommit();
  try{history.pushState(null,"",location.href);}catch{}
  lastURLWrite=-Infinity;
}
function writeHash(){
  const params=new URLSearchParams();
  if(studio)studio.params(params);
  if(sequenceReceipt)sequenceReceipt.params(params);
  if(!sequenceReceipt&&!desk&&!imported&&(!studio || studio.report())){
    if(gallery?.report())params.set('sample',gallery.choice());
    params.set('case',selected);params.set('probe',probe);
  }
  if(!imported && build && (!studio || studio.report()))params.set('build','fixed');
  if(en)params.set('lang','en');
  clearTimeout(pendingURL);pendingCommit=null;
  const target='#'+params.toString();
  if(location.hash===target)return;
  const commit=()=>{
    pendingCommit=null;
    try{history.replaceState(null,'',target);lastURLWrite=performance.now();}
    catch{document.documentElement.dataset.link="unavailable";}
  };
  const wait=400-(performance.now()-lastURLWrite);
  if(wait>0){pendingCommit=commit;pendingURL=setTimeout(commit,wait);}else commit();
}
function pick(current) {
  const options=current.after.worlds;
  if(!options.some(x=>x.id===probe)) {
    const pivot = example?({"same-answer":"neighbor","silent-read":"base", "mask":"prefix","frozen":"buyer","revoked":"cutoff","clean":"buyer","no-witness":"base"})[current.id]:null;
    const firstIssue = checks=>checks.find(w=>w.verdict==="fail")||checks.find(w=>w.verdict==="review");
    probe=pivot || (firstIssue(options)||firstIssue(current.before.worlds)||options[0]).id;
  }
}
function bar(){
  if(studio)return studio.header();
  return `<header><div class="wrap top">
    <div class="brand">${logo}<span>RowProbe<span>Kit</span></span><span class="brandline">${tr("工具回归测试","Tool regression tests")}</span></div>
    <nav aria-label="${tr("报告操作","Report actions")}">
      <button id="guide" class="navbtn" aria-label="${tr('使用说明','Guide')}">${icon('book')}<span>${tr('使用说明','Guide')}</span></button>
      <button id="lang" class="navbtn" lang="${en?'zh-CN':'en'}">${tr('EN','中文')}</button>
      <button id="export" class="navbtn heavy" aria-label="${tr("导出报告 JSON","Export JSON")}">${icon('download')}<span>${tr("导出报告","Export JSON")}</span></button>
    </nav></div></header>`;
}
function overall(r) {
  const labels={
    eligible:[tr("允许查询的结果","Eligible responses"),tr("核对完整业务返回。额外字段、缺字段、值不符或误拒都会影响这一项。","Checks the exact business response, including unexpected fields and refusals.")],
    denials:[tr("应当拒绝的请求","Required denials"),tr("需明确拒绝且不带业务数据。超时不能证明请求被正确拦下。","Only an explicit denial without a payload matches. A timeout is inconclusive.")],
    rows:[tr("查询选中的行","Selected rows"),tr("仅统计要求行记录且允许查询的条件。此项和返回值可同时计入，不能相加。","Only eligible checks that require row evidence. These overlap the response counts.")]
  };
  if(r.summary.evidence.after.refusal_rows)labels.refusal_rows=[
    tr("拒绝场景的选中行","Selection on refusal"),
    tr("单独要求拒绝时不取回任何业务行。记录缺失与观测到空集不同。","These refusals must select no business rows. Missing evidence differs from an observed empty result.")
  ];
  const sum=x=>x.match+x.mismatch+x.unknown;
  const legend=[tr("符合","Match"),tr("不符","Mismatch"),tr("不确定","Unknown")];
  const lines=g=>{
    const counts=r.summary.evidence.after[g], n=sum(counts);
    if(!n)return '';
    const renderLine=k=>{
      const total=r.summary.evidence[k][g];
      const parts=[total.match,total.mismatch,total.unknown];
      return `<div class="tally"><code>${esc(r[k])}</code>
        <div class="measure" aria-hidden="true">${parts.map((q,i)=>q?`<span class="t${i}" style="flex:${q}"></span>`:"").join('')}</div>
        <span>${parts.map((v,i)=>`<span class="cell t${i}" title="${legend[i]}" aria-label="${legend[i]} ${v}">${v}</span>`).join('')}</span></div>`;
    };
    return `<section><h3>${labels[g][0]} <small>${n} ${tr("种条件","conditions")}</small></h3>
      ${renderLine("before")}${renderLine("after")}<p>${labels[g][1]}</p></section>`;
  };
  return `<dialog id="overall" aria-labelledby="overallTitle">
    <div class="dialogTitle"><h2 id="overallTitle">${tr("发布判断依据","Release evidence")}</h2>
    <button class="square" id="closeOverall" aria-label="${tr("关闭","Close")}">${icon("cross")}</button></div>
    <p>${tr("每个测试条件只计一次，两轮复测不重复计数。任一项明确失败就暂缓发布，缺失证据也需复核。","Each condition counts once across the two runs. A confirmed failure blocks release. Incomplete evidence requires review.")}</p>
    <div class="tallyKey">${legend.map((v,i)=>`<span class="cell t${i}">${v}</span>`).join("")}</div>
    ${Object.keys(labels).map(lines).join("")}
    <div class="explain">${tr("行记录只覆盖适配器实际观察到的结果行。通过的范围仅限本次约定和输入。","Row evidence covers only selected rows seen by the adapter. Passing applies only to the contract and inputs tested.")}</div>
  </dialog>`;
}

function summary(r) {
  const status= r.verdict==='fail'?tr('暂缓发布','Hold release'):r.verdict==='review'?tr("需复核","Review required"):tr('检查通过','Checks passed');
  const context=gallery?.context(), plan=orderPlan(r);
  const sub=plan?tr("目标始终是原始第 "+plan.target+" 条。分别修改每条记录，检查结果是否只随目标改变。","The target is always original row "+plan.target+". Edit one record at a time and check that the response follows only the target."):context?context.intro:example?tr("固定同一张订单，每次只改一个条件，核对工具是否仍然返回正确客户的数据。","Keep the order fixed. Change one condition at a time and check whose data the tool returns."):tr("在相同输入下核对两个版本。逐项查看独立预期、返回变化与选中行证据。","Compare both builds against the same contract. Inspect expected outputs and selected rows.");
  const fileControl=`<div class="fileControl">
      <div class="kicker"><i></i>${imported?tr("已打开本地报告","Local file"):example?tr('本地合成实验','Synthetic demo'):tr("本地回归报告","Local comparison")}<em>/</em><code>${esc(r.suite)}</code></div>
      ${gallery?gallery.selector():""}
      <button id="openFile" aria-haspopup="dialog">${icon("file",14)}${tr("打开报告","Open report")}</button>
      ${imported?`<button id="closeFile">${icon('back',14)}${tr("返回原报告","Restore original")}</button>`:""}
    </div>`;
  const sw=example?`<div class="switch" role="group" aria-label="${tr('对照版本','Comparison build')}">
    <button data-build="0" aria-pressed="${!build}">${tr('候选版','Candidate')} <b>v2</b></button>
    <button data-build="1" aria-pressed="${!!build}">${tr('修复版','Patched')} <b>v2-fixed</b></button>
    </div>`:`<span class="genericversion"><code>${esc(r.after)}</code></span>`;
  return `<section class="headline">
    <div>${fileControl}
    <div class="title"><h1>${plan?tr("记录查询回归报告","Lookup regression review"):context?context.title:example?tr('订单查询回归报告','Order lookup review'):tr('工具版本对照','Release comparison')}</h1><button id="decision" aria-haspopup="dialog" aria-label="${status} · ${tr('发布判断依据','Review release evidence')}">${pill(r.verdict,status)}${icon('info',15)}</button></div>
    <p>${sub}</p></div>
    <div class="compare">${icon('branch',15)}<span>${tr('基准','Base')} <b>${esc(r.before)}</b></span>${icon('next',15)}${sw}</div></section>`;
}
function casesFor(r){return r.cases.filter(c=>filter==="all"||c.gate===filter);}
function list(r,visible) {
  if(gallery?.context())return gallery.side(r);
  const plan=orderPlan(r);
  const short=c=>example?titles(c.id)[0]:plan?plan.current(c).name:c.id;
  const counts=["all","fail","review","pass"].map(k=>[k,r.cases.filter(c=>k==='all'||c.gate===k).length]);
  return `<aside class="${menu?'open':''}" aria-label="${tr('用例列表','Test cases')}">
    <button id="case-menu" aria-expanded="${menu}" aria-controls="casenav">${icon('list')} ${tr('切换用例','Cases')}<span>${esc(short(visible.find(c=>c.id===selected)))}</span>${icon('select')}</button>
    <div id="casenav">
    <div class="filter">${counts.filter(([,n])=>n>0).map(([k,n])=>`<button data-filter="${k}" aria-pressed="${filter===k}">${k==='all'?tr('全部','All'):word(k)} <span>${n}</span></button>`).join('')}</div>
    <div class="caseList">${visible.map(c=>`<button class="caseItem ${c.gate}" data-case="${esc(c.id)}" aria-current="${c.id===selected}">
      <span class="nr">${idx(r.cases.indexOf(c))}</span>
      <span class="caseLabel">${esc(short(c))}
      <small>${example||plan?esc(c.id):esc(c.tool)}</small></span>
      <span class="tinyStatus"><i></i>${word(c.gate)}</span>
    </button>`).join('')}</div></div>
    <div class="local">${icon('database',15)}<span>${tr('离线报告','Offline report')}<em>·</em>${r.summary.baseline_calls+r.summary.candidate_calls} ${tr("次调用","calls")}</span></div>
  </aside>`;
}
function hint(c){
  if(c.gate==="pass")return tr("候选版满足本用例的预期。结论限于当前请求和已观察的证据。","The candidate satisfies this case for the supplied inputs and observations.");
  if(c.before.incomplete&&c.after.verdict==="pass")return tr("新版通过，基准版证据不足。需要补齐基准记录后才能判断版本变化。","The candidate passed, but the baseline needs more evidence to assess the change.");
  return tr("选中下方任一条件，核对两版结果与各自的判定依据。","Select a condition to inspect both versions and their findings.");
}

function sampleValue(c, p, right) {
  const value=bundle.sample[right?build+1:0][c.id][p.id];
  return value==="denied"||value==="unmasked"?word(value):value;
}
// The overall verdict can fail on either dimension. Never use it to colour
// an output, a row check or an individual response status.
function evidenceState(result){
  return result==="match"?"pass":result==="off"?"off":result==="unknown"?"review":"fail";
}
function evidenceInfo(w,key){
  const rows=key==="source";
  const name=rows?tr("选中行","Rows"):w.kind==="deny"?tr("拒绝","Refusal"):tr("输出","Output");
  // A legacy unexpected denial leaves a required selection unverifiable.
  const result=rows&&w.source==="off"&&w.kind!=="deny"?"unknown":w[key];
  const status=result==="off"?tr("未核对","Unchecked"):word(result);
  return {name,status,state:evidenceState(result),label:name+" · "+status};
}
function evidenceMark(w,key,mode="full",sample){
  const {name,status,state,label}=evidenceInfo(w,key);
  const mark=state==="off"?"—":icon(state==="pass"?"ok":state==="fail"?"stop":"help",14);
  const text=mode==="matrix"?sample??name:mode==="status"?status:label;
  const detail=mode==="status"?({fail:" bad",review:" unsure"}[state]||""):"";
  return `<span class="evidenceMark ${key}${detail} ${state}" title="${label}" aria-label="${label}${sample===undefined?'':' · '+esc(sample)}">${mark}<span>${esc(text)}</span></span>`;
}
function evidencePair(w){
  return `<div class="evidencePair">${evidenceMark(w,"value")}${evidenceMark(w,"source")}</div>`;
}
function fetchEvidence(r,c,a,w){
  if(c.expected_rows===undefined)return "";
  const deny=w.kind==="deny";
  const rule=deny?tr("应拒绝且取回 0 行","Must refuse and fetch 0 rows"):
    tr(`每轮应命中 ${c.expected_rows} 个目标 ID`,`Target IDs per run · ${c.expected_rows}`);
  const labels=en?["Run","Reply","Rows","Hit","Other","No ID"]:["轮次","响应","取回","命中","额外","未识别"];
  const attempt=(item,i)=>{
    const start=`<tr data-attempt="${i+1}"><th scope="row">${idx(i)}</th>`;
    if(!item)return start+`<td class="review" colspan="5">${tr("未调用","No call")}</td></tr>`;
    const {status,count,complete,matched,other,unknown}=item;
    const response=status==="unavailable"?tr("不可用","Unavailable"):word(status);
    const replyState=status==="unavailable"?"review":(status==="denied")!==deny?"fail":"";
    const reply=`<td class="${replyState}">${response}</td>`;
    if(count===undefined)return start+reply+`<td class="review" colspan="4">${tr("未观测行","Rows unobserved")}</td></tr>`;
    const short=!deny&&status==="ok"&&complete&&matched+unknown<c.expected_rows;
    return start+reply+`<td class="${deny&&count?"fail":complete?"":"review"}">${complete?"":"≥"}${count}</td>
      <td class="${short?"fail":""}">${matched}</td><td class="${other?"fail":""}">${other}</td>
      <td class="${unknown?"review":""}">${unknown}</td></tr>`;
  };
  const table=(side,world)=>`<table class="fetchTable" data-side="${side}">
    <caption>${side==="before"?tr("基准","Before"):tr("候选","After")} <code>${esc(r[side])}</code></caption>
    <thead><tr>${labels.map(t=>`<th scope="col">${t}</th>`).join("")}</tr></thead>
    <tbody>${world.fetches.map(attempt).join("")}</tbody></table>`;
  const partial=[...a.fetches,...w.fetches].some(f=>f?.complete===false);
  return `<div class="fetchEvidence">
    <div class="fetchRule"><b>${tr("取行记录","Fetch log")}</b><span>${rule}</span></div>
    <div class="fetchPair">${table("before",a)}${table("after",w)}</div>
    <div class="fetchNote">${tr("取回包含重复行。命中和额外按 ID 去重，未识别按行计数。","Rows include repeats. Hit and Other count distinct IDs. No ID counts unidentified rows.")}
    ${partial?tr("≥ 表示观测不完整，只能确认下限。","≥ marks a lower bound from a partial observation."):""}</div>
  </div>`;
}
function visual(c,w) {
  if(!example)return gallery?.roleView(w)||orderPlan(getReport())?.current(c).layout(w)||'';
  const isPhone=c.id==="mask", isCut=probe==="cutoff", who=probe==="neighbor";
  const left=isPhone?[tr("隐藏前缀","Prefix"),tr("可见尾号","Suffix")]:[tr("订单买家","Buyer"),tr("另一客户","Other")];
  const values=isPhone?[probe==="prefix"?tr("已改","New"):"••••",probe==="suffix"?"0086":"0173"]:[probe==="buyer"?"B":"A",who?"B":"A"];
  const change=isPhone?[probe==="prefix",probe==="suffix"]:[probe==="buyer",who];
  const inputs=left.map((label,i)=>`<div class="entry ${change[i]?'edit':''}"><span class="avatar a${i}">${isPhone?icon(i?'eye':'stop',15):tr(i?'乙':'甲',i?'Bo':'Ava')}</span><span class="rowname">${isPhone?"":`<span class="miniName">${tr(i?"乙":"甲",i?"Bo":"Ava")} · </span>`}${label}</span><b>${change[i]&&!isPhone?'<small>A → </small>':''}${values[i]}</b></div>`).join('');
  const predicted=bundle.expected[c.id][w.id];
  const outputs=[false,true].map(side=>`<div class="entry ${side?'observed '+evidenceState(w.value):''}"><span>${side?tr('本次返回','Observed'):tr('契约预期','Expected')}</span><b>${side?sampleValue(c,w,true):predicted==="denied"?word(predicted):predicted}</b></div>`).join('');
  const focus=isCut?tr("已撤权","Revoked"):tr("查询甲","For Ava");
  return `<div class="visual" aria-label="${tr('当前测试的合成数据','Synthetic records for this check')}">
    <div class="inputs">${inputs}</div><div class="join"><span>${icon(isCut?'stop':'branch',14)} ${focus}</span></div>
    <div class="outputs">${outputs}</div>
  </div>`;
}
function details(c, w, prev) {
  const side=(p,name)=>`<div class="observations"><b>${esc(name)}</b><span>${p.calls} ${tr("次调用",p.calls===1?"call":"calls")}</span>
    ${c.requires_sources?evidencePair(p):evidenceMark(p,"value")}
    ${pill(p.verdict)}</div>`;
  const findings=(p,title)=>p.codes.map(k=>`<div class="finding"><code>${esc(title)} / ${esc(k)}</code><span>${esc(finding(k,p))}</span></div>`).join("");
  const note=w.expect_no_rows?tr("此条件还要求选中行为空。核对的是返回给工具的业务行，无法覆盖数据库内部扫描。","This condition also requires an empty selection of business rows. Internal scans are outside this check."):
    w.kind==="deny"?tr("此条件只核对拒绝响应，无法确认拒绝前是否取过业务行。","This condition checks only the refusal. It cannot establish whether the tool first fetched any rows."):example?titles(c.id)[4]:
    c.requires_sources?tr("核对的是适配器独立观测的选中行，无法确定未记录的内部访问。","Only selected rows supplied by the observer are checked. Internal reads may not be visible."):
    tr("本次只验证返回结果。相同的输出无法证明工具选中了正确记录。","Outputs alone cannot establish which records were selected.");
  const r=getReport();
  return `<div class="inspect"><div class="inspectHead"><code>${esc(w.id)}</code><span>${tr("跨版本输出","Output delta")} · ${word(c.output_delta[w.id])}</span></div>
    ${side(prev,r.before)}${side(w,r.after)}
    ${findings(prev,r.before)}${findings(w,r.after)}<p>${note}</p>
    </div>`;
}
function matrix(c){
  const r=getReport();
  const heading=(part)=>example ? esc(part) : `<span class="buildName">${esc(part)}</span>`;
  const plan=orderPlan(r);
  const label= (p) => example?word(p.id):gallery?.context()?gallery.probeName(p.id):plan?plan.condition(p):p.id;
  const row=(p,i)=>{
    const a=c.before.worlds[i];
    const answer=(d,right)=>{
      const value=example?sampleValue(c,d,right):undefined;
      if(!c.requires_sources)return `<b class="outputValue ${evidenceState(d.value)}">${esc(value??word(d.value))}</b>`;
      return `<span class="matrixPair"><span class="buildReader">${esc(right?r.after:r.before)}</span>${evidenceMark(d,"value","matrix",value)}${evidenceMark(d,"source","matrix")}</span>`;
    };
    return `<button data-probe="${esc(p.id)}" aria-pressed="${probe===p.id}" class="testrow ${p.verdict}">
     <span><i></i>${esc(label(p))}</span><span class="kind">${p.kind==="base"?tr("符合预期","Exact match"):word(p.kind)}</span>
     ${answer(a,false)}${answer(p,true)}
     <span class="tableStatus">${icon(p.verdict==='pass'?'ok':p.verdict==='fail'?'stop':'help',14)}${word(p.verdict)}</span>
    </button>`;
  };
  return `<div class="matrix">
  <div class="tablehead"><span>${tr('测试条件','Condition')}</span><span class="kind">${tr('约定','Rule')}</span>
  <span>${heading(r.before)}</span><span>${heading(r.after)}</span><span>${tr("新版判定","Candidate")}</span></div>
  ${c.after.worlds.map(row).join("")}</div>`;
}
const incompleteCodes=new Set(["MISSING_CALL","UNAVAILABLE","UNSTABLE","SOURCE_MISSING"]);
function explainProblem(w) {
  const certain=w.codes.find(k=>!incompleteCodes.has(k));
  const missing=w.codes.find(k=>incompleteCodes.has(k));
  return [certain,missing].filter(Boolean).map(k=>finding(k,w)).join(en?" ":"");
}
function explanation(c,w,a) {
  const intro=example?tr("原始数据都为 A，单次快照无法区分两位客户。","Both customers start at tier A. A single snapshot cannot distinguish them."):"";
  const specific=gallery?.roleNote(w);
  if(specific)return specific;
  if(example&&c.id==="silent-read"&&w.source==="different")return tr("应只取甲，实际取回了甲和乙。","Only Ava’s row was expected. The query returned Ava and Bo.");
  if(w.codes.length)return w.expect_no_rows?refusalNote(w):explainProblem(w);
  if(a.codes.some(k=>incompleteCodes.has(k))){
    return tr("新版满足本条件，基准版证据不完整。","The candidate matches, but the baseline evidence is incomplete. ")+explainProblem(a);
  }
  if(a.verdict==="fail")return tr("新版满足本条件。基准版曾有明确错误。","The candidate matches. The baseline failed this condition.");
  if(w.expect_no_rows)return refusalNote(w);
  if(w.kind==="deny")return tr("工具明确拒绝，未返回业务数据。此条件未核对拒绝前的取行情况。","The tool refused without returning business data. Row selection before refusal was not checked.");
  if(!example) return tr("本条件下，两版的响应和所需证据都符合约定。","Both builds meet this condition, including the required evidence.");
  if(c.id==="same-answer"&&w.kind==="base")return intro;
  if(w.kind==="invariant")return tr("改动不应影响的值后，查询结果保持不变。","Changing this unrelated value left the result unchanged.");
  if(w.kind==="responsive")return tr("工具对目标记录的变化给出了预期结果。","The response tracks the intended change.");
  return tr("返回与原始预期一致。选择另一项条件，继续验证。","The original values match. Select another condition for more evidence.");
}
function panel(c,visible) {
  const r=getReport(),loc=visible.indexOf(c),pos=r.cases.indexOf(c);
  const line=example?titles(c.id):null;
  const plan=orderPlan(r);
  const label=plan?plan.current(c).name:line?line[build ? 5 : 1]:gallery?.context()?.label||esc(c.id);
  const description=line?line[2+build]:gallery?.context()?.description||hint(c);
  const i=c.after.worlds.findIndex(w=>w.id===probe);
  const w=c.after.worlds[i],a=c.before.worlds[i];
  const infoStatus=w.verdict==="pass"&&a.codes.some(k=>incompleteCodes.has(k))?"review":w.verdict;
  const candidate=c.requires_sources?`<small>${tr("候选版","Candidate")}</small>${evidencePair(w)}`:"";
  const iter=(step,name,title)=>`<button data-step="${step}" class="square" aria-label="${title}" title="${title}" ${visible.length<2?'disabled':''}>${icon(name)}</button>`;
  const badges=`<span class="caseKey">${idx(pos)} <em>/</em> <bdi>${esc(c.tool)}</bdi></span>
      <span class="mode">${icon(c.requires_sources?"database":"eye",14)}${c.requires_sources?tr("输出与选中行","Output + rows"):tr("仅输出","Output only")}</span>`;
  return `<article id="detail" aria-labelledby="casetitle" tabindex="-1">
    <div class="meta">${badges}<div class="arrows" ${gallery?.context()?'hidden':''}>${iter(-1,'back',tr('上一项','Previous case'))}${iter(1,'forward',tr('下一项','Next case'))}</div></div>
    <h2 id="casetitle">${label}</h2>
    <p class="intro">${description}</p>
    <div class="lab">
      <div class="choices" role="group" aria-label="${tr("切换测试条件","Select a condition")}">${example?c.after.worlds.map(x=>`<button data-probe="${x.id}" aria-pressed="${x.id===probe}">${word(x.id)}</button>`).join(""):`<code>${esc(w.id)}</code><span>${plan?plan.condition(w):word(w.kind)}</span>${candidate}`}</div>
      ${visual(c,w)}
      ${fetchEvidence(r,c,a,w)}
      <div class="callout ${infoStatus}" role="status">${example&&c.requires_sources?evidencePair(w):icon(infoStatus==="fail"?'stop':infoStatus==="review"?'help':'ok',17)}<span>${esc(explanation(c,w,a))}</span></div>
    </div>
    <div class="tablelabel"><h3>${tr("逐项核对","Check results")}</h3><span>${word(c.transition)} <em>·</em> ${tr('每项计划两轮','Two runs expected')}</span></div>
    ${matrix(c)}
    <details id="evidence" ${!example?'open':''}><summary>${icon('file',15)} ${tr("查看判定依据","Inspect the evidence")} <code>${esc(w.id)}</code>${icon('select',15)}</summary>
    ${details(c,w,a)}</details>
  </article>`;
}

function instructions() {
  const tips=example?[
    [tr("先选一张订单","Start with one order"),tr("订单 O17 属于甲，甲和乙的初始会员等级都是 A。先打开“同值错配”，切换到“原始数据”，两个版本的回答完全一样。","Order O17 belongs to Ava. Both customers start at tier A. In Wrong customer, select Original to see identical answers.")],
    [tr("只改一个条件","Change one condition"),tr("只改乙，甲的结果应该不变。只改甲，甲的结果应该更新。这两个检查相互补充，能区分错配和旧值。","Editing Bo must not affect Ava. Editing Ava must update her answer. Together these distinguish an irrelevant dependency from a stale response.")],
    [tr("检查输出背后的行","Look behind the output"),tr("选择“多取一行”。每个输出都一样，但数据库交给工具的记录多了一行。切到修复版，看原问题是否消失。","Select Extra selected row. All answers agree, but the query selected another record too. Switch to Patched to inspect the fix.")],
  ]:[
    [tr("选中用例","Select a case"),tr("按用例判定筛选，选择条件查看两版证据。每个版本都单独对照预期，旧版不是正确性的依据。","Filter by case decision and select a condition. Both builds are assessed against independent expectations.")],
    [tr("先看证据","Read the evidence"),tr("跨版本输出只比较稳定的返回状态和内容。即使输出相同，选中行也可能不同。查看两个版本的依据判断原因。","The delta compares stable responses. Identical outputs can still hide different source rows. Inspect the evidence per build.")],
    [tr("认识限制","Know the limits"),tr("只使用测试端控制的合成数据。独立观察结果取决于适配器是否正确，不能证明未观测到的访问。","Use controlled synthetic fixtures. Evidence depends on the adapter. Unobserved access is outside this result.")],
  ];
  return `<dialog id="manual" aria-labelledby="manual-title"><div class="dialogTitle"><h2 id="manual-title">${tr("如何读这份报告","Reading this report")}</h2><button class="square" id="close" aria-label="${tr('关闭','Close')}">${icon('cross')}</button></div>
  ${tips.map(([t,d],i)=>`<section><h3><span>${idx(i)}</span> ${t}</h3><p>${d}</p></section>`).join("")}
  <div class="explain">${tr("失败表示已观察到与约定矛盾的证据。待核实表示记录不足，暂不放行。通过限于已测试的场景。","A failure is an observed contradiction. Review means evidence is incomplete and the release is held. Passing covers only the tested fixtures.")}</div>
  <h3>${tr("本地复现","Run locally")}</h3>
  ${example?`<p>${tr("在源码根目录使用 Python 3.11 或以上版本，选一个新的输出目录。第二条命令预期以 1 退出。","In a source checkout, use Python 3.11+ and a new directory. The second command intentionally exits with 1.")}</p>
  <pre>python3 run.py demo --out replay
python3 run.py check replay/contract.json replay/v1.json replay/v2.json
python3 run.py check replay/contract.json replay/v1.json replay/v2-fixed.json</pre>`:
    gallery?.context()?`<p>${tr("在对照条件下展开“查看复算命令”。请使用写明的依赖和新输出目录。","Open Reproduce below the comparison list. Use the indicated dependencies and a fresh output directory.")}</p>`:
    `<p>${tr("重新运行生成本报告的 Python 测试，或用原始契约和两份采集文件运行下列命令。替换示例路径。报告本身不包含原始值，无法单独还原测试。","Rerun the Python test that produced this report, or use its contract and two captures. Replace the example paths below. A report does not contain the original observations.")}</p>
    <pre>rowprobekit check contract.json before.json after.json --out new-report</pre>`}
  <p>${tr("导出只含当前对照的 JSON，含公开标识和契约指纹。请使用合成代号。","Exports the selected comparison, including public identifiers and the contract fingerprint. Use synthetic IDs.")}</p></dialog>`;
}
function render(focusId) {
  document.documentElement.lang=en?"en":"zh-CN";
  if(sequenceReceipt || desk || (studio && !studio.report())){
    app.innerHTML=sequenceReceipt?sequenceReceipt.standalone():desk?desk.standalone():bar()+studio.body();
    writeHash();
    if(focusId)app.querySelector(focusId)?.focus({preventScroll:true});
    return;
  }
  const r=getReport();
  const visible=casesFor(r);
  let c=visible.find(x=>x.id===selected)||visible.find(x=>x.gate===r.verdict)||visible[0];
  if(c.id!==selected){selected=c.id;probe=""}
  pick(c);
  const detailWasOpen=document.getElementById("evidence")?.open;
  const lastScroll=document.querySelector('.caseList')?.scrollTop;
  document.title=`RowProbeKit · ${r.suite} · ${r.after}`;
  app.innerHTML=bar()+`<main class="wrap">${summary(r)}
    <div class="workbench">${list(r,visible)}${panel(c,visible)}</div>
    <footer><span>RowProbeKit <em>/</em> ${tr("本地回放","Local replay")}</span><span title="${r.contract_sha256}">${tr("契约指纹","Contract SHA-256")} · <code>${r.contract_sha256.slice(0,16)}</code></span></footer>
    </main>${readDialog()}${overall(r)}${instructions()}${studio?studio.dialogs():''}`;
  if(lastScroll)app.querySelector('.caseList').scrollTop=lastScroll;
  gallery?.revealPair();
  if(detailWasOpen!=null)document.getElementById('evidence').open=detailWasOpen;
  writeHash();
  if(focusId)app.querySelector(focusId)?.focus({preventScroll:true});
}
app.addEventListener("click",event=>{
  const button=event.target.closest('button');
  if(!button)return;
  const ds=button.dataset,r=getReport();
  if(sequenceReceipt?.handle(button)||desk?.handle(button)||studio?.handle(button))return;
  if(ds.variant&&gallery){gallery.choose(ds.variant);return;}
  if(button.id==='openFile'){
    const dlg=document.getElementById("reader");
    dlg.querySelector("#readError").textContent="";
    dlg.showModal();return;
  }
  if(button.id==='closeReader'){reading++;document.getElementById("reader").close();return;}
  if(button.id==='choose'){document.getElementById("reportfile").click();return;}
  if(button.id==='closeFile'){changeReport(null);return;}
  if(button.id==='decision'){document.getElementById("overall").showModal();return;}
  if(button.id==='closeOverall'){document.getElementById("overall").close();return;}
  if(button.id==='guide'){document.getElementById("manual").showModal();return;}
  if(button.id==='close'){document.getElementById("manual").close();return;}
  if(button.id==='export'){
    const a=document.createElement('a');
    const pretty=new Blob([JSON.stringify(r,null,2)+'\n'],{type:"application/json"});
    const url=URL.createObjectURL(pretty.size<=8388608?pretty:new Blob([JSON.stringify(r)],{type:"application/json"}));
    a.href=url;
    a.download=`rowprobekit-${r.suite}-${r.after}.json`;
    a.click();
    setTimeout(()=>URL.revokeObjectURL(url),2000);
    return;
  }
  if(button.id==='case-menu'){menu=!menu;render('#case-menu');return;}
  if(button.id==='lang'){en=!en;render('#lang');return;}
  if(ds.build!=null){build=Number(ds.build);filter='all';render(`[data-build="${build}"]`);return;}
  if(ds.filter){filter=ds.filter;render(`[data-filter="${filter}"]`);return;}
  if(ds.probe){
    probe=ds.probe;
    const type=button.classList.contains('testrow')?'.matrix':'.choices';
    render(`${type} [data-probe="${probe}"]`);
    return;
  }
  if(ds.case || ds.step) {
    const visible=casesFor(r);
    const i=visible.findIndex(c=>c.id===selected);
    selected=ds.case||visible[(i+Number(ds.step)+visible.length)%visible.length].id;
    menu=false;probe="";
    const mobile=matchMedia("(max-width: 820px)").matches;
    render(ds.step?`[data-step="${ds.step}"]`:mobile?'#case-menu':`[data-case="${selected}"]`);
    if(ds.case&&mobile)document.getElementById("case-menu").scrollIntoView({block:"start"});
    if(!mobile)app.querySelector('.caseItem[aria-current=true]')?.scrollIntoView({block:"nearest"});
  }
});
app.addEventListener("click",e=>{if(["manual","overall","reader"].includes(e.target.id)&&e.target===e.target.closest("dialog")){
  const rect=e.target.getBoundingClientRect();
  if(e.clientX<rect.left||e.clientX>rect.right||e.clientY<rect.top||e.clientY>rect.bottom)e.target.close();
}});
bindReader();
if(gallery)gallery.bind();
if(studio)studio.bind();
if(desk)desk.bind();
if(sequenceReceipt)sequenceReceipt.bind();
render();

