'use strict';

// Python builds every public replay in scripts/query_pages.py. A local
// fixture can generate a test, never a pre-certified browser report.
function createQueryLab(data,glyph,state){
  let method="filter",presence=false,noMatch=false;
  const titles=()=>({
    filter:tr("取回再过滤","Filter in Python"), first:tr("只取第一条","First match"),
    exact:tr("精确查询","Exact match"), unkeyed:tr("省略行标识","Omit the key"),
    late:tr("取数后拒绝","Check access late"), companion:tr("依赖另一行","Require a peer")
  });
  const notes=()=>({
    filter:tr("取回匹配行，再按完整条件筛选","Fetch matches, then narrow the result"),
    first:tr("按插入顺序取第一条匹配行","Use the earliest matching row"),
    exact:tr("授权后，用全部条件查询","Authorize first and use every filter"),
    unkeyed:tr("查询时没有返回主键","Leave the row key out of the result"),
    late:tr("撤权时也先取回目标行","Fetch before checking for revocation"),
    companion:tr("只有另一行也匹配才返回目标","Return the target only if a peer exists")
  });
  function parse(q){
    const value=q.get("method");
    method=data.methods.includes(value)?value:"filter";
    presence=q.get("presence")==="1";
    noMatch=q.get("missing")==="1";
  }
  function params(q){
    q.set("method",method);
    if(presence)q.set("presence","1");
    if(noMatch)q.set("missing","1");
  }
  const n2=n=>String(n+1).padStart(2,"0");
  function report(s=state()){
    if(s.local)return null;
    const {match,omit}=s.plan;
    const mask=match.reduce((n,f,i)=>n+(omit.includes(f)?1<<i:0),0);
    const route=[s.sample,mask,method,Number(presence)].join("/")+(noMatch?"/absent":"");
    return data.reports[data.index[route]];
  }
  function condition(r){
    const worlds=r.cases[0].after.worlds;
    if(method==="late")return worlds.find(w=>w.id==="revoked");
    if(method==="companion")return worlds.find(w=>w.verdict==="fail")||worlds[0];
    if(noMatch&&method!=="unkeyed"){
      const blanks=worlds.filter(w=>w.id.startsWith("absent-"));
      const plan=state().plan;
      const direct=blanks.find(w=>w.verdict==="fail"&&plan.omit.includes(plan.match[Number(w.id.slice(-2))-1]));
      return direct||blanks.find(w=>w.verdict==="fail")||blanks[0];
    }
    return worlds[0];
  }
  function absent(plan){
    const {target,match,records}=plan, rows=Object.values(records);
    const original=Object.fromEntries(match.map(f=>[f,records[target][f]]));
    if(new TextEncoder().encode(JSON.stringify(original)).length>data.maxKey)return {error:"width"};
    const probes=new Map();
    match.forEach((key,i)=>{
      for(const row of rows){
        const where={...original,[key]:row[key]};
        if(!rows.some(r=>match.every(f=>r[f]===where[f]))){
          probes.set("absent-"+n2(i),{key,where});
          break;
        }
      }
    });
    if([...probes.values()].some(p=>new TextEncoder().encode(JSON.stringify(p.where)).length>data.maxKey))return {error:"width"};
    return probes.size?{probes}:{error:"absent"};
  }
  const constraints=()=>({
    width:tr("查空测试中每个请求的查询条件合计需在 3 KiB 内。","Keep the key within 3 KiB for no-match tests."),
    absent:tr("逐列替换为本列已有值后，每个组合仍有匹配记录。请新增一个可用于查空的值，或关闭查空测试。","Every single-field change using an existing value matches a record. Add another value or turn off no-match tests."),
    columns:tr("请在 project 中指定一个不属于 match 的返回字段。","Use one returned field in project, separate from match."),
    names:tr("列名请使用字母开头的英文别名，只含字母、数字和下划线，不区分大小写。请避开 row_key、rowid、oid。","Use unique SQL aliases starting with a letter, then ASCII letters, digits or underscores. Reserve row_key, rowid and oid."),
    length:tr("查询示例需要 2 至 31 行。更大的样本仍可用于条件检查。","Use 2–31 rows for SQLite. Larger fixtures still work for the fixture check."),
    kinds:tr("每列请统一使用文本、布尔值或整数，不能有空值。","Use one type per column. Text, booleans and integers are supported without nulls."),
    size:tr("所选数据超过 12 KiB。请缩小样本再生成测试。","Keep the selected fixture within 12 KiB before generating a test.")
  });
  function prepare(plan){
    const {format,match,target,project=[],records,omit}=plan;
    if(project.length!==1||match.includes(project[0]))return {error:"columns"};
    const fields=[...match,...project], lower=fields.map(f=>f.toLowerCase());
    if(new Set(lower).size!==lower.length||lower.some(f=>!/^[a-z][a-z0-9_]{0,47}$/.test(f)||
       ["row_key","rowid","oid"].includes(f)))return {error:"names"};
    const ids=Object.keys(records);
    if(ids.length<2||ids.length>31)return {error:"length"};
    for(const f of fields){
      const kind=typeof records[target][f];
      if(!["string","boolean","number"].includes(kind)||ids.some(k=>typeof records[k][f]!==kind))return {error:"kinds"};
    }
    const unique=(plan.unique||[match]).map(group=>match.filter(f=>group.includes(f)));
    const picked=Object.fromEntries(ids.map(id=>[id,Object.fromEntries(fields.map(f=>[f,records[id][f]]))]));
    const fixture={format,match,unique,project,target,records:picked,omit:match.filter(f=>omit.includes(f))};
    if(new TextEncoder().encode(JSON.stringify(fixture)).length>data.maxPlan)return {error:"size"};
    if(noMatch){const {error}=absent(fixture);if(error)return {error};}
    return {fixture};
  }
  const sequences=createSequenceBuilder(data.sequence,()=>prepare(state().plan).fixture);
  function script(plan){
    // Two JSON encodings are intentional. Decode the surrogate pairs inside
    // the JSON parser. A replacement function keeps $ patterns in values literal.
    const text=JSON.stringify(plan).replace(/[\u007f-\uffff]/g,c=>"\\u"+c.charCodeAt(0).toString(16).padStart(4,"0"));
    return data.template.replace("@@METHOD@@",JSON.stringify(method))
      .replace("@@PRESENCE@@",presence?"True":"False").replace("@@NO_MATCH@@",noMatch?"True":"False")
      .replace("@@ROTATE@@","False").replace("@@EDITS@@","None")
      .replace("@@FIXTURE@@",()=>JSON.stringify(text));
  }
  function command(s=state(),rotate=false){
    const data=s.local?"fixture.keys.json":"--sample "+s.sample;
    const omit=s.plan.omit.length?" --omit "+s.plan.omit.join(" "):" --keep-all";
    return "python3 -B run.py query "+data+" --method "+method+omit+(presence?" --presence":"")+(noMatch?" --no-match":"")+(rotate?" --rotate --out rowprobe-orders":" --out rowprobe-sqlite");
  }
  function commands(){
    const s=state(), validation=prepare(s.plan);
    if(validation.error)return [[tr("调整样本","Adjust fixture"),constraints()[validation.error],"python3 -B run.py keys fixture.keys.json --json"]];
    const replay=tr("在源码根目录运行，打开 rowprobe-sqlite/index.html。","From the source root, open rowprobe-sqlite/index.html after running.");
    return [
      [tr("复现查询","Reproduce"),(s.local?tr("先在样本检查页下载当前样本，命名为 fixture.keys.json。","First save the current fixture as fixture.keys.json. "):"")+replay,command(s)],
      [tr("运行测试","Run test"),tr("把下载的 Python 文件放在源码根目录。若已安装 wheel，可省去 PYTHONPATH=src。","Place the downloaded file in the source root. Omit PYTHONPATH=src with the wheel installed."),"PYTHONPATH=src python3 -B test_rowprobe_sqlite.py --lang "+tr("zh","en")],
      [tr("输出简报","Brief"),tr("先复现查询。简报保留原报告退出码，可直接复制到本地评审记录。","Reproduce first. The Markdown brief keeps the original exit status."),"python3 -B run.py explain rowprobe-sqlite/report.json --lang "+tr("zh","en")],
      [tr("轮换顺序","Rotate"),tr("在本机补测每种循环写入顺序。仅用于不依赖顺序的查询。结果在 rowprobe-orders/index.html。","Try each cyclic order locally when order should have no effect. Open rowprobe-orders/index.html.")+(s.local?tr(" 先将样本保存为 fixture.keys.json。"," Save the fixture as fixture.keys.json first."):""),command(s,true)]
    ];
  }
  function sql(plan){
    const {match,project,omit}=plan;
    const fields=method==="unkeyed"?[]:["row_key"];
    if(method==="filter")fields.push(...match);
    fields.push(...project);
    const kept=match.filter(f=>!omit.includes(f));
    const selected=["first","filter"].includes(method)?kept:match;
    const where=selected.map(f=>`r."${f}" = :${f}`);
    if(method==="companion")where.push("EXISTS (SELECT 1 FROM records AS p WHERE "+
      ['p."row_key" <> r."row_key"',...kept.map(f=>`p."${f}" = r."${f}"`)].join(" AND ")+")");
    return `SELECT ${fields.map(f=>`r."${f}"`).join(", ")}\nFROM records AS r${where.length?"\nWHERE "+where.join(" AND "):""}\nORDER BY r.rowid`;
  }
  function methods(fixture){
    const name=titles(), help=notes(), glyphs=["rows","arrow","terminal","expand","swap","link"];
    const missing=absent(fixture);
    const hint=missing.error?constraints()[missing.error]:
      tr("只换一个条件，查找不存在的记录。要求明确拒绝，取回零行。","Change one field to form a missing key. Require refusal with no rows fetched.");
    return `<section class="keyCard qOptions">
      <h2>${tr("查询方式","Query behavior")}</h2>
      <div class="qChoose" role="group" aria-label="${tr("候选查询","Candidate query")}">
        ${data.methods.map((m,i)=>`<button data-method="${m}" aria-pressed="${m===method}">
          <span class="qMethodIcon">${glyph(glyphs[i],17)}</span><span>${name[m]}<small>${help[m]}</small></span><i></i></button>`).join("")}
      </div>
      <button class="qPresence" id="qAbsent" role="switch" aria-checked="${noMatch}" ${missing.error?"disabled":""}>
        <span>${tr("验证未命中请求","Test missing keys")}</span><i aria-hidden="true"></i></button>
      <p>${hint}${noMatch?` <b>${tr("可替换字段","Eligible fields")} ${missing.probes.size}/${fixture.match.length}</b>`:""}</p>
      <button class="qPresence" id="qPresence" role="switch" aria-checked="${presence}">
        <span>${tr("移除其他行再测","Test missing peers")}</span><i aria-hidden="true"></i></button>
      <p>${tr("逐一移除其他行，最后只留目标。仅在查询本应独立时启用。","Remove each peer, then isolate the target. Enable only for independent lookups.")}</p>
    </section>`;
  }
  function trace(plan,w){
    const {target,records,omit,match}=plan;
    const ids=Object.keys(records), base=records[target], position=ids.indexOf(target);
    const absentKey=w?.id?.startsWith("absent-")?absent(plan).probes.get(w.id):null;
    const search=absentKey?absentKey.where:base;
    const hits=ids.filter(k=>match.every(f=>omit.includes(f)||records[k][f]===search[f]));
    let taken=method==="filter"?hits:method==="first"?hits.slice(0,1):[target];
    if(method==="companion"&&(hits.length===1||w?.status==="denied"||(!w&&presence)))taken=[];
    if(method==="unkeyed")taken=[null];
    if(absentKey&&!["first","filter"].includes(method))taken=[];
    return {hits,taken,position,absentKey};
  }
  function describe(s,fixture,w){
    const {hits,taken,absentKey}=trace(fixture,w);
    if(absentKey){
      const change=({site:tr("把北区换为南区","Switch from North to South"),account:tr("把账号 A 换为账号 B","Switch from account A to B"),ticket:tr("把 Q3 换为 Q7","Switch from Q3 to Q7")})[absentKey.key];
      const premise=tr(`${change}，其余条件不变。没有取书单符合完整请求。`,`${change} and keep the rest. No ticket satisfies the full request. `);
      if(!taken.length)return [tr("查无记录，未取行","Correct refusal, zero rows"),premise+tr("工具明确拒绝，未取回记录。","The tool refused without fetching a row.")];
      if(w.status==="ok")return [tr("查无此单，却返回了状态","No matching ticket, yet a reply"),premise+tr("只取首行，把不符合完整条件的记录当成了结果。","The first match belonged to another request.")];
      return [tr("查无此单，仍然取了数据","No matching ticket, but rows fetched"),premise+tr("最终回复是拒绝，但查询已把不匹配的行交给 Python。","The tool refused after fetching unrelated rows into Python.")];
    }
    const hit=taken[0],same=hit&&fixture.records[hit][fixture.project[0]]===fixture.records[fixture.target][fixture.project[0]];
    if(method==="late")return [tr("已拒绝，仍取回一行","Refused after reading a row"),
      tr("权限已经撤回。即使最终回复是拒绝，业务记录也已经进入 Python。应先判断授权，再执行查询。","Access has been revoked. The tool refuses, yet a row has already reached Python. Check permission before querying.")];
    if(method==="unkeyed")return [tr("取回一行，身份待核实","One row with no identity"),
      tr("返回字段符合预期，但没有主键可供核对。把 row_key 放回 SELECT，业务回复无需增加字段。","The value matches. Include row_key in SELECT so the observer can verify the row. Keep it out of the public answer.")];
    if(method==="companion"){
      if(!taken.length||presence)return [tr("另一行消失，查询被误拒","Without a peer, lookup fails"),
        tr("目标仍在且权限有效。EXISTS 额外要求另一行也符合条件，导致本来可查的记录消失。","The target is present and authorized. An extra EXISTS requires a peer, so a valid lookup is refused.")];
      return [tr("依赖被样本掩盖了","The data hides a dependency"),
        tr("改状态不会让另一行消失。打开“移除其他行再测”，看看只剩目标时会怎样。","Editing a value leaves the peer in place. Turn on Test missing peers to isolate the target.")];
    }
    if(method==="filter"&&taken.length>1)return [
      tr(`答案正确，多取 ${taken.length-1} 行`,`Right answer, ${taken.length-1} extra ${taken.length===2?"row":"rows"}`),
      tr("业务代码最后只返回目标的状态。但在过滤之前，其他符合条件的行已经进入了 Python。","The handler returns the correct status, but other matching rows reached Python before it filtered the result.")];
    if(method==="first"&&hit!==fixture.target)return same?
      [tr("状态相同，首行却选错了","Same value, wrong first row"),
       tr("两行的状态相同。只改第一行时，目标的回答也会跟着变。","The first row has the same status. Editing that row alone changes the target’s answer.")]:
      [tr("第一条就是错误答案","The first reply is already wrong"),
       tr("第一行和目标状态不同。一次调用就能发现回答和选中行都不符合。","The first hit and target differ. A single call exposes the wrong output and row.")];
    if(method==="first"&&hits.length>1)return [tr("顺序让这次查询通过了","The order hides the mistake"),
      tr("目标碰巧排在前面。交换顺序再查，第一条匹配行就会换掉。","The target happens to come first. Reverse the order and the first match changes.")];
    if(method!=="exact"&&fixture.omit.length)return [tr("样本里只有一行符合","Only one row qualifies"),
      tr("当前数据无法暴露被省略的条件。加一条满足剩余条件的记录再测。","The fixture masks the missing filter. Add another row matching the retained filters and rerun.")];
    return [tr("只取目标行","Only the target is returned"),
      tr("先确认权限，再按全部条件查询。状态应只随目标行变化，撤权请求不应取回任何业务行。","Check access and match every filter. Only a target edit should change the answer. Revoked requests should fetch no rows.")];
  }
  function flow(s,fixture,w){
    const {target,records}=fixture, ids=Object.keys(records);
    const {taken,position,absentKey}=trace(fixture,w);
    const denied=w?w.status==="denied":method==="late"||(method==="companion"&&!taken.length);
    const ticket=k=>s.local?"#"+n2(ids.indexOf(k)):records[k].ticket;
    const tag=k=>k===null?tr("未识别","Unknown"):ticket(k);
    const line=(text,name)=>`<div class="qNode"><small>${text}</small><strong>${name}</strong></div>`;
    const targetLabel=tr("目标","Target"), outside=tr("其他","Other");
    const selected=taken.slice(0,3).map(k=>`<span class="${k===null?"maybe":k===target&&method!=="late"&&!absentKey?"right":"extra"}">
      ${tag(k)} <small>${k===null?"":k===target&&!absentKey?targetLabel:outside}</small></span>`).join("");
    const same=!taken.length||!taken[0]||method!=="first"||records[taken[0]][fixture.project[0]]===records[target][fixture.project[0]];
    const answer=denied?tr("拒绝","Refused"):s.local?(same?tr("相同","Same"):tr("不同","Different")):
      (records[method==="first"?taken[0]:target].ready?tr("已就绪","Ready"):tr("未就绪","Not ready"));
    const observed=w?w.fetches[0].count:taken.length;
    const head=absentKey?tr("完整匹配","Full match"):method==="late"?tr("已撤权","Revoked"):tr("查询目标","Requested");
    return `<div class="qDiagram" aria-label="${tr("查询流程","Lookup path")}" role="group">
      ${line(head,absentKey?tr("无","None"):s.local?"#"+n2(position):ticket(target))}
      <span class="qConnector">${glyph("arrow",17)}</span>
      <div class="qNode qFetched">
        <small>${tr(`取回 ${observed} 行`,`${observed} ${observed===1?"row":"rows"} fetched`)}</small>
        ${selected||`<strong>${tr("无","None")}</strong>`}${taken.length>3?`<small>+ ${taken.length-3}</small>`:""}
      </div>
      <span class="qConnector">${glyph("arrow",17)}</span>
      ${line(tr("业务回复","Response"),answer)}
    </div>`;
  }
  function probeName(id){
    const n=id.split("-").at(-1);
    if(id.startsWith("absent-"))return [tr("换校区","Change site"),tr("换账号","Change account"),tr("换取书号","Change ticket")][Number(n)-1]||id;
    if(id.startsWith("without-"))return tr(`移除第 ${n} 行`,`Remove #${n}`);
    if(id.startsWith("other-"))return tr(`只改第 ${n} 行`,`Edit #${n}`);
    return ({base:tr("原始查询","Original"),target:tr("只改目标","Edit target"),
      revoked:tr("撤回权限","Revoke access"),alone:tr("只留目标","Target alone")})[id]||id;
  }
  function info(){
    const s=state(),r=report(s);
    if(!r)return null;
    const w=condition(r);
    const [title,description]=describe(s,s.plan,w);
    return {title:tr("取书查询回归报告","Pickup lookup review"),intro:s.caption+" · "+titles()[method]+" · "+tr("同组 SQLite 回放","Same SQLite replay"),
      label:title,description};
  }
  function side(r){
    const label=tr("本次查询","Selected query"),s=state();
    const entry=tr("每个条件执行两轮","Two runs per condition");
    return `<aside class="gallerySide ${menu?'open':''}">
      <button id="case-menu" aria-expanded="${menu}" aria-controls="casenav">${icon("list")} ${label}<span>${titles()[method]}</span>${icon("select")}</button>
      <div id="casenav"><h2>${label}</h2><div class="qRecap"><b>${titles()[method]}</b><p>${s.caption} · ${entry}</p>
        <button class="linkbtn" data-return-query>${glyph("arrow",15)} ${tr("调整查询","Edit lookup")}</button></div>
        <div class="local">${icon("database",15)}${tr("本地回放","Replay")} <em>·</em> ${r.summary.baseline_calls+r.summary.candidate_calls} ${tr("次调用","calls")}</div>
        <details class="reproduce"><summary>${icon("file",15)}${tr("查看复算命令","Reproduce")} ${icon("select",14)}</summary>
        <p>Python 3.11+ · SQLite</p><pre tabindex="0">${esc(command(s))}</pre></details>
      </div></aside>`;
  }
  function body(s,fixture,pickup){
    const r=report(s), w=r?condition(r):null;
    const [title,desc]=describe(s,fixture,w);
    const mode=s.local?tr("等值预览 · 尚未执行","Preview · not executed"):tr("SQLite 实测回放","Recorded SQLite run");
    const count=r?r.cases[0].after.worlds.length:0;
    const usage=tr(`${count} 个条件 × 两轮 · 每版 ${count*2} 次调用`,`${count} checks × 2 runs · ${count*2} calls per build`);
    const tag=method==="companion"&&!w&&presence?tr("只留目标","Target alone"):probeName(w?.id||(method==="late"?"revoked":"base"));
    const badges=r?`<div class="qMarks">${evidenceMark(w,"value")}${evidenceMark(w,"source")}</div>`:"";
    const titleBlock=`<div class="qConclusion" aria-live="polite">
      <div class="qSource">${glyph("rows",15)} ${mode}<em>·</em> ${esc(tag)}</div>
      <h2>${title}</h2>
      <p>${desc}</p></div>`;
    const statement=sql(fixture);
    const subtitle=s.local?tr("本地样本","Local fixture"):tr("北区取书","Campus pickup");
    const fields=fixture.omit;
    const drop=fields.length?fields.join(", "):tr("无","None");
    const filters=["filter","first","companion"].includes(method);
    const fieldTitle=method==="companion"?tr("同伴匹配时省略","Peer filters dropped"):tr("省略条件","Omitted");
    return `<section class="keyCard qReplay">
      <div class="kTop"><h2>${subtitle} <code>${Object.keys(fixture.records).length} ${tr("行","rows")}</code></h2>
        ${s.switches||`<button class="linkbtn" id="keyForget">${tr("清除本地数据","Clear local data")}</button>`}</div>
      <div class="qContext"><span>${filters?fieldTitle+" <code>"+esc(drop)+"</code>":tr("保留全部条件","All filters retained")}</span>
        <button class="linkbtn" data-design="keys">${tr("调整样本","Edit fixture")} ${glyph("north",14)}</button></div>
      ${titleBlock}
      ${flow(s,fixture,w)}
      ${badges}
      <div class="qFooter">${r?`<span>${usage}</span>
        <div class="qActions">${pickup?`<button class="linkbtn" data-pickup-review="${pickup}">${tr("同组 MCP 复核","MCP review")} ${glyph("north",14)}</button>`:""}
        <button class="solid" data-query-report>${tr("查看这组报告","Open this report")} ${glyph("arrow",16)}</button></div>`:
        `<p>${tr("这里只按条件预览。下载测试并在本机运行，才能判断实际取数。","This preview uses equality only. Download and run the test to observe real fetches.")}</p>`}</div>
      <details class="qSql"><summary>${glyph("terminal",16)} ${tr("查看 SQL 与取数方式","Inspect SQL and fetch method")} ${icon("select",15)}</summary>
        <pre tabindex="0" id="qStatement">${esc(statement)}</pre>
        <p><code>${method==="filter"?"fetchall()":"fetchone()"}</code> ${tr("统计交给 Python 的结果行。数据库内部扫描、子查询和其他连接不可见。","Counts result rows delivered to Python. Scans, subqueries and other connections are outside this observation.")}</p></details>
      </section>`;
  }
  function page(canOpenPickup=false,retained=""){
    document.title=tr("查询验证 · RowProbeKit","SQLite check · RowProbeKit");
    const s=state(),{fixture,error}=prepare(s.plan);
    const pickup=canOpenPickup&&!s.local&&!presence&&!noMatch&&s.sample==="same_before"&&s.plan.omit.join()==="ticket"?
      ({exact:"control",filter:"filter",late:"late"})[method]:"";
    const current=!s.local&&fixture?condition(report(s)):null;
    const absentProbe=current?.id.startsWith("absent-");
    const headline=s.local?tr("本地样本，<span>怎样验证查询？</span>","Your data. <span>Which tests?</span>"):
      absentProbe?tr("查无此单，<span>会返回什么？</span>","No match. <span>What comes back?</span>"):
      method==="late"?tr("已经撤权，<span>还取了数据吗？</span>","Access revoked. <span>Any rows?</span>"):
      method==="companion"?tr("移走另一行，<span>还能查到吗？</span>","Remove a peer. <span>Still works?</span>"):
      method==="first"?tr("只查第一行，<span>选对了吗？</span>","First match. <span>Right row?</span>"):
      method==="unkeyed"?tr("没有主键，<span>能确认来源吗？</span>","No key. <span>Which row?</span>"):
      tr("答案正确，<span>取数越界了吗？</span>","Right answer. <span>Right rows?</span>");
    const result=current?describe(s,fixture,current)[0]:"";
    const quickTitle=current&&current.id!=="base"?probeName(current.id):tr("账号 A · Q3","Account A · Q3");
    const help=s.local?tr("本地模式只显示行号。下载私有测试，交给本机的 Python 执行。","Only row positions are shown. Download the private test and run it in Python."):
      absentProbe?tr("从北区账号 A 的 Q3 出发，只换一个条件。请求仍获授权，但没有任何记录符合全部条件。","Change one field of account A’s North campus request for Q3. Access remains active, but no record matches all fields."):
      tr("账号 A 查询北区取书单 Q3。比较同一组数据下，查询方式怎样影响回答和取数范围。","Account A asks for ticket Q3 on the North campus. Compare replies and rows using the same data.");
    return `<main class="wrap studio builder keyLab queryLab" id="queryLab">
      <section class="buildIntro">
        <div class="keyTop"><div class="flag"><span></span>${tr("测试设计","Test design")}</div>${s.modes}</div>
        <h1>${headline}</h1>
        <p class="qIntroHelp">${help}</p>
        ${result?`<button class="qFast" data-show-result>${glyph("rows",15)}<span>${quickTitle} · ${result}</span>${glyph("arrow",14)}</button>`:""}
      </section>
      ${retained}
      ${s.expired?`<p class="fixtureExpired">${tr("刷新后本地数据已清除。以下为公开示例。","Local data cleared on reload. Showing the public example.")}</p>`:""}
      ${error?`<section class="keyCard qError"><h2>${tr("调整样本后再生成测试","Adjust the fixture to continue")}</h2><p>${constraints()[error]}</p>
        <div class="featureBtns">${["width","absent"].includes(error)?`<button id="qDisableAbsent" class="solid">${tr("关闭查空继续","Disable missing keys")}</button>`:""}<button class="outline" data-design="keys">${tr("返回样本检查","Back to fixture")}</button>
        <button class="outline" id="keyForget">${tr("清除并返回示例","Clear and use demo")}</button></div></section>`:
      `<div class="qLayout">${methods(fixture)}${body(s,fixture,pickup)}</div>
       <section class="keyCard qRun"><div><h2>${tr("带回自己的项目","Take it into your project")}</h2>
          <p>${tr("测试含所选合成值。运行后可替换 candidate 函数接入自己的查询。","The test includes selected synthetic values. Run it, then replace candidate with your own lookup.")}</p></div>
          <div class="qActions">${!s.local?`<button class="linkbtn" id="queryJson">${tr("导出报告 JSON","Report JSON")}</button>`:""}
          <button class="outline" data-open="run">${glyph("terminal",16)}${tr("运行命令","Commands")}</button>
          <button class="solid" id="queryTest">${icon("download",16)}${tr("下载 Python 测试","Python test")}</button></div></section>${sequences.panel(fixture)}`}
      </main>`;
  }
  function handle(b){
    if(b.dataset.showResult!=null){
      const panel=document.querySelector(".qConclusion");
      panel.tabIndex=-1;panel.focus({preventScroll:true});
      panel.scrollIntoView({block:"start"});
    }else if(b.dataset.method&&data.methods.includes(b.dataset.method)){
      method=b.dataset.method;render(`[data-method="${method}"]`);
    }else if(b.id==="qAbsent"||b.id==="qDisableAbsent"){
      noMatch=b.id==="qAbsent"&&!noMatch;render(b.id==="qAbsent"?"#qAbsent":".qChoose [aria-pressed=true]");
    }else if(b.id==="qPresence"){
      presence=!presence;render("#qPresence");
    }else if(b.id==="queryJson"&&report()){
      deskDownload("report.json",report());
    }else if(b.id==="queryTest"||b.id==="qSeqTest"){
      const {fixture}=prepare(state().plan);if(!fixture)return true;
      const series=b.id==="qSeqTest";
      const text=series?sequences.source():script(fixture);
      if(!text)return true;
      const link=document.createElement("a");
      const url=URL.createObjectURL(new Blob([text],{type:"text/plain;charset=utf-8"}));
      link.href=url;link.download=series?"test_rowprobe_history.py":"test_rowprobe_sqlite.py";link.click();
      setTimeout(()=>URL.revokeObjectURL(url),2000);
    }else return false;
    return true;
  }
  return {page,params,parse,commands,report,info,probeName,side,handle,bind:sequences.bind,focus:()=>condition(report()).id,first:(include=false)=>{method="first";noMatch=include;}};
}
