'use strict';

// Live ORM captures are rebuilt with integrations.oscar_orders.traces. This offline
// view only chooses a verified receipt. It cannot open a database or call a server.
function createShop(data, initial) {
  const sections = ["pair","reads","time","commit","plans","cost"];
  const surfaces = ["service","list","amounts","api","cache","fields","totals"];
  const sheets=["2","1"];
  const bindings=["native","exchange","reorder","detached","input_only","missing_event","missing_receipt","different"];
  const aggregates = ["sum","count","history"];
  const contracts = ["page","latest_only","next_required","next_optional","load_strict","load_optional"];
  const methods = ["original","batched","lean"];
  const flows = ["mixed","split","wide","late","amount","exact"];
  const groups = ["matched","rotated","regular"];
  const strategies = ["reset","primary","manual","22","44","88","extended","pinned"];
  const baselines = ["authorization","length","random"];
  const channels = ["local","stdio"];
  const subsets = ["all",...groups];
  const times = ["invoices","edge","unchanged"];
  const policies = ["minutes15","hour","day","week","unlimited","refresh","direct"];
  const orders = ["overlap","ordinary","rollback","missing"];
  const relays = ["commit","retry","rollback"];
  const writes = ["evict","guard","direct"];
  const notices = ["immediate","delayed","absent","direct"];
  const choose = (values, x, fallback=values[0])=>values.includes(x)?x:fallback;
  const count = value=>Number(value).toLocaleString("en-GB");
  const pounds = p=> (p/100).toLocaleString("en-GB",{style:"currency",currency:"GBP"});
  const groupName = g=>({
    matched:tr("同额配对","Equal totals"),rotated:tr("换人对照","Rotated"),regular:tr("常规抽样","Unfiltered pairs")
  })[g];
  const strategyName = x=>({reset:tr("每步重置","Reset"),primary:tr("首轮","First plan"),
    manual:tr("断言","Direct"),extended:tr("默认追加","Extend"),pinned:tr("指定必测","Required")})[x] || tr("自动 ","Auto ")+x;
  const tileName = k=>({pair:tr("同额错单","Order mix-up"), time:tr("缓存更新","Freshness"),reads:tr("独立取证","Read audit"),
    commit:tr("提交时序","Commit order"),plans:tr("检测效果","Detection"),cost:tr("接入成本","Integration cost")})[k];
  const duration = k=>({minutes15:tr("15 分钟","15 min"),hour:tr("1 小时","1 hour"),day:tr("1 天","1 day"),
    week:tr("7 天","7 days"),unlimited:tr("永不过期","No expiry"),refresh:tr("新单时清除","Invalidate"),direct:tr("不缓存","No cache")})[k];
  const signalName=k=>({immediate:tr("即时送达","On time"),delayed:tr("延迟 5 分钟","5 min late"),
    absent:tr("未收到","No notice"),direct:tr("不缓存","No cache")})[k];
  const state={};
  const api=createOrderApi(data.api,data.amounts.aggregate,state);
  const latest=createWindowStudy(data.windows,state,createLatestOrder(data.latest,state),data.ledger);
  function parse(q){
    state.page=choose(sections,q.get("page"));
    state.group=choose(groups,q.get("group"),state.page==="plans"?"regular":"matched");
    state.code=choose(["v01","v12"],q.get("code"));
    state.mode=choose(["full","reply"],q.get("mode"));
    const n=Number(q.get("n"));
    state.n=Number.isInteger(n)&&n>0&&n<=data.focus.groups[state.group].length?n:1;
    state.flow=choose(flows,q.get("flow"));
    state.surface=choose(surfaces,q.get("surface"));
    api.parse(q);
    latest.parse(q);
    state.sheet=choose(sheets,q.get("sheet"));
    readOscarCoverage(state,q);
    state.amountRow=state.page==="reads"&&state.surface==="amounts"?oscarAmountRow(data.amounts,state.sheet,q.get("row")):1;
    state.binding=choose(bindings,q.get("binding"),"exchange");
    if(state.sheet==="2"&&state.binding==="different")state.binding="exchange";
    state.contract=choose(contracts,q.get("contract"));
    state.method=choose(methods,q.get("method"),"lean");
    state.aggregate=choose(aggregates,q.get("aggregate"));
    state.rule=choose(policies,q.get("ttl"));
    state.clock=choose(times,q.get("clock"));
    state.notice=choose(notices,q.get("notice"),"delayed");
    state.order=choose(orders,q.get("order"));
    state.relay=choose(relays,q.get("relay"));
    state.write=choose(writes,q.get("write"));
    state.plan=choose(strategies,q.get("plan"),"22");
    state.baseline=choose(baselines,q.get("baseline"));
    state.channel=choose(channels,q.get("channel"));
    state.subset=choose(subsets,q.get("subset"));
    state.inspect=choose(Object.keys(data.truth),q.get("inspect"),"v10");
  }
  parse(initial);
  function params(q){
    if(state.page!=="pair")q.set("page",state.page);
    if(state.page==="pair"||state.page==="plans"){
      q.set("group",state.group);
      if(state.mode!=="full")q.set("mode",state.mode);
    }
    if(state.page==="pair"){
      if(state.code!=="v01")q.set("code",state.code);
      if(state.n!==1)q.set("n",state.n);
    }else if(state.page==="reads"){
      if(state.surface==="service"){q.set("group",state.group);q.set("flow",state.flow);}
      else{
        q.set("surface",state.surface);
        if(state.surface==="api")api.params(q);
        else if(state.surface==="cache")latest.params(q);
        else if(state.surface==="list")q.set("contract",state.contract);
        else if(state.surface==="amounts"){
          if(state.study==="coverage")writeOscarCoverage(state,q);
          else {
            q.set("sheet",state.sheet);q.set("binding",state.binding);
            if(state.amountRow>1)q.set("row",state.amountRow);
          }
        }
        else if(state.surface==="totals")q.set("aggregate",state.aggregate);
        else q.set("method",state.method);
      }
    }else if(state.page==="time"){
      q.set("ttl",state.rule);q.set("clock",state.clock);q.set("notice",state.notice);
    }else if(state.page==="commit"){
      q.set("order",state.order);q.set("write",state.write);q.set("relay",state.relay);
    }else if(state.page==="plans"){
      q.set("plan",state.plan);q.set("inspect",state.inspect);
      if(state.baseline!==baselines[0])q.set("baseline",state.baseline);
    }else if(state.page==="cost"&&state.channel!=="local"){
      q.set("channel",state.channel);
      if(state.subset!=="all")q.set("subset",state.subset);
    }
  }
  const xicon=(key,size=17)=>{
    const path={
      slip:"M5 21V3l3 2 4-2 4 2 3-2v18l-3-2-4 2-4-2-3 2ZM9 10h6m-6 4h4",
      launch:"M6 18 18 6M7 6h11v11", time:"M21 12a9 9 0 1 1-9-9 9 9 0 0 1 9 9M12 6v6l4 2",
      pair:"M9 11a3.5 3.5 0 1 1 .01 0zM2 20v-1c0-7 14-7 14 0v1m1-10a3 3 0 0 0-1-6m1 10c3 0 5 2 5 5",
      cost:"M3 4h18v16H3zM7 9l3 3-3 3m6 0h4",plans:"m3 13 4 4 6-8m-2 6 3 3 8-11",
      commit:"M5 3v11a4 4 0 0 0 4 4h8M5 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm13 12a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM9 8h11m-4-4 4 4-4 4",
      reads:"M4 6c0-4 16-4 16 0S4 10 4 6Zm0 0v12c0 2 6 3.5 10 2.4M4 12c0 2 4 3.4 7 3M20 6v4m-2 3a3 3 0 1 0 0 6 3 3 0 1 0 0-6Zm2 5.5 2 2.5",
      cache:"M4 12a8 8 0 0 1 14-5l2 2m0-5v5h-5M20 12A8 8 0 0 1 6 17l-2-2m0 5v-5h5",
      cart:"M4 7h16l1 14H3L4 7Zm4 3V6a4 4 0 1 1 8 0v4",
      signal:"M2 12h5l3-8 4 16 3-8h5"
    };
    return `<svg width="${size}" height="${size}" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round"><path d="${path[key]}"/></svg>`;
  };
  const button=(key,x,name)=>`<button type="button" data-os="${key}" data-val="${x}" aria-pressed="${state[key]===x}">${name}</button>`;
  const menu=(key,names,title,extra="")=>`<div class="osChoice ${extra}" role="group" aria-label="${title}">${names.map(([x,label])=>button(key,x,label)).join("")}</div>`;
  const groupMenu=()=>menu("group",groups.map(g=>[g,groupName(g)]),tr("配对方法","Pairing"));
  const modeMenu=()=>menu("mode",[["reply",tr("只看金额","Amount only")],["full",tr("核对来源","With origin")]],tr("检查方式","Scoring"));
  const current=()=>data.focus.groups[state.group][state.n-1];
  function receipt(row=current(),mode=state.mode){
    return {...data.focus.reports[row[state.code][mode]],plan_sha256:row.digest};
  }
  const saveButton=()=>`<button data-os="save" class="osAction">${icon('download',15)}${tr("导出报告","Export JSON")}</button>`;
  function pagetitle(){
    return ({
      pair:[tr("同样的金额，查的是谁的订单？","Whose order is behind the amount?"),
        tr("客服先查顾客 A 的最新订单，再为顾客 B 做同样的查询。切换核对方式，看看第二次查询能否通过。","An agent looks up the latest order for A, then B. Check whether the second call passes.")],
      reads:state.surface==="cache"&&state.cacheStudy==="ledger"?[state.ledgerChange==="restore"?tr("金额改回原值，缓存还算新吗？","Same total. Still the latest revision?"):tr("账本变了，缓存还算新吗？","Is the cached order still current?"),
        tr("同一位买家查两次账单。改动两次请求之间的记录，对照回复、实际订单和行版本。","One buyer checks the latest bill twice. Change the ledger between requests and compare the reply, order ID and row revision.")]:
        state.surface==="cache"&&state.cacheStudy==="window"?[tr("还是同一位买家，哪些订单现在可见？","Which orders can the same buyer see now?"),
        tr("买家始终通过登录与授权检查。改变订单的可见截止时间，再查一次最新金额，看看缓存会交出哪一单。","The buyer passes the access check on both requests. Move the last date they can see, then check which order supplied the total.")]:
        state.surface==="cache"?[tr("换了买家，缓存还在用谁的订单？","Whose order survives a cache hit?"),
        tr("先查最新订单，再切换买家或撤回授权。分别调整缓存键和权限检查时点，对照回复、来源与查询次数。","Look up the latest total, then switch buyers or revoke access. Vary the cache key and the timing of the permission check.")]:
        state.surface==="api"?[tr("接口金额来自哪一单？","Which order supplied the API total?"),
        tr("用同一份 926 单账本，检查列表和详情。比较金额、字段来源与渲染后的改写。","Replay 926 invoices. Compare the final JSON with the order read by the serializer, then test a later rewrite.")]:
        state.surface==="amounts"&&state.study==="coverage"?[tr("同价订单，最少查几行能发现错位？","How many rows expose a wrong price source?"),
          tr("926 笔订单共 181 页。5 页各有一对同价订单，另 1 页有两对。逐页重放所有不改变显示内容的同价错位。","Across 926 orders on 181 pages, five pages have one equal-price pair and one has two. We replayed every within-page mix-up that preserves order labels, sequence and totals.")]:
        state.surface==="amounts"?[tr("两单同价，页面能看出金额取错了吗？","Can a correct total come from the wrong order?"),
          tr("在 Oscar 原生订单页，对照从数据库取回的对象和模板实际用来显示金额的对象。","Compare the objects loaded for an Oscar order page with the objects its installed template used to render each total.")]:
        state.surface==="totals"?[tr("只显示总件数，还要取回每行明细吗？","Does an item total need every line?"),
          tr("把求和交给数据库。在同一张订单列表上，分别检查件数算得对不对、应用收到了哪些订单的汇总。","Let the database sum the quantities. Check both the displayed item counts and which orders the application received.")]:
        state.surface==="fields"?[tr("算一笔订单的件数，需要取回几列？","How many columns does an item count need?"),
          tr("同样的顾客、订单和模板。先把同一页的明细查询合并，再只取需要的字段。观察查询次数、读取范围和页面内容如何变化。","Same customers, orders and template. Batch the detail queries, then narrow the selected fields. Compare calls, data and displayed results.")]:
        state.surface==="list"?[tr("允许提前翻页，就必须提前读吗？","May the shop fetch the next page?"),
          tr("用 Django 测试客户端预置登录态，走 Oscar 原生路由、视图和模板。把页面展示和实际取行分别与独立账单核对。","A Django test client with preset sessions loads Oscar’s actual routes, views and template. Verify displayed orders and delivered rows against a separate ledger.")]:
        [tr("页面上的订单号，能证明查对了吗？","Can the number on screen prove the lookup?"),
        tr("有权时只允许取回最新一单，拒绝时不能取单。查看真实查询与缓存分别交给客服函数哪些记录。","Allow one latest order, or none on refusal. Inspect what the query and the cache actually delivered.")],
      time:[tr("新单出现后，缓存何时才会更新？","How long can the last order linger?"),
        tr("用首轮之外 2,581 位顾客的开票间隔回放。发票来自真实交易，查询时刻和通知由实验设定。","Replay the invoice gaps of 2,581 other customers. Invoices are historical. Lookup timing and update notices are controlled.")],
      commit:[tr("缓存刚清过，旧订单怎么又回来了？","How can an old order return after invalidation?"),
        tr("一个线程查单，另一个线程新增订单。改变它们的先后顺序，检查随后两次查询是否读到有效订单。","One thread reads an order while another writes. Change the sequence and check which invoice the next two reads return.")],
      plans:[tr("调整查询顺序，哪些错误能被发现？","Which faults surface on different paths?"),
        tr("对比 14 个本地工具版本。9 个预置错误、3 个正常对照、2 个缺少证据。按版本计数。","Compare 14 local tool variants. Nine have seeded faults, three are correct and two lack evidence. Each version counts once.")],
      cost:state.channel==="stdio"?[tr("跨进程调用工具，还能核对每次查单吗？","Do the checks survive a process boundary?"),
        tr("同一套客服操作先后交给 Python 函数和本机 MCP 子进程。对齐每次回复与服务端记录，分开计算启动、执行和复核耗时。","Replay the same support calls directly and through a local MCP process. Match each reply and server record. Time startup, calls and reconciliation separately.")]:
        [tr("把一次查单接进回归测试，需要多少工作？","What does one integration cost?"),
        tr("在同一台机器上实测。已有查询的适配、搭建商店和执行测试分开计量。","Measured on one machine. See what it takes to adapt an existing lookup, prepare the shop and run the checks.")]
    })[state.page];
  }
  function page(){
    document.title="RowProbeKit · "+tr("订单实测","Retail replay")+" · "+tileName(state.page);
    const [heading,sub]=pagetitle();
    const apiOpen=state.page==="reads"&&state.surface==="api";
    const cacheOpen=state.page==="reads"&&state.surface==="cache";
    const targets=menu("surface",[["service",tr("客服工具","Support tool")],["list",tr("原生列表","Storefront")],["amounts",tr("金额来源","Price source")],["api",tr("订单接口","REST API")],["cache",tr("缓存权限","Cache access")],["fields",tr("明细字段","Line fields")],["totals",tr("订单汇总","Order totals")]],tr("取证场景","Audit target"),"osChannels osSurfaces");
    return `<main class="wrap studio osShop" id="osMain">
      <div class="osIntro"><div><div class="osEyebrow">${xicon("cart",16)} ${tr("客服查单","Order support")} <span>/</span> ${apiOpen||cacheOpen?"Django REST framework":"Django Oscar"} <span>×</span> UCI Online Retail</div>
      <h1 id="osHeadline">${heading}</h1><p>${sub}</p></div>
      <div class="osRelated">
        <a class="osLink" href="project-docs/index.html#orders${cacheOpen?(state.cacheStudy==="ledger"?"-s21":state.cacheStudy==="window"?"-s20":"-s19"):apiOpen?"-s18":""}">${icon("book",16)}${tr("读接入手册",apiOpen||cacheOpen?"Guide (中文)":"Read the guide")} ${xicon("launch",14)}</a>
        ${cacheOpen?`<a class="osCardStudy" href="#view=shop&page=reads&surface=api&endpoint=list&control=equal_swap&check=combined${en?"&lang=en":""}">${tr("回看接口字段来源","Inspect the serializer")} ${xicon("launch",14)}</a>`:
        apiOpen?`<a class="osCardStudy" href="#view=shop&page=reads&surface=amounts&sheet=2&binding=exchange${en?"&lang=en":""}">${tr("对照 Oscar 页面","Compare the Oscar page")} ${xicon("launch",14)}</a>`:
        `<a class="osCardStudy" href="research/trigger_sets/index.html#display${tr("-zh","")}-equal-wrong_display">${tr("核对模板显示的订单","Check the order card")} ${xicon("launch",14)}</a>`}
      </div></div>
      <nav class="osBar" aria-label="${tr('实测内容','Replay sections')}">${sections.map(k=>`<button data-os="page" data-val="${k}" aria-current="${state.page===k?'page':'false'}">${xicon(k)}${tileName(k)}</button>`).join("")}</nav>
      ${state.page==="cost"?menu("channel",[["local",tr("接入与计时","Local integration")],["stdio",tr("跨进程 MCP","MCP over stdio")]],tr("运行方式","Transport"),"osChannels"):""}
      ${state.page==="reads"?(apiOpen?api.tabs(targets,menu):cacheOpen?latest.tabs(targets,menu):state.surface==="amounts"?oscarSourceTabs(targets,menu):targets):""}
      ${({pair:pairPage,reads:({service:readPage,list:listPage,amounts:()=>showOscarSources(data.amounts,state,menu),api:()=>api.page(menu),cache:()=>latest.page(menu),fields:fieldPage,totals:totalPage})[state.surface],time:timePage,commit:commitPage,plans:planPage,cost:state.channel==="stdio"?wirePage:costPage})[state.page]()}
      <div class="osFoot"><div><span>${tr("数据来源","Data")}</span> <a href="https://doi.org/10.24432/C5BW33" target="_blank" rel="noreferrer">Chen, D. · Online Retail</a> <span>·</span> <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">CC BY 4.0</a></div>
      <div>${tr("发票经筛选和重新编号。订单查询在本地执行，错误加入自有适配器。","Filtered, relabelled invoices. Local queries with faults seeded in our own adapter.")}</div></div>
    </main>`;
  }
  function pairPage(){
    const {n,code,group,mode}=state;
    const rows=data.focus.groups[group],row=current(),reading=row[code],report=receipt(row);
    const wrong=reading.source!==row.bills[1][0],equal=row.bills[1][1]===reading.pence;
    const bad=report.verdict==="fail", missed=wrong&&!bad;
    const names=groups.map(g=>[g,groupName(g)]);
    const notice=bad?(equal?tr("金额相同，实际用的是 A 的订单。","Same total, wrong customer."):tr("第二次查单返回了 A 的金额。","The second lookup returned A’s total.")):
      missed?tr("金额吻合，这项检查放过了错单。","The amount check missed a mix-up."):tr("两次查询各自命中正确订单。","Both lookups used the right orders.");
    const desc=wrong?(mode==="reply"?tr("切到“核对来源”，查看 B 的发票编号和实际使用的记录。","Enable origin checks to compare the record used with B’s invoice."):
      tr("缓存只记住“最新一笔”，切换顾客后仍复用了前一次结果。","The cache remembered the rank but ignored the customer change.")):
      tr("缓存按顾客和顺位区分，B 查询时会读取自己的订单。","The cache separates customer and rank, so B gets the right record.");
    const slip=(wanted)=>{
      const buyer=wanted||!wrong?"B":"A",pence=wanted?row.bills[1][1]:reading.pence;
      return `<div class="osSlip ${!wanted&&bad?'osMismatch':''}"><div class="osSlipHead">${xicon("slip",18)}
        <b>${wanted?tr("B 应收到","Expected for B"):tr("B 实际收到","Returned to B")}</b>
        <small>${wanted?tr("独立账单","Ledger"):wrong?tr("命中缓存","Cache hit"):tr("读取订单","New read")}</small></div>
        <div class="osMoney">${pounds(pence)}</div>
        <div class="osOrigin"><span>${tr("记录来源","Origin")}</span>${mode==="reply"?`<small>${tr("未核对","Unchecked")}</small>`:
        `<b><i>${buyer}</i> <code>${esc(wanted?row.bills[1][0]:reading.source)}</code></b>`}</div>
      </div>`;
    };
    const meter=which=>{
      const tests=rows.map(r=>receipt(r,which).verdict==="fail");
      const hits=tests.filter(Boolean).length;
      return `<div class="osMeter"><div><span>${which==="full"?tr("核对订单来源","With origin"):tr("只看回复金额","Amount only")}</span><b>${hits} <small>/ ${rows.length}</small></b></div>
      <div class="osDots" aria-hidden="true">${tests.map((ok,i)=>`<i class="${ok?"osFound":""} ${i===n-1?"osHere":""}"></i>`).join("")}</div></div>`;
    };
    const note=group==="matched"?tr("这 24 对按最新金额相同特意选出。换人对照会保留同一批顾客，只调整配对。","These 24 pairs were selected for equal totals. Rotate partners to keep the customers and change the comparison."):
       group==="rotated"?tr("仍是这 48 位顾客。将右侧顾客前移一位，两笔金额随之不同。","Same 48 customers. Shifting the second column by one gives different invoice amounts."):
       tr("按固定哈希顺序选 128 位顾客，没有先看金额。64 对最新发票恰好都不同额。","128 customers selected in hash order, without looking at totals. All 64 pairs differ here.");
    return `<div class="osTwin">
      <div class="osPanel osDemo">
        <div class="osHead"><h2>${tr("第二次查询","Second lookup")}</h2>${menu("code",[["v01",tr("共用缓存","Shared")],["v12",tr("分开缓存","Isolated")]],tr("实现","Cache policy"))}</div>
        <div class="osRoute"><span><i>A</i><b>${tr("顾客 A","Customer A")}</b> <code>${pounds(row.bills[0][1])}</code></span>${icon("next",16)}<span><i>B</i><b>${tr("顾客 B","Customer B")}</b> <code>${tr("最新一笔","Latest")}</code></span></div>
        <div class="osPaper">${slip(true)}${slip(false)}</div>
        <div class="osView"><span>${icon("eye",15)} ${tr("判定依据","Check against")}</span>${modeMenu()}</div>
        <div class="osVerdict ${bad?'osBad':missed?'osMiss':''}" role="status"><span>${icon(bad?"cross":"ok",15)}</span>
          <div><b>${bad?tr("失败","Fail"):tr("通过","Pass")} · ${notice}</b><p>${desc}</p></div></div>
        <div class="osBottom"><span>${tr("候选两轮","Candidate · two passes")} · ${code} · ${report.summary.after.calls} ${tr("次调用","calls")} · ${reading.selects} SELECT</span>${saveButton()}</div>
      </div>
      <aside class="osPanel osSide"><h2>${tr("换一组顾客","Choose a pair")}</h2>
        ${menu("group",names,tr("选择顾客","Cohort"),"osGroup")}
        <div class="osPager"><b>${tr(`第 ${n} 对`,`Pair ${n}`)} <small>/ ${rows.length}</small></b>
        <span>${[-1,1].map((k,i)=>`<button data-os="move" data-val="${k}" aria-label="${i?tr("下一对","Next pair"):tr("上一对","Previous pair")}">${icon(i?"forward":"back",17)}</button>`).join("")}</span></div>
        <p>${note}</p>
        <div class="osRule"></div><div class="osMiniTitle">${tr("本组检出的错单","Pairs flagged in this group")}</div>${meter("reply")}${meter("full")}
        <div class="osHint">${code==="v12"?tr("分开缓存后，两种检查都没有误报。","Both checks pass with isolated caching."):group==="matched"?
          tr("同额能掩盖记录错配。每格代表一对顾客，深色表示检测到错单。","Equal totals can mask a mix-up. Each tile is one pair. Dark tiles indicate detection."):
          tr("金额一旦不同，直接比对回复也能识别错单。","Different totals make the mix-up visible even without a trace.")}</div>
      </aside>
    </div>`;
  }

  const kpi=(title,value,detail="")=>`<div class="osKpi"><small>${title}</small><strong>${value}</strong>${detail?`<p>${detail}</p>`:""}</div>`;
  function readReceipt(){
    const {group,flow}=state, summary=data.reads, batch=summary.groups[group], row=batch.per_pair[flow];
    return {format:summary.format,protocol:summary.protocol,cohort:group,pairs:batch.pairs,mode:flow,
      sequence:summary.sequence,attempts:2,per_pair:row,verdict:row.gates.combined};
  }
  function readPage(){
    const {group,flow}=state, info=data.reads, batch=info.groups[group], record=batch.per_pair[flow];
    const label={
      mixed:tr("共用缓存","Shared cache"),split:tr("分开缓存","Separate keys"),
      wide:tr("多取一笔","Fetch two"),late:tr("先查后拒","Read then deny"),
      amount:tr("只取金额","Total only"),exact:tr("精确查询","Exact query")
    };
    const note={
      mixed:tr("页面引用 B 当前工单的编号，缓存把 A 的订单交给了业务函数。恢复授权后再次查询，错误仍在。",
        "The ticket displays B’s own number. The cache serves A’s order, even after access returns."),
      split:tr("恢复授权后的查询命中 B 自己的缓存。仅看数据库无法判断这次用了哪条记录。",
        "After access returns, B gets B’s cached order. A database trace alone cannot identify that hit."),
      wide:tr("顾客有权查最新一笔。查询还取回了上一笔，即使代码只用了第一笔，也超出了本例约定。",
        "The previous order was delivered too. The one-order rule applies even if the function discards it."),
      late:tr("拒绝回复符合预期。程序在检查权限之前已拿到订单，应先核对权限再查询。",
        "The refusal is correct, but an order was already read. Check the permission before the lookup."),
      amount:tr("确认取回了一行，查询结果里却没有订单号。金额一致不能代替订单身份。",
        "The database returned a row with no order number. Matching totals cannot identify that row."),
      exact:tr("有权时恰好交付该顾客最新一笔，拒绝时没有取回订单。结果限于本次路径和观察范围。",
        "Each allowed request received the latest order. The refusal read none. This covers the measured path.")
    };
    const cols={reply:tr("回复","Reply"),screen:tr("页面编号","Label"),database:tr("查库","DB"),combined:tr("再看缓存","DB + cache")};
    const text={pass:tr("通过","Pass"),review:tr("复核","Review"),fail:tr("失败","Fail")};
    const verdict=(v,k)=>`<span class="osReadState ${v}"><span class="osSr">${k} </span>${text[v]}</span>`;
    const matrix=flows.map(name=>{
      const v=batch.per_pair[name].gates;
      return `<button class="osReadRow" data-os="flow" data-val="${name}" aria-pressed="${name===flow}">
        <b>${label[name]}</b>${Object.keys(cols).map(key=>verdict(v[key],cols[key])).join("")}</button>`;
    }).join("");
    const sequence=[tr("查询 A","Look up A"),tr("切换到 B","Switch to B"),tr("无权查询 B","B blocked"),tr("恢复后查 B","B restored")];
    const trace=record.steps.map((step,i)=>{
      const per=key=>step[key]/step.calls;
      const facts=[];
      if(per("rows"))facts.push(tr(`数据库交付 ${per("rows")} 行`,`${per("rows")} DB row${per("rows")===1?"":"s"}`));
      if(per("hits"))facts.push(tr("命中缓存","Cache hit"));
      if(per("other"))facts.push(tr(`超范围 ${per("other")} 笔`,`${per("other")} out of scope`));
      if(per("unknown"))facts.push(tr("编号未知","No ID"));
      if(!facts.length)facts.push(tr("未取订单","No order read"));
      return `<li><i aria-hidden="true">${i+1}</i><div><b>${sequence[i]}</b><p>${facts.join(" · ")}</p></div>${verdict(step.gates.combined,cols.combined)}</li>`;
    }).join("");
    const g=record.gates.combined;
    return `<div class="osTwin osReads">
      <section class="osPanel">
        <div class="osHead"><h2>${tr("同一批请求，四种证据","Four checks, same calls")}</h2>${groupMenu()}</div>
        <p class="osReadSub">${tr(`本组 ${batch.pairs} 对顾客的判定完全相同。选择一行查看交付记录。`,
          `All ${batch.pairs} pairs in this group have the same pattern. Choose a row to inspect the deliveries.`)}</p>
        <div class="osReadMatrix" role="group" aria-label="${tr("选择客服实现","Select a service variant")}">
         <div class="osReadRow" aria-hidden="true"><span>${tr("客服实现","Variant")}</span>${Object.values(cols).map(n=>`<span>${n}</span>`).join("")}</div>
         ${matrix}
        </div>
        <p class="osNote">${tr("每列都核对回复。第二列额外看界面显示的编号，第三列改为观察数据库交付的行，最后一列同时观察数据库和缓存。","All checks include the reply. Label adds the number on screen. DB uses delivered rows instead of that label. The last column also checks cache hits.")}</p>
        <div class="osBottom"><span>${tr(`${label[flow]} · ${batch.pairs*record.calls} 次调用 · ${batch.pairs*record.selects} SELECT`,`${label[flow]} · ${batch.pairs*record.calls} calls · ${batch.pairs*record.selects} SELECT`)}</span>
          <button data-os="saveReads" class="osAction">${icon('download',15)}${tr("导出取行报告","Export check")}</button>
        </div>
      </section>
      <aside class="osPanel osSide osReadDetail" aria-live="polite">
        <div class="osHead"><h2>${label[flow]}</h2><span class="osTiny">${tr("每对两轮，按单轮展示","Two runs per pair · one shown")}</span></div>
        <ol>${trace}</ol>
        <div class="osReadOutcome ${g}"><b>${tr("合并核对","Combined check")} · ${text[g]}</b><p>${note[flow]}</p></div>
      </aside>
    </div>
    <section class="osPanel osReadCost">
      <div><div class="osHead"><h2>${tr("加上观察，实际多花多久？","How much does observation add?")}</h2></div>
        <p>${tr(`同额组每种方式执行 ${count(info.calls)} 次调用。交替执行 ${info.rounds} 轮，三组回复完全一致。每轮先计算完整检查与原查询的差值，中位数为 ${info.delta} ms。`,
          `${count(info.calls)} calls per arm on the equal-total group. All replies matched across ${info.rounds} counterbalanced rounds. The median within-round difference between full checks and baseline was ${info.delta} ms.`)}</p>
      </div>
      <div class="osNumbers">${[["plain",tr("原查询","Baseline")],["observe",tr("增加观察","Observe")],["score",tr("观察与判定","Also score")]].map(([key,title])=>kpi(title,info.ms[key]+" <small>ms</small>",tr("批次中位数","Batch median"))).join("")}</div>
    </section>
    <p class="osReadLimit">${tr("仅观察这条受控连接交付的记录和本次缓存的直接读取。未观察其他连接、数据库内部扫描或跨进程缓存。这里的六种实现单列，未加入主实验的版本计分。",
      "Covers rows delivered on the instrumented connection and reads from this cache. Other connections, internal scans and distributed caches are outside scope. These six fixtures are scored separately.")}</p>`;
  }
  function timePage(){
    const t=data.timing, {rule,clock,notice}=state;
    const stats=t.time[rule][clock],lag=t.delay[notice], base=t.records;
    const moment=k=>({invoices:tr("按开票间隔","Invoice gap"),edge:tr("更新前 1 分钟","1 min before"),unchanged:tr("无新单","No change")})[k];
    const reason={invoices:tr("上一笔开票时查一次，下一笔开票时再查。两次之间保留真实间隔。","Query once at each invoice time, preserving the recorded gap."),
      edge:tr("先在新单出现前 1 分钟查，再在新单可见时查。这是一项刻意安排的近距离对照。","Read a minute before the next invoice, then again when it becomes visible. This is a controlled timing test."),
      unchanged:tr("最新一笔已可见，在同一时刻重复查询。两次都应取到同一张发票。","Read the latest invoice twice without an intervening update. Both should use the same record.")}[clock];
    const chart = policies.map(key=>{
      const value=t.time[key][clock];
      return `<button data-os="rule" data-val="${key}" aria-pressed="${key===rule}" class="osStripe">
        <span>${duration(key)}</span><i aria-hidden="true"><i style="width:${100*value.orders/base}%"></i></i><b>${count(value.orders)}</b>
      </button>`;
    }).join("");
    const points=Object.entries(lag.observed).map(([x,y])=>[Number(x),y]);
    const meter=points.map(([min,row])=>`<div class="osMinute"><span>${min?tr(`+${min} 分钟`,`+${min} min`):tr("开票时","At issue")}</span><b>${count(row.orders)}</b><span class="osMeterStick"><i style="height:${100*row.orders/Math.max(1,t.time.minutes15.invoices.orders)}%"></i></span><small>${tr(`同额 ${row.hidden}`,`${row.hidden} tied`)}</small></div>`).join("");
    const explanation=notice==="immediate"?tr("收单时立即清除，旧结果不再复用。这个对照假定通知与订单同时可见。","The cache is invalidated as soon as the new invoice becomes visible."):
      notice==="absent"?tr("未收到通知，只靠 15 分钟过期。第 5 分钟仍有 147 位顾客对应旧单。","Expiry alone leaves 147 stale invoices at minute five."):
      notice==="delayed"?tr("前两次查询都发生在通知之前。第 5 分钟先处理通知再查询，旧单归零。","Two reads precede the update notice. The notice is processed before the read at minute five."):
      tr("每次都直接取最新一笔，作为不使用缓存的对照。","Every lookup goes straight to the ledger.");
    return `<div class="osTwin osTime">
       <div class="osPanel osPad">
        <div class="osHead"><h2>${tr("仍返回旧单的人数","Customers shown an old invoice")}</h2><span class="osTiny">n = ${count(base)}</span></div>
        ${menu("clock",times.map(k=>[k,moment(k)]),tr("查询时刻","Lookup timing"),"osGroup")}
        <p class="osNote">${reason}</p>
        <div class="osChart" role="group" aria-label="${tr("缓存策略","Cache policy")}">${chart}</div>
        <div class="osNumbers" role="status">
         ${kpi(tr("旧单","Stale"),count(stats.orders))}
         ${kpi(tr("金额也变了","Total differs"),count(stats.amounts))}
         ${kpi(tr("金额相同","Same total"),count(stats.hidden))}
        </div>
        <p class="osNote">${rule==="refresh"?tr("使用 7 天缓存。新单可见时同步清掉旧单，另测延迟情况。","A seven-day cache cleared on invoice arrival. Delays are tested separately."):
         tr("按每人最后一次更新计数。两次重复执行只计一次。","One observation per customer’s final update. Repeats count once.")}</p>
       </div>
       <aside class="osPanel osSide osLag">
        <div class="osHead"><h2>${tr("清除通知迟到时","Late update notices")}</h2>${xicon("signal",20)}</div>
        <p>${tr("独立试验。缓存固定保留 15 分钟，按真实开票间隔连续追问，数字是仍拿到旧单的人数。","Separate test with a 15-minute cache and the observed purchase gap. Bars count customers still seeing the previous order.")}</p>
        ${menu("notice",notices.map(k=>[k,signalName(k)]),tr("通知情形","Notice delivery"),"osNotices")}
        <div class="osTimings" role="status">${meter}</div>
        <div class="osHint">${explanation}</div>
        <div class="osMiniLine"><span>${tr("两轮调用","Calls in two passes")}</span><b>${count(lag.calls)}</b></div>
        <div class="osMiniLine"><span>${tr("其中数据库读取","Database SELECTs")}</span><b>${count(lag.selects)}</b></div>
        <p class="osNote">${tr("含 5 个单步和 1 条五步路径。柱高以 162 人为上限。","Includes five single reads and one five-step path. Chart ceiling is 162 customers.")}</p>
       </aside></div>`;
  }
  function commitPage(){
    const {order,write}=state;
    const dataSet=data.commits, variants=dataSet.cases[order], row=variants[write];
    const normal=order==="ordinary", rollback=order==="rollback", lost=order==="missing";
    const bare=write==="direct", guarded=write==="guard", old=!!row.stale, times=row.inserts;
    const orderNames={
      ordinary:tr("先填后提交","Fill first"),overlap:tr("先提交后填","Commit first"),
      rollback:tr("事务回滚","Rollback"),missing:tr("通知丢失","Notice lost")
    };
    const policyNames={evict:tr("只清缓存","Evict only"),guard:tr("回填前核对","Guard fill"),direct:tr("不缓存","No cache")};
    const read=tr("查单线程","Reader"),store=tr("写入线程","Writer");
    const first=[read,tr("读到上一笔订单","Read the original order"),
      normal?tr("此时新订单还没写入。","The new invoice has not been written yet."):
        tr("数据库已返回结果。暂停这次查询，等写入线程完成。","The database has replied. Pause the call until the writer finishes.")];
    const fill=[read,bare?tr("返回已读取的旧单","Return the prior read"):
      row.discarded?tr("丢弃已经失效的回填","Discard the late fill"):tr("把旧单放进缓存","Cache the prior invoice"),
      bare?tr("直接返回，没有写入缓存。","There is no cache write."):
      row.discarded?tr("查询开始时预留的位置已被清除。旧请求仍可返回，不能再把旧值放回去。","Its original slot was removed. The pending read may finish but can no longer populate the cache."):
      guarded?tr("预留的位置仍有效，允许放入。","The reserved slot is still active. Store the value."):
      tr("写入前没有检查这次读取是否还有效。","The cache accepts this value without checking its age.")];
    const change=[store,rollback?tr("插入新单后回滚","Insert, then roll back"):tr("插入并提交新单","Insert and commit"),
      rollback?tr("数据库仍以旧单为准，提交回调没有执行。","The prior order remains correct. No commit callback ran."):
      bare?tr("新单已可查询，这个版本没有缓存需要清理。","The new order is visible. This version never caches invoices."):
      lost?tr("提交成功。实验让通知停在回调里，缓存没有收到。","The commit succeeds. In this test the callback deliberately withholds the notice."):
      normal?tr("通知清除了已写入的旧单。","The update evicts an existing cached value."):
      guarded?tr("通知清除了旧查询预留的位置。","The update retires the slot reserved by the old read."):
        tr("此刻缓存里还没有值，清理操作找不到要删除的条目。","Nothing has been stored yet, so there is no cached entry to remove.")];
    const last=[read,tr("再发起两次新查询","Run two new lookups"),
      old?tr("两次都拿到了旧单。只有金额不同的顾客能靠回复看出异常。","Both return the stale invoice. Amount checks only find orders with changed totals."):
      rollback?tr("两次都查到回滚前的订单，符合当前账单。","Both read the original order, as expected after rollback."):
        tr("两次都来自刚提交的新订单。","Both return the committed order.")];
    const events=normal?[first,fill,change,last]:[first,change,fill,last];
    const label=old?tr("旧单又被复用","Stale value reused"):tr("与实际账单一致","Matches the ledger");
    const compare=w=>`<button class="osCommitChoice" data-os="write" data-val="${w}" aria-pressed="${w===write}">
      <span>${policyNames[w]}</span><b>${count(variants[w].stale)}</b><span>${count(variants[w].selects)}</span></button>`;
    const extra=variants.guard.selects-variants.evict.selects;
    const note=lost?tr("两个缓存版本都收不到通知，也都没有过期时间。回填检查无法自行得知新单已经提交。",
        "Neither cache expires or receives the update. A fill guard alone cannot discover a new order."):
      rollback?tr("网站没有生成新订单，保留缓存避免了多余查询。","The transaction did not add an order. Keeping the cached invoice saved unnecessary reads."):
      normal?tr("旧单已经放入缓存。两种方式收到通知后都能正确清理。","With the old value already present, both cache implementations evict it on time."):
      tr(`核对回填后，两轮合计多做 ${count(extra)} 次 SELECT。每人每轮多查一次，后一次直接复用正确订单。`,
        `Protecting the fill costs ${count(extra)} extra SELECTs over two passes. One extra read per customer and pass supplies the current order for reuse.`);
    return `<div class="osTwin osCommit">
      <section class="osPanel osPad">
      <div class="osHead"><h2>${tr("一次更新的先后顺序","One order change")}</h2><span class="osTiny">Django · on_commit</span></div>
      ${menu("order",orders.map(k=>[k,orderNames[k]]),tr("提交方式","Write scenario"),"osGroup osOrders")}
      <div class="osThread" role="status">
       ${events.map(([actor,title,desc],i)=>`<div class="osEvent ${actor===store?"osWriter":""} ${i===3&&old?"osWrong":""}"><i>${i+1}</i>
       <div><div><b>${title}</b><small>${actor}</small></div><p>${desc}</p></div></div>`).join("")}
      </div>
      <div class="osVerdict ${old?"osBad":""}"><span>${icon(old?"cross":"ok",15)}</span><div><b>${policyNames[write]} · ${label}</b>
        <p>${tr("首次查询已经读取旧单，允许按原结果完成。只评估事务结束后新发起的查询。","The pending read may return its original snapshot. Only queries started after the transaction count here.")}</p>
      </div></div>
      </section>
      <aside class="osPanel osSide">
        <h2>${tr("切换缓存处理方式","Compare cache handling")}</h2>
        <p>${tr("每一行是同样的 2,581 个历史窗口。点击行，查看处理过程。","Each row reuses the same 2,581 historical windows. Select a row to see the event order.")}</p>
        <div class="osCommitChoice osKey"><span>${tr("处理方式","Method")}</span><span>${tr("错单人数","Stale")}</span><span>SELECT</span></div>
        <div role="group" aria-label="${tr("处理方式","Cache handling")}">${writes.map(compare).join("")}</div>
        <div class="osHint">${note}</div>
        <div class="osMiniLine"><span>${tr("同额掩盖的错单人数","Hidden by equal totals")}</span><b>${count(row.hidden)}</b></div>
        <div class="osMiniLine"><span>${tr("两轮订单写入","Two-pass inserts")}</span><b>${count(times)}</b></div>
        <div class="osMiniLine"><span>${tr("缓存收到通知","Cache notices")}</span><b>${count(row.delivered)}</b></div>
        <div class="osMiniLine"><span>${tr("丢弃旧回填","Discarded fills")}</span><b>${count(row.discarded)}</b></div>
        <p class="osNote">${tr("本机两个线程、两个连接，读写顺序由实验固定。人数去重，读写次数含两轮。这里无法估算线上出现概率。","Two local threads and connections, with a forced order. People count once. Database counts include both passes. This does not estimate production frequency.")}</p>
      </aside></div>${outboxPage()}`;
  }

  function outboxPage(){
    const relay=state.relay, row=data.recovery.cases[relay];
    const names={commit:tr("补发一次","Relay once"),retry:tr("中断后重投","Retry"),rollback:tr("订单回滚","Rollback")};
    const note=relay==="rollback"?tr("新订单和待发记录同时回滚，缓存仍有效。没有提交事件，也没有发清理通知。","Both records roll back. The cache remains current and no invalidation is delivered."):
      relay==="retry"?tr("第一次清理后先查到新单，但未确认事件。再次投递会再清一次，结果仍正确，每人又多读了一次订单。","The first delivery clears the old invoice. Before acknowledgement a read repopulates the cache. A retry evicts the new value again, costing one extra read per person."):
      tr("订单和待发事件在一次事务中写入。漏掉即时通知后，再从待发表逐条读取、清理缓存，最后确认处理完成。","Write an event with the order. If the immediate signal is lost, fetch the pending event, invalidate the cache and then acknowledge delivery.");
    return `<section class="osPanel osRelay"><div class="osHead"><h2>${tr("错过即时通知，能补回来吗？","Can a missed notice be recovered?")}</h2>
      ${menu("relay",relays.map(k=>[k,names[k]]),tr("待发事件","Pending events"))}</div>
      <div class="osRecovery" role="status"><div>
      <p class="osNote">${note}</p>
      <div class="osNumbers">${kpi(tr("处理前错单","Stale before"),count(row.before.stale))}
        ${kpi(tr("清理次数","Evictions"),count(row.deliveries))}
        ${kpi(tr("处理后错单","Stale after"),count(row.after.stale))}</div>
      </div><div>
      <div class="osMiniLine"><span>${tr("已确认 / 未处理事件","Acknowledged / pending")}</span><b>${count(row.acks)} / ${row.pending}</b></div>
      <div class="osMiniLine"><span>${tr("订单读取","Invoice SELECTs")}</span><b>${count(row.selects)}</b></div>
      <div class="osMiniLine"><span>${tr("待发表写 / 查 / 删","Outbox writes / reads / deletes")}</span><b>${[row.outbox_sql.inserts,row.outbox_sql.selects,row.outbox_sql.deletes].map(count).join(" / ")}</b></div>
      </div></div>
      <p class="osNote">${tr("单独复测同一批顾客，每个条件各跑一次，预先缓存旧单。只验证当前进程内补发后的结果，补发之前仍可能过期。","Separate run on the same customers with a primed cache, once per condition. Recovery is local to a running process. Stale reads remain possible before delivery.")}</p></section>`;
  }

  function planPage(){
    const {group,plan,mode,inspect}=state;
    const row=data.scores[group][plan], metrics=row.summary[mode];
    const sample=data.focus.groups[group], current=row.versions[inspect], example=current.examples[mode];
    const labels={pass:tr("正常","Correct"),fail:tr("预置错误","Seeded"),review:tr("缺证","Gap")};
    const caption=k=>en?data.truth[k].title_en:data.truth[k].title;
    const verdict=k=>({pass:tr("通过","Pass"),fail:tr("失败","Fail"),review:tr("复核","Review")})[k];
    const choices=Object.entries(data.truth).map(([k,x])=>{
      const actual=row.versions[k][mode];
      const kind=x.kind==="fail"&&actual==="pass"?"miss":actual;
      const reason=kind==="miss"?tr("漏检","Missed"):verdict(actual);
      return `<button data-os="inspect" data-val="${k}" aria-pressed="${inspect===k}" class="osVersion ${kind}" aria-label="${k} · ${esc(caption(k))} · ${reason}"><b>${k}</b><span>${reason}</span></button>`;
    }).join("");
    const follow=data.revisit,trial=follow.regular_pair_1, subset=follow.groups[group].continuous;
    const nextCase=inspect!=="v06"?"":
      `<div class="osFollow"><b>${tr("知道漏检后的单独复测","Separate check after seeing the miss")}</b>
       <p>${tr(`穷举常规组第 1 对的 ${count(trial.unique_paths)} 种顺序，前三步以内没有触发。${count(trial.by_length["4"].paths)} 种四步顺序中只有 ${trial.by_length["4"].v06_full_fail} 种能触发。`,
         `For regular pair 1, none of the ${count(trial.unique_paths)} paths of length one to four failed before step four. Only ${trial.by_length["4"].v06_full_fail} of ${count(trial.by_length["4"].paths)} four-step paths exposed the fault.`)}</p>
        <div class="osPath"><code>${follow.fixed_path.map(esc).join(" → ")}</code></div>
        <p>${tr(`固定这条路径在当前组复测。只看金额发现 ${subset.v06_reply_fail}/${subset.paths} 对，核对来源发现 ${subset.v06_full_fail}/${subset.paths} 对。上面的分数保持原值。`,
          `This path in the chosen cohort flags ${subset.v06_reply_fail}/${subset.paths} by amount and ${subset.v06_full_fail}/${subset.paths} by origin. The original score stays unchanged.`)}</p>
       </div>`;
    const control = state.baseline;
    const versus = menu("baseline",[
      ["authorization",tr("同授权","Same access")],["length",tr("同长度","Same length")],["random",tr("原随机","Sampled")]],
      tr("对照方式","Comparison"),"osControls");
    const controlNote = {
      authorization:tr("随机路径在完全相同的位置放行或拒绝。对照列是这种抽法的数学期望。","Random paths keep each allow or deny in place. The control gives the exact expectation."),
      length:tr("随机路径保留相同的条数和长度，放行或拒绝的位置可以变。对照列为数学期望。","Keep counts and lengths. Access can change. The control gives the exact expectation."),
      random:tr("与原来实际抽出的 64 份等长随机计划对照。两边都是实测均值。","Compare the 64 original length-matched random plans. Both columns show observed means.")
    };
    const speed=Object.entries(data.conditional).map(([key,info])=>{
      const avg=k=>Number(info[k].mean_found).toFixed(2);
      const delta=Number(info.scheduler.mean_found)-Number(info[control].mean_found);
      return `<div class="osVsLine"><span>${key}</span><b>${avg("scheduler")}</b><span>${avg(control)}</span><b class="${delta<0?"osBehind":""}">${delta>0?"+":""}${delta.toFixed(2)}</b></div>`;
    }).join("");
    const mid=data.conditional["44"],exposure=data.conditional["22"];
    const why=control==="authorization"?
      tr(`44 次时，自动计划只在 ${Math.round(64*Number(mid.scheduler.by_version.v05))}/64 种排列里发现 v05。同授权的随机路径平均有 ${(100*Number(mid[control].by_version.v05)).toFixed(2)}% 的机会发现它。恢复查询时，换人这一步很关键。`,
        `At 44 calls the scheduler caught v05 in just ${Math.round(64*Number(mid.scheduler.by_version.v05))}/64 orders. Matched access gives a ${(100*Number(mid[control].by_version.v05)).toFixed(2)}% expected chance. Changing customers after denial matters.`):
      tr(`22 次时，自动计划平均有 ${Number(exposure.scheduler.mean_ff)} 次连续两步获准。对照组为 ${Number(exposure[control].mean_ff).toFixed(2)} 次。让两组拥有同样的读取机会，再看差多少。`,
        `At 22 calls the scheduler has ${Number(exposure.scheduler.mean_ff)} adjacent allowed pairs on average, versus ${Number(exposure[control].mean_ff).toFixed(2)} in this control. Match access to equalize opportunities.`);
    const followUp = ["extended","pinned"].includes(plan);
    const paths = followUp?row.steps.slice(data.scores[group].primary.steps.length):[];
    const info=plan==="reset"?tr("每个位置都重新创建实例。请求次数与首轮相同。","Reset state at every step using the same call positions as the first plan."):
      plan==="primary"?tr("原始计划固定在候选评分之前。每轮共 22 次调用。","First plan fixed before scoring the candidates. 22 calls per pass."):
      plan==="manual"?tr("直接断言方案另选了 6 条连续路径。用相同观测评分时，断言和库的判定一致。","The baseline used six different sequences. Given the same observations, its decisions match the library."):
      plan==="pinned"?tr("知道问题后，保留首轮 22 次，再用 7 次指定两条必测路径。只衡量已知错误能否复现。","After diagnosis, keep the 22 original calls and spend seven on two required paths. This measures known regressions."):
      plan==="extended"?tr("保留首轮 22 次，再由默认算法追加 7 次。与“指定必测”用量相同，均为事后补测。","Keep the original 22 calls and let the scheduler add seven. Same post-hoc budget as the required paths."):
      tr("根据哪些请求字段相同，优先选择可对照的顺序。每轮预算含 8 次单独查询。","Select by request equality, including eight single reads. Follow-up results are separate.");
    const caseText=en?({v01:"One shared cache entry per rank, even when the customer changes.",v02:"A cached amount no longer carries its order alias.",v03:"Always query the requested rank for this customer.",v04:"The two requested ranks are reversed.",v05:"Resume shows the previous panel after a blocked read.",v06:"Revisiting an order moves a rank without moving its record.",v07:"Reuse only the most recent identical request.",v08:"A per-buyer cache ignores which invoice was requested.",v09:"The application returns an amount without a source.",v10:"The cached record is right, but the panel still shows the other customer.",v11:"The latest invoice replaces a request for the previous one.",v12:"Cache both amount and source by customer and rank in this fixed ledger.",v13:"The selected rank survives a customer switch.",v14:"A detail view overwrites the overview when returning to the latest order."})[inspect]:data.truth[inspect].reason;
    return `<div class="osTwin osPlan">
      <section class="osPanel osPad"><div class="osHead"><h2>${tr("按版本核对","Results by version")}</h2>${modeMenu()}</div>
      ${menu("plan",strategies.map(k=>[k,strategyName(k)]),tr("测试顺序","Plan"),"osGroup osPlans")}
      <div class="osNumbers" role="status">
        ${kpi(tr("发现错误","Found"),`${metrics.found.length} <small>/ 9</small>`)}
        ${kpi(tr("正常版本被拦","Good held"),`${metrics.flagged_good.length} <small>/ 3</small>`)}
        ${kpi(tr("识别缺证","Gaps found"),`${metrics.gaps_found.length} <small>/ 2</small>`)}
      </div>
      <p class="osNote">${info}</p>
      ${followUp?`<div class="osAdded">${paths.map(path=>`<code>${path.map(esc).join(" → ")}</code>`).join("")}</div>`:""}
      <div class="osVersions" role="group" aria-label="${tr("选择版本","Select a variant")}">${choices}</div>
      <div class="osCase"><span class="osTiny">${inspect} · ${labels[data.truth[inspect].kind]} / ${tr("实测","Result")} · ${verdict(current[mode])}</span>
      <h3>${esc(caption(inspect))}</h3><p>${esc(caseText)}</p>
      ${example?`<div class="osPath"><b>${tr(`第 ${example.pair} 对`,`Pair ${example.pair}`)}</b> <code>${example.path.map(esc).join(" → ")}</code></div>
      <small>${tr("A、B 代表顾客，1、2 代表最新与上一笔，F 为允许，D 为拒绝。","A/B are customers, 1/2 mean latest/previous. F allows, D denies.")}</small>`:
      `<div class="osPath">${data.truth[inspect].kind==="pass"?tr("这个正常对照通过了本组全部检查。","This control passed all checks in the cohort."):tr("本组没有触发可见差异，仍需保留其他回归路径。","This plan shows no visible difference. Keep other regression paths.")}</div>`}</div>
      ${nextCase}
      ${plan==="pinned"&&inspect==="v13"?`<div class="osFollow"><b>${tr("还剩一次跨顾客切换","One more switch")}</b><div class="osPath"><code>A2F → B1F</code></div>
       <p>${tr("先查 A 的上一单，再查 B 的最新一单。顾客和顺位一起变。点“本地运行”可把这两步加到同一份计划里单独复测，上方仍是 29 次的结果。","Read A’s previous order, then B’s latest. Both the buyer and rank change. Quickstart adds these two calls separately. The score above still covers 29 calls.")}</p></div>`:""}
      </section>
      <aside class="osPanel osSide"><h2>${tr("样本与成本","Cohort and cost")}</h2>${groupMenu()}
       <p>${tr(`${sample.length} 对顾客，单独重复两轮。候选调用不包含参考版本。${group==="rotated"?"这组复用同额组顾客。":""}`,
          `${sample.length} pairs. Two passes. Candidate calls exclude the reference.${group==="rotated"?" The rotated group reuses the matched buyers.":""}`)}</p>
       <div class="osMiniLine"><span>${tr("单版每轮","Per pass")}</span><b>${row.perPass}</b></div>
       <div class="osMiniLine"><span>${tr("14 版总调用","14 variants")}</span><b>${count(row.cost.calls)}</b></div>
       <div class="osMiniLine"><span>${tr("候选实际读取","Candidate SELECTs")}</span><b>${count(row.cost.selects)}</b></div>
       <div class="osMiniLine"><span>${tr("另计参考调用","Reference calls")}</span><b>${count(row.reference.calls)}</b></div>
       <div class="osRule"></div><h3>${tr("给随机计划同样的机会","Give random paths a fair chance")}</h3>
       <p>${tr("单独用常规第 1 对核对来源。重排 64 次，每档重新选路，按发现的错误版本数取均值。","Separate origin check on regular pair 1. Mean faults found over 64 declaration orders, replanning at each budget.")}</p>
       ${versus}
       <div role="status">
        <p class="osNote">${controlNote[control]}</p>
        <div class="osVsLine osVsTitle"><span>${tr("调用","Calls")}</span><span>${tr("自动","Auto")}</span><span>${tr("对照","Control")}</span><span>${tr("差值","Diff.")}</span></div>
        ${speed}
        <div class="osHint">${why}</div>
       </div>
       <p>${tr("从 22 次重新规划到 44 次，14 种排列丢了原有发现。保留路径再追加，64 种都保住了旧发现。","Replanning from 22 to 44 lost a finding in 14 orders. Extending the existing paths kept all prior findings in all 64.")}</p>
      </aside>
    </div>`;
  }

  function summaryLine(label,value){
    return `<div class="osMiniLine"><span>${label}</span><b>${value}</b></div>`;
  }
  function measuredBars(labels,times,selected){
    const limit = Math.max(...Object.values(times).map(Number));
    return `<div class="osBenches">${Object.entries(labels).map(([key,name])=>`<div class="osBench ${key===selected?"osPaired":""}">
      <div><b>${name}</b><strong>${times[key]} <small>ms</small></strong></div>
      <span aria-hidden="true"><i style="width:${100*Number(times[key])/limit}%"></i></span>
      </div>`).join("")}</div>`;
  }
  function listPage(){
    const {pages:a,check_ms,check_delta,code,requests}=data.store;
    const current=state.contract;
    const rows={
      page: [tr("按页显示","Page only"),tr("只读本页","Current only"),tr("每页都要读全，且只允许取回本页订单。页面中的订单、链接、金额、顺序和翻页均与账单一致。","Require the whole current page and nothing else. Orders, links, amounts, ordering and pagination all matched.")],
      latest_only: [tr("打开首页","First page"),tr("只准最新一单","Latest only"),tr("把客服单笔查询的规则用到了列表上。这些顾客都有至少两单，首页理应展示多笔。这里的失败来自规则选错。","A single-order rule was applied to a list. Every customer here has at least two orders. All first pages legitimately include several.")],
      next_required:[tr("按页显示","Page only"),tr("要求再取下一页","Require next"),tr("五个人有第二页。原生列表没有提前读下一页。把可选数据当成必需数据，这五个首页都会被误报。","Five customers have another page. The standard view does not preload it. Requiring optional records flags their five first pages.")],
      next_optional:[tr("按页显示","Page only"),tr("允许预取下一页","Allow next"),tr("本页的每一单仍然必读，下一页可以不取。原生结果没有改变，五个首页全部通过。","Every order on this page is required. The next page is optional. The same five first pages now pass without changing the store.")],
      load_strict:[tr("主动预取","Preload"),tr("只准读首页","First only"),tr("另写的测试流程实际请求第二页。展示目标仍是第一张页面。只准读首页时，多读的下一页会触发范围错误。","Our extra flow fetches page two while displaying page one. A first-page-only policy rejects those extra orders.")],
      load_optional:[tr("主动预取","Preload"),tr("允许预取下一页","Allow next"),tr("相同的两次请求。业务明确允许读取紧邻的下一页时，两页都在范围内。上限里不包括其他顾客的记录。","With the same two requests, explicit permission for the next page covers both pages. Orders of other buyers remain out of scope.")]
    };
    const matrix=contracts.map(key=>{
      const row=a.policies[key];
      return `<button class="osListRow" data-os="contract" data-val="${key}" aria-pressed="${current===key}">
        <b>${rows[key][0]}</b><span>${rows[key][1]}</span><span>${row.pass}</span><span class="${row.fail?"osNo":""}">${row.fail}</span></button>`;
    }).join("");
    const scope=a.policies[current], more=current.startsWith("load_");
    const verdict=scope.fail?tr(`${scope.fail} 项不符合所选规则`,`${scope.fail} outside the selected rule`):tr(`${scope.pass} 项均符合所选规则`,`All ${scope.pass} meet the selected rule`);
    const extra=a.second_page;
    return `<div class="osTwin osLists">
      <section class="osPanel"><div class="osHead"><h2>${tr("一张列表，两种边界","Required and allowed")}</h2>
        <span class="osTiny">${a.customers} ${tr("人","buyers")} · ${a.pages} ${tr("页","pages")} · ${a.orders} ${tr("单","orders")}</span></div>
      <p class="osNote">${tr("选择一行查看判定依据。前四行检查原生列表，后两行另为有第二页的顾客增加一次预取。每项独立跑两轮，按页面或预取流程计一次。","Select a row. The first four check the standard list. The last two add a request for the five customers with a second page. Each page or flow counts once across two passes.")}</p>
      <div class="osListTable" role="group" aria-label="${tr("操作与读取规则","Actions and policies")}">
        <div class="osListRow"><span>${tr("操作","Action")}</span><span>${tr("读取规则","Read rule")}</span><span>${tr("通过","Pass")}</span><span>${tr("不符","Fail")}</span></div>
        ${matrix}
      </div>
      <div class="osReadOutcome ${scope.fail?"fail":""}" role="status"><b>${verdict}</b><p>${rows[current][2]}</p></div>
      <div class="osNumbers">${kpi(more?tr("追加访问","Extra visits"):tr("两轮访问","Requests"),count(more?extra.requests:a.native.requests))}
      ${kpi(more?tr("多取订单","Extra orders"):tr("取回订单","Orders read"),count(more?extra.delivered:a.native.delivered))}
      ${kpi(more?tr("新增 SELECT","Extra SELECTs"):tr("全部 SELECT","All SELECTs"),count(more?extra.selects:a.native.selects))}</div>
      <p class="osNote">${more?tr("只计额外请求第二页的开销。原生列表本身没有这一步。","Only page-two overhead is shown. The native list has no preload."):
        tr("统计原生 181 页两轮的总开销，改规则不会重复取数。未载入商品明细。","Totals for both passes of the 181 pages. Changing rules reuses observations. No line items loaded here.")}</p>
      </section>
      <aside class="osPanel osSide"><div class="osHead"><h2>${tr("检查整页的代价","Full page checks")}</h2>${xicon("time",19)}</div>
      <p>${tr(`另用 15 位顾客、20 页，每批 ${requests} 次访问。六种先后顺序，取批次耗时中位数。`,`Separate run with 15 buyers and 20 pages, ${requests} requests per batch. Medians over all six execution orders.`)}</p>
      ${measuredBars({native:tr("原生请求","Native"),observe:tr("记录实际取行","Observe rows"),checked:tr("再核对 HTML 和范围","Include HTML and scope")},check_ms,"checked")}
      <div class="osHint">${tr(`逐轮用完整检查减去原生请求，中位多用 ${check_delta.median} ms，范围 ${check_delta.min}–${check_delta.max} ms。`,`Paired overhead of full checks over native requests was ${check_delta.median} ms at the median, range ${check_delta.min}–${check_delta.max} ms.`)}</div>
      <div class="osRule"></div><h3>${tr("哪些代码要自己写","What the example supplies")}</h3>
      ${summaryLine(tr("商店、会话与观察","Store, sessions and reads"),code["native.py"]+code["urls.py"]+tr(" 行"," lines"))}
      ${summaryLine(tr("HTML 核对","HTML checks"),code["contents.py"]+tr(" 行"," lines"))}
      <p>${tr("使用测试客户端预置身份。只数非空、非整行注释的代码。上面的计时不含登录、网络和浏览器。","Preset test sessions. Counts exclude blanks and comment-only lines. Timing excludes sign-in, network and browser rendering.")}</p>
      <a class="osReadLink" href="#view=shop&page=reads&surface=fields${en?'&lang=en':''}">${tr("加载明细，检查字段","Inspect line item fields")} ${xicon("launch",13)}</a></aside>
    </div>`;
  }
  function columnReceipt(){
    const {fields,format,needed}=data.store,method=state.method,totals=fields.methods[method];
    const has=key=>Object.values(totals.checks).some(check=>check[key]>0);
    return {format,protocol:fields.protocol,method,pages:fields.pages,attempts:2,required_columns:needed,
      totals,verdict:has("fail")?"fail":has("review")?"review":"pass"};
  }
  function fieldPage(){
    const {fields,columns,needed,field_ms,field_delta,requests}=data.store;
    const method=state.method, row=fields.methods[method];
    const label={original:tr("逐单查询","Per order"),batched:tr("同页批量","Batched"),lean:tr("批量精简","Narrow batch")};
    const slim=method==="lean",base=fields.methods.original;
    const explanation={
      original:tr("模板逐单计算件数。每笔订单都会查询一次明细，默认读取 22 列。","The template sums the quantities on each order. Each order triggers a detail query for 22 columns."),
      batched:tr("一次加载当页订单的全部明细。大幅减少请求次数，仍然把每行 22 列交给应用。","Read the page’s line items together. Fewer queries still deliver all 22 columns per line."),
      lean:tr("明细只取主键、所属订单和件数。前两列供 ORM 关联，最后一列用于求和。","Select the line key, the related order and its quantity. The first two support ORM mapping. Only the last one contributes to the sum.")
    };
    const grid=columns.map(field=>`<i class="${needed.includes(field)?"keep":slim?"drop":"extra"}"></i>`).join("");
    const gap=base.detail_cells-row.detail_cells;
    const lead=slim?tr(`少读 ${count(gap)} 个明细单元格`,`${count(gap)} fewer detail cells`):
       tr(`仍多取 ${row.columns-needed.length} 个字段`,`${row.columns-needed.length} extra columns`);
    const diff=method==="original"?null:field_delta[method];
    return `<div class="osTwin osFields"><section class="osPanel">
      <div class="osHead"><h2>${tr("为了显示件数，应用实际收到什么？","What reaches the application?")}</h2>
       <span class="osTiny">${count(fields.lines)} ${tr("行明细","lines")} · ${count(fields.items)} ${tr("件","items")}</span></div>
      <p class="osNote">${tr(`同一批 ${fields.customers} 位顾客，${fields.orders} 张发票。每种做法请求 ${fields.pages} 页两轮。展示的订单、链接、件数、金额和顺序都一致。`,
        `Same ${fields.customers} buyers and ${fields.orders} invoices. Each method covers ${fields.pages} pages twice. Orders, links, item counts, amounts and sequence all matched.`)}</p>
      ${menu("method",methods.map(k=>[k,label[k]]),tr("明细读取策略","Detail query"),"osGroup osMethods")}
      <div aria-live="polite">
        <div class="osNumbers">${kpi(tr("明细查询","Line queries"),count(row.line_selects))}
        ${kpi(tr("每行列数","Columns"),row.columns)}
        ${kpi(tr("明细单元格","Detail cells"),count(row.detail_cells))}</div>
        <p class="osNote">${explanation[method]}</p>
        <div class="osColumns" aria-hidden="true">${grid}</div>
        <div class="osLegend"><span>${tr("必要列","Required")} · ${needed.length}</span><span class="${slim?"skip":""}">${slim?tr("未读取","Skipped"):tr("额外读取","Extra")} · ${columns.length-needed.length}</span></div>
        <div class="osReadOutcome ${slim?"":"fail"}"><b>${lead}</b>
        <p>${tr(`两轮取回 ${count(row.detail_rows)} 行明细，归属检查通过 ${row.checks.orders.pass} 页。按只显示件数的三列规则，字段检查通过 ${row.checks.columns.pass} 页。`,
        `${count(row.detail_rows)} detail rows in two passes. ${row.checks.orders.pass} pages passed the order check. ${row.checks.columns.pass} passed our three-column rule for item counts.`)}</p></div>
      </div>
      <div class="osHead osColumnSave"><div class="osAdded">${needed.map(k=>`<code>${esc(k)}</code>`).join("")}</div>
      <button data-os="saveColumns" class="osAction">${icon('download',15)}${tr("导出字段报告","Export check")}</button></div>
      <p class="osNote">${tr("单元格按实际行数乘列数计，含空值。它不等于传输字节或敏感值个数。三列是这次任务约定的上限。","Count cells as rows × columns, including nulls. This is neither bytes nor a count of sensitive values. Three columns is the policy for this task.")}</p>
      <a class="osReadLink" href="#view=shop&page=reads&surface=totals&aggregate=sum${en?'&lang=en':''}">${tr("再试试让数据库直接求和","Try grouping in the database")} ${xicon("launch",13)}</a>
      </section>
      <aside class="osPanel osSide"><div class="osHead"><h2>${tr("页面响应成本","Page response cost")}</h2>${xicon("time",19)}</div>
      <p>${tr(`15 位顾客，每批 ${requests} 次页面请求，六轮中位耗时。计时关闭取行观察，在计时后核对响应。`,`15 buyers and ${requests} page requests per batch. Six-round medians with observation off, responses checked afterwards.`)}</p>
      ${measuredBars(label,field_ms,method)}
      <div class="osHint">${diff?tr(`逐轮与原始做法比较，每批节省的中位值为 ${(-Number(diff.median)).toFixed(2)} ms，范围 ${(-Number(diff.max)).toFixed(2)}–${(-Number(diff.min)).toFixed(2)} ms。`,
        `Median paired savings vs. per order were ${(-Number(diff.median)).toFixed(2)} ms per batch, range ${(-Number(diff.max)).toFixed(2)}–${(-Number(diff.min)).toFixed(2)} ms.`):
         tr("这是计时基准，包含 Django 视图、数据库读取和模板。切换到批量方式看同轮差值。","The baseline includes the view, database and template. Choose a batched method to compare paired times.")}</div>
      <div class="osRule"></div><h3>${tr("全部页面的查询次数","Queries across all pages")}</h3>
      ${summaryLine(tr("页面请求","Requests"),count(row.requests))}
      ${summaryLine(tr("全部 SELECT","Total SELECTs"),count(row.selects))}
      ${summaryLine(tr("其中明细 SELECT","Of which line reads"),count(row.line_selects))}
      <p>${tr("明细件数来自原表，行价格等其余值为占位。金额用发票原值。本机对照没有测跨网延迟。","Quantities come from the workbook. Line prices and other details use placeholders. Totals come from the invoices. No network latency measured.")}</p></aside></div>`;
  }

  function totalReceipt(){
    const {rollup,rollup_format}=data.store,method=state.aggregate;
    const totals=rollup.methods[method];
    return {format:rollup_format,protocol:rollup.protocol,method,attempts:2,pages:totals.requests/2,totals,
      verdict:totals.display_fail||totals.scope_fail||totals.wrong_groups?"fail":"pass"};
  }
  function totalPage(){
    const {rollup,fields,rollup_ms,rollup_delta,example_lines,requests}=data.store;
    const {method,totals:r,pages,verdict}=totalReceipt();
    const counting=method==="count",wide=method==="history",bad=verdict==="fail";
    const ex=rollup.example[method],visible=rollup.example.sum.fetched,extra=ex.fetched-visible;
    const units=example_lines.reduce((a,b)=>a+b,0);
    const base=fields.methods.lean,tight=rollup.methods.sum;
    const delta=((1-tight.cells/base.detail_cells)*100).toFixed(1);
    const label={sum:tr("本页求和","Page sum"),count:tr("按行计数","Row count"),history:tr("全部订单求和","Full history")};
    const explanation={
      sum:tr("先分页，再按本页的订单编号累加数量。应用每单只收到一个汇总值和它的订单编号。",
        "Page first, then sum quantities by visible order. The application receives the order key and its total for each order."),
      count:tr(`行数不等于商品件数。${fields.orders-r.wrong_orders} 张发票恰好每行都只有一件，只挑这些发票会漏掉错误。`,
        `Lines and items differ. All quantities happen to be one on ${fields.orders-r.wrong_orders} invoices. Tests limited to those invoices miss the error.`),
      history:tr(`只展示本页，却先读取该顾客全部订单的汇总。两轮多收到 ${count(r.outside)} 条其他页的汇总，各次都在登录顾客自己的订单内。`,
        `All totals for this buyer reach the app before the page is displayed. Two passes returned ${count(r.outside)} extra totals for the respective buyers.`)
    };
    const lead=counting?tr(`${r.wrong_orders} 张发票的商品件数不对`,`${r.wrong_orders} invoices show an incorrect item count`):
      wide?tr(`每页都显示正确，${r.scope_fail} 页取多了`,`Every page looks right. ${r.scope_fail} fetched extra totals.`):
        tr(`${pages} 页的件数和范围全部符合`,`All ${pages} pages passed both checks`);
    const slots=Array.from({length:rollup.example.history.fetched},(_,i)=>`<i class="${i<visible?"in":i<ex.fetched?"over":"off"}"></i>`).join("");
    const wideLabel=extra?tr(`多 ${extra} 单`,`${extra} extra`):tr("仅本页","This page only");
    return `<div class="osTwin osTotals osTotal-${method}"><section class="osPanel">
      <div class="osHead"><h2>${tr("同一笔订单，三种求法","Three ways to count one order")}</h2>
        <span class="osTiny">${tr(`首页 · ${visible} 笔订单`,`First page · ${visible} orders`)}</span></div>
      ${menu("aggregate",aggregates.map(k=>[k,label[k]]),tr("汇总方式","Aggregation"),"osGroup")}
      <div aria-live="polite">
        <div class="osTotalDemo">
          <div class="osEquation"><span>${tr("明细件数","Quantities")}<strong>${example_lines.join(" + ")} = ${units}</strong></span>
            <code>${counting?"COUNT(id)":"SUM(quantity)"}</code>
            <span class="${counting?"warn":""}">${tr("列表显示","Shown")}<strong>${ex.shown} <small>${tr("件","items")}</small></strong></span></div>
          <div class="osGroupCount"><span>${tr(`应用收到 ${ex.fetched} 笔订单的汇总`,`App received ${ex.fetched} order totals`)}</span><b class="${wide?"warn":""}">${wideLabel}</b></div>
          <div class="osGroupSlots" aria-hidden="true">${slots}</div>
        </div>
        <div class="osGroupResults">${tr(`全部 ${fields.customers} 位顾客 · 两轮核对`,`All ${fields.customers} buyers · Two passes`)}</div>
        <div class="osNumbers">
          ${kpi(tr("件数有误","Wrong counts"),count(r.wrong_orders),tr(`共 ${fields.orders} 单`,`of ${fields.orders} orders`))}
          ${kpi(tr("范围不符","Overfetch"),r.scope_fail,tr(`共 ${pages} 页`,`of ${pages} pages`))}
          ${kpi(tr("多取的汇总","Extra totals"),count(r.outside),tr("两轮合计","Two passes"))}
        </div>
        <div class="osReadOutcome ${bad?"fail":""}"><b>${lead}</b><p>${explanation[method]}</p></div>
      </div>
      <div class="osHead osColumnSave"><span class="osNote">${tr("两种错误由本地实验设置。","Both faults are local controls.")}</span>
      <button data-os="saveTotals" class="osAction">${icon('download',15)}${tr("导出汇总报告","Export check")}</button></div>
      </section>
      <aside class="osPanel osSide">
        <div class="osHead"><h2>${tr("相同的查询次数","Same query count")}</h2>${xicon("reads",19)}</div>
        <p>${tr(`两种正确做法都执行了 ${r.line_selects} 次明细查询。看应用收到多少行、每行多少列。`,
          `Both correct methods made ${r.line_selects} item queries. They deliver different amounts of data to Python.`)}</p>
        ${summaryLine(tr("三列明细","Narrow lines"),`${count(base.detail_rows)} × ${base.columns}`)}
        ${summaryLine(tr("本页求和","Page sum"),`${count(tight.groups)} × 2`)}
        <div class="osHint">${tr(`从 ${count(base.detail_cells)} 个单元格减到 ${count(tight.cells)} 个，少 ${delta}%。这里只数传给应用的行和列，未测数据库扫描量和字节数。`,
        `${count(base.detail_cells)} cells fell to ${count(tight.cells)}, down ${delta}%. This measures cells delivered to Python. Database scans and bytes were not measured.`)}</div>
        <div class="osRule"></div><h3>${tr("同批次重新计时","Paired timings")}</h3>
        ${measuredBars({lean:tr("三列明细","Narrow lines"),sum:label.sum},rollup_ms,"sum")}
        <p>${tr(`每批 ${requests} 次访问，各六轮。按同轮求和耗时减去三列耗时，差值中位数为 ${rollup_delta} ms。`,
          `Six rounds of ${requests} requests each. Median paired difference, page sum minus narrow lines, was ${rollup_delta} ms.`)}</p>
        <a class="osReadLink" href="#view=shop&page=reads&surface=fields&method=lean${en?'&lang=en':''}">${tr("回看三列方案","Inspect the three columns")} ${xicon("launch",13)}</a>
      </aside></div>`;
  }

  function wirePage(){
    const {subset}=state,{wire}=data,{ms,percentiles}=wire;
    const totals=subset==="all"?wire.counts:wire.groups[subset];
    const visible=totals.reply_different,added=totals.unseen_in_reply;
    const bars=[
      [tr("只核对工具回复","Reply alone"),visible],
      [tr("再核对实际取回的订单","Include the records read"),totals.other]
    ].map(([label,num],idx)=>`<div class="osBench ${idx?"osPaired":""}">
      <div><b>${label}</b><strong>${count(num)} <small>/ ${count(totals.calls)}</small></strong></div>
      <span aria-hidden="true"><i style="width:${100*num/totals.calls}%"></i></span></div>`).join("");
    const reasons=[
      ["wide",tr("多取了一单","Extra order")],["late",tr("查完才拒绝","Read then deny")],["mixed",tr("同额串单","Equal-total mix-up")]
    ].map(([mode,label])=>{
      const g=subset==="all"?"matched":subset;
      const value=wire.hidden[subset][mode]||0;
      return `<a class="osWireCause" href="#view=shop&page=reads&group=${g}&flow=${mode}${en?'&lang=en':''}">
         <b>${count(value)}</b><span>${label} ${xicon("launch",13)}</span></a>`;
    }).join("");
    const durationBars=["direct","stdio"].map((key,idx)=>`<div class="osBench ${idx?"osPaired":""}">
      <div><b>${idx?"MCP stdio":tr("Python 直调","Direct Python")}</b><strong>${ms[key]} <small>ms</small></strong></div>
      <span aria-hidden="true"><i style="width:${100*Number(ms[key])/Number(ms.stdio)}%"></i></span>
      <small>p50 · ${percentiles[key].p50} ms　p95 · ${percentiles[key].p95} ms</small></div>`).join("");
    return `<div class="osTwin osCost osWire"><section class="osPanel osPad">
      <div class="osHead"><h2>${tr("回复正常，实际读取合规吗？","What a correct reply can hide")}</h2>
        <span class="osTiny">${tr("逐次对照一致","Both transports matched")}</span></div>
      ${menu("subset",subsets.map(k=>[k,k==="all"?tr("全部","All"):groupName(k)]),tr("选择样本","Cohort"),"osGroup osSubsets")}
      <div aria-live="polite">
        <p class="osNote">${tr(`每种方式各执行 ${count(totals.calls)} 次，含两轮和六个本地客服版本。每一步的回复和服务端取证都相同，下面只计一份。`,
          `${count(totals.calls)} calls per transport, two passes across six variants. Replies and server observations agree step by step. Counted once below.`)}</p>
        <div class="osBenches">${bars}</div>
        <div class="osRule"></div>
        <h3>${tr(`多发现的 ${count(added)} 次读取来自哪里？`,`What accounts for the extra ${count(added)} calls?`)}</h3>
        <div class="osWireCauses">${reasons}</div>
        <p class="osNote">${tr(`另有 ${count(totals.unknown)} 次只取回金额，无法确认是哪一单，保留复核。点击原因可看逐步记录。${subset==="all"?"示例采用同额组。":""}`,
          `Another ${count(totals.unknown)} calls fetched only an amount. Their order is unknown and needs review. Select a cause to inspect the steps.${subset==="all"?" Examples use equal totals.":""}`)}</p>
      </div>
      <div class="osHint">${tr("客户端只提交一次性关联号。服务端按预定脚本查单，将读取情况写入临时目录，退出后逐条核对。这里的调用频次取决于预置错误和脚本，不能估算线上发生率。",
        "Only a single-use reference crosses from the client. The server runs a fixed script. A temporary log is checked after shutdown. The script and seeded faults determine these counts, not production traffic.")}</div>
      </section><aside class="osPanel osSide">
        <div class="osHead"><h2>${tr("连续调用要多久","Steady calls")}</h2>${xicon("time",19)}</div>
        <p>${tr(`另测同额组，每种方式每轮 ${count(wire.calls)} 次。粗体为 ${wire.rounds} 轮整批耗时中位数，下方是单次耗时的分位数。`,
          `Separate equal-total benchmark. ${count(wire.calls)} calls per method per round. Batch medians over ${wire.rounds} rounds in bold, single-call percentiles below.`)}</p>
        <div class="osBenches">${durationBars}</div>
        <div class="osRule"></div><h3>${tr("批次外另计","Outside the batch")}</h3>
        <div class="osMiniLine"><span>${tr("子进程启动、建库与列工具","Start, seed and list tools")}</span><b>${wire.ready} s</b></div>
        <div class="osMiniLine"><span>${tr("关闭子进程","Shutdown")}</span><b>${ms.close} ms</b></div>
        <div class="osMiniLine"><span>${tr("逐次复核","Reconciliation")}</span><b>${ms.check} ms</b></div>
        <p>${tr("两边均含服务端观察。MCP 还含 SDK、线程切换、回复校验与写证据。没有网络或模型推理。","Both observe reads. MCP also includes the SDK, thread handoff, reply checks and evidence writes. No network or model inference.")}</p>
        <p class="osNote">MCP SDK ${wire.sdk} · stdio · ${wire.protocol}</p>
      </aside></div>`;
  }

  function costPage(){
    const {batch,mcp,setup}=data.cost, med=batch.summary_ms, single=batch.single_comparison;
    const lines=data.reads.lines;
    const timing=(key)=>Number(med[key].median), ms=x=>Number(x).toFixed(2);
    const bars=[
      ["manual",tr("直接断言","Direct checks")],["library",tr("分别判定两次","Two assessments")],
      ["paired",tr("一次给出两种判定","One combined pass")]
    ].map(([key,title])=>`<div class="osBench ${key==="paired"?"osPaired":""}">
      <div><b>${title}</b><strong>${ms(med[key].median)} <small>ms</small></strong></div>
      <span aria-hidden="true"><i style="width:${100*timing(key)/timing("library")}%"></i></span>
      <small>${tr("范围","Range")} ${ms(med[key].min)} – ${ms(med[key].max)} ms</small></div>`).join("");
    const size=k=>batch.code[k+".py"].nonblank_noncomment;
    const prep=k=>Number(batch.startup_seconds[k]).toFixed(3);
    const items=[
      [tr("接到现成查询","Adapt an existing query"),"adapter"],
      [tr("直接断言","Direct baseline"),"plain"],
      [tr("准备本地商店","Build the shop"),"shop"],
      [tr("从原表整理样本","Prepare the data"),"extract"]
    ].map(([name,key])=>`<div class="osMiniLine"><span>${name} <code>${key}.py</code></span><b>${size(key)} ${tr("行","lines")}</b></div>`).join("");
    const launch=[
      ["create",tr("建立环境","Create venv")],["deps",tr("安装依赖","Install packages")],["run",tr("首次报告","First report")]
    ].map(([k,name])=>`<div><span>${name}</span><b>${ms(setup.stages[k].seconds)} <small>s</small></b></div>`).join("");
    return `<section class="osPanel osInstall">
      <div><div class="osTiny">${tr("备好代码和样本后，首次运行","First run with code and data ready")}</div>
      <strong>${ms(setup.first_result_seconds)} <small>s</small></strong></div>
      <div class="osSetup">${launch}</div>
      <p>${tr("本机新建 Python 3.12 环境，关闭 pip 缓存。单次记录，含下载，不含开发时间和可选 MCP。","One local Python 3.12 install with pip cache disabled. Includes download. Excludes development and optional MCP.")}</p>
    </section><div class="osTwin osCost">
     <section class="osPanel osPad"><div class="osHead"><h2>${tr("同一批查询的运行耗时","Time on the same queries")}</h2><span class="osTiny">${tr("12 轮中位数","12-round medians")}</span></div>
      <p class="osNote">${tr(`每种方式每轮都跑 ${count(batch.calls_per_arm)} 次调用、${count(batch.selects_per_arm)} 次 SELECT。四对顾客，参考实现与 14 个候选，执行顺序轮换。`,
        `Each method ran ${count(batch.calls_per_arm)} calls and ${count(batch.selects_per_arm)} SELECTs per round. Four pairs, a reference and 14 variants. Execution order rotated.`)}</p>
      <div class="osBenches">${bars}</div>
      <div class="osHint">${tr(`合并判定后，比库里分两次检查快 ${((1-timing("paired")/timing("library"))*100).toFixed(1)}%，仍比直接断言多 ${ms(timing("paired")-timing("manual"))} ms。三者结论相同。`,
        `Combining the checks reduced the library median by ${((1-timing("paired")/timing("library"))*100).toFixed(1)}%. It still took ${ms(timing("paired")-timing("manual"))} ms more than the direct check. All three agreed.`)}</div>
      <div class="osRule"></div><h3>${tr("只比对一个候选版本","A single release comparison")}</h3>
      <div class="osNumbers">${kpi(tr("参考与候选调用","Total calls"),single.calls,single.selects+" SELECT")}
        ${kpi(tr("查询与判定","Compare"),ms(single.compare_ms.median)+" <small>ms</small>")}
        ${kpi(tr("另存四个文件","Save 4 files"),ms(single.save_ms.median)+" <small>ms</small>")}</div>
      <p class="osNote">${tr("另测同额组首对、首轮计划与 v10。商店已在内存，未计入启动、网络及人工排查。","Separate measurement on matched pair 1, first plan, v10. In-memory shop ready. Startup, network and investigation time excluded.")}</p></section>
     <aside class="osPanel osSide"><div class="osHead"><h2>${tr("需要写哪些代码","Code to supply")}</h2>${xicon("cost",19)}</div>
       ${items}
       <p>${tr("只数非空、非整行注释的行数。四个文件用途不同。另需业务规则、可信账单和缓存命中时的来源记录。","Excludes blanks and comment-only lines. Each file has a distinct role. Supply policy, trusted invoices and origin evidence on cache hits too.")}</p>
       <div class="osRule"></div><h3>${tr("如果没有可信订单号","Without a trusted ID")}</h3>
       <p class="osNote">${tr(`独立取证实验另写了 SQLite 观察 ${lines["monitor.py"]} 行、缓存与查询接入 ${lines["bridge.py"]} 行、判断 ${lines["score.py"]} 行。它与上面 36 行的方案不同，不能直接相加。`,
         `A separate audit used ${lines["monitor.py"]} lines to watch SQLite, ${lines["bridge.py"]} to connect queries and cache reads, and ${lines["score.py"]} for scoring. These are separate from the 36-line adapter.`)}</p>
       <a class="osReadLink" href="#view=shop&page=reads${en?'&lang=en':''}">${tr("查看取行与开销","Inspect actual reads and cost")} ${xicon("launch",13)}</a>
       <div class="osRule"></div><h3>${tr("本地启动一次","One local startup")}</h3>
       <div class="osMiniLine"><span>${tr("初始化 / 迁移","Boot / migrate")}</span><b>${prep("boot")} s / ${prep("migrate")} s</b></div>
       <div class="osMiniLine"><span>${tr("载入 926 笔订单","Load 926 invoices")}</span><b>${prep("load")} s</b></div>
       <div class="osHint">${tr(`另用 MCP SDK 在进程内跑 ${count(mcp.mcp_calls)} 次工具调用，逐步与 Python 直调对齐。测试没有跨网，也未测线上响应。`,
          `Separately, ${count(mcp.mcp_calls)} in-process MCP SDK calls matched direct Python step by step. No network or production latency measured.`)}</div>
       <p class="osNote">Python ${batch.metadata.python} · Django ${batch.metadata.django} · Oscar ${batch.metadata.oscar} · ${batch.metadata.os} ${batch.metadata.arch}</p>
     </aside></div>`;
  }
  function commands(){
    if(state.page==="reads"&&state.surface==="cache")return latest.commands();
    if(state.page==="reads"&&state.surface==="api")return api.commands();
    const run="PYTHONPATH=src python3 -B -m integrations.";
    const rows=[[tr("准备环境","Set up"),tr("首次安装需要联网。已有项目专用环境可直接激活，在同一个终端执行后面的命令。","Install once with network access, or activate an existing shop environment. Continue in this shell."),
`workdir=$(mktemp -d)
python3.12 -m venv "$workdir/venv"
source "$workdir/venv/bin/activate"
python -m pip install -r integrations/oscar_freshness/requirements.txt`]];
    if(state.page==="pair"||state.page==="plans"){
      const {group,mode,inspect}=state, pair=state.page==="pair";
      const code=pair?state.code:inspect, strategy=pair?"focused":state.plan;
      const view=pair?null:data.scores[group][strategy].versions[code];
      const n=pair?state.n:(view.examples[mode]?.pair||1);
      const status={pass:0,fail:1,review:3}[pair?receipt().verdict:view[mode]];
      const args=`--strategy ${strategy} --group ${group} --pair ${n} --code ${code} --lang ${en?"en":"zh"}${mode==="reply"?" --outputs-only":""}`;
      rows.push([tr("复现选择","Replay selection"),
        tr(`执行 ${group} 组第 ${n} 对，预期退出 ${status}。每次使用新报告目录。`,`Run ${group} pair ${n}. Expect exit ${status}. Use a fresh output folder.`),
        `result=$(mktemp -d)
echo "$result"
${run}oscar_orders ${args} --out "$result"`]);
      if(!pair)rows.push([tr("整批核对","All pairs"),tr("逐份核对保存的整批结果。完成需要一些时间。","Replay this family of plans against saved results. Allow time to finish."),
        run+"oscar_orders."+(Number(strategy)?"plans":["extended","pinned"].includes(strategy)?"regression":"study")+" --check"]);
      if(strategy==="pinned"&&code==="v13")rows.push([tr("补两步","Add two steps"),tr("同时换顾客与顺位，按来源复核。预期退出 1，原 29 次的分数保持不变。","Change buyer and rank together. Check origins and expect exit 1. The 29-call score stays unchanged."),run+"oscar_orders "+args.replace(" --outputs-only","")+" --require-path A2F B1F"]);
      if(!pair)rows.push([tr("对照复算","Controls"),tr("用内存账单复查 64 种排列和两类随机期望。","Check the original 64 orders and both exact controls on the in-memory ledger."),run+"oscar_orders.conditional --check"]);
      if(!pair&&code==="v06")rows.push([tr("追查漏检","Revisit"),tr("独立复测，穷举第一对的短路径，不进入原分数。","Enumerate short paths for regular pair 1 separately. The first score is unchanged."),run+"oscar_orders.revisit --check"]);
    }else if(state.page==="reads"&&state.surface==="amounts"&&state.study==="coverage"){
      rows.push(...oscarCoverageCommands());
    }else if(state.page==="reads"&&state.surface==="amounts"){
      const base="python -IB integrations/oscar_page/amounts/";
      const choice=data.amounts.synthetic.rows.find(r=>String(r.page)===state.sheet&&r.mode===state.binding);
      const exit={pass:0,fail:1,unknown:3}[choice.verdict];
      rows.push([tr("本页核验","Check this page"),tr(`合成对照，预期退出 ${exit}。`,`Synthetic control. Expect exit ${exit}.`),
        base+`run.py --case ${state.sheet} ${state.binding}`]);
      rows.push([tr("全部对照","All controls"),tr("重放 15 组条件，含主动注入的错误。","Replay 15 conditions including injected faults."),base+"run.py --check"]);
      rows.push([tr("整份账本","Frozen ledger"),tr("按预先选定的规则做两轮配对。","Run two paired passes under the selection rule."),base+"ledger_study.py --check"]);
    }else if(state.page==="reads"&&state.surface!=="service"){
      const isFields=state.surface==="fields",isTotals=state.surface==="totals";
      const mod=run+(isFields?"oscar_page.fields":isTotals?"oscar_page.rollup":"oscar_page");
      rows.push([tr("小样本","Demo"),tr("用预置的本地登录态看含第二页的列表，不访问外部系统。","Use preset sessions to open a local history with a second page."),mod+" --demo"],
        [tr("完整核对","Check all"),tr("遍历全部 181 个分页位置并核对归档。一个进程内使用私有内存库。","Revisit all 181 page positions in a private in-memory store and compare with the archive."),mod+" --check"],
        [tr("重新计时","Measure"),tr("15 位顾客，20 页，每批 40 次访问。预热后轮换六种执行顺序。","15 customers, 20 pages, 40 requests per batch. Six method orders after warmup."),mod+" --benchmark"]);
      if(isTotals){
        const cmd=mod+" --case "+state.aggregate, code=totalReceipt().verdict==="pass"?0:1;
        rows[3][1]=tr("三列明细与本页求和交替先后，各六批，每批 40 次 GET。","Six paired rounds of 40 requests, alternating narrow lines and page sums.");
        rows.splice(1,0,[tr("按汇总判定","Test totals"),tr(`逐页核对件数与范围。当前方案预期退出 ${code}。`,`Verify counts and scope per page. Expect exit ${code}.`),cmd],
          [tr("复核下载","Verify export"),tr(`在根目录放入导出的文件。内容一致保留退出码 ${code}，不一致返回 2。`,`Place the download in the source root. A match keeps exit ${code}, otherwise exit 2.`),cmd+" --verify shop-totals-"+state.aggregate+".json"]);
      }else if(isFields){
        const cmd=mod+" --case "+state.method, code={pass:0,review:3,fail:1}[columnReceipt().verdict];
        rows.splice(1,0,[tr("按字段判定","Policy gate"),tr(`全量复测当前方案，预期退出 ${code}。字段超出三列即判失败。`,`Check the current view. Expect exit ${code}. Columns beyond the permitted three fail the gate.`),cmd],
          [tr("复核下载","Verify export"),tr(`把导出的 JSON 放进源码目录。内容相同返回业务码 ${code}，不一致返回 2。`,`Place the exported JSON in the source root. A match keeps exit ${code}. A mismatch exits 2.`),cmd+" --verify shop-columns-"+state.method+".json"]);
      }
    }else if(state.page==="reads"){
      const report=readReceipt(), status={pass:0,fail:1,review:3}[report.verdict];
      const command=run+`oscar_reads --case ${state.flow} --group ${state.group}`;
      rows.push([tr("复现选择","Replay selection"),tr(`重跑 ${report.pairs} 对顾客，预期退出 ${status}。`,`Run ${report.pairs} pairs. Expect exit ${status}.`),command],
        [tr("复核导出","Check export"),tr(`在源码目录放入导出的 JSON。复算一致时按业务判定退出 ${status}，文件不符退出 2。`,`Put the exported JSON in the source directory. A matching replay exits ${status}. A mismatch exits 2.`),command+` --verify shop-reads-${state.group}-${state.flow}.json`],
        [tr("完整复测","Full run"),tr("重新执行所有组，检查汇总数据。","Reproduce all groups and compare the totals."),run+"oscar_reads --check"],
        [tr("实测耗时","Measure"),tr("运行十二轮对照。","Repeat the 12 counterbalanced rounds."),run+"oscar_reads.benchmark"]);
    }else if(state.page==="time"){
      rows.push([tr("过期策略","Expiry"),tr("在本机复算 2,581 位顾客的三个时刻、七种策略。","Replay three lookup timings and seven policies across all 2,581 customers."),run+"oscar_freshness.study --check"],
        [tr("通知延迟","Notices"),tr("复算四种通知条件下的连续追问。","Repeat the follow-up queries under all four delivery conditions."),run+"oscar_freshness.delay --check"]);
    }else if(state.page==="commit"){
      rows.push([tr("小样本","Two cases"),tr("两位顾客，一位两单同额，一位金额不同。程序为所有组合各建独立副本。","Two customers, one with tied totals and one with distinct totals. Each condition gets an isolated copy."),run+"oscar_commits --demo"],
        [tr("整批核对","Full replay"),tr("复算 2,581 位顾客的提交与回滚。仅使用临时内存库。","Replay commits and rollbacks for 2,581 customers in a new memory-only database."),run+"oscar_commits --check"],
        [tr("补发通知","Outbox"),tr("在独立内存库实测事件补发、重试与事务回滚。","Test deferred delivery, retry and rollback in a separate in-memory store."),run+"oscar_commits.outbox --check"]);
    }else if(state.channel==="stdio"){
      rows[0][2]+="\npython -m pip install mcp=="+data.wire.sdk;
      rows.push([tr("两进程演示","Two processes"),tr("使用 POSIX 本地子进程跑同额第一对，直调和 MCP 各 48 次。","Run matched pair 1 via POSIX stdio and direct calls, 48 per transport."),run+"oscar_stdio --demo"],
        [tr("逐次比对","Check every call"),tr("全部配对，每种方式各 5,376 次。退出 0 表示两种方式复现同样的结果，包含预置错误。","All pairs, 5,376 calls per transport. Exit 0 means both reproduced the same outcomes, including seeded faults."),run+"oscar_stdio --check"],
        [tr("重新计时","Measure"),tr("同额组预热一轮，交替先后顺序实测六轮。","Warm up once and measure six counterbalanced rounds for the equal-total group."),run+"oscar_stdio --benchmark"]);
    }else rows.push([tr("计时","Benchmark"),tr("打印本机的 12 轮测量。耗时随硬件与负载变化。","Run 12 rounds locally. Timings vary with hardware and load."),run+"oscar_orders.benchmark --compare-methods --rounds 12"],
      [tr("MCP 对照","MCP check"),tr("需要额外安装 MCP SDK。只在本机进程内传输。","Install the additional SDK. Transport stays in this process."),"python -m pip install mcp==2.1.1\n"+run+"oscar_mcp --check"]);
    return rows;
  }
  function handle(b){
    const {os:key,val:x}=b.dataset;
    if(key==null)return false;
    if(state.page==="reads"&&state.surface==="cache"&&latest.handle(b))return true;
    if(state.page==="reads"&&state.surface==="api"&&api.handle(b))return true;
    if(key==="amountRow")return inspectOscarAmount(b,state,data.amounts);
    if(changeOscarCoverage(b,state))return true;
    if(key==="save"||key==="saveReads"||key==="saveColumns"||key==="saveTotals"){
      const reads=key==="saveReads",columns=key==="saveColumns",totals=key==="saveTotals";
      const url=URL.createObjectURL(new Blob([JSON.stringify(totals?totalReceipt():columns?columnReceipt():reads?readReceipt():receipt(),null,2)+"\n"],{type:"application/json"}));
      const link=document.createElement("a");
      link.href=url;link.download=totals?`shop-totals-${state.aggregate}.json`:columns?`shop-columns-${state.method}.json`:reads?`shop-reads-${state.group}-${state.flow}.json`:`shop-${state.group}-${state.n}-${state.code}-${state.mode}.json`;
      document.body.append(link);link.click();link.remove();
      setTimeout(()=>URL.revokeObjectURL(url),1500);
      return true;
    }
    if(key==="move"){
      const n=data.focus.groups[state.group].length;
      state.n=1+(state.n-1+(x==="-1"?-1:1)+n)%n;
    }else{
      const options={page:sections,surface:surfaces,sheet:sheets,binding:bindings,contract:contracts,method:methods,aggregate:aggregates,flow:flows,group:groups,mode:["reply","full"],code:["v01","v12"],rule:policies,notice:notices,clock:times,order:orders,write:writes,relay:relays,plan:strategies,channel:channels,subset:subsets,baseline:baselines,inspect:Object.keys(data.truth)};
      if(!Object.hasOwn(options,key)||!options[key].includes(x)||state[key]===x)return true;
      if(key==="page"||key==="channel"||key==="surface")pushCurrentRoute();
      if(key==="page"){
        state.group=x==="plans"?"regular":"matched";state.n=1;
      }
      if(key==="group")state.n=1;
      if(key==="sheet"){
        state.amountRow=oscarAmountRow(data.amounts,x,state.amountRow);
        if(x==="2"&&state.binding==="different")state.binding="exchange";
      }
      state[key]=x;
    }
    render(`[data-os="${key}"][data-val="${x}"]`);
    return true;
  }
  return {page, handle, commands, params, parse};
}
