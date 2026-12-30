"use strict";

// This viewer only projects checked fixture data. It never receives live orders.
(() => {
  const prices = allocationEvidence.prices;
  const centers = ["North", "South"];
  const id = key => document.getElementById(key);
  const view = id("view");
  const money = cents => "$" + (cents / 100).toFixed(2);
  const sum = rows => rows.reduce((total, row) => total + row.amount, 0);
  const forCenter = (rows, center) => rows.filter(row => row.target === center);
  const name = center => center === "North" ? t("North", "北区") : t("South", "南区");
  let state, lastHash;
  const t = (en, zh) => state.lang === "zh" ? zh : en;
  const verdict = value => ({pass:t("Pass", "通过"), review:t("Review", "需复核"), fail:t("Fail", "失败")})[value];
  const names = () => ({
    split:t("Six rows", "分成六行"), merge:t("Merge rows", "按区合并"),
    swap:t("Swap shares", "互换比例"), missing:t("Lose IDs", "来源丢失"),
    round:t("Round twice", "分别舍入"), late:t("Late rewrite", "后续改写")
  });
  const select = (key, value, text) =>
    `<button type="button" data-key="${key}" data-choice="${value}" aria-pressed="${state[key] === value}">${text}</button>`;
  const icon = value => {
    const paths = {pass:"M5 10l3.5 3.5L15 6.5", fail:"M7 7l6 6M13 7l-6 6", review:"M10 6v4l2.5 1.5"};
    return `<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10" cy="10" r="8"/><path d="${paths[value]}"/></svg>`;
  };
  function route() {
    const query = new URLSearchParams(location.hash.slice(1));
    const pick = (key, choices, fallback) => choices.includes(query.get(key)) ? query.get(key) : fallback;
    const price = pick("price", Object.keys(prices), "1250");
    const method = pick("case", Object.keys(prices[price].cases), "swap");
    const stage = method === "late" ? pick("stage", ["before","final"], "final") : "final";
    return {lang:pick("lang", ["zh","en"], "en"), case:method, price, stage};
  }

  function move(key, value) {
    if (state[key] === value) return;
    const next = {...state, [key]:value};
    if (key === "case") next.stage = "final";
    if (next.case !== "late") delete next.stage;
    history.pushState(null, "", "#" + new URLSearchParams(next));
    render();
    const control = key === "lang" ? id("language") : view.querySelector(`[data-key="${key}"][data-choice="${value}"]`);
    control.focus({preventScroll:true});
  }

  function summary(result) {
    const wrong = result.checks.centers === "fail";
    switch (state.case) {
      case "split":
        return [t("Six pieces, all correctly assigned.", "拆成六行，六笔分摊都对。"),
          t("The client lists C first and A last. Each line still gives both centers the approved amounts.",
          "客户端倒序列出六笔明细，先列 C 再列 B 和 A。每条来源分给两区的金额都符合约定。")];
      case "merge":
        return [t("Two rows preserve all six shares.", "六笔合成两行，分摊仍然正确。"),
          t("The export keeps one total per center. Each total retains its contributions from A, B and C.",
          "每区只导出一个合计，同时保留 A、B、C 分别贡献了多少。")];
      case "missing":
        return wrong
          ? [t("One cent proves the totals are wrong.", "总额差了一美分，足以判错。"),
             t("North is short one cent and South has one extra. Four shares still lack a verified source.",
             "北区少一美分，南区多一美分。四笔分摊的来源仍然无法确认。")]
          : [t("Four shares have no verified source.", "四笔分摊缺少来源，需要复核。"),
             t("The same swap ran on copies of A and B. The totals match, but the writer cannot bind those copies to the original rows.",
             "客户端对 A、B 的副本互换了比例。两区总额吻合，但无法把副本绑定到原始对象。")];
      case "round":
        return [t("Rounding twice spends an extra cent.", "两边各自四舍五入，多分了一美分。"),
          t("Half of $11.01 is $5.505. Give North $5.51 and send South the $5.50 remainder. Here each gets $5.51.",
          "C 的 11.01 美元平分后各为 5.505 美元。北区取 5.51，南区应拿余下的 5.50。这里两边都拿了 5.51。")];
      case "late":
        return state.stage === "before"
          ? [t("The first check passes too early.", "第一次检查通过了，但出口还会改写。"),
             t("This snapshot precedes a second writer. Switch to the final export to see what the first observer missed.",
             "这里记录的是第二个写入步骤之前的结果。切到最终导出，查看第一次检查遗漏的变化。")]
          : [t("A later writer changes four shares.", "后续写入改错了四笔分摊。"),
             t("The first observer passed a correct merge. A later export hook swapped A and B’s rates.",
             "第一步合并正确，检查通过。后续导出步骤又调换了 A 和 B 的分摊比例。")];
      default:
        return [t("Four of six shares are wrong.", "六笔分摊中，有四笔分错了。"),
          t("North receives 40% of A instead of 60%. B moves the other way. " +
            (wrong ? "North now falls short by one cent." : "Both centers still get the right totals."),
            "北区应拿 A 的 60%，实际只拿到 40%。B 的比例也被调反了。" +
            (wrong ? "这次北区合计少了一美分。" : "两区合计却都正确。"))];
    }
  }

  function bar(rows, title) {
    // Unbound pieces share a single grey segment. Never guess their sources by position or value.
    const pieces = ["A","B",null,"C"].map(source => ({
      source, amount:sum(rows.filter(row => row.source === source))
    })).filter(piece => piece.amount);
    const total = sum(pieces);
    return `<div class="barLabel"><span>${title}</span><strong>${money(total)}</strong></div>
      <div class="bar">${pieces.map(piece => `<div class="segment ${piece.source || "unknown"}" style="flex-grow:${piece.amount}">
        <b>${piece.source || t("Unbound","未知")}</b><span>${money(piece.amount)}</span></div>`).join("")}</div>`;
  }

  function centerPanel(center, approved, output) {
    const plan = forCenter(approved, center);
    const actual = forCenter(output, center);
    const parts = actual.flatMap(row => row.parts);
    const gap = sum(actual) - sum(plan);
    const differences = plan.map(cell => {
      const seen = parts.filter(part => part.source === cell.source);
      if (!seen.length) return `<span class="review">${cell.source} ${t("unknown","未知")}</span>`;
      const diff = sum(seen) - cell.amount;
      const label = diff ? (diff > 0 ? "+" : "−") + money(Math.abs(diff)) : t("unchanged","不变");
      return `<span class="${diff ? "fail" : ""}">${cell.source} ${label}</span>`;
    });
    const status = gap === 0 ? t("Total matches","合计相符")
      : (gap < 0 ? t("Short ","少分 ") : t("Over ","多分 ")) + money(Math.abs(gap));
    return `<section class="center" data-center="${center}">
      <div class="centerTitle"><h2>${name(center)}</h2>
        <span class="${gap ? "fail":"pass"}">${icon(gap ? "fail":"pass")}${status}</span>
      </div>
      ${bar(plan, t("Approved","约定分摊"))}
      ${bar(parts, state.stage === "before" ? t("Before rewrite","改写前") : t("Exported","实际导出"))}
      <div class="differences">${differences.join("")}</div>
    </section>`;
  }

  function workspace(example, result) {
    const [title, detail] = summary(result);
    const status = result.report.verdict;
    const items = [
      [t("Center totals","各区总额"),result.checks.centers],
      [t("Sources per center","各区来源名单"),result.checks.membership],
      [t("Line totals","每行总额"),result.checks.sources],
      [t("Each line’s share","逐笔分摊"),status]
    ];
    return `<article class="workspace">
      <div class="cases" role="group" aria-label="${t("Export policy","导出方式")}">
        ${Object.entries(names()).map(([key,label])=>select("case",key,label)).join("")}
      </div>
      <div class="finding ${status}">
        <div><div class="conclusion"><span id="decision" data-verdict="${status}">${icon(status)}${verdict(status)}</span>
          <h2>${title}</h2></div><p>${detail}</p></div>
        ${state.case === "late" ? `<div class="chooser" role="group" aria-label="${t("Observation point","检查位置")}">${select("stage","before",t("Earlier","改写前"))}${select("stage","final",t("Final","最终导出"))}</div>` : ""}
      </div>
      <div class="centers">${centers.map(c => centerPanel(c, example.expected, result.outputs)).join("")}</div>
      <div class="checks">${items.map(([label,value]) => `<div><span>${label}</span><b class="${value}" data-status="${value}">${icon(value)}${verdict(value)}</b></div>`).join("")}</div>
    </article>`;
  }

  function explanation(example) {
    const quote = example.quote;
    const trials = Object.entries(prices).map(([price, trial]) => {
      const north = rows => sum(forCenter(rows, "North"));
      const expected = north(trial.expected), actual = north(trial.cases.swap.outputs);
      return `<tr ${price === state.price ? 'aria-current="true"' : ""}><th scope="row">${money(price)}</th>
        <td>${money(expected)}</td><td class="${actual === expected ? "" : "fail"}">${money(actual)}</td></tr>`;
    });
    return `<div class="explanation">
      <section><h2>${t("How the quotation adds up","报价是怎么算出来的")}</h2>
        <p>${t("Odoo applies a 20% discount to A, then adds 10% tax on each line.",
          "Odoo 给 A 打八折，再对每条明细分别加收 10% 的税。")}</p>
        <table class="quote"><thead><tr><th>${t("Line","明细")}</th><th>${t("Units × price","数量 × 单价")}</th>
          <th>${t("Net","税前")}</th><th>${t("Tax","税额")}</th><th>${t("Total","含税")}</th></tr></thead>
          <tbody>${quote.lines.map(row => `<tr><th scope="row"><b class="source ${row.source}">${row.source}</b></th>
            <td>${row.quantity} × ${money(row.unit)}</td><td>${money(row.net)}</td><td>${money(row.total - row.net)}</td>
            <td>${money(row.total)}</td></tr>`).join("")}</tbody></table>
        <p>${t("North gets 60% of A, 40% of B and 50% of C. Each share rounds to cents. South receives what is left.",
          "北区应拿 A 的 60%、B 的 40% 和 C 的 50%，分别四舍五入到美分，剩余部分归南区。")}</p>
      </section>
      <section><h2>${t("Why one cent hides the swap","为什么加一美分仍看不出错")}</h2>
        <p>${t("Compare North’s total at all three prices when the client swaps A and B’s rates.",
          "固定互换 A、B 的比例，比较三种单价下北区应得与实得的合计。")}</p>
        <table class="probe"><thead><tr><th>${t("A unit price","A 单价")}</th><th>${t("Approved","约定合计")}</th>
          <th>${t("Swapped","互换后")}</th></tr></thead><tbody>${trials.join("")}</tbody></table>
        <p>${t("At $12.51, A gains two cents after tax. Either split adds one cent to each center. At $12.52, A gains three cents, so the rates decide who gets the extra cent.",
          "单价 12.51 美元时，A 含税多两美分，两种比例都让两区各多一分。涨到 12.52 时共多三分，第三分的去向取决于比例。")}</p>
      </section></div>`;
  }

  function evidence(result) {
    const rows = result.outputs;
    return `<details id="detail"><summary>${t("Inspect the writer’s ","查看写入的 ")}${rows.length}${t(" output rows"," 行记录")}</summary>
      <table class="export"><thead><tr><th>${t("Center","地区")}</th><th>${t("Contributions","来源与分摊金额")}</th>
        <th>${t("Total","合计")}</th></tr></thead><tbody>${rows.map(row=>`<tr><th scope="row">${name(row.target)}</th>
          <td>${row.parts.map(part=>`<span>${part.source || "?"} ${money(part.amount)}</span>`).join(" + ")}</td>
          <td>${money(row.amount)}</td></tr>`).join("")}</tbody></table>
      <p>${t("A question mark means the source could not be bound to an original row. The writer can still show the amount.",
        "问号表示无法绑定到原始行。即使金额可见，也不能用它猜测来源。")}</p></details>`;
  }

  function notes() {
    return `<div class="notes"><div><h2>${t("Replay boundary","回放范围")}</h2>
        <p>${t("An ordinary salesperson read, edited and restored one synthetic draft in each of two fresh databases. We reversed insertion and edit order. Odoo returned the prices. The local client supplied every allocation and deliberate error.",
          "两次独立建库都用普通销售账号读取、改价并恢复同一份合成报价，插入和改价顺序相反。价格来自 Odoo，分摊和故障对照都由本地客户端生成。")}</p>
        <p>${t("The check trusts the observed writer. A later rewrite can escape it. This replay does not test invoices, payments or a production system.",
          "核对依赖观察到的写入步骤，后续改写可能漏过。本例未测试发票、付款或生产系统。")}</p>
      </div><div class="download"><h2>${t("Verify this case","独立核对本例")}</h2>
        <p>${t("The JSON includes the final verdict and any earlier snapshot.","JSON 包含最终判定及已有的早期快照。")}</p>
        <button id="download" type="button">${t("Download JSON","下载 JSON")} ↓</button>
        <code>python3 -ISB integrations/odoo_allocations/audit.py --verify allocation-example.json</code>
      </div></div>`;
  }

  function download() {
    const example = prices[state.price];
    const receipt = {
      format:"rowprobekit/allocation-example-v1", case:state.case, price:state.price,
      quote:example.quote, expected:example.expected, ...example.cases[state.case]
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(receipt,null,2)+"\n"],{type:"application/json"}));
    const link = document.createElement("a");
    link.href = url;
    link.download = "allocation-example.json";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  }

  function render() {
    if (location.hash === lastHash) return;
    lastHash = location.hash;
    state = route();
    const example = prices[state.price], final = example.cases[state.case];
    const result = state.stage === "before" ? final.before : final;
    const open = id("detail")?.open;
    document.documentElement.lang = t("en","zh-CN");
    document.title = t("Cost allocation","费用分摊") + " · RowProbeKit";
    id("home").href = "../../index.html#view=lab&lang=" + state.lang;
    id("snapshots").href = "../odoo_snapshots/index.html#lang=" + state.lang + "&case=mixed";
    id("sales").href = "../odoo_sales/index.html#lang=" + state.lang + "&case=mix&mode=kept&page=1&row=Q01&slot=3";
    id("language").lang = t("zh-CN","en");
    for (const [key,en,zh] of [
      ["snapshots","Compare editions →","比较报价版本 →"],
      ["section","Cost allocation","费用分摊"],["sales","Quotation lines","报价明细"],["language","中文","English"],
      ["guide","Reproduce","复现实验"],["protocol","Protocol","实验协议"],["fixture","Ledger","合成账本"],
      ["observations","Sales reads","报价观测"],["results","Results","判定结果"]
    ]) id(key).textContent = t(en,zh);
    const priceControls = Object.keys(prices).map(price => select("price",price,money(price))).join("");
    view.innerHTML = `<div class="intro">
      <div><div class="kicker">ODOO SALES <span>·</span> ${t("QUOTATION","报价单")} R01</div>
      <h1>${t("Where did the ","这笔 ")}<span>${money(example.quote.total)}</span>${t(" go?"," 怎么分？")}</h1>
      <p>${t("Follow three service lines from one quotation into two cost centers.",
        "同一张报价单的三条服务明细，按不同比例分到两个费用中心。")}</p></div>
      <div class="price"><p id="priceLabel">${t("Change A’s unit price","调整 A 的单价")}</p>
        <div class="chooser" role="group" aria-labelledby="priceLabel">${priceControls}</div></div>
      </div>${workspace(example,result)}${evidence(result)}${explanation(example)}${notes()}`;
    if (open) id("detail").open = true;
    id("announce").textContent = names()[state.case] + " " + money(state.price) + " " + summary(result).join(" ");
  }

  id("language").addEventListener("click", () => move("lang",t("zh","en")));
  view.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (button?.id === "download") download();
    else if (button?.dataset.key) move(button.dataset.key,button.dataset.choice);
  });
  window.addEventListener("popstate",render);
  window.addEventListener("hashchange",render);
  render();
})();
