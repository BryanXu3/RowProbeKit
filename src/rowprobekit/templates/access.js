'use strict';

// Public aliases are the only text that may leave the CSV editor. These checks
// mirror scope.py. Nothing is saved or fetched in the browser.
const grantDims=["role","system","feature","field","action","region"];
const grantId=x=>typeof x==="string" && /^[A-Za-z][A-Za-z0-9_-]{0,47}$/.test(x);
const grantKey=g=>grantDims.map(k=>g[k]).join("\t");
const grantCols=()=>en?["Role","System","Feature","Field","Action","Region"]:["角色","系统","功能","字段","操作","地区"];
const accessCSV=rows=>grantDims.join(",")+"\n"+rows.map(g=>grantDims.map(k=>g[k]).join(",")+"\n").join("");
function sortGrants(rows) {
  if(!Array.isArray(rows)||rows.length>4096)throw new Error("size");
  const ordered=new Map();
  for(const g of rows){
    if(!g || typeof g!=="object" || Array.isArray(g) || Object.keys(g).length!==6 ||
        !grantDims.every(k=>Object.hasOwn(g,k)&&grantId(g[k])))throw new Error("columns");
    const key=grantKey(g);
    if(ordered.has(key))throw new Error("duplicate");
    ordered.set(key,Object.fromEntries(grantDims.map(k=>[k,g[k]])));
  }
  return [...ordered.keys()].sort().map(k=>ordered.get(k));
}
const privateCols=["角色","系统","功能","字段","操作","地区"];
const acceptableLabel=v=>/^[A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff _./()（）-]{0,63}$/.test(v)&&!v.endsWith(" ");
function aliasGrants(approved,candidate){
  const both=approved.concat(candidate),aliases={},lookups={};
  for(const k of grantDims){
    const labels=[...new Set(both.map(g=>g[k]))].sort();
    const pairs=labels.map((v,i)=>[k+"-"+String(i+1).padStart(4,"0"),v]);
    aliases[k]=Object.fromEntries(pairs);
    lookups[k]=new Map(pairs.map(([key,v])=>[v,key]));
  }
  const encode=rows=>sortGrants(rows.map(row=>Object.fromEntries(grantDims.map(k=>[k,lookups[k].get(row[k])]))));
  return {approved:encode(approved),candidate:encode(candidate),aliases};
}
function readGrants(text,labels=false) {
  const bad=(what,row=0)=>{const err=new Error(what);err.row=row;throw err;};
  if(typeof text!=="string"||text.length>2097152||new TextEncoder().encode(text).length>2097152)bad("size");
  const lines=text.replace(/^\uFEFF/,"").replaceAll("\r\n","\n").replace(/\n$/,"").split("\n",4098);
  if(lines.length>4097)bad("size");
  const unpack=line=>line.split(",",7).map(v=>v.startsWith('"')&&v.endsWith('"')?v.slice(1,-1):v);
  let names=unpack(lines.shift());
  if(labels&&names.length===6&&privateCols.every(k=>names.includes(k)))names=names.map(k=>grantDims[privateCols.indexOf(k)]);
  if(names.length!==6||!grantDims.every(k=>names.includes(k)))bad("header",1);
  const seen=new Set(),values=[];
  for(const [i,line] of lines.entries()){
    const parts=unpack(line);
    if(parts.length!==6||!parts.every(labels?acceptableLabel:grantId))bad("columns",i+2);
    const row=Object.fromEntries(names.map((k,j)=>[k,parts[j]])),key=grantKey(row);
    if(seen.has(key))bad("duplicate",i+2);
    seen.add(key);
    values.push(row);
  }
  return labels?values:sortGrants(values);
}
function grantDiff(approved,candidate) {
  const left=sortGrants(approved),right=sortGrants(candidate);
  const a=new Set(left.map(grantKey)),b=new Set(right.map(grantKey));
  const added=right.filter(g=>!a.has(grantKey(g))),removed=left.filter(g=>!b.has(grantKey(g)));
  const cols=grantDims.map(k=>new Set(left.map(g=>g[k])));
  const recombined=added.filter(g=>grantDims.every((k,i)=>cols[i].has(g[k])));
  return {format:"rowprobekit/access-diff-v1",approved:left.length,candidate:right.length,retained:left.length-removed.length,
          added,removed,recombined,verdict:added.length?"fail":removed.length||!left.length?"review":"pass"};
}
function deskDownload(name,value,csv=false){
  const body=csv?value:JSON.stringify(value);
  const text=csv||new Blob([body]).size>=8*1024*1024?body:body+"\n";
  const url=URL.createObjectURL(new Blob([text],{type:csv?"text/csv;charset=utf-8":"application/json"}));
  const a=document.createElement("a");
  a.href=url;a.download=name;a.click();
  setTimeout(()=>URL.revokeObjectURL(url),2000);
}
function deskSVG(name,size=18) {
  const paths={
    scale:"M12 3v17M5 6h14M7 20h10M5 6l-3 8h6L5 6Zm14 0-3 8h6l-3-8ZM2 14q3 5 6 0m8 0q3 5 6 0",
    flow:"M4 5h4l8 14h4M4 19h4l3-5m3-5 2-4h4m-3-3 3 3-3 3m0 8 3 3-3 3",
    sheet:"M4 3h16v18H4zM4 9h16M4 15h16M10 9v12",
    file:"M3 6h7l2 3h9v11H3zM3 12h18",
    upload:"M12 17V4m-5 5 5-5 5 5M4 16v4h16v-4",
    switch:"M3 8h17l-4-4M21 16H4l4 4",
    release:"M8 5H4v14h16V5h-4m-8 0V3h8v4H8V5m0 8 3 3 5-6",
    layers:"M2 8l10-5 10 5-10 5-10-5Zm0 4 10 5 10-5M2 16l10 5 10-5",
    globe:"M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M4 12h16M12 3q-8 9 0 18 8-9 0-18Z",
    reset:"M3 5v6h6m-6 0a9 9 0 1 1 2 7",
    lens:"M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0Zm-2 6 5 5",
    lock:"M5 10h14v11H5zm3 0V7a4 4 0 0 1 8 0v3m-4 5v2",
    grid:"M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
    code:"M8 6l-6 6 6 6m8-12 6 6-6 6m-2-15-4 18",
    minus:"M5 12h14",plus:"M5 12h14m-7-7v14",
  };
  if(!paths[name])return icon(name,size);
  return `<svg width="${size}" height="${size}" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`;
}
function deskClose(){
  return `<button type="button" class="square" data-dclose aria-label="${tr('关闭','Close')}">${icon('cross')}</button>`;
}
function deskHeader(){
  return `<header><div class="wrap top"><div class="brand">${logo}<span>RowProbe<span>Kit</span></span></div>
  <button class="navbtn" id="lang" lang="${en?'zh-CN':'en'}">${tr('EN','中文')}</button></div></header>`;
}
function deskFoot(text) {
  return `<footer class="deskEnd"><span>${deskSVG("lock",14)}${tr('仅在本页处理 · 刷新后恢复原始内容','Local to this page · Reload to reset')}</span><span>${text}</span></footer>`;
}
function grantNearest(target,source){
  let closest=null,best=7,count=0;
  for(const row of source){
    const diff=grantDims.reduce((n,k)=>n+Number(row[k]!==target[k]),0);
    if(diff<best){closest=row;best=diff;count=1;}
    else if(diff===best)count++;
  }
  return {closest,best,count};
}
function grantCompare(target,reference,removed=false,show=(row,k)=>row?.[k]??"—") {
  const {closest,best,count}=grantNearest(target,reference);
  const left=removed?target:closest,right=removed?closest:target;
  const cols=grantCols();
  const hint=!closest?tr("另一份清单为空。","The other inventory is empty."):
      (en?`Closest row differs in ${best} of 6 fields. ${count>1?`Showing one of ${count} ties. `:""}Similarity does not prove replacement.`:
      `最接近的一条相差 ${best} 项。${count>1?`共有 ${count} 条并列，仅展示一条。`:""}相似度只能辅助排查。`);
  return `<div class="nearest">
    <div class="grantHead"><span>${tr("维度","Key")}</span><span>${tr('已批准','Approved')}</span><span>${tr('候选','Candidate')}</span></div>
    ${grantDims.map((key,i)=>`<div class="${left?.[key]!==right?.[key]?"altered":""}"><span>${cols[i]}</span><code>${esc(show(left,key))}</code><code>${esc(show(right,key))}</code></div>`).join("")}
  </div><p class="fine">${hint}</p>`;
}
const changeLabel=type=>({added:tr("新增","Added"),removed:tr("移除","Removed"),retained:tr("保留","Retained")})[type];
function createAccess(data,standalone=false){
  const start={approved:sortGrants(data.approved),candidate:sortGrants(data.candidate)};
  let files=start, local=false, sim=false, display, v, list, active=0, scope="changes", keyword="";
  const keys=["approved","candidate"], n=6;
  let lookup=null, reveal=false, source=null, sampleLoaded=false, demoDraft=false;
  const show=(row,key)=>row?(lookup&&reveal?lookup[key][row[key]]:row[key]):"—";
  const useLabels=()=>document.getElementById("acAliases").checked;
  let drafts=[], reads=[0,0], blocked=[false,false];
  const label=i=>i?tr("候选清单","Candidate"):tr("已批准清单","Approved");
  function compute(){
    const before=files.approved,known=new Set(before.map(grantKey));
    display=sim?files.candidate.filter(g=>known.has(grantKey(g))):files.candidate;
    v=grantDiff(before,display);
    const mixed=new Set(v.recombined.map(grantKey));
    list=["added","removed","retained"].flatMap(type=>
      (type==="retained"?display.filter(g=>known.has(grantKey(g))):v[type]).map(row=>({type,row,mixed:mixed.has(grantKey(row)),search:grantDims.map(k=>show(row,k)).join("\t").toLowerCase()}))
    );
    scope=v.added.length+v.removed.length?"changes":"retained";
    active=0;keyword="";
  }
  compute();
  function filtered(){
    return list.filter(t=>(scope==="changes"?t.type!=="retained":scope===t.type)&&t.search.includes(keyword.toLowerCase().trim()));
  }
  function title() {
    if(v.added.length)return en?`${v.added.length} new grant${v.added.length===1?"":"s"} beyond approval`:`发现 ${v.added.length} 条未批准的授权`;
    if(v.removed.length)return en?`Review ${v.removed.length} removed grant${v.removed.length===1?"":"s"}`:`有 ${v.removed.length} 条授权被移除`;
    return v.retained?tr("两份授权清单一致","Both inventories match"):tr("两份清单均为空","Both inventories are empty");
  }
  function story(){
    const a=files.approved,b=display;
    const sameColumns=a.length===b.length&&grantDims.every(k=>a.map(g=>g[k]).sort().join("\t")===b.map(g=>g[k]).sort().join("\t"));
    if(sameColumns&&v.added.length)return tr("六列的每个值出现次数都相同。把各维度合在一行，才能发现角色拿到了不同的权限。",
      "The distributions match in every column. Comparing full rows reveals new combinations.");
    if(v.recombined.length)return en?`${v.recombined.length} new grant(s) use familiar values in new combinations. Inspect the full rows.`:`其中 ${v.recombined.length} 条使用了已有的列值，却组成了新的授权。请逐条核实。`;
    if(v.added.length)return tr("新增组合超出已批准清单。请核实实际业务需要和授权来源。","Review the business need and authorization for each new combination.");
    if(v.removed.length)return tr("没有新增授权。请让业务方确认删除后能否继续完成原有任务。","No added grants. Confirm that existing work can continue after removal.");
    return v.retained?tr("范围保持一致。是否符合最小权限仍需结合岗位职责和实际使用情况判断。","The scope matches. Check job duties and usage before concluding that access is minimal."):
      tr("请先确认导出范围和数据来源，空文件无法支持放行。","Verify both exports before making a decision.");
  }
  function headline(){
    return `<section class="acHero">
      <div><div class="deskLead">${pill(v.verdict)}<span>${sim?tr("预演中","Simulation"):tr("完整授权逐行核对","Exact grant comparison")}</span></div>
      <h1>${title()}</h1><p>${story()}</p></div>
      <div class="acBalance">
        ${[[v.approved,label(0),v.removed.length,"removed"],[v.candidate,label(1),v.added.length,"added"]].map(([total,name,delta,type])=>`
        <div><span>${name}<b>${total}</b></span><div class="acMeter" aria-hidden="true">
          <i style="width:${100*v.retained/Math.max(1,v.approved,v.candidate)}%"></i><i class="${type}" style="width:${100*delta/Math.max(1,v.approved,v.candidate)}%"></i></div>
          <strong class="${type}">${type==="removed"?"−":"+"}${delta}</strong></div>`).join("")}
        <div class="acLegend">${["retained","removed","added"].map(k=>`<span><i class="${k}"></i>${changeLabel(k)} ${k==="retained"?v[k]:v[k].length}</span>`).join("")}</div>
      </div></section>`;
  }
  function info(){
    const item=filtered()[active];
    if(!item)return `<div class="deskEmpty">${deskSVG("layers",26)}<p>${tr("选择一条授权查看完整维度。","Select a grant to inspect all dimensions.")}</p></div>`;
    const {type,row,mixed}=item,removed=type==="removed";
    return `<div class="dBetween"><h2>${tr("授权明细","Inspect grant")}</h2>
        <span class="deltaTag ${type}">${changeLabel(type)}</span></div>
      <p class="fine">${mixed?tr("各列值均在原清单中出现过，组合首次出现。","Every value occurs in the approved column. This combination is new."):
         type==="retained"?tr("原清单中已有完全相同的授权。","This exact grant was retained."):
         removed?tr("候选清单缺少这条完整授权。","This grant is missing from the candidate."):
         tr("至少一列出现了新的值。","At least one column contains a new value.")}</p>
      ${grantCompare(row,removed?display:files.approved,removed,show)}`;
  }

  function table(){
    const rows=filtered(),from=Math.floor(active/n)*n;
    const delta=(type)=>type==="retained"?"ok":type==="added"?"plus":"minus";
    const searchEmpty=tr("没有匹配的授权。换个关键词或清空搜索。","No matching grants. Try a different search.");
    return `<div class="acRows">
      ${rows.length?rows.slice(from,from+n).map(({type,row,mixed},i)=>`<button data-ac-row="${from+i}" aria-pressed="${active===from+i}">
        <span class="deltaSign ${type}" aria-label="${changeLabel(type)}">${deskSVG(delta(type),15)}</span><span class="acMain"><b>${esc(show(row,"role"))}</b><small>${esc(show(row,"region"))}</small></span>
        <span class="acObject"><b>${esc(show(row,"field"))}</b><small>${esc(show(row,"system"))} / ${esc(show(row,"feature"))}</small></span>
        <span class="acVerb"><code>${esc(show(row,"action"))}</code>${mixed?`<small>${tr("新组合","New mix")}</small>`:""}</span>
        ${icon("forward",15)}</button>`).join(""):`<div class="deskEmpty">${deskSVG("lens",24)}<p>${keyword?searchEmpty:tr("本组没有授权记录。","No grants in this group.")}</p></div>`}
      </div><div class="acPager"><span role="status">${rows.length?`${from+1}–${Math.min(from+n,rows.length)} / ${rows.length}`:tr("0 条","0 grants")}</span>
        <button class="square" data-ac-page="-1" aria-label="${tr('上一页','Previous page')}" ${!from?"disabled":""}>${icon('back',15)}</button>
        <button class="square" data-ac-page="1" aria-label="${tr('下一页','Next page')}" ${rows.length<=from+n?"disabled":""}>${icon("forward",15)}</button></div>`;
  }
  function editor(){
    return `<dialog class="deskDlg wideDlg" id="grantEditor" aria-labelledby="acDialogTitle">
      <div class="dialogTitle"><h2 id="acDialogTitle">${tr("对照两份权限清单","Compare grant inventories")}</h2>${deskClose()}</div>
      <p>${tr("默认直接按英文代号比较。中文表头或名称请开启本地转换。请使用合成或已脱敏数据。","Compare public aliases directly, or enable local coding for display names and Chinese headers. Use synthetic or de-identified data.")}</p>
      <div class="dBetween acLocal"><label><input type="checkbox" id="acAliases" autocomplete="off">${tr("本地转代号","Encode local labels")}</label>
      ${data.samples?`<button class="dText" data-ac="example">${deskSVG("sheet",15)}${tr("填入中文示例","Chinese sample")}</button>`:""}</div>
      <p class="acPrivacy" id="acPrivacy" hidden>${tr("两表共用当次字典。原名只留在本页，可切换查看。导出仅含代号，跨批次不可复用，也不能保证匿名。","This pair shares one temporary mapping. Original labels stay on this page. Exported codes apply only to this pair and cannot guarantee anonymity.")}</p>
      <div class="sheetPair">${[0,1].map(i=>`<div><div class="dBetween">
        <label for="acText${i}">${label(i)}</label><button class="dText" data-ac-open="${i}">${deskSVG("file",16)}${tr("选取 CSV","Choose CSV")}</button>
        <input type="file" id="acFile${i}" accept=".csv,text/csv" hidden></div>
        <textarea id="acText${i}" aria-describedby="acError${i}" autocomplete="off" spellcheck="false" autocapitalize="off" wrap="off" placeholder="${grantDims.join(',')}"></textarea>
        <div class="acErr" id="acError${i}" role="alert"></div></div>`).join("")}</div>
      <details class="csvFormat"><summary>${tr("CSV 表头与限制","Header and limits")} ${icon("select",15)}</summary>
        <code>${grantDims.join(",")}</code>
        <code>${privateCols.join(",")}</code>
        <p>${tr("开启转换后，表头可全中文或全英文。每格 1 至 64 位，以常用汉字、英文字母或数字开头，另可含单个或多个内部空格、_ . / ( ) （ ） -。末尾不可留空格。","Local coding accepts all-Chinese or all-English headers. Labels use 1–64 common CJK characters, ASCII letters or digits. Internal spaces and _ . / ( ) （ ） - are allowed after the first character.")}</p>
        <p>${tr("UTF-8，每侧最多 4,096 行、2 MiB。未开启转换时，每格以英文字母开头，只含字母、数字、下划线或连字符，最长 48 位，区分大小写。不可重复，不支持通配符、继承或拒绝规则。",
            "UTF-8, up to 4,096 rows and 2 MiB per file. In direct mode, each case-sensitive alias starts with an ASCII letter, followed by letters, digits, underscores or hyphens. Max 48 characters. No duplicates, wildcards, inheritance or deny rules.")}</p>
      </details>
      <div class="dlgActions"><button class="dText" data-ac="clear">${tr("清空","Clear")}</button>
        <button class="dText" data-ac="swap">${deskSVG("switch",16)}${tr("交换两侧","Swap sides")}</button>
        <button class="navbtn heavy" data-ac="apply">${tr("开始对比","Compare")}${icon('next',16)}</button></div>
    </dialog>`;
  }
  function page(){
    document.title=tr("权限清单","Access diff")+" · RowProbeKit";
    const label=sampleLoaded?tr("中文示例","Chinese sample"):local?tr("本地输入","Local input"):standalone?tr("本地报告","Local report"):tr("合成示例","Example");
    const simCta=sim?tr("退出预演","Reset preview"):tr("预演移除全部新增","Preview removing additions");
    return `<main class="wrap desk" id="accessDesk">
      <div class="dBetween deskHead"><div class="deskPath">${deskSVG("layers")}${tr("权限清单","Grant inventory")}<em>/</em><span>${label}</span></div>
       <div class="deskActions">${local?`<button class="dText" data-ac="reset">${deskSVG("reset",15)}${tr("还原","Reset")}</button>`:""}
        <button class="dBtn" data-ac="edit">${deskSVG("upload",16)}${tr("导入或粘贴","Import or paste")}</button>
        <button class="navbtn heavy" data-ac="export">${icon("download",16)}${tr("导出","Export")}</button></div></div>
      ${lookup?`<div class="acNotice"><span>${deskSVG("lock",15)}${reveal?tr("本页正在展示原名。导出仅含当次代号。","Labels visible here. Exports contain pair-specific codes only."):tr("代号仅限本次比较。字典置换不保证匿名。","Pair-specific codes do not guarantee anonymity.")}</span><button class="dText" data-ac="reveal">${reveal?tr("隐藏原名","Hide labels"):tr("在本页看原名","Show local labels")}</button></div>`:""}
      ${headline()}
      <div class="dBetween acHint">
        <span>${deskSVG(sim?'reset':'info',16)}${sim?tr("预演只保留两份清单的交集，原文件不变。","Preview of the intersection. Files stay unchanged."):
          lookup?tr("每行是一条精确授权，按原名区分大小写。","One exact grant per row. Labels are case-sensitive."):tr("每行是一条精确授权。仅使用公开别名。","One exact grant per row. Use public aliases only.")}</span>
        ${sim||v.added.length?`<button class="dText" data-ac="simulate">${simCta}${deskSVG(sim?"reset":"next",15)}</button>`:""}
      </div>
      <div class="deskGrid">
      <section class="dCard acList" aria-label="${tr("权限明细列表","Grant list")}">
       <div class="dBetween acFilters"><div class="acPicks">
       ${["changes","added","removed","retained"].map(k=>`<button aria-pressed="${scope===k}" data-ac-scope="${k}">${k==="changes"?tr('全部变动','Changes'):changeLabel(k)}<b>${k==="changes"?v.added.length+v.removed.length:k==="retained"?v[k]:v[k].length}</b></button>`).join("")}
       </div>
       <label class="acSearch">${deskSVG("lens",15)}<input id="acSearch" type="search" autocomplete="off" value="${esc(keyword)}" aria-label="${tr("搜索权限","Search grants")}" placeholder="${tr("搜索六列","Search")}"></label></div>
       <div id="acTable">${table()}</div>
      </section><section class="dCard detailCard" id="acDetail" aria-live="polite">${info()}</section></div>
      ${deskFoot(tr("完整匹配 · 区分大小写","Exact tuples · Case sensitive"))}</main>
      ${editor()}
      <dialog class="deskDlg" id="accessExport" aria-labelledby="acExportTitle"><div class="dialogTitle">
        <h2 id="acExportTitle">${sim?tr("导出预演","Export preview"):tr("导出清单与差异","Export grants and changes")}</h2>${deskClose()}</div>
        <p>${tr("文件包含全部公开别名，与列表搜索或筛选无关。","Files contain public aliases across all rows, regardless of search or filter.")}</p>
        <div class="dDownloads">${[["approved",tr("已批准清单","Approved")],["candidate",sim?tr("预演清单","Preview"):tr("候选清单","Candidate")],["added",tr("全部新增","All additions")],["removed",tr("全部移除","All removals")],["access",tr("完整差异","Full diff")]].map(([k,t])=>`<button data-ac-save="${k}">${deskSVG(k==="access"?"code":"sheet")}${t}<small>${k==="access"?"JSON":"CSV"}</small>${icon("download",15)}</button>`).join("")}</div>
      </dialog>`;
  }
  const editorNode=()=>document.getElementById("grantEditor");
  function errorText(i,error){
    const message={
      header:tr("请检查六列表头。","Check all six column names."),
      columns:useLabels()?tr("请核对六列名称和允许的字符。","Check all six labels and supported characters."):tr("需填六列英文代号，中文请先开启本地转换。","Use six aliases or enable local coding for labels."),
      duplicate:tr("授权重复。","Duplicate grant."),
      size:tr("最多 4,096 条授权，2 MiB。","Limit of 4,096 grants and 2 MiB."),
      pending:tr("正在读取本地文件…","Reading local file…"),
      file:tr("无法读取。请检查 UTF-8 编码。","Cannot read file. Check UTF-8 encoding."),
    };
    document.getElementById("acError"+i).textContent=error?(error.row?tr(`第 ${error.row} 行 · `,`Line ${error.row} · `):"")+(message[error.message]||message.file):"";
    document.getElementById("acText"+i).setAttribute("aria-invalid",String(!!error&&error.message!=="pending"));
  }
  function setDraft(i,text){
    reads[i]++;blocked[i]=false;
    drafts[i]=text;document.getElementById("acText"+i).value=text;
    errorText(i,null);
  }
  async function file(i,f){
    if(!f)return;
    const token=++reads[i],panel=editorNode();
    blocked[i]=true;demoDraft=false;drafts[i]="";document.getElementById("acText"+i).value="";
    errorText(i,new Error("pending"));
    try{
      if(f.size>2097152)throw new Error("size");
      const raw=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(await f.arrayBuffer());
      if(!panel.open||!panel.isConnected||reads[i]!==token)return;
      readGrants(raw,useLabels());
      setDraft(i,raw);
    }catch(err){
      if(panel.open&&panel.isConnected&&reads[i]===token)errorText(i,err);
    }
  }
  function refreshTable(){
    document.getElementById("acTable").innerHTML=table();
    document.getElementById("acDetail").innerHTML=info();
  }
  function handle(button){
    const d=button.dataset,a=d.ac;
    if(d.acOpen!=null)document.getElementById("acFile"+d.acOpen).click();
    else if(d.acScope){
      scope=d.acScope;active=0;render(`[data-ac-scope="${scope}"]`);
    }else if(d.acRow!=null||d.acPage!=null){
      active=d.acRow!=null?Number(d.acRow):(Math.floor(active/n)+Number(d.acPage))*n;
      refreshTable();
      document.querySelector(`[data-ac-row="${active}"]`)?.focus({preventScroll:true});
      if(matchMedia("(max-width: 820px)").matches&&d.acRow!=null)
        document.getElementById("acDetail").scrollIntoView({block:"nearest"});
    }else if(d.acSave){
      const k=d.acSave,sub=sim?"preview-":"";
      if(k==="access")deskDownload(sub+"access.json",v);
      else deskDownload(sub+k+".csv",accessCSV(k==="approved"?files.approved:k==="candidate"?display:v[k]),true);
    }else if(a==="reveal"){
      reveal=!reveal;compute();render('[data-ac="reveal"]');
    }else if(a==="example"){
      document.getElementById("acAliases").checked=true;
      document.getElementById("acPrivacy").hidden=false;
      demoDraft=true;
      keys.forEach((k,i)=>setDraft(i,data.samples[i]));
    }else if(a==="reset"||a==="simulate"){
      if(a==="reset"){local=false;sim=false;files=start;lookup=source=null;reveal=sampleLoaded=false;drafts=[];}else sim=!sim;
      compute();render(a==="reset"?'[data-ac="edit"]':'[data-ac="simulate"]');
    }else if(a==="edit"){
      demoDraft=sampleLoaded;
      document.getElementById("acAliases").checked=!!lookup;
      document.getElementById("acPrivacy").hidden=!lookup;
      keys.forEach((k,i)=>setDraft(i,source?source[i]:accessCSV(files[k])));
      editorNode().showModal();
    }else if(a==="export")document.getElementById("accessExport").showModal();
    else if(a==="clear"||a==="swap"){
      if(a==="swap"&&blocked.some(Boolean))return true;
      demoDraft=false;
      const swap=[drafts[1],drafts[0]];
      keys.forEach((k,i)=>setDraft(i,a==="clear"?"":swap[i]));
      document.getElementById("acText0").focus();
    }else if(a==="apply"){
      let ok=true;
      const next={};
      for(const [i,k] of keys.entries()){
        if(blocked[i]){ok=false;continue;}
        try{next[k]=readGrants(drafts[i],useLabels());errorText(i,null);}
        catch(err){errorText(i,err);ok=false;}
      }
      if(ok){
        const encoded=useLabels()?aliasGrants(next.approved,next.candidate):null;
        source=encoded?[...drafts]:null;lookup=encoded?.aliases||null;
        files=encoded?{approved:encoded.approved,candidate:encoded.candidate}:next;
        reveal=false;sampleLoaded=demoDraft;drafts=[];editorNode().close();local=true;sim=false;compute();render('[data-ac="edit"]');window.scrollTo({top:0});}
    }else return false;
    return true;
  }
  function bind(){
    app.addEventListener("input",e=>{
      const id=e.target.id;
      if(id==="acSearch"){keyword=e.target.value;active=0;refreshTable();}
      if(id==="acText0"||id==="acText1"){
        const i=Number(id.at(-1));demoDraft=false;reads[i]++;blocked[i]=false;drafts[i]=e.target.value;errorText(i,null);
      }
    });
    app.addEventListener("change",e=>{
      const id=e.target.id;
      if(id==="acAliases"){
        document.getElementById("acPrivacy").hidden=!useLabels();
        if(!useLabels())demoDraft=false;
        keys.forEach((k,i)=>{if(!blocked[i])errorText(i,null);});
      }
      if(id==="acFile0"||id==="acFile1"){file(Number(id.at(-1)),e.target.files[0]);e.target.value="";}
    });
  }
  app.addEventListener("close",e=>{if(e.target.id==="grantEditor"&&!e.target.open){drafts=[];for(const node of e.target.querySelectorAll("textarea"))node.value="";}},true);
  return {bind,handle,page};
}

