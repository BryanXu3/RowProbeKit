'use strict';

// Filters select independently audited aggregates. This page never receives a buyer, order or amount.
function createOrderApi(archive,oscar,state){
  const groups={
    list:[["native","equal_swap","different_swap","missing_event","partial_swap"],
      ["renderer_equal","renderer_different"],["after_render","tagged_swap","tag_identity","tag_loss"]],
    detail:[["native","equal_swap","different_swap","missing_event"],["detached","extra_read"]]
  };
  const stages=["json","field","combined"];
  const endpoints=["list","detail"];
  const {results,cost}=archive||{};
  const choose=(options,x,fallback)=>options.includes(x)?x:fallback;
  const current=()=>results?.endpoints?.[state.endpoint]?.[state.control];
  const filename=()=>"drf-"+state.endpoint+"-"+state.control+".json";
  const stageLabels=()=>[tr("只看 JSON","JSON only"),tr("字段来源","Field source"),tr("联合核对","Combined")];
  const label=key=>({
    native:tr("原生接口","Native API"),
    equal_swap:tr("同价交换","Equal swap"),
    different_swap:tr("异价交换","Unequal swap"),
    missing_event:tr("缺少记录","Lost event"),
    partial_swap:tr("同价交换，漏记一笔","Swap with one event lost"),
    renderer_equal:tr("同价改写","Equal rewrite"),
    renderer_different:tr("异价改写","Unequal rewrite"),
    after_render:tr("未跟踪回调","No callback trace"),
    tagged_swap:tr("跟踪同价交换","Trace the swap"),
    tag_identity:tr("保留原顺序","No swap"),
    tag_loss:tr("转成普通整数","Strip the tags"),
    detached:tr("同号副本","Detached copy"),
    extra_read:tr("多查一单","Extra read")
  })[key];

  app.addEventListener("change",event=>{
    if(event.target.id!=="drfSelect")return;
    const key=event.target.value;
    if(!groups[state.endpoint].flat().includes(key))return;
    state.control=key;
    render("#drfSelect");
  });

  function parse(q){
    state.endpoint=choose(endpoints,q.get("endpoint"),"list");
    state.control=choose(groups[state.endpoint].flat(),q.get("control"),"equal_swap");
    state.check=choose(stages,q.get("check"),"combined");
  }
  function params(q){
    for(const key of ["endpoint","control","check"])q.set(key,state[key]);
  }
  function tabs(targets,menu){
    return `<div class="srcRoute drfRoute">${targets}${menu("endpoint",
      [["list",tr("分页列表","Order list")],["detail",tr("单笔详情","Order detail")]],
      tr("接口选择","Endpoint"),"srcStudy")}</div>`;
  }
  function handle(button){
    const {os:key,val:x}=button.dataset;
    if(key==="saveApi"){
      const row=current(), status=document.getElementById("drfExport");
      if(!row||!status)return true;
      try{
        const body={endpoint:state.endpoint,control:state.control,result:row};
        const url=URL.createObjectURL(new Blob([JSON.stringify(body,null,2)+"\n"],{type:"application/json"}));
        const link=document.createElement("a");
        link.download=filename();link.href=url;
        document.body.append(link);link.click();link.remove();
        setTimeout(()=>URL.revokeObjectURL(url),1500);
        status.textContent=tr("已请求下载三项核对结果。","Download requested for all three checks.");
      }catch{
        status.textContent=tr("无法导出，请用本地命令复算。","Export unavailable. Use the local replay command.");
      }
      return true;
    }
    if(key==="inspectApi"){
      if(!groups.list[2].includes(x))return true;
      pushCurrentRoute();
      state.endpoint="list";state.control=x;state.check="combined";
      render('.drfChecks [aria-pressed="true"]');
      document.querySelector(".drfFindings").scrollIntoView({block:"start"});
      return true;
    }
    if(!["endpoint","control","check"].includes(key))return false;
    const options={endpoint:endpoints,control:groups[state.endpoint].flat(),check:stages};
    if(!options[key].includes(x)||state[key]===x)return true;
    if(key==="endpoint")pushCurrentRoute();
    state[key]=x;
    if(key==="endpoint")state.control=choose(groups[x].flat(),state.control,"equal_swap");
    render(`[data-os="${key}"][data-val="${x}"]`);
    return true;
  }

  function intervention(row){
    const list=state.endpoint==="list";
    const perPage=tr("每个符合条件的页面只取第一对。","Use the first eligible pair on each page.");
    const peers=list?perPage:tr("每对订单分两次请求，各自另查同一买家的另一单。","Each pair is requested in both directions. Each GET loads the other order for the same buyer.");
    const notes={
      native:list?tr("每页最多 20 单，按时间倒序读取所有非空页。","Read every nonempty page, newest first, up to 20 orders at a time."):
        tr("逐单请求，每次只取这位买家的目标订单。","Request each invoice separately, loading only that buyer’s requested order."),
      equal_swap:tr("保留订单号，金额字段改读同价的另一单。","Keep the order label and read the price from its equal-priced peer.")+" "+peers,
      different_swap:tr("保留订单号，金额字段改读不同价的另一单。","Keep the order label and read the price from a differently priced order.")+" "+peers,
      missing_event:tr("金额没有改动。每次请求撤掉一条字段取值记录。","Keep the amounts intact. Withhold one field event per request."),
      partial_swap:tr("每页交换一对同价订单的金额来源，再撤掉其中一条记录。","Swap one equal-price pair per page, then remove one of the two field events."),
      renderer_equal:tr("字段取值正确。自定义渲染器把同价金额交换后再生成 JSON。","The serializer is correct. A custom renderer exchanges equal prices before encoding JSON."),
      renderer_different:tr("字段取值正确。自定义渲染器将不同价的金额交换后再生成 JSON。","A custom renderer swaps unequal prices after the serializer has selected the correct orders."),
      after_render:tr("原生渲染结束后，回调交换同价金额，再次编码。响应字节完全相同。","A callback swaps equal prices after native rendering. Encoding them again produces identical response bytes."),
      tagged_swap:tr("同一回调中，每个金额先绑定独立对象。交换后，在最后一次编码前检查对象身份。","In the same callback, give each price a distinct object. Check identity after the swap and before final encoding."),
      tag_identity:tr("金额经过相同的标记和回调，保留原顺序，作为正常对照。","Run the same tagging and callback without exchanging any prices."),
      tag_loss:tr("交换后将带标记的金额转成普通整数。只有交换的两笔失去标记。","After the swap, convert just the two exchanged prices to plain integers. Their identity tags disappear."),
      detached:tr("用相同编号和价格构造新对象，替代数据库原先交付的对象。","Read from a separate object with the same key and price as the one loaded by the ORM."),
      extra_read:tr("另查一笔同价订单，仍然返回正确订单的金额。","Load an equal-price peer too, but return the amount from the requested order.")
    };
    const n=list?tr(`${row.requests} 页`,`${row.requests} pages`):tr(`${row.requests} 次请求`,`${row.requests} requests`);
    return `<p class="drfTreatment"><strong>${n} · ${tr(`${row.cells} 笔金额`,`${row.cells} prices`)}</strong> ${notes[state.control]}</p>`;
  }

  function explanation(row,snapshot){
    const {check,control}=state;
    const focus=snapshot.rebound;
    const missed=focus.pass>0;
    const extra=control==="extra_read";
    const kind=missed||extra?"miss":snapshot.cells.fail?"fail":snapshot.cells.review?"review":"pass";
    let title;
    if(missed)title=tr(`漏掉 ${focus.pass} 笔已知错位`,`${focus.pass} known mix-ups passed this check`);
    else if(extra)title=tr("金额通过，多读了一单","Right price, extra read");
    else if(row.rebound&&!focus.review)title=tr(`已标出全部 ${focus.fail} 笔错位`,`All ${focus.fail} mix-ups flagged`);
    else if(row.rebound)title=tr(`标出 ${focus.fail} 笔错位，另有 ${focus.review} 笔待核实`,`${focus.fail} mix-ups flagged · ${focus.review} unresolved`);
    else if(snapshot.cells.review)title=tr(`${snapshot.cells.review} 笔来源待核实`,`Source unresolved for ${snapshot.cells.review} prices`);
    else title=tr(`${snapshot.cells.pass} 笔金额通过本项核对`,`${snapshot.cells.pass} prices passed this check`);

    let reason;
    if(control==="after_render")reason=tr("字段和原生渲染器都看不到后续交换。只剩相同的 JSON，无法反推出来源。试试“跟踪同价交换”。","The field and native renderer cannot see the later swap. Identical JSON cannot recover the source. Try “Trace the swap”.");
    else if(extra)reason=tr("金额来源核对不限制读取范围。对照“同价交换”，两种情况都额外查询一次，只有一种取错金额。","Compare Equal swap. Both controls issue a second query. Only one returns the other order’s price. Read scope needs a separate test.");
    else if(check==="json")reason=tr("只核对最终响应与账本。金额相同或回调记录丢失时，这一项仍可能通过。","Compare the response with the ledger. Equal prices and missing callbacks can both escape this check.");
    else if(check==="field")reason=tr("核对序列化字段实际读取的对象。渲染器和后续回调还可以改写金额。","Check the object actually read by the price field. A renderer or a later callback can still change the result.");
    else if(control==="tagged_swap")reason=tr("逐笔核对改写前的订单、传递的对象和最终响应。相同金额仍能区分，发出的 JSON 中没有标记。","Join each input order to the object passed through the callback and verify the final response. The JSON contains no tags.");
    else if(control==="tag_loss")reason=tr("相等的数字不能接续已丢失的对象身份。只有保留标记的金额能通过。","An equal number cannot replace a lost identity tag. Only prices retaining their tag can pass.");
    else if(control==="tag_identity")reason=tr("原始对象与末端标记逐笔一致。此对照检查标记本身是否误报。","The final tags agree with the original objects. This control checks for false alerts from tagging alone.");
    else if(control==="renderer_equal")reason=tr(`自定义渲染器超出可信范围。全部 ${row.cells} 行都需复核，含 ${row.cells-row.rebound} 行未改动金额。`,`The custom renderer is outside the trusted path. All ${row.cells} prices need review, including ${row.cells-row.rebound} unchanged ones.`);
    else if(control==="renderer_different")reason=tr("最终金额不符可直接判错。字段对象仍然正确，无法单凭数值确定渲染器改用了哪一单。","A wrong final amount proves a mismatch. The field read the correct order. The JSON alone cannot identify its replacement.");
    else if(control==="partial_swap")reason=tr("每页剩下的一条记录足以触发告警。缺少记录的那一笔仍然无法定位。","One surviving event flags each page. The other misplaced price still lacks enough evidence.");
    else if(control==="missing_event"||control==="detached")reason=tr("只有一次字段事件且能绑定到本次实际加载的对象，才可确认金额来源。","Require a single field event bound to the actual object loaded on this request.");
    else if(control==="native")reason=tr("核对订单顺序、金额、对象身份和原生 JSON 输出。范围限于这份账本和测试接口。","Labels, amounts, loaded objects and native JSON agree for this local fixture.");
    else reason=tr("即使金额相同，实际提供数值的订单对象仍可区分。联合核对也检查最终响应。","Equal numbers do not erase the identity of the order read by the field. The combined check also verifies the response.");
    return `<div class="drfFinding ${kind}" role="status"><b>${title}</b><p>${reason}</p></div>`;
  }

  function verdicts(row,snapshot){
    const keys=["pass","fail","review"];
    const words=[tr("通过","Passed"),tr("失败","Failed"),tr("待核实","Review")];
    const amounts=keys.map(k=>snapshot.cells[k]);
    return `<div class="drfBreakdown"><div class="drfBar" aria-hidden="true">${keys.map((key,i)=>
      amounts[i]?`<i class="${key}" style="flex:${amounts[i]}"></i>`:"").join("")}</div>
      <table><thead><tr><th>${tr("判定范围","Scope")}</th>${words.map((w,i)=>`<th class="${keys[i]}">${w}</th>`).join("")}</tr></thead>
      <tbody>${[["cells",tr("全部金额","All prices"),row.cells],["requests",tr("全部请求","All requests"),row.requests]].map(([key,title,n])=>
        `<tr data-drf-count="${key}"><th scope="row">${title} <small>· ${n}</small></th>${keys.map(k=>`<td>${snapshot[key][k]}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }

  function findings(row){
    const snapshot=row.checks[state.check];
    const moved=row.rebound>0;
    const metric=moved?tr("已知错位中，能发现几笔？","How many mix-ups are flagged?"):tr("有几笔金额通过核对？","How many prices pass?");
    return `<section class="osPanel drfFindings">
      ${compact()}<div class="osHead"><h2>${metric}</h2><code>GET /orders/${state.endpoint==="detail"?"{id}/":""}</code></div>
      ${intervention(row)}
      <div class="drfChecks" role="group" aria-label="${tr("选择核对依据","Choose a check")}">${stages.map((key,i)=>{
        const result=row.checks[key];
        return `<button type="button" data-os="check" data-val="${key}" aria-pressed="${state.check===key}">
          <span>${stageLabels()[i]}</span><strong>${moved?result.rebound.fail:result.cells.pass}<small> / ${moved?row.rebound:row.cells}</small></strong></button>`;
      }).join("")}</div>
      ${explanation(row,snapshot)}${verdicts(row,snapshot)}
      <div class="drfActions"><button class="osAction" data-open="run">${icon("file",15)}${tr("复现当前对照","Replay this control")}</button>
      <button class="osAction" data-os="saveApi">${icon("download",15)}${tr("导出汇总","Export counts")}</button></div>
      <p id="drfExport" role="status"></p>
    </section>`;
  }

  function groupNames(){
    return state.endpoint==="list"?[tr("序列化字段","Serializer"),tr("自定义渲染器","Custom renderer"),tr("渲染后的回调","Post-render callback")]:
      [tr("序列化字段","Serializer"),tr("对象与查询范围","Objects and read scope")];
  }
  function compact(){
    const names=groupNames();
    return `<label class="drfCompact">${tr("测试条件","Control")}<select id="drfSelect">
      ${groups[state.endpoint].map((items,i)=>`<optgroup label="${names[i]}">${items.map(key=>
        `<option value="${key}" ${state.control===key?"selected":""}>${label(key)}</option>`).join("")}</optgroup>`).join("")}
      </select></label>`;
  }
  function options(menu){
    const names=groupNames();
    return `<aside class="osPanel drfOptions"><h2>${tr("切换测试条件","Change the control")}</h2>
      ${groups[state.endpoint].map((items,i)=>`<h3>${names[i]}</h3>
        ${menu("control",items.map(k=>[k,label(k)]),names[i],"drfCases")}`).join("")}
      ${state.endpoint==="detail"?detailReads():""}
      <p>${tr("各组可能重复使用同一批订单，不能相加。所有改动均由本地测试注入。","Controls overlap and cannot be added together. All changes are injected by the local test.")}</p></aside>`;
  }

  function detailReads(){
    const keys=["native","extra_read","equal_swap"];
    return `<div class="drfReads"><h3>${tr("多查一单，两种结果","Two outcomes with the same extra query")}</h3>
      <table><thead><tr><th>${tr("详情","Detail")}</th><th>SELECT / GET</th><th>${tr("错单","Wrong source")}</th></tr></thead><tbody>
      ${keys.map(key=>{
        const r=results.endpoints.detail[key];
        return `<tr><th scope="row">${label(key)}</th><td>${r.sql.plain_selects/r.sql.pairs}</td><td>${r.checks.field.cells.fail} / ${r.cells}</td></tr>`;
      }).join("")}</tbody></table></div>`;
  }

  function lastStep(){
    const keys=["after_render","tagged_swap","tag_loss"];
    const total=results.endpoints.list.after_render.rebound;
    return `<details class="drfEnd"><summary>${tr(`跟到最后一步，这 ${total} 笔如何判定？`,`What happens to the same ${total} prices after rendering?`)}${icon("select",14)}</summary>
      <p>${tr("下表按联合核对计数。选择一行查看完整对照。只有可信回调能保留临时对象身份时，才可追到最终编码。","Combined check on the same late swap. Select a row to inspect it. The last step requires a trusted callback that preserves object identity.")}</p>
      <table><thead><tr><th>${tr("渲染后","Callback")}</th><th>${tr("检出","Flagged")}</th><th>${tr("待核实","Review")}</th><th>${tr("漏检","Missed")}</th></tr></thead><tbody>
      ${keys.map(key=>{
        const r=results.endpoints.list[key].checks.combined.rebound;
        return `<tr data-drf-late="${key}"><th scope="row"><button data-os="inspectApi" data-val="${key}">${label(key)}</button></th><td>${r.fail}</td><td>${r.review}</td><td>${r.pass}</td></tr>`;
      }).join("")}</tbody></table>
      </details>`;
  }
  function comparison(){
    const entries=[
      ["native",tr("原生通过","Native passes")],
      ["equal_swap",tr("同价检出","Equal swaps")],
      ["different_swap",tr("异价检出","Unequal swaps")]
    ];
    return `<section class="osPanel drfTransfer"><h2>${tr("换成接口，结论还成立吗？","Does the result transfer to an API?")}</h2>
      <p>${tr("两条链路独立核对同一份 181 页账本。7 对同价订单分布在 6 页，每页只交换第一对。正常组统计通过数，交换组统计定位数。","Separate observers check the same 181 pages. Seven equal-price pairs span six pages. Swap only the first pair on each. Count passes for native orders and detections for swaps.")}</p>
      <table><thead><tr><th>${tr("逐笔核对","Per price")}</th><th>Oscar HTML</th><th>DRF JSON</th></tr></thead>
      <tbody>${entries.map(([key,title])=>{
        const page=oscar.arms[key], api=results.endpoints.list[key], normal=key==="native";
        const html=normal?page.row_verdicts.pass:page.confirmed_swapped_cells;
        const detected=normal?api.checks.combined.cells.pass:api.checks.combined.rebound.fail;
        const total=normal?api.cells:api.rebound;
        return `<tr data-drf-pair="${key}"><th scope="row">${title}</th><td>${html} / ${total}</td><td>${detected} / ${total}</td></tr>`;
      }).join("")}</tbody></table>
      <p>${tr("模板与序列化字段都能识别源对象。二者无法单靠相同的最终文本证明后续处理没有换单。","The template and the serializer can each identify the source object. Identical output cannot prove that later processing preserved it.")}</p>
      <a class="osCardStudy" href="#view=shop&page=reads&surface=amounts&sheet=2&binding=exchange${en?"&lang=en":""}">${tr("查看 Oscar 同价交换","Inspect the Oscar swap")} ${icon("next",14)}</a>
      ${lastStep()}
      </section>`;
  }

  function workload(row){
    const tagged=state.endpoint==="list"&&groups.list[2].includes(state.control);
    const run=tagged?cost.rewrite:cost.endpoints[state.endpoint];
    const ms=n=>(n/1e6).toFixed(2);
    const delta=n=>(n>0?"+":"")+ms(n);
    const note=tagged?tr("另测 6 页同价改写，每轮重复 20 遍。两侧均检查字段，另加回调标记。","Separate timing of six rewritten pages repeated 20 times. Both sides trace the field. Add callback tags on one side."):
      tr("计时另用原生接口整批请求。两侧都核对 JSON，观察侧再检查金额来源。","Time full native batches separately. Both sides check JSON. One also checks price sources.");
    return `<section class="osPanel drfCost">
      <h2>${tr("取证多做了多少工作？","What did tracing add?")}</h2>
      ${state.endpoint==="detail"?detailReads():""}
      <dl>${[[tr("本组两轮配对 GET","Paired GETs · two passes"),row.sql.pairs],
        [tr("未开启 → 开启 · SELECT","SELECTs · off → on"),row.sql.plain_selects+" → "+row.sql.observed_selects],
        [tr("每轮加载对象 / 额外对象","Models / extra per pass"),row.loaded_models+" / "+row.extra_models],
        [tr("每轮保留的字段记录","Field events per pass"),row.recorded_prices]].map(([title,value])=>`<div><dt>${title}</dt><dd>${value}</dd></div>`).join("")}</dl>
      <div class="drfTime"><span>${tr("配对耗时差中位数","Median paired delta")}</span><b>${delta(run.median_paired_delta_ns)} ms</b><small>${tr(`每批 ${run.requests_per_batch} 次请求，共 6 轮`,`6 rounds · ${run.requests_per_batch} requests per batch`)}</small></div>
      <p>${note}</p><details><summary>${tr("查看 6 轮计时与接入范围","Inspect timings and scope")}${icon("select",14)}</summary>
        <table><thead><tr><th>ms</th><th>${tr("对照","Base")}</th><th>${tr("观察","Traced")}</th><th>${tr("差值","Delta")}</th></tr></thead><tbody>
        ${run.samples_ns.map(([a,b],i)=>`<tr><th scope="row">${i+1}</th><td>${ms(a)}</td><td>${ms(b)}</td><td>${delta(b-a)}</td></tr>`).join("")}</tbody></table>
        <p>${tr(`预热后交替先后。观察器 ${cost.observer_nonblank_noncomment} 行，末端适配器另 ${cost.terminal_nonblank_noncomment} 行，排除空行和整行注释。计时来自单台机器，不能代表生产延迟。`,
          `Alternate the order after warmup. The observer has ${cost.observer_nonblank_noncomment} lines and the optional callback adapter adds ${cost.terminal_nonblank_noncomment}, excluding blank and comment-only lines. Local timings do not predict production latency.`)}</p>
        <small>Python ${cost.python} · Django ${results.django} · DRF ${results.drf}</small>
      </details></section>`;
  }

  function page(menu){
    const row=current();
    if(!row||!cost||!stages.every(key=>row.checks?.[key]?.cells)){
      return `<section class="osPanel drfError" role="alert">${tr("缺少可核对的接口汇总，请从源码核验离线包。","Missing API evidence. Verify the offline build from source.")}</section>`;
    }
    return `<div class="drfStudy" data-drf="${state.control}">${findings(row)}${options(menu)}
      ${comparison()}${workload(row)}</div>`;
  }

  function commands(){
    const root="integrations/drf_orders/";
    const replay="python -IB "+root+"run.py";
    const audit=[tr("离线核对","Audit counts"),tr("仅用标准库按账本复算，不启动 Django。","Rebuild the counts without starting Django."),"python -ISB "+root+"audit.py --check"];
    const verdict=current()?.checks?.combined?.requests;
    if(!verdict)return [audit];
    const exit=verdict.fail?1:verdict.review?3:0;
    const selected=replay+" --case "+state.endpoint+" "+state.control;
    return [
      [tr("准备环境","Set up"),tr("仅本地重放需要安装。首次安装需联网。","Install only for a native replay. Initial setup requires network access."),
        'workdir=$(mktemp -d)\npython3.12 -m venv "$workdir/venv"\nsource "$workdir/venv/bin/activate"\npython -m pip install -r '+root+"requirements.txt"],
      [tr("当前对照","Selected control"),tr(`命令输出三项结果，退出码按联合核对计算。本组预期退出 ${exit}。`,`All three checks are printed. The combined check sets the status. Expect exit ${exit}.`),selected],
      [tr("核对导出","Verify export"),tr(`将下载的 JSON 放入源码根目录。复算一致时退出 ${exit}，不符时退出 2。`,`Place the download at the checkout root. A match exits ${exit}. A mismatch exits 2.`),selected+" --verify "+filename()],
      audit,
      [tr("全部重放","All controls"),tr("重新执行两轮本地请求，逐项比对汇总。","Replay both passes and compare the aggregate archive."),replay+" --check"],
      [tr("计时","Time batches"),tr("预热后交替先后测六轮，耗时因环境而异。","Warm up and time six alternating rounds. Timings vary."),"python -IB "+root+"benchmark.py"]
    ];
  }
  return {parse,params,tabs,page,commands,handle};
}
