'use strict';

// All counts come from the checked projection. The browser does not contact a test service.
function createLatestOrder(archive,state){
  const policies=["shared","scoped","guarded","fixed"];
  const scenarios=["equal","different","revoked","repeat","cold"];
  const labels=()=>[tr("同价换人","Equal totals"),tr("异价换人","Unequal totals"),tr("授权撤回","Revoke access"),tr("本人复查","Same buyer"),tr("冷缓存拒绝","Cold denial")];
  const names=()=>[tr("共用缓存键","Shared key"),tr("只按买家隔离","Buyer key only"),tr("只提前鉴权","Early check only"),tr("同时启用","Both controls")];
  const get=()=>archive.policies[state.policy][state.scenario];
  const filename=()=>"latest-"+state.policy+"-"+state.scenario+".json";
  function parse(q){
    state.policy=policies.includes(q.get("policy"))?q.get("policy"):"shared";
    state.scenario=scenarios.includes(q.get("scenario"))?q.get("scenario"):"equal";
    state.evidence=q.get("evidence")==="hidden"?"hidden":"full";
  }
  function params(q){
    q.set("policy",state.policy);q.set("scenario",state.scenario);
    if(state.evidence==="hidden")q.set("evidence","hidden");
  }
  function handle(b){
    const {os:key,val:value}=b.dataset;
    if(key==="saveLatest"){
      const note=document.getElementById("latestExport");
      try{
        const data={policy:state.policy,scenario:state.scenario,result:get()};
        const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)+"\n"],{type:"application/json"}));
        const link=document.createElement("a");
        link.href=url;link.download=filename();document.body.append(link);link.click();link.remove();
        setTimeout(()=>URL.revokeObjectURL(url),1500);
        note.textContent=tr("已请求下载当前对照的汇总。","Download requested for the selected control.");
      }catch{note.textContent=tr("无法导出，可用本地命令复核。","Export unavailable. Use the local replay command.")}
      return true;
    }
    if(key==="dimension"&&["scoped","early"].includes(value)){
      const index=policies.indexOf(state.policy);
      state.policy=policies[index^(value==="scoped"?1:2)];
    }else{
      const options={policy:policies,scenario:scenarios,evidence:["full","hidden"]};
      if(!Object.hasOwn(options,key))return false;
      if(!options[key].includes(value)||state[key]===value)return true;
      if(key==="scenario")pushCurrentRoute();
      state[key]=value;
    }
    render(`[data-os="${key}"][data-val="${value}"]`);
    return true;
  }
  function settings(){
    const index=policies.indexOf(state.policy);
    const options=[
      ["scoped",tr("按买家隔离缓存","Key by buyer"),index%2?"latest:{buyer}":"latest"],
      ["early",tr("读取缓存前检查授权","Check access before lookup"),index>=2?"has_permission":"has_object_permission"]
    ];
    return `<aside class="osPanel latestSettings"><h2>${tr("分别试两项修复","Try each control")}</h2>
      ${options.map(([key,title,detail],i)=>`<button class="latestSwitch" type="button" data-os="dimension" data-val="${key}" role="switch" aria-checked="${!!(index&(1<<i))}">
        <span>${title}<code>${detail}</code></span><i aria-hidden="true"></i></button>`).join("")}
      <p>${tr("关闭提前鉴权时，只有缓存未命中、加载订单后才检查对象权限。登录检查始终保留。","With early checks off, the object check runs only on a miss, after loading the order. Authentication stays on.")}</p>
      <h3>${tr("两种风险，一起看","Compare both risks")}</h3>
      <table><thead><tr><th>${tr("选择策略","Choose a policy")}</th><th>${tr("同价串单","Mix-ups")}</th><th>${tr("撤权后放行","After revoke")}</th></tr></thead>
      <tbody>${policies.map((key,i)=>{
        const row=archive.policies[key];
        return `<tr class="${state.policy===key?"picked":""}"><th scope="row"><button type="button" data-os="policy" data-val="${key}" aria-pressed="${state.policy===key}">${names()[i]}</button></th>
        ${[[row.equal.wrong_origin,row.equal.requests],[row.revoked.status_200,row.revoked.requests]].map(([n,total])=>`<td class="${n?"warn":""}">${n}<small> / ${total}</small></td>`).join("")}</tr>`;
      }).join("")}</tbody></table>
      <p>${tr("两列分别统计同价换人时用错订单、撤权后仍返回 200 的次数。点击策略切换。","Counts show wrong sources on equal-price switches and HTTP 200 after revocation. Select a row to apply it.")}</p>
    </aside>`;
  }
  function path(row){
    const cross=["equal","different"].includes(state.scenario);
    const denied=["revoked","cold"].includes(state.scenario);
    const buyer=cross?"B":"A";
    const source=row.status_403?tr("拒绝","Denied"):tr("订单 ","Order ")+(row.wrong_origin?"A":buyer);
    const steps=[
      [tr("首次请求","First request"),row.warmups?tr("买家 A","Buyer A"):tr("无预热","Skipped"),row.warmups?tr("写入 A 的金额","Store A’s total"):tr("缓存为空","Empty cache")],
      [tr("目标请求","Probe"),tr("买家 ","Buyer ")+buyer,denied?tr("已无权限","Access denied by plan"):tr("有权限","Access granted")],
      ["LocMemCache",row.hits?tr("命中","Hit"):row.skipped?tr("未访问","Skipped"):tr("未命中","Miss"),`${row.selects/row.requests} SELECT`],
      [row.status_403?"HTTP 403":"HTTP 200",source,row.status_403?tr("未返回金额","No amount"):row.reply_fail?tr("回复不符","Reply differs"):tr("回复吻合","Reply matches")]
    ];
    return `<ol class="latestPath">${steps.map(([tag,main,note],i)=>`<li class="${i===3&&row.combined_fail?"warn":""}"><small>${tag}</small><strong>${main}</strong><span>${note}</span></li>`).join("")}</ol>`;
  }
  function explain(row){
    if(state.scenario==="cold")return row.selects?
      tr("每次最终都拒绝了，但先查了订单。提前鉴权可以把这 176 次查询降为零。","Every response refused access, but each request loaded an order first. Checking the grant earlier avoids all 176 reads."):
      tr("请求在访问缓存和数据库之前就已被拒绝。","The permission check refused every request before the cache or database was touched.");
    if(state.scenario==="revoked")return row.status_200?
      tr("还是本人，缓存键没有变。命中时跳过了对象权限检查，撤权后仍读到金额。","The buyer and key stayed the same. A hit bypassed the object check and returned the price after access was revoked."):
      tr("DRF 在查缓存之前重新检查了授权。所有撤权请求都被拒绝。","DRF rechecked the grant before cache access and refused every revoked request.");
    if(state.evidence==="hidden"&&row.hidden_review)return tr("隐藏命中来源后，数字仍然吻合。仅凭响应无法确定订单归属，需保留复核。","With hit provenance withheld, the numbers still match. The response alone cannot establish ownership.");
    if(state.scenario==="repeat")return tr("同一买家仍有权限，复查都命中自己的订单，无需再次查询。","The same buyer still has access. All repeat requests use their own cached order without another query.");
    if(!row.wrong_origin)return tr("买家 B 使用独立的缓存键，首次请求会查询自己的订单。","Buyer B uses a separate key and loads their own latest order on the first request.");
    return state.scenario==="equal"?tr("两笔金额相等，返回字节也相同。B 实际命中的是 A 写入的订单，单看回复会全部漏掉。","The response bytes match B’s expected total, yet the cache entry came from A. A response-only check misses every switch."):
      tr("两人金额不同，直接比对回复就能发现异常。配对保留了每位买家在两侧出现的次数。","Unequal amounts expose the error in the reply. The control preserves each buyer’s frequency on both sides.");
  }
  function page(menu){
    const r=get(),lost=state.evidence==="hidden",failed=lost?r.hidden_fail:r.combined_fail,review=lost?r.hidden_review:r.combined_review;
    const warning=state.scenario==="cold"&&r.selects;
    const title=review?tr(`${review} 次来源待核实`,`${review} origins unresolved`):failed?
      tr(`${failed} 次${r.wrong_origin?"串单":"撤权后仍放行"}`,r.wrong_origin?`${failed} wrong orders`:`${failed} replies after revocation`):
      warning?tr("回复正确，拒绝前仍查了订单","Correct denial, unnecessary reads"):tr("回复与来源核对通过","Response and origin checks passed");
    const metrics=[[tr("回复不符","Reply failures"),r.reply_fail],[tr("联合核对失败","Combined failures"),failed],[tr("待核实","Review"),review]];
    return `<div class="latestStudy">
      <section class="osPanel latestProbe">
        <div class="osHead"><h2>${tr("买家操作顺序","Buyer session")}</h2><code>GET /latest/</code></div>
        ${menu("scenario",scenarios.map((s,i)=>[s,labels()[i]]),tr("请求顺序","Request sequence"),"latestScenarios")}
        ${path(r)}
        <div class="latestEvidence"><span>${tr("命中时的订单来源","Source on cache hits")}</span>${menu("evidence",[["full",tr("保留","Keep")],["hidden",tr("隐藏","Hide")]],tr("命中来源","Hit evidence"))}</div>
        <div class="latestResults" role="status">
          <div class="latestMetrics">${metrics.map(([name,n])=>`<div><span>${name}</span><strong>${n}<small> / ${r.requests}</small></strong></div>`).join("")}</div>
          <div class="drfFinding ${failed?"fail":review?"review":warning?"miss":""}"><b>${title}</b><p>${explain(r)}</p></div>
        </div>
        <div class="drfActions"><button class="osAction" data-open="run">${icon("file",15)}${tr("本地复现","Replay locally")}</button><button class="osAction" data-os="saveLatest">${icon("download",15)}${tr("导出本组证据","Export counts")}</button></div>
        <p role="status" id="latestExport"></p>
      </section>
      ${settings()}
      <section class="osPanel latestScope">
        <div class="osHead"><h2>${tr("这些数字怎么读？","Reading the counts")}</h2><small>${tr("目标请求，不含预热","Probe requests only")}</small></div>
        <dl>${[["HTTP 200",r.status_200],["HTTP 403",r.status_403],[tr("缓存命中","Hits"),r.hits],[tr("未命中","Misses"),r.misses],[tr("未访问缓存","Skipped"),r.skipped],["SELECT",r.selects]].map(([k,v])=>`<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl>
        <p>${tr("从 926 单中取 176 位买家各自的最新订单。49 位买家组成 26 对同价组合，双向切换共 52 次。异价对照保持两侧买家频次。另三组各测 176 人，组间有重叠。","The 926-order ledger has 176 buyers. Among their latest orders, 49 buyers form 26 equal-price pairs. Testing both directions gives 52 switches. Unequal controls match buyer frequencies. The remaining groups reuse all 176 buyers.")}</p>
        <p>${tr("上图展示完整记录下的操作顺序，隐藏来源只改变评分。联合核对检查回复和订单来源，读取次数单独报告。页面展示本机 DRF 回放的汇总，使用预置登录与授权，不连接线上服务。","The diagram retains the full trace. Hiding origins changes the score only. The combined check covers replies and order sources. Read counts are separate. These are archived local DRF runs with preset authentication and grants.")}</p>
      </section>
    </div>`;
  }
  function commands(){
    const dir="integrations/drf_orders/latest/",run="python -IB "+dir+"run.py";
    const command=run+" --case "+state.policy+" "+state.scenario;
    const code=get().combined_fail?1:0;
    return [
      [tr("准备环境","Setup"),tr("本地原生重放使用 Python 3.12 和独立环境。","Use Python 3.12 in a dedicated environment."),'workdir=$(mktemp -d)\npython3.12 -m venv "$workdir/venv"\nsource "$workdir/venv/bin/activate"\npython -m pip install -r integrations/drf_orders/requirements.txt'],
      [tr("当前对照","Selected control"),tr(`同时输出保留和隐藏来源的判定。按完整来源退出 ${code}。`,`Both scores are printed. Full evidence sets exit ${code}.`),command],
      [tr("核对导出","Verify export"),tr("下载文件放在仓库根目录，若不一致则退出 2。","Save the file at the checkout root. A mismatch exits 2."),command+" --verify "+filename()],
      [tr("核对汇总","Audit counts"),tr("标准库按账本重新计算预期，不执行请求。","Rebuild expectations from the ledger without issuing requests."),"python3 -ISB "+dir+"audit.py --check"],
      [tr("重跑全部","Replay all"),tr("核对全部 20 组有无观察的配对请求。","Compare all 20 controls with and without tracing."),run+" --check"]
    ];
  }
  return {parse,params,handle,page,commands};
}
