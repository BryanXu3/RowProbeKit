'use strict';

// The only module that knows example names, amounts and cache events. A local
// receipt gets a separate structural view with no illustrations from this module.
function createHistoryLab(data) {
  const values=createSequenceValues(data.values);
  let byValue=false, caseKey=null;
  const presets=[
    ["shared",["north","south"],"company"],["projection",["north","limited"],"role"],
    ["late",["north","revoked"],"revoke"],["repeat",["north","north","south"],"repeat"],
    ["untraced",["north","north"],"gap"]
  ];
  const names=()=>[
    [tr("切换公司","Change company"),tr("金额相同，记录不同","Same amount, different rows")],
    [tr("切换岗位","Change role"),tr("财务与员工看到的字段","Finance and staff fields")],
    [tr("撤回权限","Revoke access"),tr("已缓存的结果还能看吗","Can a cached reply survive?")],
    [tr("重复后缓存","Repeated reads"),tr("第二次才写入缓存","Only cache the second read")],
    [tr("来源缺失","Missing origin"),tr("缓存命中后证据中断","Evidence lost on a hit")],
  ];
  const pictogram=(name,size=18)=>{
    const paths={
      company:"M3 21h18M5 21V5l9-2v18m0-13 5 1v12M8.5 8h2M8.5 12h2m-2 4h2",
      role:"M15 7a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0M4 19v-1c0-3 3-5 7-5m4 5 2 2 5-6",
      revoke:"M7 10V7a5 5 0 0 1 10 0v3M6 10h12q2 0 2 2v7q0 2-2 2H6q-2 0-2-2v-7q0-2 2-2M10 15.5h4",
      repeat:"M3 11a9 9 0 0 1 15.8-5l2 3m0-6v6h-6M21 13a9 9 0 0 1-15.8 5l-2-3m0 6v-6h6",
      gap:"M2 12h5l3-7 4 14 3-7h5",
      swap:"m17 4 4 4-4 4m4-4H4m3 4-4 4 4 4m-4-4h17",
      plus:"M5 12h14M12 5v14",minus:"M5 12h14",
      sheet:"M5 22V3h14v19l-3-2-4 2-4-2-3 2M9 8h6m-6 4h5",
      layers:"m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5",
      route:"M6 17h11a3 3 0 1 0 0-6H8a3 3 0 0 1 0-6h10m-3-3 3 3-3 3M7 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0"
    };
    return `<svg width="${size}" height="${size}" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`;
  };
  const short=id=>({
    north:tr("北区财务","North finance"),south:tr("南区财务","South finance"),
    limited:tr("北区员工","North staff"),revoked:tr("北区已撤权","North revoked"),
    other:tr("北区财务","North finance")
  })[id];
  const full=id=>`${short(id)} · ${step(id).request.ref}`;
  const step=k=>data.plan.steps.find(s=>s.id===k);
  const sourceName=k=>({
    n17:tr("北区","North"), s17:tr("南区","South"),n23:tr("北区","North"),s23:tr("南区","South")
  })[k];
  const aliases=data.plan.steps.map(s=>s.id);
  let selected=0, order=[], focused=1, repaired=false, reply=false, expanded=false;
  const method=()=>repaired?"safe":presets[selected][0];
  const choice=()=>data.paths[order.join(".")];
  const picks=()=>choice().methods[method()];
  function report() {
    if(caseKey)return assertHistory(data.followup[caseKey].report);
    if(byValue)return values.report();
    const [base,summary,controls,sequence]=picks()[reply?"reply":"full"].map(i=>data.library[i]);
    return assertHistory({...base,summary,plan_sha256:choice().digest,paths:[...controls,sequence]});
  }
  function test() {
    if(byValue)return values.test();
    const plan={...data.plan,paths:[order]};
    // The only inputs of this generator are the allow-listed, fixed public exercise.
    return data.starter.replace("@@METHOD@@",JSON.stringify(method()))
      .replace("@@OUTPUTS_ONLY@@",reply?"True":"False")
      .replace("@@PLAN@@","'"+JSON.stringify(plan)+"'");
  }
  function parse(q) {
    caseKey=q.get("detail")==="1"&&Object.hasOwn(data.followup,q.get("study"))?q.get("study"):null;
    byValue=q.get("scenario")==="values";
    values.parse(q);
    selected=Math.max(0,presets.findIndex(([m])=>m===q.get("scenario")));
    const seq=q.get("steps")||"";
    order=Object.hasOwn(data.paths,seq)?seq.split("."):presets[selected][1].slice();
    const n=Number(q.get("at"))-1;
    focused=Number.isInteger(n)&&n>=0&&n<order.length?n:order.length-1;
    repaired=q.get("fix")==="1";reply=q.get("replies")==="1";expanded=q.get("trace")==="1";
  }
  function params(q) {
    if(caseKey)q.set("study",caseKey);
    if(byValue){values.params(q);return;}
    q.set("scenario",presets[selected][0]);q.set("steps",order.join("."));
    if(focused!==order.length-1)q.set("at",String(focused+1));
    if(repaired)q.set("fix","1");
    if(reply)q.set("replies","1");
    if(expanded)q.set("trace","1");
  }
  function commands(){
    if(caseKey){
      const check=`PYTHONPATH=src python3 -B -m experiments.histories.case ${caseKey}${en?"":" --lang zh"}`;
      return [
        [tr("复算当前报告","Replay c09"),tr("运行固定的预约版本和基准，重新生成当前示例报告。","Run the fixed reservation fixture against its control."),check+" --out history-c09-"+caseKey],
        [tr("复算三组对照","All conditions"),tr("核对同一批 15 个合成版本。每个新增组各补 8 条路径。","Check the original and two sets of eight extra paths on all 15 synthetic versions."),"PYTHONPATH=src python3 -B -m experiments.histories.followup --check"]
      ];
    }
    if(byValue)return values.commands();
    const check=`python3 -B run.py history --method ${method()} --path ${order.join(" ")}${reply?" --outputs-only":""}${en?"":" --lang zh"}`;
    const expected={pass:0,review:3,fail:1}[report().verdict];
    return [
      [tr("当前顺序","This sequence"),
       tr(`五个单步对照，外加当前顺序。两轮结论对应退出码 ${expected}。`,`Five cold controls plus this sequence. Expect exit ${expected} for this verdict.`),
       check+" --out history-"+method()],
      [tr("生成测试","Test file"),
       tr("第一条命令会写出可修改的测试。用第二条命令运行该文件。","The first command writes an editable test. The second runs the file."),
       check+" --test test_rowprobe_history.py\nPYTHONPATH=src python3 -B test_rowprobe_history.py --check-only"+(en?"":" --lang zh")],
      [tr("完整枚举","All sequences"),
       tr("对五个请求枚举长度 1 到 3 的顺序。每个版本跑 155 条路径、两轮共 860 次调用。","Enumerate one to three calls using all five requests. Each build runs 155 sequences and 860 calls over two passes."),
       `python3 -B run.py history --method ${method()} --depth 3${reply?" --outputs-only":""}${en?"":" --lang zh"}`],
    ];
  }
  function sidebar(){
    return `<aside class="sxCases" aria-label="${tr("场景","Scenarios")}"><div class="sxSidebarTitle">${tr("选择场景","Scenario")}</div>
      <div class="sxChoices">${names().map(([title,caption],i)=>`<button data-sx-scenario="${presets[i][0]}" aria-pressed="${!byValue&&i===selected}">
        <i>${pictogram(presets[i][2],19)}</i><span><b>${title}</b><small>${caption}</small></span>${icon("forward",15)}</button>`).join("")}
        <button data-sx-values aria-pressed="${byValue}"><i>${icon("database",19)}</i>
          <span><b>${tr("换数据验证","Vary data")}</b><small>${tr("没有来源编号怎么办","When row IDs are unavailable")}</small></span>${icon("forward",15)}</button></div>
      <div class="sxSidebarNote">${icon("info",16)}<span>${tr("每条顺序都从空缓存开始。只有同一条顺序内的查询共享状态。","Each sequence starts empty. Calls in the same sequence share a cache.")}</span></div></aside>`;
  }
  const grade=c=>c.origin==="different"||!["match","denied"].includes(c.reply)?"fail":c.origin==="missing"?"review":"pass";
  function flow(row){
    const node=(id,i)=>`<div class="sxNode ${focused===i?"chosen":""}">
      <button data-sx-focus="${i}" aria-pressed="${i===focused}" aria-label="${tr(`查看第 ${i+1} 次，${full(id)}，${word(grade(row[i]))}`,`Inspect call ${i+1}, ${full(id)}, ${word(grade(row[i]))}`)}">
        <span class="sxNum hx-${grade(row[i])}">${i+1}</span>
        <span>${short(id)}<small>${step(id).request.ref}</small></span></button>
      <div class="sxEdit">${icon("select",16)}
        <select aria-label="${tr(`更改第 ${i+1} 次查询`,`Change query ${i+1}`)}" data-sx-step="${i}">
          ${aliases.map(k=>`<option ${k===id?"selected":""} value="${k}">${full(k)}</option>`).join("")}
        </select>
      </div></div>`;
    return `<div class="sxFlow size${order.length}">${order.map((id,i)=>
      (i?`<button class="sxSwap" data-sx-swap="${i}" title="${tr("交换顺序","Swap queries")}" aria-label="${tr(`交换第 ${i} 和第 ${i+1} 次查询`,`Swap queries ${i} and ${i+1}`)}">${pictogram("swap",16)}</button>`:"")+node(id,i)).join("")}
      <button class="sxLength" data-sx-size aria-label="${order.length===2?tr("复制末步，添加第三次查询","Repeat the last step as a third query"):tr("移除第三次查询","Remove third query")}" title="${order.length===2?tr("添加一步","Add a step"):tr("移除末步","Remove last step")}">${pictogram(order.length===2?"plus":"minus",17)}</button>
    </div>`;
  }

  function receipt(snapshot,cell,cold) {
    const id=order[focused], read=snapshot.result;
    const key=read.sources?.[0], allowed=read.status==="ok", value=read.data;
    const hit=snapshot.trace.some(e=>e.event==="hit");
    const hasAmount=allowed&&Object.hasOwn(value,"total"), role=step(id);
    const state=allowed?(value.state==="posted"?tr("已入账","Posted"):tr("待入账","Pending")):tr("已拒绝","Denied");
    const flag=cell.origin==="different"?"fail":cell.origin==="missing"?"review":"pass";
    const differs=cell.reply!=="match"&&cell.reply!=="denied";
    const label=allowed?(hit?tr("命中缓存","Cache hit"):tr("读取账本","Ledger read")):tr("权限检查","Access check");
    const src=key?`<span class="sxStamp ${key[0]==='s'?'south':'north'}">${key[0].toUpperCase()}</span>${sourceName(key)} <code>${key}</code>`:
      allowed?tr("未记录","Not recorded"):tr("无回复记录","No record returned");
    const field=hasAmount?`<span class="sxAmount"><small>¥</small>${value.total.toLocaleString("en-US")}</span>`:
      `<strong class="sxPlain">${allowed?tr("仅状态","Status only"):tr("未返回内容","No data")}</strong>`;
    return `<div class="sxSlip ${cold?"cold":"warm"} sxGrade-${grade(cell)}">
      <div class="sxSlipHead"><span>${pictogram(cold?"sheet":"layers",17)}${cold?tr("单独查询","Isolated call"):tr("连续查询","In sequence")}</span><small>${label}</small></div>
      <div class="sxValue ${differs?"hx-fail":""}">
        <div>${field}<span class="sxStatus">${state}</span></div>
        <small>${tr("报销单","Expense")} <code>${role.request.ref}</code></small>
      </div>
      <div class="sxSource"><span>${tr("记录来源","Origin")}</span><b class="hx-${flag}">${src}${flag==="fail"?icon("stop",14):flag==="review"?icon("help",14):""}</b></div>
    </div>`;
  }
  function conclusion(cell,row){
    if(cell.reply==="unexpected_reply")return [
      tr("权限已撤回，缓存仍返回了报销单。","A cached reply survived revocation."),
      tr("这次先查缓存，命中后就直接返回。把当前调用的权限检查放在读缓存之前。","The cache returned early. Check current access before looking up an entry.")
    ];
    if(cell.reply==="extra")return [
      tr("员工看到了只对财务开放的金额。","Staff could see the finance-only total."),
      tr("两次查询指向同一条记录。缓存里却存了财务版的完整回复，切换岗位后仍在复用。","Both calls refer to the right row. The cached finance projection was reused after the role changed.")
    ];
    if(cell.reply==="missing_fields")return [
      tr("财务少拿到了应有的金额。","Finance lost a required field."),
      tr("员工版的回复被直接复用。应按当前岗位重新选字段，或把岗位纳入缓存键。","The cached staff view omitted the total. Reapply the projection or include the role in the key.")
    ];
    if(cell.origin==="different")return [
      tr("两笔金额相同，连续查询却取错了记录。","Same amount, wrong record."),
      selected===3?tr("同一请求到第二次才写入缓存。第三次换公司，缓存键没用公司信息，复用了旧记录。","The second read populates the cache. The next company matches the same key and inherits the previous row."):
        tr("缓存键只用了单号和岗位。两家公司都用 R17，第二家公司读到了前一家的记录。","The key includes the expense ID and role. Both companies use R17, so the second lookup picked up the first company’s row.")
    ];
    if(cell.origin==="missing")return [
      tr("金额对得上，来源还无法确认。","The amount matches. The origin is unknown."),
      tr("这次命中了缓存，测试观察器没有拿到来源标识。补齐来源证据后再判断。","The observer received no origin for this hit. Record the source on cache hits before accepting it.")
    ];
    if(row.some(c=>grade(c)!=="pass"))return [
      tr("这一步通过了，整条路径还有问题。","This step passed. The sequence still has a finding."),
      tr("选择上方带颜色标记的步骤，查看首次出现差异的位置。","Select the flagged step above to inspect the discrepancy.")
    ];
    if(reply)return [
      tr("只核对回复时，这条顺序通过。","The replies alone passed."),
      tr("来源证据没有参与计分。切换到“回复与来源”，再看能否得出同样结论。","Origins did not affect the verdict. Switch to reply + origin and compare.")
    ];
    if(repaired)return [
      tr("修复后，这条顺序的每一步都符合预期。","The repair passed every step of this sequence."),
      tr("先检查当前权限，再用公司、单号和岗位定位缓存。写入和命中时都保留记录来源。","Check access first, then key on company, ID and role. Carry the origin on both writes and hits.")
    ];
    return [tr("这条顺序没有观察到差异。","No discrepancy observed in this order."),
      tr("只代表选中的路径。试试交换步骤，或重新选择左侧场景还原典型顺序。","Only this sequence was checked. Swap the calls or reselect the scenario to restore its example.")];
  }
  function traceLine(snapshot){
    return snapshot.trace.map(e=>{
      const text=({
        check:e.active?tr("授权有效","Allowed"):tr("拒绝","Denied"),
        miss:tr("缓存未命中","Cache miss"), read:tr("读账本","Read"),store:tr("写缓存","Store"),hit:tr("命中缓存","Cache hit")
      })[e.event];
      // When the public exercise simulates a missing observer, do not infer the missing origin from the illustration.
      const origin=e.source&&(e.event!=="hit"||snapshot.result.sources)?` <code>${e.source}</code>`:"";
      return `<span>${text}${origin}</span>`;
    }).join(icon("forward",13));
  }
  function tracebox(illustrations){
    return `<section class="sxTrace">
      <button class="hxLink" data-sx-trace aria-expanded="${expanded}">${pictogram("route",17)}${tr("查看调用细节","Inspect calls")} ${icon("select",14)}</button>
      <button class="hxLink" data-hx="report">${tr("查看两轮报告","Open both runs")} ${icon("next",14)}</button>
      ${expanded?`<div class="sxTraceList">
        ${illustrations.map((s,i)=>`<div class="sxEvent"><b>${idx(i)} · ${full(order[i])}</b><div>${traceLine(s)}</div></div>`).join("")}
        <p>${tr("上图展示合成程序在第一轮记录的事件。第二轮使用新实例重跑，事件相同。导出的报告只保留判定与公开别名。","These events come from the first run of the synthetic fixture. A second fresh run matched. The receipt retains only public aliases and structural decisions.")}</p>
      </div>`:""}
    </section>`;
  }
  function exercise(r) {
    const row=r.paths.at(-1).after[0], current=row[focused];
    const id=order[focused], pos=aliases.indexOf(id);
    const illustrations=picks().sequence.map(i=>data.library[i]);
    const cold=data.library[data.library[picks().cold][pos]];
    const [title,detail]=conclusion(current,row);
    return `<article class="sxExercise hxPane">
      <div class="sxBoardTop"><h2>${tr("查询顺序","Query order")}</h2>
       <div class="hxSwitch" role="group" aria-label="${tr("实现版本","Implementation")}">
         <button data-sx-fix="0" aria-pressed="${!repaired}">${tr("原实现","Original")}</button>
         <button data-sx-fix="1" aria-pressed="${repaired}">${tr("修复后","Repaired")}</button>
       </div></div>
      ${flow(row)}
      <div class="sxPairArea">
        <div class="sxPairIntro"><span>${tr(`对照第 ${focused+1} 次查询`,`Compare call ${focused+1}`)} <b>${full(id)}</b></span>
          <button data-sx-reply role="switch" aria-checked="${!reply}"><span aria-hidden="true"></span>${reply?tr("仅核对回复","Reply only"):tr("回复与来源","Reply + origin")}</button></div>
        <div class="sxPair">
          ${receipt(cold,r.paths[pos].after[0][0],true)}
          ${receipt(illustrations[focused],current,false)}
        </div>
      </div>
      <div class="sxResult sx-${r.verdict}" role="status">
        ${pill(r.verdict)}
        <div><h3>${title}</h3><p>${detail}</p></div>
      </div>
      ${tracebox(illustrations)}
    </article>`;
  }

  function reduction(){
    const d=data.shrink;
    const labels=k=>({other:tr("另一单","Other"),north:tr("北区","North"),limited:tr("员工","Staff"),revoked:tr("撤权","Revoked"),south:tr("南区","South")})[k];
    let at=0;
    const tape=d.original.map((id,i)=>{
      const keep=id===d.kept[at];
      if(keep)at++;
      return `<li class="${keep?"retained":""}"><small>${idx(i)}</small>${keep?`<b>${labels(id)}</b>`:`<del>${labels(id)}</del>`}</li>`;
    }).join("");
    return `<section class="sxReduce">
      <div class="sxReduceTop"><div><div class="hxLabel">${tr("独立复现实例 · 重复后缓存","Reproduction · Cache after two reads")}</div>
        <h2>${tr("8 次调用里，哪 3 次就能重现错误？","Which three of eight calls still fail?")}</h2></div>
        <button class="hxBtn" data-sx-small>${icon("download",16)}${tr("下载三步测试","Get the three-step test")}</button>
      </div>
      <ol class="sxTape" aria-label="${tr("原顺序与保留步骤","Original and retained steps")}">${tape}</ol>
      <p>${tr(`第 7 步第一次取错记录。把“南区”留在末尾，按原顺序删减前面的调用，去重后实测 ${d.tried} 条子序列。只有先查两次北区，南区才会沿用旧记录。去掉任意一次北区查询都无法复现。`,
      `Call 7 is the first wrong record. Keeping South last, we ran ${d.tried} distinct subsequences in the original order. It takes two North reads to cause this result. Dropping either clears the discrepancy.`)}</p>
      <details><summary>${tr("怎样确认和计算调用量","Confirmation and cost")} ${icon("select",15)}</summary>
        <p>${tr(`两轮都必须在相同步骤得到相同的错误回复与来源。找到更短的顺序后再独立执行两轮。本例原计划、搜索与确认合计 ${d.calls} 次本地调用，含两版。结论只覆盖这一段调用的有序子序列。下载的测试含两个单步对照和一条三步路径。`,
        `Both runs must have the same erroneous reply and origin at the same step. The chosen sequence is checked in two more fresh runs. The original, search and confirmation used ${d.calls} local calls across both builds. Only subsequences of this prefix are considered. The test includes two cold controls and one triple.`)}</p>
        <pre tabindex="0">python3 -B run.py history --method repeat --path ${d.original.join(" ")} --shrink --test test_history_short.py${en?"":" --lang zh"}</pre></details>
    </section>`;
  }
  const money=n=>n.toLocaleString("en-US");
  function study() {
    const rows=[
      ["matched_reset",tr("每次重置","Reset every call")],
      ["short",tr("连续查询","Keep state")],
      ["outputs_only",tr("仅核对回复","Replies only")],
      ["depth_2",tr("枚举至两步","All up to two")],
      ["depth_3",tr("枚举至三步","All up to three")]
    ];
    return `<section class="sxStudy">
      <div class="sxCopy"><div class="hxLabel">${tr("独立场景 · 预约查询","Separate fixture · Reservations")}</div>
        <h2>${tr("保留前一次调用，能多发现什么？","What does keeping state reveal?")}</h2>
        <p>${tr(`另一组实验先固定 8 条短序列，再对照 15 个合成版本。相同的 ${money(data.study.short.calls)} 次候选调用，逐次清空状态发现 3 个错误版本，保留状态发现 7 个。`,
          `An eight-sequence plan was fixed before scoring 15 synthetic versions. For the same ${money(data.study.short.calls)} candidate calls, resets exposed 3 faulty versions and stateful runs exposed 7.`)}</p>
        <p>${tr("短清单漏掉了 c09。连续两次查同一预约再换办公室，第三次才出现差异。三步枚举发现了它，调用量也大幅增加。","The short list missed c09. It takes two identical reads and an office switch. Exhaustive triples exposed it at much greater cost.")}</p>
        <div><a class="hxLink" data-sx-triggers href="research/trigger_sets/index.html#v05${en?"":"-zh"}">${tr("删减一次查询，重现串单","Find a minimal trigger")} ${icon("next",14)}</a>
        <a class="hxLink" href="project-docs/index.html#history-s8">${tr("方法与漏检案例","Method and missed case")} ${icon("next",14)}</a>
        <a class="hxLink" href="project-docs/index.html#history">${tr("连续调用手册","Guide (中文)")} ${icon("next",14)}</a></div>
      </div>
      <div class="sxCompare">
        <div class="sxScore sxScoreHead"><span>${tr("方法","Method")}</span><span>${tr("错误版本命中","Faults found")}</span><span>${tr("缺证命中","Gaps")}</span><span>${tr("候选调用","Calls")}</span></div>
        ${rows.map(([key,label])=>{
          const item=data.study[key];
          return `<div class="sxScore ${key==="short"?"isMain":""}"><b>${label}</b>
            <div><div class="sxTiles" aria-hidden="true">${Array.from({length:8},(_,i)=>`<i class="${i<item.hits?"on":""}"></i>`).join("")}</div>${item.hits}/8</div>
            <span>${item.gaps}/3</span><span>${key==="outputs_only"?tr("复用","Reused"):money(item.calls)}</span></div>`;
        }).join("")}
        <small>${tr("4 个正确版本在所有组均通过。仅核对回复复用连续查询记录。计划与候选由模型分别生成，结果限于这组样本。",
                    "All four valid versions passed in each group. Reply-only scoring reused the same logs. Plans and candidates were generated separately by the same model family. Results apply to this fixture.")}</small>
      </div>
    </section>`;
  }
  function caseStrip(){
    const names={
      short:tr("原清单","Original"),
      ref:tr("只换预约号","Change reference"),
      office:tr("只换办公室","Change office")
    };
    const descr={
      short:tr("原清单没有在连续两次相同查询后立刻切换办公室，c09 通过。","The short list misses the immediate office change after two identical calls. c09 passes."),
      ref:tr("补了 8 条路径。前两次查同一笔，第三次只换预约号，c09 仍通过。","Eight extra paths read twice and change only the reference. c09 still passes."),
      office:tr("补了 8 条路径。前两次查同一笔，第三次只换办公室，c09 错用了上次的记录。","Eight extra paths read twice and change only the office. c09 reuses the previous record.")
    };
    const extra=data.followup.office.calls-data.followup.short.calls;
    return `<section class="sxFollowStudy ${caseKey?"isReceipt":""}">
      <div class="sxCasesIntro">
        <div class="hxLabel">${tr("事后补测 · 预约版本 c09","Follow-up · Reservation version c09")}</div>
        <h2>${caseKey?names[caseKey]:tr("同样多测 8 条，换什么才有用？","Eight more sequences. What should change?")}</h2>
        <p>${caseKey?descr[caseKey]:tr(`已知 c09 漏检后，分别增加两组测试。每组在 15 个版本上各多运行 ${money(extra)} 次候选调用。下面只看 c09 的两轮证据。`,`After the miss, each alternative added ${money(extra)} candidate calls over 15 versions. Inspect the two runs of c09 below.`)}</p>
      </div>
      <div class="sxCaseList" role="group" aria-label="${tr("预约查询对照","Reservation receipts")}">
      ${Object.entries(data.followup).map(([key,item])=>{
        const r=item.report, count=r.summary.paths;
        return `<button data-hx-study="${key}" ${caseKey?`aria-pressed="${caseKey===key}"`:""}>
          <span>${names[key]}<small>${tr(`${count} 条路径 · ${r.summary.after.calls} 次调用`,`${count} paths · ${r.summary.after.calls} calls`)}</small></span>
          ${pill(r.verdict)} ${icon("next",15)}</button>`;
      }).join("")}</div>
    </section>`;
  }
  function page(tools,warn){
    const r=report();
    return `<main class="wrap hx sx">
      <div class="hxHeading">
        <div class="hxIntro"><div class="hxLabel">${byValue?tr("连续调用   /   SQLite 订单","Sequence lab   /   SQLite orders"):tr("连续调用   /   报销查询","Sequence lab   /   Expenses")}</div>
        <h1 tabindex="-1" id="hxTitle">${byValue?tr("只看状态，能发现查错单吗？","Can a status alone reveal a mix-up?"):tr("上一次查询，会影响这一次吗？","Does the previous call matter?")}</h1>
        <p>${byValue?tr("甲、乙两家公司都有一笔 E 区 X1 订单。只改其中一张，再按相同顺序查询。","Two companies have order X1 in branch E. Change just one order, then replay the same calls."):tr("用同一条请求对照空缓存和连续查询。选择步骤看结果，用下拉菜单换人或换单。","Compare one request with and without prior calls. Select a step to inspect it or use its menu to change the request.")}</p></div>
        ${tools}
      </div>
      ${warn}
      <div class="sxBoard">${sidebar()}${byValue?values.page():exercise(r)}</div>
      <div class="sxBoundary"><span>${tr("本地合成样例 · 两轮独立执行 · 每版","Synthetic replay · Two fresh runs · Per build")} ${r.summary.after.calls} ${tr("次调用","calls")}</span>
        <span>${byValue?tr("测试和报告都包含 27 条路径。此处只核对回复与拒绝。","The test and receipt include all 27 paths. Only replies and refusals are checked."):tr("核对回复关联的记录。数据库实际返回了哪些行，请用查询验证检查。","Checks logical origins. Use the SQLite lab to inspect rows fetched into Python.")}</span></div>
      ${!byValue&&selected===3?reduction():""}
      ${study()}${caseStrip()}
    </main>`;
  }
  function handle(b,download){
    const d=b.dataset;
    if(d.sxSmall!=null){
      download(new Blob([data.shrink.test],{type:"text/plain;charset=utf-8"}),"test_history_short.py");
      return true;
    }
    if(d.sxValues!=null){
      byValue=true;render("[data-sx-values]");
    }else if(byValue&&values.handle(b))return true;
    else if(d.sxScenario){
      byValue=false;
      selected=presets.findIndex(([v])=>v===d.sxScenario);order=presets[selected][1].slice();
      focused=order.length-1;repaired=false;reply=false;
      render(`[data-sx-scenario="${d.sxScenario}"]`);
    }else if(d.sxFocus!=null){
      focused=Number(d.sxFocus);render(`[data-sx-focus="${focused}"]`);
    }else if(d.sxSwap!=null){
      const i=Number(d.sxSwap);
      [order[i-1],order[i]]=[order[i],order[i-1]];
      focused=order.length-1;
      render(`[data-sx-swap="${i}"]`);
    }else if(d.sxSize!=null){
      if(order.length===3)order.pop();else order.push(order.at(-1));
      focused=order.length-1;render("[data-sx-size]");
    }else if(d.sxFix!=null){
      repaired=d.sxFix==="1";render(`[data-sx-fix="${d.sxFix}"]`);
    }else if(d.sxReply!=null){
      reply=!reply;render("[data-sx-reply]");
    }else if(d.sxTrace!=null){
      expanded=!expanded;render("[data-sx-trace]");
    }else return false;
    return true;
  }
  function change(node){
    const at=node.dataset?.sxStep;
    if(at==null||!aliases.includes(node.value))return;
    order[Number(at)]=node.value;focused=order.length-1;render(`[data-sx-step="${at}"]`);
  }
  function preferred(){
    if(caseKey){
      const base=data.followup.short.report;
      return caseKey==="short"?base.steps.length:base.paths.length;
    }
    return byValue?values.index():report().paths.length-1;
  }
  const studyKey=()=>caseKey;
  function showStudy(key){caseKey=key&&Object.hasOwn(data.followup,key)?key:null;}
  return {report,test,parse,params,commands,page,handle,change,preferred,studyKey,showStudy,caseStrip};
}

