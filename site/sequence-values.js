'use strict';

// Real, synthetic value-only SQLite replays. Only the get-state response is in scope.
function createSequenceValues(examples) {
  const methods=["shared","repeat","late","safe"], conditions=["base","editFirst","editNext"];
  let method="shared", edit="editFirst", double=false, withdrawn=false, reverse=false;
  const selected=()=>examples[method];
  const aliases=()=>{
    const first=reverse||withdrawn?"next":"first", last=withdrawn?"stop":reverse?"first":"next";
    return (double?[first,first,last]:[first,last]).map(s=>edit+"-"+s);
  };
  const report=()=>assertHistory(selected().report);
  const index=()=>report().paths.findIndex(p=>p.path.join(".")===aliases().join("."));
  function parse(q){
    method=methods.includes(q.get("method"))?q.get("method"):"shared";
    edit=conditions.includes(q.get("data"))?q.get("data"):"editFirst";
    double=q.get("twice")==="1";
    withdrawn=q.get("withdraw")==="1";
    reverse=!withdrawn&&q.get("reverse")==="1";
  }
  function params(q){
    q.set("scenario","values");q.set("method",method);q.set("data",edit);
    if(double)q.set("twice","1");
    if(withdrawn)q.set("withdraw","1");
    if(reverse)q.set("reverse","1");
  }
  function commands(){
    const cmd=`python3 -B run.py history --keys examples/tenants.keys.json --edits examples/tenants.edits.json --method ${method}${en?"":" --lang zh"}`;
    return [
      [tr("全部条件","All checks"),tr("按当前实现重跑三份数据库、27 条路径。每个版本共 108 次查询。","Run this implementation against all three datasets. Each build makes 108 calls over 27 paths."),cmd+" --out order-history-"+method],
      [tr("生成测试","Get a test"),tr("先运行第一行生成文件。用自己的只读函数替换 candidate 后运行第二行。","Generate the file, replace candidate with your own lookup, then run the second line."),
      cmd+" --test test_rowprobe_history.py\nPYTHONPATH=src python3 -B test_rowprobe_history.py --check-only"+(en?"":" --lang zh")]
    ];
  }
  const words=()=>[tr("共用缓存","Shared"),tr("二次缓存","After two"),tr("先读后验权","Late check"),tr("修复后","Repaired")];
  const edits=()=>[tr("保持原样","Original"),tr("只改乙单","Change B"),tr("只改甲单","Change A")];
  const state=s=>s==="open"?tr("处理中","Open"):s==="closed"?tr("已关闭","Closed"):tr("拒绝","Denied");
  const company=k=>k.endsWith("-first")?tr("乙公司","Company B"):tr("甲公司","Company A");
  function explanation(path,expected,observed){
    if(path.gate==="fail"&&withdrawn)return [
      tr("甲已撤权，工具仍返回了订单状态。","A’s status survived revocation."),
      tr("缓存命中提前结束了查询。先检查当前权限，再决定能否使用旧结果。","A cache hit returned early. Verify current access before serving a saved result.")
    ];
    if(path.gate==="fail")return [
      tr(`${company(path.path.at(-1))}应为「${state(expected)}」，实际返回「${state(observed)}」。`,`${company(path.path.at(-1))} expected “${state(expected)}”, received “${state(observed)}”.`),
      tr("精确 SQL 在单步下能查对。连查时，前一公司的状态沿用了下来。仅凭这些响应，还不能证明数据库实际取了哪几行。","Every isolated SQL lookup passed. In sequence the previous company’s status persisted. Replies cannot establish which rows were fetched.")
    ];
    if(method==="safe")return [
      tr("修复后，三个数据条件都通过了。","The repair passed across all three datasets."),
      tr("先核实权限，按公司、分部和单号区分缓存。这里验证了回复和拒绝，没检查内部的取行范围。","Authorize first and include company, branch and order in the key. These checks cover responses and refusals only.")
    ];
    if(method==="late")return [
      tr("这次查询仍有权限。","This call is still authorized."),
      tr("选择“末步撤权”。即使两张订单状态相同，已撤权的请求也应该被拒绝。","Choose “Revoke last”. That request must be refused even when the status matches.")
    ];
    if(withdrawn)return [
      tr("当前请求已被拒绝。","The current call was refused."),
      tr("改回跨公司连查，观察另一家公司的数据变化是否影响这次返回。","Switch back to a company change and compare the effect of changing one order.")
    ];
    if(method==="repeat"&&!double)return [
      tr("连续两次还不足以触发这个错误。","Two calls do not expose this fault."),
      tr("前一张订单要查两次才会写入缓存。开启“重复首步”，再只改一张单。","The first request must run twice to populate the cache. Repeat it and change one order.")
    ];
    return [
      tr("两张订单状态相同，只看回复分辨不出来。","Matching states hide the wrong reply."),
      tr("选“只改乙单”或“只改甲单”。保持同样的查询顺序，比较末次回复。","Change only A or only B. Keep the sequence fixed and check the final reply again.")
    ];
  }
  function button(attr,value,label,on) {
    return `<button data-sv-${attr}="${value}" aria-pressed="${on}">${label}</button>`;
  }
  function page(){
    const data=selected(), r=report(), n=index(), path=r.paths[n];
    const baseline=data.before[n], candidate=data.after[n], last=path.path.at(-1);
    const observed=candidate.at(-1), expected=baseline.at(-1);
    const first=company(path.path[0]), next=company(last);
    const [title,text]=explanation(path,expected,observed);
    const info=(key,unit,order)=>{
      const changed=edit===key, value=data.before[r.paths.findIndex(p=>p.path.length===1&&p.path[0]===edit+"-"+order)][0];
      return `<div class="svRecord ${changed?"edited":""}"><i>${unit}</i><span>${company("-"+order)}<small>E · X1</small></span><span>${changed?`<del>${state("open")}</del>`:""}<b>${state(value)}</b></span></div>`;
    };
    return `<article class="sxExercise hxPane svExercise">
      <div class="sxBoardTop"><h2>${tr("订单查询","Order lookup")}</h2>
        <div class="hxSwitch" role="group" aria-label="${tr("候选实现","Implementation")}">${methods.map((m,i)=>button("method",m,words()[i],method===m)).join("")}</div></div>
      <div class="svOrder">
        <div><span><small>1</small>${first}${double?`<b> × 2</b>`:""}</span>${icon("next",18)}
          <span><small>${double?3:2}</small>${next}${withdrawn?`<b> · ${tr("已撤权","Revoked")}</b>`:""}</span></div>
        <div class="svTools">${button("reverse","1",tr("反向查询","Reverse"),reverse)}${button("repeat","1",tr("重复首步","Repeat first"),double)}${button("deny","1",tr("末步撤权","Revoke last"),withdrawn)}</div>
      </div>
      <div class="sxPairArea svStage">
        <div class="hxSwitch" role="group" aria-label="${tr("选择数据条件","Select dataset")}">${conditions.map((c,i)=>button("edit",c,edits()[i],edit===c)).join("")}</div>
        <div class="svDiagram">
          <div class="svFacts">${info("editFirst","B","first")}${info("editNext","A","next")}</div>
          <div class="svArrow">${icon("next",23)}</div>
          <div class="svObserved sxGrade-${path.gate}">
            <span>${tr("末次回复","Last reply")} · ${next}</span>
            <strong data-sv-answer>${state(observed)}</strong>
            <div>${tr("预期","Expected")} <b>${state(expected)}</b></div>
          </div></div>
      </div>
      <div class="sxResult" role="status">${pill(path.gate)}<div><h3>${title}</h3><p>${text}</p></div></div>
      <div class="sxTrace"><span>${tr("27 条路径合并结论","All 27 paths")} <b class="hx-${r.verdict}">${word(r.verdict)}</b></span>
        <button class="hxLink" data-hx="report">${tr("查看当前路径与全部结果","Inspect this path and all results")} ${icon("next",15)}</button></div>
    </article>`;
  }
  function handle(b){
    const d=b.dataset;
    if(d.svMethod){
      method=d.svMethod;
      if(method!=="safe"){double=method==="repeat";withdrawn=method==="late";}
      if(withdrawn)reverse=false;
      render(`[data-sv-method="${method}"]`);
    }else if(d.svEdit){
      edit=d.svEdit;render(`[data-sv-edit="${edit}"]`);
    }else if(d.svReverse){
      reverse=!reverse;withdrawn=false;render("[data-sv-reverse]");
    }else if(d.svRepeat){
      double=!double;render("[data-sv-repeat]");
    }else if(d.svDeny){
      withdrawn=!withdrawn;reverse=false;render("[data-sv-deny]");
    }else return false;
    return true;
  }
  return {parse,params,report,index,commands,page,handle,test:()=>selected().test};
}

