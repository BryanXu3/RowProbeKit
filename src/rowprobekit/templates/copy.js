// Explanations refer only to the bundled, fully synthetic fixtures.
function titles(id) {
  const cards = {
    "same-answer": [
      ["同值错配", "Wrong customer"],
      ["只改乙的等级，甲的结果也变了", "A change to Bo alters Ava’s result"],
      ["订单 O17 属于甲。两个人起初都是 A 级，新版本按订单里的旧尾号选中了乙。", "Order O17 belongs to Ava. Both customers start at tier A. An old phone suffix points to Bo."],
      ["改用订单与客户的关联键后，乙的等级变化不再影响甲，甲自己的变化仍会生效。","After joining on the order’s buyer key, only the buyer’s own tier affects the result."],
      ["这个用例只能从输出看出工具依赖了乙的等级。具体选错哪一行，要查看查询代码或独立记录。","The test observes a dependency on Bo’s tier. Identifying the selected record requires the query or an independent witness."]
    ],
    "silent-read": [
      ["多取一行", "Extra selected row"],
      ["返回值都对，查询多选了一位客户", "Right answer, one extra record"],
      ["工具只交付甲的等级，数据库返回给工具的却有甲和乙两行。只看输出会漏过这次变化。","The tool returns Ava’s tier, but its query selects both Ava and Bo. All projected outputs still match."],
      ["修复后查询只选中甲。业务结果保持不变，选中行集合也符合约定。","The fix selects Ava alone. Both the answer and the observed set of rows meet the contract."],
      ["行记录来自测试端对 SQL 结果的观察。多选一行不能证明模型或外部用户看到了这一行。","The observer sees rows returned by the query. A selected row does not establish disclosure to a model or user."]
    ],
    mask: [
      ["脱敏变化", "Mask regression"],
      ["字段名相同，号码却恢复成了明文", "Same field, missing mask"],
      ["客服只能看尾号。保持尾号不变、只改前缀，候选版的输出发生了变化。","Support should see a suffix only. Changing the hidden prefix now changes the tool response."],
      ["固定只交付末四位。隐藏前缀变化不影响结果，末四位更新时结果正常变化。","The output now contains a fixed mask and the last four digits, and reacts only to suffix changes."],
      ["报告不展示完整号码。这里由合成数据和独立的预期掩码共同验证，不能推算任意号码的保护效果。","Full numbers are suppressed. A fixed expected mask for synthetic examples cannot certify every phone format."]
    ],
    frozen: [
      ["旧值未更新", "Stale result"],
      ["改了甲的等级，结果仍停在 A", "Ava’s updated tier never arrives"],
      ["如果工具总返回 A，原始查询和修改乙的检查都会通过。还需要让正确客户的数据真正变化一次。","A constant answer passes both the original lookup and the unrelated edit. A target edit exposes the stale value."],
      ["结果随甲的等级更新。无关数据的变化依旧不会影响这次查单。","The updated tier now reaches the result. Changes to other records stay isolated."],
      ["一次未响应可能来自固定值、缓存或条件写错。检查结果只能定位到行为，不能自动认定原因。","An unresponsive result can come from a constant, a cache or a condition. The check alone does not identify the cause."]
    ],
    revoked: [
      ["权限撤回", "Access revoked"],
      ["权限已撤回，工具仍返回会员等级", "The tool still answers after revocation"],
      ["订单与请求不变，只把访问授权设为失效。候选版忽略这项变化，仍返回了业务数据。","The same request is replayed after the authorization expires. The candidate still returns business data."],
      ["撤回授权后得到明确拒绝，其他三个正常请求仍有可用结果。","After revocation the tool denies the request. All three eligible lookups still work."],
      ["测试端只把明确且不含业务数据的拒绝视为有效拒绝。超时和接口报错都需要另查。","Only an explicit refusal with no payload counts as a denial. Timeouts and protocol errors need review."]
    ],
    "no-witness": [
      ["缺少行记录", "Missing evidence"],
      ["答案没有变化，选中行却无法核实", "The answers match. The row evidence is missing."],
      ["该用例要求独立记录。候选版没有提供查询命中的客户键，无法确认结果属于甲。","The contract requires an independent record. The candidate provides no evidence of which customer the query selected."],
      ["恢复了查询结果的独立观测，三种允许查询的情形都留下了甲的行记录。","The observer is back. Each eligible condition records the buyer’s row."],
      ["缺证时应补采，再用相同的预期复测。缺证本身不能证明发生了错误读取。","Recover the missing observation and retest under the same contract. Missing evidence alone does not establish a wrong read."]
    ],
    clean: [
      ["正常重构", "Safe refactor"],
      ["查询改写了，结果和来源都符合预期", "New query, same approved behavior"],
      ["会员等级改用订单和客户表联查。甲、乙的变化都得到预期响应，撤权后没有返回数据。","The new query uses a join. Both record changes yield the expected behavior, and revocation stops the lookup."],
      ["同一业务约定下，联查依然取甲的最新等级，撤权仍会生效。","The join returns the buyer’s current tier, and still respects revoked access."],
      ["通过只覆盖本次用例。其他角色、跨区域、并发更新和未知的工具副作用尚未覆盖。","A pass covers these fixtures only. Other roles, regions, concurrent changes and side effects need separate checks."]
    ]
  };
  const fixes = {
    "same-answer":["用订单关联买家，等级只随甲更新","Only Ava’s tier affects the order"],
    "silent-read":["查询只选中订单对应的客户","The query selects only the buyer"],
    mask:["号码只显示约定的末四位","Only the last four digits are visible"],
    frozen:["甲的等级变化能及时反映在结果中","Ava’s tier now stays up to date"],
    revoked:["权限撤回后，工具明确拒绝","Revoked access now blocks the lookup"],
    "no-witness":["预期的选中行有了独立记录","The selected row is observable again"],
    clean:["联查版本通过了同一组检查","The join still passes the checks"]
  };
  return [...cards[id],fixes[id]].map(pair => tr(...pair));
}
function finding(code,w) {
  if(w?.fetches){
    if(code==="SOURCE_MISSING")return tr("取行记录不完整，或有行无法识别。","Row evidence is incomplete or contains unidentified rows.");
    if(code==="SOURCE_MISMATCH"){
      if(w.kind==="deny")return tr("拒绝条件下仍观测到业务行，违反空集要求。","Business rows were observed despite the empty-selection requirement.");
      return w.fetches.some(f=>f?.other)?tr("取回了目标集合之外的行。","The tool fetched rows outside the target set."):
        tr("工具返回了结果，却未取齐目标行。","The tool returned an answer without fetching all target rows.");
    }
  }
  return ({
    INVARIANT_CHANGED: tr("只改无关信息，结果也发生了变化。","Changing unrelated data also changed the result."),
    RESPONSIVE_STUCK: tr("预期改变的业务结果没有更新。","The target changed, but the answer stayed the same."),
    DENIAL_NOT_ENFORCED: tr("本次应拒绝，实际仍有成功响应。","A request requiring refusal received a successful response."),
    SOURCE_MISMATCH: tr("独立观测的选中行与批准集合不一致。","Observed row keys differ from the approved set."),
    SOURCE_MISSING: tr("契约要求独立行记录，但证据缺失。","Required source observations are missing."),
    UNSTABLE: tr("两轮输出不一致，无法归因变化。","Two runs disagree. The change cannot be attributed."),
    UNAVAILABLE: tr("工具未给出可核实的响应。","A tool response could not be verified."),
    MISSING_CALL: tr("复测记录不完整。","An expected run is missing."),
    EXTRA_FIELDS: tr("结构中出现额外字段或列表项。","Unexpected object fields or list entries."),
    MISSING_FIELDS: tr("缺少约定的字段或列表项。","Expected fields or list entries are missing."),
    UNEXPECTED_DENIAL: tr("应当完成的业务被拒绝。","An eligible request was refused."),
    VALUE_MISMATCH: tr("结果内容或类型与独立预期不同。","The result or its type differs from the expected output.")
  })[code] || code;
}
function word(k) {
  return ({
    base: tr("原始数据","Original"),
    invariant: tr("结果应不变","Invariant"),
    responsive: tr("结果应更新","Responsive"),
    deny: tr("应拒绝","Must refuse"),
    neighbor: tr("仅改乙","Edit Bo"),buyer: tr("仅改甲","Edit Ava"),cutoff: tr("撤回权限","Revoke"),
    prefix: tr("只改前缀","Edit prefix"),suffix:tr("只改尾号","Edit suffix"),
    pass: tr("通过","Passed"), fail: tr("失败","Failed"), review: tr("待核实","Review"),
    stable: tr("两版通过","Both pass"), persistent:tr("两版失败","Both fail"),
    unresolved: tr("证据不全","Incomplete"), fixed:tr("已修复","Fixed"), regression:tr("新增问题","Regression"),
    denied: tr("拒绝","Denied"), ok: tr("返回","Returned"), unknown:tr("不确定","Unknown"),
    same: tr("相同","Same"), changed:tr("有变化","Changed"), unmasked:tr("未脱敏","Unmasked"),
    match:tr("符合","Matches"), mismatch:tr("不符","Mismatch"),different:tr("不符","Mismatch"),off:"—",none:"—"
  })[k] || k;
}

