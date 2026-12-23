'use strict';

// Show values only for the public example. Imported fixtures are reduced
// to equalities, row positions and field aliases in the results.
function createKeyLab(data,initial,glyph){
  const ids=data.scenarios.map(s=>s.id);
  const names=()=>[tr("原始样本","Original"),tr("同值在后","Twin last"),tr("同值在前","Twin first"),tr("改新单状态","Edit twin")];
  let active=false,sqlite=false,started=false,expired=false,scenario=0,local=null,dropped=["ticket"],pageIndex=0,groupIndex=0;
  const size=6;
  let saved=null;
  function holdLocal(){
    if(!local)return;
    saved={local,dropped,pageIndex,groupIndex};
    local=null;
  }
  function restoreLocal(){
    if(!saved)return;
    ({local,dropped,pageIndex,groupIndex}=saved);
    saved=null;expired=false;
  }
  const retained=()=>saved?`<div class="qRemember"><span>${tr("已在本页保留导入的样本。","Your imported fixture stays in this page.")}</span>
     <button class="linkbtn" id="keyResume">${tr("回到本地样本","Resume local fixture")}</button>
     <button class="linkbtn" id="keyDiscard">${tr("清除","Clear")}</button></div>`:"";
  const queryLab=createQueryLab(data.query,glyph,()=>({
    plan:snapshot(),sample:ids[scenario],local:!!local,get caption(){return names()[scenario]},
    get switches(){return local?"":condition()},get modes(){return modes()},expired
  }));
  function parse(params){
    sqlite=params.get("mode")==="sqlite"||(params.get("view")==="report"&&params.get("sample")==="sqlite");
    active=params.get("mode")==="keys"||sqlite;
    if(!active)return;
    started=true;
    if(sqlite)queryLab.parse(params);
    if(params.get("input")==="local")restoreLocal();else holdLocal();
    expired=params.get("input")==="local"&&!local;
    if(!local){
      scenario=ids.indexOf(params.get("fixture"));
      if(scenario<0)scenario=sqlite?2:0;
      const mask=params.get("omit")?.split(".")||["ticket"];
      dropped=data.example.match.filter(f=>mask.includes(f));
    }
    pageIndex=groupIndex=0;
  }
  parse(initial);
  function params(q){
    if(!active)return;
    q.set("mode",sqlite?"sqlite":"keys");
    if(local)q.set("input","local");
    else {q.set("fixture",ids[scenario]);q.set("omit",dropped.join("."));}
    if(sqlite)queryLab.params(q);
  }
  const modes=()=>`<div class="simSwitch keyModes" role="group" aria-label="${tr("测试设计","Test design")}">
    <button data-design="pair" aria-pressed="${!active}">${tr("双行测试","Pair test")}</button>
    <button data-design="keys" aria-pressed="${active&&!sqlite}">${tr("样本检查","Fixture check")}</button>
    <button data-design="sqlite" aria-pressed="${sqlite}">${tr("查询验证","SQLite check")}</button>
  </div>`;
  const fixture=()=>{
    if(local)return local;
    const {records}=data.example;
    const twin={ticket:"Q9",site:"north",account:"acct-a",ready:scenario===3};
    return {...data.example,records:!scenario?records:scenario===1?{...records,twin}:{twin,...records}};
  };
  const snapshot=()=>({...fixture(),omit:[...dropped]});
  const byPlan=()=>inspectKeys(fixture(),dropped.length?dropped:null);
  const label=name=>local?esc(name):({site:tr("校区","Campus"),ticket:tr("取书号","Ticket"),account:tr("账号","Account")})[name];
  const list=fields=>fields.map(label).join(tr("、",", "));
  const number=pos=>String(pos+1).padStart(2,"0");
  const condition=()=>`<div class="simSwitch keyChoices" role="group" aria-label="${tr('合成数据','Sample')}">${names().map((name,i)=>
    `<button data-fixture="${i}" aria-pressed="${i===scenario}">${name}</button>`).join("")}</div>`;
  function table(plan,rows){
    const labels=Object.keys(plan.records);
    const headers=local?[tr("行号","Row"),tr("与目标不同的条件","Differences"),tr("显示值","Output"),tr("匹配","Match")]:
      [tr("顺序","Row"),...plan.match.map(label),tr("就绪","Ready"),tr("匹配","Match")];
    const first=rows.find(r=>r.eligible||r.target);
    const start=pageIndex*size;
    const body=rows.slice(start,start+size).map(row=>{
      const {pos,target,eligible,delta,same}=row, item=plan.records[labels[pos]];
      const tone=target?"target":eligible?"competitor":"";
      const status=target?tr("目标","Target"):eligible?tr("也符合","Also fits"):tr("排除","Out");
      const mark=first.pos===pos?`<span class="firstMark" aria-label="${tr('首个匹配','First match')}" role="img">${glyph('arrow',15)}</span>`:"";
      const cells=local?`<td>${list(delta)||"—"}</td><td>${!plan.project?"—":same?tr("相同","Same"):tr("不同","Different")}</td>`:
        `<td>${item.site==="north"?tr("北区","North"):tr("南区","South")}</td><td>${esc(item.account.at(-1).toUpperCase())}</td>
         <td><code>${esc(item.ticket)}</code></td><td>${item.ready?tr("是","Yes"):tr("否","No")}</td>`;
      return `<tr class="${tone}"><th scope="row">${mark}${number(pos)}</th>${cells}<td><span>${status}</span></td></tr>`;
    }).join("");
    return `<table class="kRows ${local?"ownRows":""}">
      <thead><tr>${headers.map((s,i)=>`<th scope="col" class="${!local&&dropped.includes(plan.match[i-1])?"dropped":""}">${s}</th>`).join("")}</tr></thead><tbody>${body}</tbody>
      </table><div class="keyLegend"><span>${glyph("arrow",15)} ${tr('首个匹配','First match')}${local?tr(" · 跟目标行比较，隐藏原值"," · Relative to target, values hidden"):""}</span>
      ${rows.length>size?pager(pageIndex,rows.length,"row"):local?"":`<span>${tr("校区内取书号唯一","Tickets unique per campus")}</span>`}</div>`;
  }
  function pager(index,total,mode){
    const btn=(forward,disabled)=>`<button class="square" ${disabled?"disabled":""} aria-label="${forward?tr('下一页','Next page'):tr('上一页','Previous page')}" data-keypage="${mode}" data-step="${forward?1:-1}">${icon(forward?"forward":"back",15)}</button>`;
    return `<div class="keyPager">${btn(false,!index)}<span>${index*size+1}–${Math.min(total,(index+1)*size)} / ${total}</span>${btn(true,(index+1)*size>=total)}</div>`;
  }
  function result(report,rows){
    const check=report.focus, first=rows.find(r=>r.eligible||r.target);
    const wide=check?.status==="witness", blocked=check?.status==="unique";
    let title,desc;
    if(!check){
      title=tr("所有条件都保留了","All filters retained");
      desc=tr("只有目标行符合。去掉一个条件，看看还会匹配哪些记录。","Only the target fits. Drop a filter to see what else would match.");
    }else if(blocked){
      title=tr("剩下的条件仍能唯一定位","A unique key remains");
      desc=local?tr("已有目标的查询无法区分这种遗漏。再测目标不存在或不归当前账号的请求。","A successful lookup cannot expose this omission. Try a denied or missing target."):
        tr("校区和取书号已能锁定一张单。换另一个账号查询，确认明确拒绝且未取回业务行。","Campus and ticket identify one row. Try another account and check for a refusal with no selected rows.");
    }else if(!wide){
      title=tr("现有样本藏住了遗漏","This fixture hides the gap");
      desc=!local&&dropped.join()==="ticket"?tr("账号 A 在北区只有一张单。试试“同值在前”，给 A 再加一张状态相同的取书单。","Account A has one ticket here. Choose Twin first to add another with the same status."):
        !local&&dropped.join()==="site"?tr("缺少同账号、同号、不同校区的记录。可另做一组样本，把南区 Q3 分给 A。","No other campus has this ticket for this account. Try a separate fixture assigning South Q3 to A."):
        tr("去掉所选条件，仍然只有目标行符合。业务允许时可加一行，只改动已去掉的条件。","Only the target qualifies. If allowed, add a row differing only on dropped fields.");
    }else if(first.target){
      title=tr("首行碰巧选对了","First match happens to work");
      desc=tr("另有记录符合。只取第一条会掩盖错误。把另一行放在前面再试。","Another row matches. Move it ahead of the target and try again.");
    }else if(first.same){
      title=tr("回复相同，却选错了行","Right answer, wrong row");
      desc=tr("第一条是另一行。显示字段相同，单看答案无法发现。核对选中行，或只改那一行再试。","The first hit has the same visible fields. Compare the selected row or edit just that row and replay.");
    }else{
      title=tr("第一条已经不是目标","First match misses the target");
      desc=report.project.length?tr("显示值和目标不同。核对返回值和行标识都能暴露这次错选。","Projected fields differ. Both an output check and a row check can expose this substitution."):
        tr("没有指定显示字段。这里仅判断哪一行先匹配。","No projection was supplied. We can only identify the first matching row.");
    }
    const rules=[[tr("符合条件","Matches"),String(check?check.before+check.after+1:1)],[tr("首行模拟","First hit"),"#"+number(first.pos)],[tr("正确目标","Target"),"#"+number(rows.find(r=>r.target).pos)]];
    const verdict=!first.target?"wrong":!check||blocked?"clear":"caution";
    return `<section class="keyCard keyResult ${verdict}" aria-live="polite" aria-atomic="true">
      <div class="keyKicker">${glyph("lab",16)} ${tr("只取第一条时","If the first match wins")}</div>
      <h2>${title}</h2><p>${desc}</p>
      <div class="kStats">${rules.map(([s,n])=>`<div><span>${s}</span><b>${n}</b></div>`).join("")}</div>
      <div class="keyHint">${!local&&dropped.join()==="ticket"?`<span class="keyDot"></span>${tr("取书服务实测","Pickup service replay")} · r08 · ${data.scenarios[scenario].r08.kit.decision==="fail"?tr("失败","Fail"):tr("通过此样本","Pass on this fixture")}`:
        tr("本页模拟等值查询，未执行外部工具。","Equality model only. No external tool was run.")}</div>
      ${!local&&blocked?`<button class="solid keyTry" id="keyAbsent" data-design="sqlite">${tr("试试换账号再查","Try another account")} ${glyph("arrow",15)}</button>`:""}
      <button class="outline keyTry" id="keyTry" data-design="sqlite">${tr("用这组数据验证查询","Test this lookup")} ${glyph("arrow",15)}</button>
    </section>`;
  }

  function summary(report){
    const {counts,minimum,unique_when_dropped:fixed}=report;
    const total=Object.values(counts).reduce((a,b)=>a+b,0);
    const legend={witness:tr("会多匹配","Extra matches"),gap:tr("样本缺口","Blind spots"),unique:tr("仍然唯一","Still unique")};
    const start=groupIndex*size;
    const parts=minimum.slice(start,start+size).map((item,i)=>
      `<button data-witness="${start+i}" aria-pressed="${item.omit.join(".")===dropped.join(".")}">
      <span>${list(item.omit)}</span><span class="keyState ${item.status}">${item.status==="gap"?tr("缺样本","Missing"):tr("已有","Present")}</span>${icon('forward',14)}</button>`).join("");
    return `<section class="keyCard keySummary"><div>
      <h2>${tr(`所有遗漏组合 · ${total} 种`,`All ${total} filter subsets`)}</h2>
      <div class="keyGraph" aria-hidden="true">${Object.keys(counts).filter(k=>counts[k]).map(k=>`<i class="${k}" style="flex:${counts[k]}"></i>`).join("")}</div>
      <div class="keyCounts">${Object.entries(counts).map(([k,n])=>`<span><i class="${k}"></i>${legend[k]} <b>${n}</b></span>`).join("")}</div>
      <p>${fixed.length?tr(`单独漏掉${list(fixed)}，其余条件仍包含唯一键。还要试无权请求和不存在的目标。`,`Removing any one of ${list(fixed)} preserves a unique key. Test denied requests and absent targets separately.`):
        tr("多匹配说明样本能区分查询条件。具体实现是否取错，仍要调用验证。","An extra match distinguishes the filters. Run the implementation to see which row it selects.")}</p>
      </div><div><h2>${tr("最少需要哪些对照行？","Which examples are needed?")}</h2>
      <p>${tr("每项各需要一行，仅列出的字段与目标不同。点选后看上方试算。","Each pattern needs a row differing only on the listed fields. Select one to preview.")}</p>
      <div class="witnessKeys">${parts}</div>
      ${minimum.length>size?pager(groupIndex,minimum.length,"group"):""}
      </div></section>`;
  }
  function readDialog(){
    return `<dialog class="siteDialog keyDialog" id="keyInput" aria-labelledby="keyInputTitle">
      <div class="dialogTitle"><h2 id="keyInputTitle">${tr("导入合成样本","Import a synthetic fixture")}</h2>
        <button class="square" data-close aria-label="${tr("关闭","Close")}">${icon("cross")}</button></div>
      <p>${tr("选择 keys-v1 JSON，或粘贴到下方。仅限合成数据，最多 8 MiB、4,096 行、10 个等值条件。行号按文件中的顺序计算。","Use a keys-v1 JSON file or paste it below. Synthetic data only. Up to 8 MiB, 4,096 rows and 10 equality filters. File order is preserved.")}</p>
      <div class="keyInputBar"><button id="keyChoose" class="outline">${glyph("folder",16)} ${tr("选择文件","Choose file")}</button>
        <input hidden type="file" accept=".json,application/json" id="keyFile"><button class="linkbtn" id="keyExample">${tr("填入示例","Insert example")}</button>
      </div>
      <label for="keySource">${tr("样本 JSON","Fixture JSON")}</label>
      <textarea id="keySource" spellcheck="false" autocomplete="off" autocapitalize="off" rows="7" placeholder='{"format":"rowprobekit/keys-v1", …}'></textarea>
      <p role="alert" id="keyError"></p>
      <div class="buttons"><button class="solid" id="keyLoad">${tr("检查样本","Check fixture")} ${glyph("arrow",16)}</button></div>
    </dialog>`;
  }
  const uploadError=reason=>({
    omit:tr("omit 只能包含 match 中的字段，不要重复。全部保留请填 []。","Use distinct match fields in omit, or [] to keep them all."),
    unique:tr("样本违反声明的唯一约束。检查 unique 或重复记录。","A declared unique key is repeated. Check unique and the rows."),
    target:tr("target 需要指向 records 中的一条记录。","Target must reference an existing record."),
    fields:tr("请用互不重复的英文列别名。match 最多 10 项，project 最多 32 项。","Use distinct column aliases. Up to 10 match fields and 32 projected fields."),
    ids:tr("请用字母开头的行别名。每个别名不超过 48 位。","Use row aliases starting with a letter, at most 48 characters."),
    subset:tr("unique 的每一项都应是 match 的非空子集，最多 16 组。","Each unique key must be a non-empty subset of match. Up to 16 groups."),
    columns:tr("每一行都需要包含 match 和 project 里用到的字段。","Include all match and project fields on every row."),
    type:tr("查询条件的值只能是文本、布尔值或安全整数。","Match values must be strings, booleans or safe integers."),
    size:tr("请选择不超过 8 MiB 的文件。","Use a file up to 8 MiB.")
  }[reason]||tr("无法读取，请核对 JSON、重复键和示例格式。","Check the JSON syntax, duplicate keys and fixture format."));
  function page(canOpenPickup){
    if(sqlite)return queryLab.page(canOpenPickup,retained());
    document.title=tr("样本检查 · RowProbeKit","Fixture check · RowProbeKit");
    const plan=fixture(),{rows,report}=byPlan(), total=rows.length;
    const caption=local?tr("本地样本","Local fixture"):tr("双校区取书","Campus pickup");
    const fields=plan.match.map((k,i)=>`<button data-drop="${i}" aria-pressed="${dropped.includes(k)}">${icon(dropped.includes(k)?"cross":"ok",14)}<span>${label(k)}</span></button>`).join("");
    return `<main class="wrap studio builder keyLab" id="keyLab">
      <section class="buildIntro">
        <div class="keyTop"><div class="flag"><span></span>${tr("测试设计","Test design")}</div>${modes()}</div>
        <h1>${tr("少写一个条件，测得出来吗？","Would a missing filter show up?")}</h1>
        <p>${local?tr("在下方去掉一个或多个条件，看看哪些行也符合。数据只在当前页面处理。","Drop filters to see which other rows qualify. Your data stays in this page."):
         tr("北区的账号 A 查询取书单 Q3。试着只按校区和账号查，看看哪种样本能让错误暴露。","Account A requests ticket Q3 on the North campus. Drop the ticket filter and try another fixture.")}</p>
      </section>
      ${retained()}
      ${expired?`<p class="fixtureExpired">${tr("刷新后本地样本已清除，当前显示公开示例。","Local data cleared on reload. Showing the public example.")}</p>`:""}
      <div class="keyLayout">
      <section class="keyCard keyTable">
        <div class="kTop"><h2>${caption} <code>${total} ${tr("行","rows")}</code></h2>
         ${local?`<label class="kTarget">${tr("目标行","Target row")} <select id="keyTarget">${rows.map(r=>`<option value="${r.pos}" ${r.target?"selected":""}>#${number(r.pos)}</option>`).join("")}</select></label>`:condition()}</div>
        <div class="dropList" role="group" aria-label="${tr("去掉的查询条件","Filters to omit")}">
        <b>${tr("去掉条件","Drop filters")}</b>${fields}
        <button id="keyReset" class="linkbtn" ${!dropped.length?"disabled":""}>${tr("全部保留","Keep all")}</button></div>
        ${table(plan,rows)}
      </section>${result(report,rows)}</div>
      ${summary(report)}
      <div class="keyTools">
        <span>${icon('info',15)} ${local?tr("样本文件含原始合成值。检查摘要只含统计和别名。","Fixtures contain synthetic values. Summaries include counts and aliases."):tr("按唯一键和严格等值检查样本。下载会保留目标和去掉的条件。","Strict equality and unique keys. Downloads retain the target and omitted filters.")}</span>
        <div>${local?`<button class="linkbtn" id="keyForget">${tr("清除本地数据","Clear local data")}</button>`:""}
          <button class="linkbtn" id="keySample">${tr("下载当前样本","Download fixture")}</button>
          <button id="keyOpen" class="outline">${glyph("folder",16)}${tr("导入样本","Import")}</button>
          <button id="keySave" class="solid">${icon("download",16)}${tr("导出检查摘要","Export summary")}</button>
        </div></div><p id="keyStatus" role="status"></p>
      ${readDialog()}</main>`;
  }
  function accept(text){
    try{
      const next=readKeyPlan(text);
      document.getElementById("keyInput").close();
      const first=inspectKeys(next).report.minimum[0].omit;
      saved=null;local=next;expired=false;
      dropped=next.match.filter(f=>(next.omit??first).includes(f));
      pageIndex=Math.floor(Object.keys(next.records).indexOf(next.target)/size);groupIndex=0;
      render("#keyTarget");
      document.querySelector(".keyLayout").scrollIntoView({block:"nearest"});
    }catch(err){
      const el=document.getElementById("keyError");
      if(el)el.textContent=uploadError(err.message);
    }
  }
  function bind(){
    queryLab.bind();
    app.addEventListener("change",async e=>{
      const input=e.target;
      if(input.id==="keyFile"){
        const file=input.files[0];input.value="";
        if(!file)return;
        const dialog=input.closest("dialog");
        const error=dialog.querySelector("#keyError");
        if(file.size>8388608){error.textContent=uploadError("size");return;}
        const read=input.dataset.read=String(Number(input.dataset.read||0)+1);
        try{
          const text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());
          if(dialog.open&&dialog.isConnected&&input.dataset.read===read)accept(text);
        }catch{error.textContent=uploadError("invalid");}
      }else if(input.id==="keyTarget"&&local){
        local.target=Object.keys(local.records)[Number(input.value)];pageIndex=Math.floor(Number(input.value)/size);
        render("#keyTarget");
      }
    });
    app.addEventListener("close",e=>{
      if(e.target.id==="keyInput"){
        e.target.querySelector("textarea").value="";
        e.target.querySelector("#keyFile").dataset.read="";
      }
    },true);
  }
  function handle(button){
    const d=button.dataset, id=button.id;
    if(d.design){
      const next=d.design==="sqlite";
      if(active!==(d.design!=="pair")||sqlite!==next){pushCurrentRoute();}
      if(next&&!started&&!local)scenario=2;
      if(id==="keyTry"||id==="keyAbsent")queryLab.first(id==="keyAbsent");
      active=d.design!=="pair";sqlite=next;started||=active;
      render(`.keyModes [data-design="${d.design}"]`);
      window.scrollTo({top:0});
    }else if(d.fixture!=null){
      scenario=Number(d.fixture);expired=false;
      render(`[data-fixture="${scenario}"]`);
    }else if(d.drop!=null||id==="keyReset"){
      const field=fixture().match[Number(d.drop)];
      dropped=field?fixture().match.filter(f=>dropped.includes(f)!==(field===f)):[];
      render(field?`[data-drop="${d.drop}"]`:"[data-drop]");
    }else if(d.witness!=null){
      dropped=byPlan().report.minimum[Number(d.witness)].omit;
      render("[data-drop][aria-pressed=true]");
      document.querySelector(".keyLayout").scrollIntoView({block:"start"});
    }else if(d.keypage){
      if(d.keypage==="row")pageIndex+=Number(d.step);else groupIndex+=Number(d.step);
      const query=`[data-keypage="${d.keypage}"]`;
      render(query+`[data-step="${d.step}"]:not(:disabled)`);
      if(document.activeElement===document.body)document.querySelector(query+":not(:disabled)")?.focus({preventScroll:true});
    }else if(id==="keyOpen"){
      document.getElementById("keyError").textContent="";
      document.getElementById("keyInput").showModal();
    }else if(id==="keyExample"){
      const area=document.getElementById("keySource");
      area.value=JSON.stringify(data.example,null,2);
      document.getElementById("keyError").textContent="";
      area.focus();area.setSelectionRange(0,0);
    }else if(id==="keyLoad")accept(document.getElementById("keySource").value);
    else if(id==="keyChoose")document.getElementById("keyFile").click();
    else if(id==="keyResume"){
      restoreLocal();render(".keyModes [aria-pressed=true]");
    }else if(id==="keyDiscard"){
      saved=null;render(".keyModes [aria-pressed=true]");
    }else if(id==="keyForget"){
      saved=null;local=null;expired=false;scenario=sqlite?2:0;pageIndex=groupIndex=0;dropped=["ticket"];
      render(`[data-fixture="${scenario}"]`);
    }
    else if(id==="keySave")deskDownload("key-audit.json",byPlan().report);
    else if(id==="keySample"){
      const plan=snapshot(), msg=document.getElementById("keyStatus");
      if(new TextEncoder().encode(JSON.stringify(plan)).length>8388608){
        if(msg)msg.textContent=tr("增加选择后样本超过 8 MiB，请缩小样本再保存。","The selection takes the fixture over 8 MiB. Reduce it before saving.");
      }else deskDownload(local?"fixture.keys.json":"pickup.keys.json",plan);
    }
    else if(sqlite&&queryLab.handle(button))return true;
    else return false;
    return true;
  }
  function open(index){
    active=true;sqlite=true;
    if(!started&&!local){scenario=index;dropped=["ticket"];pageIndex=groupIndex=0;}
    started=true;
  }
  function openPickup(key){
    holdLocal();
    active=sqlite=started=true;expired=false;
    scenario=2;dropped=["ticket"];pageIndex=groupIndex=0;
    const method=key==="late"?"late":key.startsWith("filter")?"filter":"exact";
    queryLab.parse(new URLSearchParams({method}));
  }
  function studyDemo(key){
    openPickup("control");
    const account=key==="account";
    dropped=[account?"account":"ticket"];
    queryLab.parse(new URLSearchParams(account?"method=first&missing=1":"method=companion&presence=1"));
  }
  const command=()=>`python3 -B run.py keys ${local?"fixture.keys.json":scenario?"pickup.keys.json":"examples/pickup.keys.json"}${dropped.length?" --omit "+dropped.join(" "):""} --json`;
  return {bind,handle,page,params,parse,modes,open,openPickup,studyDemo,command,queryLab,sqlite:()=>sqlite,active:()=>active,custom:()=>!!local,scenario:()=>scenario};
}
