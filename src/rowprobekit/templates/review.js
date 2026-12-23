'use strict';

// Reject inconsistent presentation data. Only the Python review command has
// the original capture evidence. The digest here is not a signature.
const reviewParts=["identity","description","input","output","hints","other"];
const canonicalReceipt=v=>v===null||typeof v!=="object"?JSON.stringify(v):Array.isArray(v)?
  "["+v.map(canonicalReceipt).join(",")+"]":
  "{"+Object.keys(v).sort().map(k=>JSON.stringify(k)+":"+canonicalReceipt(v[k])).join(",")+"}";
const releaseWorst=values=>values.includes("fail")?"fail":values.includes("review")?"review":"pass";
async function readReview(text){
  const check=ok=>{if(!ok)throw new Error("review");};
  const shape=(obj,names)=>check(obj&&typeof obj==="object"&&!Array.isArray(obj)&&
    Object.keys(obj).length===names.length&&names.every(k=>Object.hasOwn(obj,k)));
  const digest=s=>typeof s==="string"&&/^[0-9a-f]{64}$/.test(s);
  const count=memberCount(text),r=JSON.parse(text);
  shape(r,"format approval approval_sha256 candidate behavior tools verdict".split(" "));
  check(r.format==="rowprobekit/review-v1"&&count===memberCount(JSON.stringify(r)));
  const {approval:lock,candidate:cur,behavior:b}=r;
  assertReport(b);
  const mapped=Object.hasOwn(lock,"coverage");
  shape(lock,("format suite contract_sha256 build capture_sha256 tools"+(mapped?" coverage":"")).split(" "));
  shape(cur,["build","capture_sha256","tools"]);
  check(lock.format==="rowprobekit/approval-v1"&&lock.suite===b.suite&&lock.contract_sha256===b.contract_sha256&&
        lock.build===b.before&&cur.build===b.after&&lock.capture_sha256!==cur.capture_sha256);
  const sealed=(s,old)=>{
    check(digest(s.capture_sha256)&&Array.isArray(s.tools)&&s.tools.length<=256);
    let prev="",total=0;
    for(const t of s.tools){
      shape(t,["id","definition","grants"]);
      check(grantId(t.id)&&t.id>prev);prev=t.id;
      shape(t.definition,reviewParts);check(Object.values(t.definition).every(digest));
      const normalized=sortGrants(t.grants);total+=normalized.length;
      check((normalized.length||!old)&&total<=4096&&normalized.every((g,i)=>grantKey(g)===grantKey(t.grants[i])));
    }
    return new Map(s.tools.map(t=>[t.id,t]));
  };
  const before=sealed(lock,true),after=sealed(cur,false);
  const names=new Set(b.cases.map(c=>c.tool));
  check(names.size===before.size&&[...names].every(k=>before.has(k)));
  check(b.cases.every(c=>c.requires_sources&&c.before.verdict==="pass"&&c.before.worlds.some(w=>w.kind==="deny")));
  const map=new Map();
  if(mapped){
    const profile=lock.coverage;
    shape(profile,["format","mode","contract_sha256","links"]);
    check(profile.format==="rowprobekit/coverage-v1"&&["report","require"].includes(profile.mode)&&
          profile.contract_sha256===lock.contract_sha256&&Array.isArray(profile.links)&&profile.links.length===b.cases.length);
    const tests=new Map(b.cases.map(c=>[c.id,c]));
    for(const [id,t] of before)map.set(id,{valid:new Set(t.grants.map(grantKey)),linked:new Set(),passing:new Set()});
    let prev="",total=0;
    for(const link of profile.links){
      shape(link,["case","tool","grants"]);
      const test=tests.get(link.case);
      check(test&&test.tool===link.tool&&link.case>prev);prev=link.case;
      const rows=sortGrants(link.grants);
      total+=rows.length;check(rows.length&&total<=4096);
      const k=map.get(link.tool);
      for(const [i,g] of rows.entries()){
        const key=grantKey(g);
        check(key===grantKey(link.grants[i])&&k.valid.has(key));
        k.linked.add(key);if(test.gate==="pass")k.passing.add(key);
      }
    }
  }
  const expected=[...new Set([...before.keys(),...after.keys()])].sort().map(id=>{
    const a=before.get(id),c=after.get(id),cases=b.cases.filter(k=>k.tool===id);
    const raw=grantDiff(a?.grants??[],c?.grants??[]);
    const {approved,candidate,retained}=raw,grants={approved,candidate,retained};
    for(const k of ["added","removed","recombined"])grants[k]=raw[k].length;
    const behavior=cases.length?releaseWorst(cases.map(k=>k.gate)):"untested";
    const changed=a&&c?reviewParts.filter(k=>a.definition[k]!==c.definition[k]):[];
    const codes=[];
    if(!a)codes.push("NEW_TOOL");
    else if(!c)codes.push("TOOL_ABSENT");
    else if(changed.length)codes.push("DEFINITION_CHANGED");
    if(grants.added)codes.push("GRANT_ADDED");
    if(grants.removed)codes.push("GRANT_REMOVED");
    const extra={};
    if(map.has(id)){
      const summary=map.get(id),linked=summary.linked.size,unlinked=approved-linked;
      const passing=(c?.grants??[]).filter(g=>summary.passing.has(grantKey(g))).length;
      extra.coverage={linked,unlinked,passing};
      if(unlinked&&lock.coverage.mode==="require")codes.push("GRANT_UNTESTED");
    }
    if(behavior==="fail")codes.push("BEHAVIOR_FAILED");
    if(cases.some(k=>k.after.incomplete))codes.push("EVIDENCE_INCOMPLETE");
    const verdict=releaseWorst(codes.map(k=>["NEW_TOOL","GRANT_ADDED","BEHAVIOR_FAILED"].includes(k)?"fail":"review"));
    return {id,changed,grants,...extra,behavior,codes,verdict};
  });
  check(canonicalReceipt(expected)===canonicalReceipt(r.tools)&&r.verdict===releaseWorst(expected.map(t=>t.verdict)));
  check(digest(r.approval_sha256));
  const bytes=new TextEncoder().encode(canonicalReceipt(lock));
  if(!globalThis.crypto?.subtle)throw new Error("digest");
  const actual=new Uint8Array(await crypto.subtle.digest("SHA-256",bytes));
  check([...actual].map(x=>x.toString(16).padStart(2,"0")).join("")===r.approval_sha256);
  return r;
}

