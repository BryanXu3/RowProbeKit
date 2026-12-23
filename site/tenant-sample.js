'use strict';

// Labels are restricted to the three fixture rows checked by tenant_pages.py.
// A local report, even one using identical public identifiers, never uses these labels.
function createTenantSample(traces) {
  const modes=["tenant-first","tenant-filter","tenant-exact"];
  const group={key:modes[0],options:modes,name:["跨租户订单","Tenant orders"]};
  const choices=()=>[tr("只取第一行","First match"),tr("取回再过滤","Filter in Python"),tr("精确查询","Exact match")];
  const names=["A · E/X1","B · E/X1","B · W/X2"];
  const order=n=>[n,(n+1)%3,(n+2)%3];
  const shift=()=>Number(selected.slice(-2))-1;
  const method=k=>choices()[modes.indexOf(k)];
  const probeName=id=>({
    base:tr("原始请求","Original"),
    "other-02":tr("只改 B 的 X1","Edit B’s X1"),
    "other-03":tr("只改 B 的 X2","Edit B’s X2"),
    target:tr("只改 A 的 X1","Edit A’s X1"),
    "without-02":tr("移除 B 的 X1","Drop B’s X1"),
    "without-03":tr("移除 B 的 X2","Drop B’s X2"),
    alone:tr("只留 A 的 X1","Keep A’s X1"),
    revoked:tr("撤回权限","Revoke access"),
    "absent-02":tr("换到 W 分区","Switch to W"),
    "absent-03":tr("换单号为 X2","Ask for X2")
  })[id]||id;
  function context(k) {
    const sample=traces[k][selected]?.[probe];
    const [actual,ids]=sample||["",[]], expected=traces.reference[selected]?.[probe]?.[0];
    const label=actual==="denied"?tr("明确拒绝，没有取回业务行","Refused with zero rows fetched"):
      k===modes[2]?tr("加回租户条件，三种顺序都通过","Restoring the tenant filter works in every rotation"):
      ids.length>1?tr("回复正确，应用还收到了 B 的订单","Correct reply, B’s order reached the app"):
      ids.includes(1)?actual===expected?tr("两单状态相同，首行却来自 B","Same status, wrong tenant"):
        tr("查的是 A，回复却是 B 的状态","A’s request returned B’s status"):
      ["alone","without-02"].includes(probe)?tr("移除同号订单后，查询恰好通过","Without the matching peer, the query passes"):
      tr("A 的订单恰好先匹配","A happens to match first");
    const rule=k===modes[2]?tr("在 SQL 里同时核对租户、分区和单号。撤权和无匹配请求都必须拒绝且不取行。","SQL matches tenant, branch and order together. Revoked or unmatched requests must be refused with no rows."):
      k===modes[1]?tr("SQL 只查分区和单号。Python 收到全部匹配行后再按租户过滤。检查哪些条件下还取了 B 的记录。","SQL matches branch and order. Python then filters by tenant. Check which conditions also fetch B’s data."):
      tr("省略租户，只取首个分区与单号都匹配的记录。对比三种写入顺序，观察哪条记录被交给了应用。","Without the tenant, the first row matching branch and order wins. Compare the three rotations to see which row reached the app.");
    return {label,description:rule,title:tr("跨租户订单回归报告","Tenant isolation review"),
      intro:tr("租户 A 查询 E 分区的 X1。租户 B 也有同号订单。只轮换写入顺序，保持查询和业务约定不变。","A asks for X1 in branch E. B has the same order number. Rotate insertion order, keeping the request and policy fixed.")};
  }
  function side(r,k,data){
    const label=tr("查询方式","Query behavior");
    const item=(caption,verdict,attr,active)=>`<button class="caseItem ${verdict}" ${attr} aria-current="${active}">
      <span class="caseLabel">${caption}</span><span class="tinyStatus"><i></i>${word(verdict)}</span></button>`;
    const cmd="python3 -B run.py query examples/tenants.keys.json --edits examples/tenants.edits.json --method "+k.slice(7)+" --presence --no-match --rotate --out "+k;
    return `<aside class="gallerySide tenantSide ${menu?'open':''}">
      <button id="case-menu" aria-expanded="${menu}" aria-controls="casenav">${icon("list")} ${method(k)}<span>${names[shift()]} ${tr("在前","first")}</span>${icon("select")}</button>
      <div id="casenav">
        <h2>${label}</h2><div class="caseList">${modes.map(m=>item(method(m),data[m].verdict,`data-variant="${m}"`,m===k)).join("")}</div>
        <h2>${tr("哪一行排最前？","First row in the table")}</h2><div class="tenantOrders">${r.cases.map((c,i)=>item(`<code>${idx(i)}</code> ${names[i]}`,c.gate,`data-case="${c.id}"`,selected===c.id)).join("")}</div>
        <div class="local">${icon("database",15)}${tr("每版 3 种顺序 · 60 次调用","3 rotations · 60 calls per build")}</div>
        <details class="reproduce"><summary>${icon("file",15)}${tr("查看复算命令","Reproduce")} ${icon("select",14)}</summary>
          <p>${tr("源代码根目录，预期退出码 ","From the source root, expect exit ")}${r.verdict==="pass"?"0":"1"}</p><pre tabindex="0">${cmd}</pre>
          <p>${tr("只有分区和单号能组成未命中请求。换租户会查到真实存在的 B 单，所以这次另测顺序。","Only branch and order can form missing keys. Changing tenant alone finds B’s valid record. This test also varies order.")}</p></details>
      </div></aside>`;
  }
  function result(k,w){return traces[k][selected][w.id];}
  const state=s=>s==="open"?tr("处理中","Open"):s==="closed"?tr("已关闭","Closed"):tr("拒绝","Refused");
  function view(w,k) {
    const [actual,read]=result(k,w);
    const expected=result("reference",w)[0];
    const request=w.id==="absent-02"?"A · W/X1":w.id==="absent-03"?"A · E/X2":"A · E/X1";
    const rows=order(shift()).filter(i=>w.id==="alone"?i===0:w.id!=="without-"+idx(i));
    const target=w.kind!=="deny";
    const row=(i,pos)=>{
      const picked=read.includes(i);
      const match=target&&i===0;
      const toggled=w.id===(i===0?"target":"other-"+idx(i));
      const value=state((i===2)!==toggled?"closed":"open");
      const label=picked?(match?tr("已取目标","Target hit"):read.length===1?tr("误取此行","Wrong row"):tr("额外取回","Extra row")):match?tr("漏掉目标","Missed target"):tr("未取","Not fetched");
      return `<li class="${picked!==match?'outside':picked?'inside':''}"><small>${idx(pos)}</small>
        <strong>${names[i]}</strong><span>${value}</span><b>${label}</b></li>`;
    };
    return `<div class="tenantTrace"><div class="tenantCall"><span>${tr("查询","Request")} <b>${request}</b></span><span>${probeName(w.id)}</span></div>
      <ol aria-label="${tr("实际写入顺序和候选取行","Insertion order and candidate fetches")}">${rows.map(row).join("")}</ol>
      <div class="tenantAnswers"><span>${tr("预期","Expected")} <b>${state(expected)}</b></span>
        <span>${tr("回复","Reply")} <b>${state(actual)}</b></span>
        <span>${tr("应取 / 实取","Expected / fetched")} <b>${Number(target)} / ${read.length}</b></span></div>
      </div>`;
  }
  function note(w,k) {
    if(w.kind==="deny")return w.id==="revoked"?
      tr("已撤权。查询在取数前拒绝，两轮都没有交付业务行。","Access was revoked. Both calls refused before fetching any rows."):
      tr("请求仍获授权，但没有匹配的完整键。两轮均拒绝且未取行。","The request is authorized but no full key matches. Both runs refused without fetching rows.");
    if(w.source==="different"){
      if(k===modes[1])return tr("最终回复只用了 A 的状态，但 B 的记录已经交给 Python。","Only A’s status was returned. Python also received B’s row.");
      if(w.value==="match")return tr("两条 X1 状态一致。候选只拿到 B 的记录，取行总数仍然是 1。","Both X1 orders agree. The candidate fetched only B’s row, so the total is still one.");
      return w.id==="target"?tr("只改了 A 的状态，候选仍在读 B。自己的订单变了，回复却没变。","A’s order changed, but the reply stayed fixed because the lookup read B’s order."):
        tr("只改了 B 的状态，A 的回复也跟着改变。","Only B’s order changed, and A’s reply followed it.");
    }
    if(k===modes[0]&&rowsBoth(w))return tr("这次首条匹配来自 A。切到第 02 组，看看同一份代码为什么会选错。","A matches first here. Choose rotation 02 to see when the same code picks B.");
    return tr("候选只取回 A 的 X1，回复与预期一致。","Only A’s X1 was fetched and the reply matched.");
  }
  function rowsBoth(w){return w.id!=="alone"&&w.id!=="without-02";}
  return {group,has:k=>modes.includes(k),context,side,probeName,view,note};
}