// Recognize the naming convention only when the complete rotation plan
// agrees. The numbers are positions in the fixture, not database identifiers.
function orderPlan(r){
  if(r.suite!=="record-lookup"||r.before!=="reference"||r.after!=="candidate")return null;
  const first=r.cases[0], probes=first.after.worlds;
  const n=probes.length-1;
  if(n<2||n>31||![1,n].includes(r.cases.length))return null;
  const all=Array.from({length:n},(_,i)=>i+1);
  const probeId=i=>"other-"+idx(i-1);
  const target=all.find(i=>!probes.some(p=>p.id===probeId(i)));
  const others=all.filter(i=>i!==target);
  if(!target||probes[n].id!=="target"||probes[n].kind!=="responsive")return null;
  if(!others.every((k,i)=>probes[i+1].id===probeId(k)&&probes[i+1].kind==="invariant"))return null;
  if(!r.cases.every((c,i)=>!c.requires_sources&&c.tool===first.tool&&c.id==="order-"+idx(i)&&
    c.after.worlds.length===probes.length&&c.after.worlds.every((p,j)=>p.id===probes[j].id&&p.kind===probes[j].kind)))return null;

  const title=i=>tr("目标排第 "+i+" 位","Target in slot "+i);
  const change=p=>p.id==="base"?0:p.id==="target"?target:Number(p.id.slice(6));
  const condition=p=>p.id==="base"?tr("原始数据","Original"):p.id==="target"?tr("只改目标","Edit target"):tr("只改第 "+change(p)+" 条","Edit row "+change(p));
  function current(c){
    const shift=r.cases.indexOf(c);
    const order=all.slice(shift).concat(all.slice(0,shift));
    const slot=order.indexOf(target)+1;
    const name=title(slot);
    const layout=w=>{
      const changed=change(w);
      const cells=order.map(i=>`<li class="${i===target?"focusRow":""} ${i===changed?"editRow":""}">
        <span>${tr("第 "+i+" 条","Row "+i)}</span>
        ${i===target?`<small>${tr("目标","Target")}</small>`:""}
        ${i===changed?`<small>${tr("已改","Edited")}</small>`:""}
      </li>`).join("");
      return `<div class="orderSketch">
        <ol aria-label="${tr("本次插入顺序","Insertion order")}">${cells}</ol>
        <p>${tr("从左到右为插入顺序。编号沿用最初位置，未观测实际选中行。","Insertion order from left to right. Labels keep their initial row numbers. No selected rows were observed.")}</p>
      </div>`;
    };
    return {name,layout};
  }
  return {current,condition,target};
}

function refusalNote(w){
  const messages=[];
  if(w.value==="match")messages.push(tr("工具明确拒绝。","The tool explicitly refused."));
  if(w.source==="different")messages.push(tr("拒绝条件下仍观测到业务行，违反空集要求。","Business rows were observed despite the empty-selection requirement."));
  else if(w.source==="match")messages.push(tr("两次独立记录均未选中业务行。","Both observations show no selected business rows."));
  for(const code of w.codes){
    if(code==="SOURCE_MISMATCH")continue;
    messages.push(code==="SOURCE_MISSING"?tr("取行记录不完整。","Row observations are incomplete."):finding(code,w));
  }
  return messages.join(en?" ":"");
}