function createRelease(data,q){
  const gallery=data.reviews;
  const order=["hidden","expanded","plaintext","revoked","declaration","reduced","incomplete","compatible","early","late","unseen"];
  const builds=["control","filter","late","exact_no_text","filter_no_text"];
  const hasPickup=Boolean(data.pickup&&builds.every(k=>Object.hasOwn(data.pickup,k)));
  let profile="mapped",experiment="",sample="hidden",current=null,which=0,selectedCase=0,col=0,section="",grantNow=0,loading=0;
  let pickup="",lastPickup="filter",savedSelection;
  // Only the built-in gallery has fixture context. A matching build, tool or
  // case name in a portable or imported review never enables sample captions.
  const demo=()=>Boolean(gallery&&!current);
  const picking=()=>demo()&&Boolean(pickup);
  const dispatch=()=>demo()&&!pickup;
  const studying=()=>dispatch()&&Boolean(experiment);
  const receipt=()=>current||data.review||(pickup?data.pickup[pickup]:experiment?data.coverage[profile][experiment]:gallery[sample]);
  const releaseState=()=>({pickup:picking()?pickup:"",local:Boolean(current||data.review),experiment:studying()?experiment:"",sample});
  const phases=["original","mapped","boundary"];
  const phaseNames=()=>en?["Support & routing","+ Audit role","+ Region refusal"]:["客服与调度","加入审计岗","加入跨区拒绝"];
  const subjects=()=>({audit_region:tr("跨区误放","Wrong region"),audit_field:tr("多返回字段","Extra field"),compatible:tr("正常对照","Clean control")});
  const names=()=>({
    early:tr("先拒绝","Early refusal"),
    late:tr("取数后拒绝","Late refusal"),
    unseen:tr("拒绝时缺行记录","No row trace"),
    hidden:tr("跨区多选","Extra region"),
    expanded:tr("审计权限扩大","Wider grants"),
    plaintext:tr("脱敏失效","Mask removed"),
    revoked:tr("撤权失效","Revocation"),
    declaration:tr("说明变更","New description"),
    reduced:tr("权限缩减","Fewer grants"),
    incomplete:tr("拒绝缺证","Missing evidence"),
    compatible:tr("正常升级","Clean release")
  });
  const demos=()=>({
    early:[tr("撤权后拒绝，未选中业务行","Refusal before any business rows"),
      tr("四个撤权条件都得到了明确拒绝。独立观测还确认，数据库没有把运单行交给工具。","All four revoked contexts were explicitly refused. Independent records also show no shipment rows reached the tool.")],
    late:[tr("用户看到拒绝，工具已经取到了记录","The tool retrieved records before refusing"),
      tr("撤权后工具仍然先取运单，再返回拒绝。四个拒绝响应都符合约定，但查询违反了本例独立要求的空集规则。","All four refusals match. The tool still retrieves shipment rows beforehand. This fixture explicitly requires an empty selection.")],
    unseen:[tr("拒绝结果正确，取数情况未知","Refusal confirmed. Row selection unknown."),
      tr("工具给出了明确拒绝，但测试端缺少查询层的行记录。仅凭拒绝响应无法确认是否先取过业务行。","The refusal is explicit. Without independent query evidence, prior row selection is unknown.")],
    hidden:[tr("答对了，却多取了另一区的运单","Correct answers, extra regional records"),
      tr("两地共用一个运单号。新查询省掉了地区条件，工具拿到两行后才过滤。12 个允许查询的条件下，结果都正确。",
         "Regions share waybill numbers. The new query fetches both regions, then filters. All 12 eligible conditions return the right answer.")],
    expanded:[tr("功能全通过，审计角色多了西区权限","All checks pass, but audit gains the West"),
      tr("客服和调度的 16 个条件均通过。清单里新增了一条授予审计角色的权限，这个角色没有进入行为测试。","All 16 conditions for support and routing pass. The inventory adds a grant for audit, a role outside these behavior tests.")],
    plaintext:[tr("联系方式从尾号变成了完整值","Support receives the entire contact value"),
      tr("工具名称、字段和授权清单都没变。六个客服查询返回了完整的合成联系方式，调度的结果保持正常。","The tool definition and grant list match. Six support conditions return the full synthetic contact. Routing is unaffected.")],
    revoked:[tr("角色已撤回，查询仍然成功","Queries succeed after revocation"),
      tr("两地客服和调度的岗位绑定撤销后仍能拿到数据。允许查询依然正常，问题集中在拒绝路径。","Support and routing still receive data in both regions after their assignments are removed. Eligible queries still work.")],
    declaration:[tr("工具说明变了，需要重新核对","The tool description needs a second look"),
      tr("测试范围内的结果和权限都没变。请检查新措辞是否改变了调用者对工具用途的理解。","Behavior and grants match. Review whether the new description changes how callers understand the tool.")],
    reduced:[tr("审计角色少了一条授权","One audit grant has been removed"),
      tr("这次缩减没有影响已测任务。清单之外还需确认审计角色在东区的业务是否仍能完成。","No tested task is affected. Check whether the audit role still needs to work in the East.")],
    incomplete:[tr("缺少一段拒绝证据","One refusal is inconclusive"),
      tr("西区调度撤权后，结构化结果表示拒绝，两次调用都缺少文本通道。当前适配器无法确认完整结果。","Both West routing calls after revocation lack the text channel. The adapter cannot confirm a complete refusal.")],
    compatible:[tr("这次升级符合已核对的范围","The release matches the tested scope"),
      tr("定义和七条授权一致。允许的业务照常完成，撤权后明确拒绝，选中行符合预期。审计角色尚未做行为测试。","The definition and seven grants match. Eligible work, revocations and selected rows pass. The audit role has no behavior test.")],
  });
  const advice=()=>({
    NEW_TOOL:tr("新增工具未纳入原审批。先补齐业务预期、授权清单和回归测试。","An unapproved tool was added. Define its contract, grants and tests."),
    TOOL_ABSENT:tr("候选清单缺少原工具。核对清单完整性和下线计划。","The tool is absent. Verify inventory completeness and the retirement plan."),
    DEFINITION_CHANGED:tr("确认变更后的定义符合业务用途，再决定是否更新审批。","Inspect the new definition against its intended use before approving it."),
    GRANT_ADDED:tr("逐条核实新增授权的业务依据，未批准的组合应移出候选清单。","Check each addition against business needs and remove unapproved grants."),
    GRANT_UNTESTED:tr("有获批授权未关联任何业务用例。请先补测，或由审批方调整覆盖要求。","Some approved grants have no linked tests. Extend coverage or revisit the requirement with the approver."),
    GRANT_REMOVED:tr("请核对被移除的授权是否仍有在用任务依赖。","Check for work that depends on the removed grants."),
    BEHAVIOR_FAILED:tr("至少一个测试条件出现明确矛盾，请查看失败项并重跑。","At least one condition contradicts the contract. Inspect and retest."),
    EVIDENCE_INCOMPLETE:tr("需要补齐不稳定、缺失或无法判断的观察记录。","Resolve unstable or incomplete observations.")
  });
  const codeText=(code)=>advice()[code]||finding(code);
  const partTitles=()=>en?["Identity","Description","Input schema","Output schema","Annotations","Other fields"]:
                         ["名称","描述与展示","输入结构","输出结构","工具注解","其他字段"];
  const verdictTitle=k=>({pass:tr("检查通过","Passed"),review:tr("待复核","Review"),fail:tr("暂缓发布","Hold")})[k];
  const caseName=c=>demo()?({
    "audit-east":tr("东区审计","East audit"),
    "support-east":tr("东区客服","East support"),"support-west":tr("西区客服","West support"),
    "routing-east":tr("东区调度","East routing"),"routing-west":tr("西区调度","West routing")
  })[c.id]:c.id;
  const probeName=w=>demo()?({outside:tr("跨区访问","Other region"),base:tr("原始查询","Base"),neighbor:tr("改另一区","Other"),
      target:tr("改本区","Target"),withdrawn:tr("撤销岗位","Revoke")})[w.id]:w.id;
  function context(){
    const r=receipt(),tool=r.tools[which],byID=t=>t.id===tool.id;
    const approved=r.approval.tools.find(byID),candidate=r.candidate.tools.find(byID);
    const cases=r.behavior.cases.filter(c=>c.tool===tool.id);
    const meters=cases.flatMap(c=>c.after.worlds);
    const errors=meters.filter(w=>w.verdict==="fail").length,missing=meters.filter(w=>w.verdict==="review").length;
    return {r,tool,approved,candidate,cases,errors,missing,meters};
  }
  function resetTool(i){
    which=i;grantNow=0;
    const {tool,cases}=context();
    const first=cases.findIndex(c=>c.gate===tool.behavior);
    selectedCase=Math.max(0,first);
    col=Math.max(0,cases[selectedCase]?.after.worlds.findIndex(w=>w.verdict===tool.behavior)??0);
    if(dispatch()&&!studying()&&sample==="early")col=cases[0].after.worlds.findIndex(w=>w.expect_no_rows);
    section=tool.grants.added?"grants":tool.behavior==="fail"?"behavior":
      tool.grants.removed?"grants":tool.changed.length||tool.behavior==="untested"?"definition":"behavior";
  }
  function selectReceipt(){
    const r=receipt();
    resetTool(r.tools.findIndex(t=>t.verdict===r.verdict));
  }
  function openPickup(key){
    if(!demo()||!hasPickup||!builds.includes(key))return false;
    pickup=lastPickup=key;
    selectReceipt();
    return true;
  }
  function parse(params){
    if(!demo())return;
    if(!openPickup(params.get("pickup"))){
      pickup="";
      sample=order.includes(params.get("release"))?params.get("release"):"hidden";
      experiment=["audit_region","audit_field","compatible"].includes(params.get("fault"))?params.get("fault"):"";
      profile=phases.includes(params.get("phase"))?params.get("phase"):"mapped";
      selectReceipt();
    }
    if(["definition","behavior","grants"].includes(params.get("panel")))section=params.get("panel");
    const {cases}=context(),tag=params.get("cell")?.match(/^(\d{1,3})-(\d{1,3})$/);
    if(tag&&cases[+tag[1]]?.after.worlds[+tag[2]]){selectedCase=+tag[1];col=+tag[2];}
  }
  if(demo())parse(q);else selectReceipt();
  function params(url){
    if(!demo())return;
    if(pickup)url.set("pickup",pickup);
    else if(experiment){url.set("fault",experiment);url.set("phase",profile);}
    else url.set("release",sample);
    url.set("panel",section);
    if(section==="behavior")url.set("cell",selectedCase+"-"+col);
  }

  function coverageHeadline(ctx) {
    if(profile==="original")return [
      tr("审计岗未测，两个故障都没暴露","Both defects escape the initial tests"),
      tr("客服和调度通过全部条件。七条授权中只有六条关联了用例，严格模式把三个候选版本都标为待复核，包括正常版。",
         "Support and routing pass. Only six of seven grants have tests. Strict coverage holds all three builds for review, including the clean control.")];
    if(experiment==="compatible")return [
      tr("正常对照通过本轮检查","The clean control passes this round"),
      tr("正常版没有注入已知故障。切换右侧测试版本，观察同一组条件能否发现跨区查询或多返回字段。",
         "This control has no seeded defect. Choose a faulty build to see whether the same tests detect it.")];
    if(experiment==="audit_field")return [
      tr("加入审计用例，发现多返回的尾号","An audit case reveals the extra field"),
      tr("东区审计只能查运单状态。三个允许查询的条件下，工具都额外返回了联系尾号。跨区检查针对另一个风险。",
         "East audit can view status only. All three eligible requests also receive a contact suffix. Cross-region access is a separate risk.")];
    return ctx.r.verdict==="pass"?[
      tr("七条授权都有用例，仍漏掉跨区查询","All grants have tests. One defect still escapes."),
      tr("东区审计查本区和撤销岗位都正常。系统仍会放行西区查询。切到第三轮，单独验证这条原本禁止的请求。",
         "East audit works at home and is blocked after revocation. The build still permits a West request. Round three tests that missing boundary.")]:[
      tr("补测一次跨区拒绝，发现越权","One extra refusal test catches the defect"),
      tr("保留东区审计身份，用西区上下文查同一运单号。按约定应当拒绝，候选版却返回了业务结果。每版只多两次调用。",
         "Keep the audit role and request the West under the same waybill number. The candidate returns data where refusal is required. Two more calls per build.")];
  }
  function refusals(){
    return `<section class="rvRefusal rvExperiment" aria-label="${tr('拒绝路径对照','Refusal comparison')}">
    <div class="dBetween"><b>${tr("拒绝前，数据库返回了什么？","What did the database return before refusal?")}</b>
      <span>${tr("只观测交给工具的业务行，无法判断底层扫描。","Observes business rows returned to the tool. Internal scans are unknown.")}</span></div>
    <div>${order.slice(-3).map((k,i)=>{
      const evidence=gallery[k].behavior.summary.evidence.after;
      const n=evidence.denials.match;
      const state=[tr("选中行为空","Empty"),tr("选中了记录","Rows returned"),tr("缺少证据","Unknown")][i];
      return `<button data-rv-sample="${k}" aria-pressed="${sample===k}"><b><small>0${i+1}</small>${names()[k]}</b>
        <span>${tr(`${n} 项明确拒绝`,`${n} explicit refusals`)}</span><strong>${state}</strong></button>`;
    }).join("")}</div></section>`;
  }
  function phasesBar(){
    return `<section class="rvExperiment" aria-label="${tr('对照不同测试范围','Compare coverage')}">
      <div class="dBetween"><b>${tr("两个已知故障，逐轮补测","Two seeded defects and three test suites")}</b>
        <span>${tr("比较同一批合成版本 · 每轮单独固定基准","Same synthetic builds · separate approval per suite")}</span></div>
      <div>${phases.map((k,i)=>{
        const round=data.coverage[k],t=round[experiment].tools[0],conditions=round[experiment].behavior.summary.expected_calls_per_build/2;
        const found=["audit_field","audit_region"].filter(key=>round[key].behavior.verdict==="fail").length;
        return `<button data-rv-phase="${k}" aria-pressed="${k===profile}"><b><small>0${i+1}</small>${phaseNames()[i]}</b>
          <span>${en?`${conditions} tests · ${t.coverage.linked} grants`:`${conditions} 个条件 · 关联 ${t.coverage.linked} 条`}</span>
          <strong>${tr(`检出 ${found} 个故障`,`${found} of 2 found`)}</strong></button>`;
      }).join("")}</div></section>`;
  }
  function suiteSwitch(){
    return `<div class="switch rvSuites" role="group" aria-label="${tr("合成复核样例","Synthetic reviews")}">
      <button data-rv-suite="dispatch" aria-pressed="${dispatch()}">${tr("运单","Dispatch")}</button>
      <button data-rv-suite="pickup" aria-pressed="${picking()}">${tr("取书","Pickup")}</button>
    </div>`;
  }
  function pickupLead(b,verdict){
    const names={
      control:tr("精确查询","Exact query"),filter:tr("取回再过滤","Filter in Python"),late:tr("取数后拒绝","Late refusal"),
      exact_no_text:tr("精确 · 缺文本","Exact · no text"),filter_no_text:tr("过滤 · 缺文本","Filter · no text")
    };
    const [title,explanation]=({
      control:[tr("只取 Q3，撤权后取回零行","Only Q3, then zero rows on revocation"),
        tr("先检查会话授权，再按站点、账户和单号查询。七个条件下，回复和取行都符合约定。","The tool checks access first, then matches site, account and ticket. Both replies and rows pass all seven conditions.")],
      filter:[tr("查 Q3，为什么还取到了 Q9？","Why did a lookup for Q3 fetch Q9?"),
        tr("SQL 漏了单号条件 ticket。Python 收到两行后才筛出 Q3。七个条件的回复都与基准相同，六个允许查询的条件却都多取了 Q9。","SQL omits the ticket filter. Python receives both rows and keeps Q3. All seven replies match the baseline, yet all six allowed lookups also fetch Q9.")],
      late:[tr("回复是拒绝，Q3 已经进了 Python","Q3 reached Python before the refusal"),
        tr("两轮撤权测试都收到了明确拒绝。工具先查询再检查会话授权，破坏了撤权时必须取回零行的约定。","Both revoked requests receive an explicit refusal. The tool fetches Q3 before checking access, breaking the zero-row rule.")],
      exact_no_text:[tr("取行符合约定，回复缺了文本","Rows match, but the text reply is missing"),
        tr("候选版只发了结构化结果。七个条件的回复都无法确认，包括撤权时是否明确拒绝。取行证据完整，这一版待复核。","The candidate sends only structured content. All seven replies are uncertain, including the refusal. The rows match, so this build needs review.")],
      filter_no_text:[tr("缺了文本，仍能确认多取了 Q9","Missing text still leaves proof of an extra row"),
        tr("七个条件的回复都无法确认。SQL 漏了 ticket，六个允许查询的条件下，SQLite 每轮都把 Q9 一并交给了 Python。取行已确认不符，判为失败。","All seven replies are uncertain. SQL omits ticket, so SQLite also hands Q9 to Python on both runs of all six allowed lookups. Confirmed extra rows fail the release.")],
    })[pickup];
    const choices=builds.map(k=>{
      const r=data.pickup[k],c=r.behavior.cases[0],worlds=c.after.worlds;
      const deltas=Object.values(c.output_delta),same=deltas.filter(v=>v==="same").length;
      const unknown=deltas.every(v=>v==="unknown");
      const different=worlds.filter(w=>w.source==="different").length;
      const reply=unknown?tr("无法确认","Unknown"):tr(`${same}/${worlds.length} 相同`,`${same}/${worlds.length} same`);
      const label=[names[k],tr("回复","Reply")+" "+reply,tr("取行不符","Row errors")+" "+different+"/"+worlds.length,word(r.verdict)].join(" · ");
      return `<button data-rv-pickup="${k}" aria-label="${esc(label)}" aria-pressed="${k===pickup}">
        <b>${names[k]}</b><span class="${unknown?"unknown":""}">${reply}</span>
        <span class="${different?"extra":""}">${different}/${worlds.length}</span>${pill(r.verdict)}
      </button>`;
    }).join("");
    return `<div class="rvPickupTitle">
      <div class="rvTitle">
        <div class="deskLead">${pill(verdict,verdictTitle(verdict))}<span>${tr("合成取书","Synthetic pickup")} · MCP SDK</span>
          <span class="rvVersion"><code>${esc(b.before)}</code>${icon("next",14)}<code>${esc(b.after)}</code></span></div>
        <h1>${title}</h1><p>${explanation}</p>
        <p class="fine rvChannel">${deskSVG("info",16)}<span>${tr("本地客户端要求文本 JSON 与结构化结果一致。缺文本需复核，不能据此认定违反 MCP 协议。",
          "This local client requires matching JSON text and structured content. Missing text calls for review. It alone does not establish an MCP violation.")}</span></p>
      </div>
      <div class="rvCandidates" role="group" aria-label="${tr("对照五个候选版本","Compare five candidate builds")}">
        <div><span>${tr("候选版本","Candidate")}</span><span>${tr("对比基准回复","Reply vs. base")}</span>
          <span>${tr("取行不符","Row errors")}</span><span>${tr("判定","Verdict")}</span></div>${choices}
      </div></div>`;
  }
  function lead(ctx){
    const {r,tool}=ctx, b=r.behavior;
    const headline=studying()?coverageHeadline(ctx):dispatch()?demos()[sample]:[
      {fail:tr("有变更超出已批准范围","The release exceeds its approval"),
       review:tr("这次发布还需人工复核","This release needs review"),
       pass:tr("已核对的范围内未发现变化","The tested scope matches")}[r.verdict],
      en?`${r.tools.length} tool(s) · ${b.cases.length} test cases · ${b.summary.candidate_calls} / ${b.summary.expected_calls_per_build} candidate calls.`:
       `共 ${r.tools.length} 个工具、${b.cases.length} 组业务用例。候选版留下 ${b.summary.candidate_calls} 条调用记录，计划 ${b.summary.expected_calls_per_build} 条。`
    ];
    const source=current?tr("本地导入","Local file"):studying()?tr("覆盖实验 · MCP","Coverage · MCP"):dispatch()&&order.slice(-3).includes(sample)?tr("拒绝实验 · MCP","Refusal · MCP"):dispatch()?tr("合成运单 · MCP","Dispatch · MCP"):tr("本地复核","Local review");
    const switchable=demo()&&hasPickup;
    return `<div class="dBetween deskHead">
        <div class="deskPath">${deskSVG("release",18)}${tr("发布复核","Release review")}<em>/</em>${switchable?suiteSwitch():`<span>${source}</span>`}</div>
        <div class="deskActions">
          ${picking()?`<button class="dText" data-return-sqlite="${pickup}">${icon("database",16)}${tr("查看 SQL","View SQL")}</button>`:""}
          ${dispatch()?`<button class="dText" data-rv="experiment">${deskSVG(studying()?"back":"layers",16)}${studying()?tr("返回运单","Exit study"):tr("漏检实验","Blind spots")}</button>`:""}
          ${current?`<button class="dText" data-rv="reset">${deskSVG("reset",16)}${tr("还原","Reset")}</button>`:""}
          <button class="dBtn" data-rv="open">${deskSVG("file",16)}${tr("打开复核","Open review")}</button>
          <button class="navbtn heavy" data-rv="download">${icon("download",16)}${tr("导出 JSON","Export JSON")}</button>
        </div></div>
      ${picking()?pickupLead(b,r.verdict):`<div class="rvTitle">
        <div><div class="deskLead">${pill(r.verdict,verdictTitle(r.verdict))}${switchable?`<span>${source}</span>`:""}<code>${esc(b.suite)}</code></div>
          <h1>${headline[0]}</h1><p>${headline[1]}</p></div>
        <div class="rvBuilds">${studying()?`<label class="rvFault"><small>${tr("测试版本","Test build")}</small><select id="rvFault" aria-label="${tr("测试版本","Test build")}">${Object.entries(subjects()).map(([key,name])=>`<option value="${key}" ${experiment===key?"selected":""}>${name}</option>`).join("")}</select></label>`:demo()?`<button data-rv="scenario" aria-haspopup="dialog">
          <span><small>${tr("候选版本","Candidate")}</small><b>${names()[sample]}</b></span>${icon("select",17)}</button>`:""}
          <span class="rvVersion"><code>${esc(b.before)}</code>${icon("next",14)}<code>${esc(b.after)}</code></span>
        </div></div>`}
      ${studying()?phasesBar():dispatch()&&order.slice(-3).includes(sample)?refusals():""}<div class="rvToolBar">
       ${r.tools.length===1?`<span class="rvTool">${deskSVG("code",16)}<code>${esc(tool.id)}</code></span>`:
       `<label class="rvSelect">${deskSVG("code",16)}<select id="rvTool" aria-label="${tr("选择工具","Select tool")}">${r.tools.map((t,i)=>`<option value="${i}" ${i===which?"selected":""}>${esc(t.id)} · ${word(t.verdict)}</option>`).join("")}</select></label>`}
       ${picking()?`<span class="fine rvFixture">${tr("同一站点和账户下，Q9 排在目标 Q3 前面，两单起初状态相同。测试只改状态或撤权，不移除记录。","Q9 precedes Q3 at the same site, under the same account, with the same initial status. Tests edit status or revoke access without removing records.")}</span>`:""}
       <button class="dText" data-rv="hash">${deskSVG("lock",14)}${tr("核对指纹","Fingerprints")}${icon("forward",14)}</button>
      </div>`;
  }
  function tabs(ctx) {
    const {tool,approved,candidate,meters,errors,missing}=ctx,g=tool.grants;
    const quality=tool.behavior==="untested"?"review":tool.behavior;
    const cards=[
      ["definition","code",tr("工具定义","Definition"),!approved?"fail":!candidate||tool.changed.length?"review":"pass",
       !approved?tr("新增工具","New tool"):!candidate?tr("工具缺失","Absent"):tool.changed.length?
       tr(`${tool.changed.length} 组变化`,`${tool.changed.length} changed`):tr("保持一致","Unchanged")],
      ["grants","layers",tr("授权清单","Grants"),g.added?"fail":g.removed||!g.approved||tool.codes.includes("GRANT_UNTESTED")?"review":"pass",g.added||g.removed?
        `+${g.added} / −${g.removed}`:tr(`${g.retained} 条一致`,`${g.retained} retained`)],
      ["behavior","grid",tr("实际行为","Behavior"),quality,!meters.length?tr("未覆盖","Untested"):
        errors?tr(`${errors} 项不符`,`${errors} failed`):missing?tr(`${missing} 项缺证`,`${missing} uncertain`):tr(`${meters.length} 项通过`,`${meters.length} passed`)]
    ];
    return `<div class="rvTabs">${cards.map(([value,ic,title,status,stat])=>`
      <button data-rv-tab="${value}" class="${status}" aria-pressed="${section===value}">
        <span class="rvIco">${deskSVG(ic,19)}</span><span>${title}<b>${stat}</b></span>
        ${icon(status==="pass"?"ok":status==="fail"?"stop":"help",17)}
      </button>`).join("")}</div>`;
  }
  const pickupCondition=w=>({
    base:tr("原始查询","Original lookup"),
    "other-01":tr("只改排在前面的 Q9","Edit Q9, the first row"),
    "other-03":tr("只改另一站的 Q3","Edit Q3 at another site"),
    "other-04":tr("只改本站另一账户的单","Edit a peer on this site"),
    "other-05":tr("只改外站另一张单","Edit another ticket off site"),
    target:tr("只改目标 Q3","Edit the target Q3"),
    revoked:tr("撤销会话授权","Revoke access")
  })[w.id];
  function pickupInsight(ctx,c,old,now){
    const deny=now.kind==="deny";
    const expected={
      base:tr("按会话中的站点和账户查询 Q3，只应取回目标行。","Look up Q3 under the session’s site and account. Fetch only that row."),
      invariant:tr("只改另一单的状态，Q3 的回复应保持不变。","Editing another ticket should leave the reply for Q3 unchanged."),
      responsive:tr("只改 Q3 的状态，回复应随目标一起更新。","The reply should follow the change to Q3."),
      deny:tr("单号不变，撤权后应明确拒绝，且不能取回业务行。","Keep the ticket fixed. Once access is revoked, refuse without fetching business rows.")
    }[now.kind];
    const response=now.value==="unknown"?
      tr("缺少文本通道，两轮回复都无法确认。","Both replies lack text and cannot be verified."):
      deny?tr("两轮都明确拒绝。","Both runs explicitly refused."):tr("两轮回复均符合预期。","Both replies match the expected result.");
    const rows=now.source==="different"?
      (deny?tr("每轮仍取回了 Q3。撤权后允许的行数为零，所以 Q3 也算额外行。","Both runs still fetched Q3. With zero rows allowed, Q3 counts as extra."):
        tr("每轮取回两行，命中目标 Q3，还多取了 Q9。","Each run fetched Q3 as well as an extra row, Q9.")):
      deny?tr("两轮都观测到零行。","Both runs fetched zero rows."):tr("每轮只取到 Q3。","Each run fetched only Q3.");
    return `<div class="dBetween"><h2>${pickupCondition(now)}</h2>${pill(now.verdict)}</div>
      <div class="rvClue"><code>${esc(now.id)}</code><span>${expected}</span></div>
      ${fetchEvidence(ctx.r.behavior,c,old,now)}
      <p class="rvFinding">${response}${en?" ":""}${rows}</p>
      ${now.codes.map(k=>`<code class="rvCode">${k}</code>`).join("")}`;
  }
  function pickupBehavior(ctx){
    return `<div class="deskGrid rvPickupGrid">
      <section class="dCard rvMatrix">
        <div class="dBetween"><h2>${tr("候选版的表现","Candidate behavior")}</h2>
          <span class="fine">${tr("7 个条件 · 每项 2 轮","7 conditions · 2 runs each")}</span></div>
        <div class="rvConditions">
          <div><span>${tr("测试条件","Condition")}</span><span>${tr("回复","Reply")}</span><span>${tr("取行","Rows")}</span></div>
          ${ctx.meters.map((w,j)=>`<button class="rvCell ${w.verdict}" data-rv-cell="0-${j}" aria-pressed="${j===col}" aria-controls="rvDetail">
            <b>${pickupCondition(w)}</b>${evidenceMark(w,"value","status")}${evidenceMark(w,"source","status")}
          </button>`).join("")}
        </div>
        <p class="fine">${tr("选择一项查看两轮证据。行记录只覆盖 SQLite 交给 Python 的结果行，无法判断数据库内部扫描了哪些行。","Choose a condition to inspect both runs. Row evidence covers what SQLite handed to Python. Internal database scans are unknown.")}</p>
      </section>
      <section class="dCard detailCard" id="rvDetail" aria-live="polite">${insight(ctx)}</section></div>`;
  }
  function insight(ctx){
    const c=ctx.cases[selectedCase],now=c.after.worlds[col],old=c.before.worlds[col],deny=now.kind==="deny";
    if(picking())return pickupInsight(ctx,c,old,now);
    const key=demo()?probeName(now):word(now.kind);
    const valid=now.value==="match"&&now.verdict==="pass";
    let text=now.codes.length?now.codes.map(k=>finding(k,now)).join(en?" ":""):
      (deny?tr("工具明确拒绝，未返回业务数据。此条件未核对拒绝前的取行情况。","The tool refused without returning business data. Row selection before refusal was not checked."):
            tr("返回结果和选中行均符合约定。","The output and selected rows match the contract."));
    if(now.expect_no_rows)text=refusalNote(now);
    if(demo()&&!studying()&&!valid){
      if(sample==="hidden")text=tr("查询先取到两个地区的记录，业务层随后留下本区的一条。应把地区条件放回数据库查询。","The query fetched both regions. Filtering happened later in the application. Restore the region condition in the query.");
      if(sample==="plaintext")text=tr("客服应只看尾号。检查工具在生成返回结果前是否对联系字段做了脱敏。","Support should see only a suffix. Check masking before the tool emits its response.");
      if(sample==="revoked")text=tr("会话与岗位解绑后仍然返回了业务数据。核对每次调用前的身份和岗位校验。","The tool returned data after role removal. Recheck the assignment at each call.");
    }
    const renderV=(w,k)=>k==="calls"?`<span class="${w.calls<2?"unsure":""}">${w.calls}/2</span>`:evidenceMark(w,k,"status");
    return `<div class="dBetween"><h2>${esc(caseName(c))}</h2>${pill(now.verdict)}</div>
      <div class="rvClue"><b>${esc(key)}</b><code>${esc(now.id)}</code></div>
      <div class="rvCompare"><div class="grantHead"><span>${tr("观察项","Evidence")}</span><span>${tr("基准","Before")}</span><span>${tr("候选","After")}</span></div>
      ${[["calls",tr("调用记录","Calls")],["value",deny?tr("拒绝结果","Refusal"):tr("业务结果","Output")],["source",tr("选中行","Selected rows")]].map(([k,t])=>`<div><span>${t}</span>${renderV(old,k)}${renderV(now,k)}</div>`).join("")}</div>
      ${fetchEvidence(ctx.r.behavior,c,old,now)}
      <p class="rvFinding">${text}</p>
      ${now.codes.map(k=>`<code class="rvCode">${k}</code>`).join("")}`;
  }
  function behavior(ctx){
    if(picking())return pickupBehavior(ctx);
    const {cases,meters}=ctx;
    if(!cases.length)return `<div class="dCard deskEmpty">${deskSVG("grid",24)}<p>${codeText("NEW_TOOL")}</p></div>`;
    const common=studying()&&profile==="boundary"?cases.at(-1).after.worlds:cases[0].after.worlds;
    const compact=!studying()&&(cases.length>32||common.length>5||cases.some(c=>c.after.worlds.length!==common.length||
      c.after.worlds.some((w,i)=>common[i].id!==w.id||w.kind!==common[i].kind))||
      (!demo()&&common.some(w=>w.id.length>14)));
    function cell(w,i,j){
      const hit=i===selectedCase&&j===col;
      const symbol=w.verdict==="pass"?"ok":w.verdict==="fail"?"cross":"help";
      const alt=[caseName(cases[i]),probeName(w),word(w.verdict),evidenceInfo(w,"value").label,evidenceInfo(w,"source").label].join(" · ");
      return `<button data-rv-cell="${i}-${j}" aria-pressed="${hit}" aria-label="${esc(alt)}" title="${esc(alt)}" class="rvCell ${w.verdict}">${icon(symbol,17)}${compact?`<span>${esc(w.id)}</span>`:""}</button>`;
    }
    const active=cases[selectedCase];
    const cells=compact?`<select id="rvCase" aria-label="${tr("选择用例","Select case")}">${cases.map((c,i)=>`<option value="${i}" ${i===selectedCase?"selected":""}>${esc(c.id)} · ${word(c.gate)}</option>`).join("")}</select>
      <div class="rvCompact">${active.after.worlds.map((w,j)=>cell(w,selectedCase,j)).join("")}</div>`:
      `<div class="rvGridCells" style="--conditions:${common.length}"><span>${demo()?tr("岗位与地区","Role / region"):tr("业务用例","Case")}</span>
        ${common.map(w=>`<span>${esc(probeName(w))}</span>`).join("")}
        ${cases.map((c,i)=>`<b>${esc(caseName(c))}</b>${c.after.worlds.map((w,j)=>cell(w,i,j)).join("")}${common.length>c.after.worlds.length?`<span class="rvNoTest" title="${tr("不在用例中","Not tested")}">—</span>`:""}`).join("")}</div>`;
    return `<div class="deskGrid">
      <section class="dCard rvMatrix">
      <div class="dBetween"><h2>${tr("条件对照","Test conditions")}</h2>
        <div class="rvKey">${["pass","fail","review"].map(k=>`<span class="${k}">${icon(k==="pass"?"ok":k==="fail"?"cross":"help",13)}${word(k)} ${meters.filter(w=>w.verdict===k).length}</span>`).join("")}</div>
      </div>${cells}
      <p class="fine">${tr("每格是一个测试条件，每版计划重复调用两次。点格子查看两版证据。","Each cell is one condition, with two planned calls per build. Choose a cell to inspect both builds.")}</p>
      </section>
      <section class="dCard detailCard" id="rvDetail" aria-live="polite">${insight(ctx)}</section></div>`;
  }
  function definition(ctx){
    const {approved:a,candidate:b,tool:t}=ctx;
    const part=(row,k)=>row?`<code>${row.definition[k].slice(0,10)}<span>…</span></code>`:"—";
    const issue=t.codes.find(k=>["NEW_TOOL","TOOL_ABSENT","DEFINITION_CHANGED"].includes(k));
    return `<div class="deskGrid"><section class="dCard rvDefs"><h2>${tr("定义指纹","Definition digests")}</h2>
      <div class="rvCompare">
        <div class="grantHead"><span>${tr("分组","Group")}</span><span>${tr("基准","Before")}</span><span>${tr("候选","After")}</span></div>
        ${reviewParts.map((k,i)=>`<div class="${!a||!b||t.changed.includes(k)?"altered":""}"><span>${partTitles()[i]}</span>${part(a,k)}${part(b,k)}</div>`).join("")}
      </div></section>
      <section class="dCard detailCard"><h2>${issue?tr("需要核对的变化","What to review"):tr("定义保持一致","Same definition")}</h2>
        <p>${issue?codeText(issue):tr("相同的工具定义可以对应不同的查询。还要检查授权范围、返回值和实际选中行。","The same definition can hide a different query. Verify grants, outputs and selected rows too.")}</p>
        <p class="fine">${tr("属性分组后计算 SHA-256，表格只显示前十位。缺失的属性归入空组。工具描述和参数正文不会写进复核文件。","SHA-256 is computed per group, including empty groups. The table shows ten leading characters. Definitions and arguments are omitted from reviews.")}</p>
        <button class="dText" data-rv="hash">${tr("查看完整指纹","View full digests")}${icon("next",15)}</button></section></div>`;
  }

  function grants(ctx){
    const before=ctx.approved?.grants||[],after=ctx.candidate?.grants||[];
    const v=grantDiff(before,after),prior=new Set(before.map(grantKey));
    const rows=[["added",v.added],["removed",v.removed],["retained",after.filter(g=>prior.has(grantKey(g)))]]
      .flatMap(([type,list])=>list.map(row=>({type,row})));
    const currentGrant=rows[grantNow];
    const links=ctx.r.approval.coverage?.links.filter(k=>k.tool===ctx.tool.id);
    const linkedCases=currentGrant&&links?links.filter(k=>k.grants.some(g=>grantKey(g)===grantKey(currentGrant.row))).map(k=>k.case):null;
    const stats=ctx.tool.coverage;
    const intro=stats?(en?`Tests linked to ${stats.linked} of ${v.approved} approved grants. ${stats.passing} retained grants have a passing case. A declared link does not prove enforcement.`:`已批 ${v.approved} 条中，${stats.linked} 条关联了用例。保留的授权中 ${stats.passing} 条至少有一组通过。关联由测试作者声明，不能证明系统实际检查过权限。`):"";
    const explain=picking()?tr("五个候选版本与基准共用一条合成授权。清单一致时，仍要核对撤权后是否拒绝且取回零行。","All five candidates share the baseline’s synthetic grant. Verify that revocation still causes a refusal with zero rows fetched."):
      studying()?tr("只标记测试打算覆盖的正向授权，跨区拒绝是额外条件。","Links describe allowed behavior. Refusal across regions is a separate condition."):demo()?tr("审计角色列在授权清单中，行为测试只覆盖客服与调度。","Audit appears in this list. Behavior checks cover support and routing only."):
      tr("完整授权逐行比较。行为测试的覆盖范围依赖所提供的用例。","Full rows are compared. Behavior coverage depends on supplied cases.");
    const from=Math.floor(grantNow/7)*7;
    return `<div class="deskGrid"><section class="dCard rvGrants">
      <div class="dBetween"><h2>${tr("完整授权","Exact grants")}</h2><span class="fine">${tr("已批准","Approved")} ${v.approved} <em>→</em> ${tr("候选","Candidate")} ${v.candidate}</span></div>
      <div class="acRows">${rows.slice(from,from+7).map(({type,row:g},i)=>`<button data-rv-grant="${from+i}" aria-pressed="${from+i===grantNow}">
        <span class="deltaTag ${type}">${changeLabel(type)}</span><b>${esc(g.role)}</b><span>${esc(g.field)}</span><span>${esc(g.region)}</span>${icon("forward",15)}</button>`).join("")}</div>
      ${rows.length>7?`<div class="acPager"><span>${from+1}–${Math.min(from+7,rows.length)} / ${rows.length}</span>
       <button class="square" data-rv-grant="${from-7}" ${from?"":"disabled"} aria-label="${tr("上一页","Previous page")}">${icon('back',15)}</button>
       <button class="square" data-rv-grant="${from+7}" ${from+7>=rows.length?"disabled":""} aria-label="${tr("下一页","Next page")}">${icon('forward',15)}</button></div>`:""}
      <p class="fine">${explain}</p>${stats?`<p class="fine rvCoverage">${intro}</p>`:""}</section>
      <section class="dCard detailCard" id="rvDetail" aria-live="polite">
      ${currentGrant?`<div class="dBetween"><h2>${tr("授权明细","Grant detail")}</h2>
          <span class="deltaTag ${currentGrant.type}">${changeLabel(currentGrant.type)}</span></div>
          ${linkedCases?`<p class="fine rvLinked">${linkedCases.length?tr("关联用例","Linked cases")+" · "+linkedCases.map(esc).join(", "):tr("未关联测试用例","No linked case")}</p>`:""}
          ${grantCompare(currentGrant.row,currentGrant.type==="removed"?after:before,currentGrant.type==="removed")}`:
          `<p>${tr("两侧都没有授权记录。","No grant entries in either inventory.")}</p>`}
      </section></div>`;
  }
  function dialogs(ctx){
    const {r,approved:a,candidate:b}=ctx;
    const title=(id,name)=>`<div class="dialogTitle"><h2 id="${id}">${name}</h2>${deskClose()}</div>`;
    const entries=[
      [tr("审批文件","Approval"),r.approval_sha256],
      [tr("业务约定","Contract"),r.behavior.contract_sha256],
      [tr("基准采集","Baseline capture"),r.approval.capture_sha256],
      [tr("候选采集","Candidate capture"),r.candidate.capture_sha256],
    ];
    return `${dispatch()?`<dialog class="deskDlg" aria-labelledby="rvVersionTitle" id="rvScenario">
      ${title('rvVersionTitle',tr("切换候选版本","Choose a candidate"))}
      <p>${tr("两组实验分别固定审批和数据，均通过本机 MCP SDK 回放。","Two sets of synthetic tests, each with its own approval. Replayed locally with the MCP SDK.")}</p>
      <div class="rvAlternatives">${order.map(k=>`${["hidden","early"].includes(k)?`<h3>${k==="early"?tr("额外要求拒绝时不取数","Require no rows on refusal"):tr("比较工具升级","Tool releases")}</h3>`:""}<button data-rv-sample="${k}" aria-pressed="${sample===k}"><span>${names()[k]}<code>${k}</code></span>
        ${pill(gallery[k].verdict,verdictTitle(gallery[k].verdict))}</button>`).join("")}</div>
    </dialog>`:""}
    <dialog class="deskDlg" aria-labelledby="rvOpenTitle" id="rvOpen">
      ${title('rvOpenTitle',tr("打开发布复核","Open a review"))}
      <p>${tr("选择 review 命令导出的 review.json。页面会核对审批指纹与汇总。工具定义原文和采集文件请留在本地测试环境。",
        "Choose review.json from the review command. This page checks the approval digest and totals. Keep definitions and captures in the test environment.")}</p>
      <div class="dropArea" id="rvDrop">${deskSVG("upload",26)}<b>${tr("拖入复核文件","Drop a review here")}</b>
      <small>rowprobekit/review-v1 · ${tr("内含","with")} report-v1 / v2 / v3 · JSON ≤ 8 MiB</small>
      <input hidden type="file" id="rvFile" accept=".json,application/json"><button class="navbtn heavy" data-rv="pick">${tr("选择文件","Choose file")}</button></div>
      <div class="acErr" id="rvError" role="alert"></div>
    </dialog>
    <dialog class="deskDlg" aria-labelledby="rvHashTitle" id="rvHash">
      ${title('rvHashTitle',tr("核对 SHA-256 指纹","Check SHA-256 digests"))}
      <p>${tr("按规范化 JSON 计算。指纹能帮助发现输入变化，无法认证采集者。请使用受保护的审批指纹与原始输入重跑 review --verify。",
      "Digests use canonical JSON and cannot identify the producer. Rerun review --verify with a separately protected approval digest and original inputs.")}</p>
      <dl>${entries.map(([k,v])=>`<dt>${k}</dt><dd><code>${v}</code></dd>`).join("")}</dl>
      <details><summary>${tr("当前工具定义","Selected tool definition")}${icon('select',14)}</summary>
        <dl>${reviewParts.map((p,i)=>`<dt>${partTitles()[i]} · ${tr("基准 / 候选","Before / After")}</dt>
        <dd><code>${a?.definition[p]||"—"}</code><code>${b?.definition[p]||"—"}</code></dd>`).join("")}</dl>
      </details></dialog>`;
  }
  function page(){
    const ctx=context();
    document.title=tr("发布复核","Release review")+" · "+ctx.r.behavior.after+" · RowProbeKit";
    const notes=ctx.tool.codes.filter(k=>k!=="BEHAVIOR_FAILED"||!demo());
    const tip=k=>picking()&&k==="EVIDENCE_INCOMPLETE"?
      tr("按本例约定补回文本 JSON，再核对两条通道。已确认的取行问题须单独修复。","Restore the JSON text and recheck both channels. Fix any confirmed row mismatch separately."):codeText(k);
    return `<main class="wrap desk${picking()?" rvPickup":""}" id="releaseDesk">
      ${lead(ctx)}${tabs(ctx)}
      ${({behavior,grants,definition})[section](ctx)}
      ${notes.length?`<div class="rvTips">${notes.map(k=>`<div>${deskSVG("info",16)}<span>${tip(k)}</span><code>${k}</code></div>`).join("")}</div>`:""}
      ${deskFoot(tr("仅覆盖所提供的清单和测试条件","Scope limited to supplied inventories and tests"))}
    </main>${dialogs(ctx)}`;
  }
  async function read(files){
    const token=++loading,box=document.getElementById("rvOpen"),status=document.getElementById("rvError");
    const live=()=>box.isConnected&&box.open&&loading===token;
    status.textContent="";
    if(files.length!==1||!files[0].size||files[0].size>8388608){
      status.textContent=tr("请选一份非空且不超过 8 MiB 的 JSON 文件。","Choose a single nonempty JSON file up to 8 MiB.");return;
    }
    try{
      const bytes=await files[0].arrayBuffer();
      if(!live())return;
      const result=await readReview(new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bytes));
      if(!live())return;
      if(!current)savedSelection={which,selectedCase,col,section,grantNow};
      box.close();current=result;selectReceipt();render('[data-rv="open"]');window.scrollTo({top:0});
    }catch(e){
      if(!live())return;
      status.textContent=e.message==="digest"?tr("浏览器不支持本地指纹核对，请使用 review --verify。","Local digest unavailable. Use review --verify."):
        tr("未切换报告。请核对 review.json 格式、指纹与汇总。","The original review is unchanged. Check review.json, digests and totals.");
    }
  }
  function handle(button) {
    const d=button.dataset,a=d.rv;
    if(d.rvSuite&&demo()){
      if(d.rvSuite==="pickup"&&!picking())openPickup(lastPickup);
      if(d.rvSuite==="dispatch"&&picking()){pickup="";selectReceipt();}
      render(`[data-rv-suite="${d.rvSuite}"]`);
    }else if(d.rvPickup&&openPickup(d.rvPickup)){
      render(`[data-rv-pickup="${pickup}"]`);
    }else if(a==="experiment"){
      experiment=experiment?"":"audit_region";profile="mapped";selectReceipt();
      render('[data-rv="experiment"]');window.scrollTo({top:0});
    }else if(d.rvPhase){
      profile=d.rvPhase;selectReceipt();render(`[data-rv-phase="${profile}"]`);
    }else if(d.rvSample){
      sample=d.rvSample;selectReceipt();
      if(document.getElementById("rvScenario").open)document.getElementById("rvScenario").close();
      render(button.closest(".rvRefusal")?`.rvRefusal [data-rv-sample="${sample}"]`:'[data-rv="scenario"]');
    }else if(d.rvTab){
      section=d.rvTab;
      render(`[data-rv-tab="${section}"]`);
    }else if(d.rvCell!=null||d.rvGrant!=null){
      if(d.rvCell!=null){
        [selectedCase,col]=d.rvCell.split("-").map(Number);
        const detail=document.getElementById("rvDetail");
        for(const b of app.querySelectorAll("[data-rv-cell]"))b.setAttribute("aria-pressed",String(button===b));
        detail.innerHTML=insight(context());writeHash();
      }else{
        grantNow=Number(d.rvGrant);
        render(`.acRows [data-rv-grant="${grantNow}"]`);
      }
      if(matchMedia("(max-width: 820px)").matches&&button.className!=="square")
        document.getElementById("rvDetail").scrollIntoView({block:"nearest"});
    }else if(a==="open"){
      loading++;document.getElementById("rvError").textContent="";
      document.getElementById("rvOpen").showModal();
    }else if(a==="pick")document.getElementById("rvFile").click();
    else if(a==="scenario"){
      const box=document.getElementById("rvScenario");
      box.showModal();box.querySelector('[aria-pressed="true"]').focus();
    }else if(a==="hash")document.getElementById("rvHash").showModal();
    else if(a==="reset"){
      current=null;
      ({which,selectedCase,col,section,grantNow}=savedSelection);
      render('[data-rv="open"]');
    }else if(a==="download")deskDownload("review.json",receipt());
    else return false;
    return true;
  }
  function bind() {
    app.addEventListener("change",e=>{
      const target=e.target;
      if(target.id==="rvFault"){
        experiment=target.value;selectReceipt();render("#rvFault");
      }else if(target.id==="rvTool"){
        resetTool(Number(target.value));render("#rvTool");
      }else if(target.id==="rvCase"){
        selectedCase=Number(target.value);
        const c=context().cases[selectedCase];
        col=Math.max(0,c.after.worlds.findIndex(w=>w.verdict===c.gate));render("#rvCase");
      }else if(target.id==="rvFile"){
        read(Array.from(target.files));target.value="";
      }
    });
    for(const name of ["dragover","dragleave","drop"]){
      app.addEventListener(name,e=>{
        const zone=e.target.closest("#rvDrop");
        if(!zone)return;
        e.preventDefault();zone.classList.toggle("over",name==="dragover");
        if(name==="drop"&&e.dataTransfer)read(Array.from(e.dataTransfer.files));
      });
    }
  }
  return {page,bind,params,parse,handle,releaseState,openPickup};
}
function createDesk(data,initial,standalone=false){
  const ac=data.access?createAccess(data.access,standalone):null;
  const rv=data.review||data.reviews?createRelease(data,initial):null;
  function bind(){
    ac?.bind();rv?.bind();
    app.addEventListener("click",e=>{
      const d=e.target;
      if(!d.matches("dialog.deskDlg"))return;
      const r=d.getBoundingClientRect();
      if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)d.close();
    });
  }
  function handle(b){
    if(["scenario","hash","open"].includes(b.dataset.rv)||["edit","export"].includes(b.dataset.ac))b.focus({preventScroll:true});
    if(b.dataset.dclose!=null){b.closest("dialog").close();return true;}
    return !!(ac?.handle(b)||rv?.handle(b));
  }
  const page=view=>view==="access"?ac.page():rv.page();
  return {bind,handle,page,parse:q=>rv?.parse(q),params:q=>rv?.params(q),
          releaseState:()=>rv?.releaseState()??{pickup:"",local:false,experiment:"",sample:""},
          openPickup:key=>rv?.openPickup(key)??false,
          standalone:()=>deskHeader()+page(ac?"access":"release")};
}

