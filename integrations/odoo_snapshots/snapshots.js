"use strict";

// All decisions come from the independently audited archive. This page works offline.
(() => {
  const {policies, cases} = snapshotEvidence;
  const byId = key => document.getElementById(key);
  const view = byId("view");
  const names = ["A", "B", "C"];
  const money = cents => "$" + (cents / 100).toFixed(2);
  const sum = rows => rows.reduce((total, row) => total + row.amount, 0);
  let state, lastHash;
  const t = (en, zh) => state.lang === "zh" ? zh : en;
  const edition = i => i === 0 ? t("Original","编辑前") : t("Edited","编辑后");
  const label = count => t(count + (count === 1 ? " unit" : " units"), count + " 件");
  const verdict = key => ({
    pass:t("Pass","通过"), review:t("Review","需复核"), fail:t("Hold export","暂停导出")
  })[key];
  const caseNames = () => ({
    before:t("Before","原报价"), mixed:t("Edit after A","读完 A 编辑"),
    balanced:t("Edit after B","读完 B 编辑"), retry:t("Read again","整批重取"),
    reverse:t("Undo after A","读完 A 恢复"), return:t("Undo after B","读完 B 恢复"),
    restored:t("Restored","已恢复")
  });
  const glyph = name => {
    const shapes = {
      arrow:"M4 10h12m-5-5 5 5-5 5", download:"M10 3v10m-4-4 4 4 4-4M4 13v3h12v-3",
      pass:"M4 10l4 4 8-8", fail:"M10 3 2 17h16L10 3zm0 5v3m0 3v.1",
      review:"M10 5v5l3 2M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0Z",
      eye:"M1.5 10s3-6 8.5-6 8.5 6 8.5 6-3 6-8.5 6-8.5-6-8.5-6Z M13 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z",
      blind:"M3 3l14 14M8 4.3c.6-.2 1.3-.3 2-.3 5.5 0 8.5 6 8.5 6s-.8 1.6-2.4 3.2M4.2 6.3A15 15 0 0 0 1.5 10s3 6 8.5 6c1.4 0 2.5-.3 3.5-.8M7 9.5a3 3 0 0 0 3.5 3.5",
      open:"m5 8 5 5 5-5"
    };
    return `<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${shapes[name]}"/></svg>`;
  };

  function route() {
    const params = new URLSearchParams(location.hash.slice(1));
    const pick = (key, choices, fallback) => choices.includes(params.get(key)) ? params.get(key) : fallback;
    return {
      lang:pick("lang",["zh","en"],"en"),
      case:pick("case",Object.keys(cases),"mixed"),
      policy:pick("policy",Object.keys(policies),"either"),
      hide:pick("hide",Object.keys(cases.mixed.reports.either),"none")
    };
  }

  function move(change, focusId) {
    const next = {...state,...change};
    if (Object.keys(next).every(k => next[k] === state[k])) return;
    history.pushState(null, "", "#" + new URLSearchParams(next));
    render();
    byId(focusId).focus({preventScroll:true});
  }

  function matches(facts, approved) {
    return facts && Object.keys(approved).every(k => facts[k] === approved[k]);
  }

  function writer() {
    const outputs = JSON.parse(JSON.stringify(cases[state.case].outputs));
    for (const row of outputs) {
      for (const part of row.parts) {
        if (state.hide.includes(part.source)) part.facts = null;
      }
    }
    return outputs;
  }

  function intro(item) {
    const shares = item.allocation.pairs.filter(x => x === "match").length;
    return `<section class="intro">
      <div><div class="eyebrow">ODOO 18 SALES <span>/</span> ${t("QUOTATION","报价单")} R01</div>
        <h1>${t("Four units quoted. <em>Five exported?</em>","两版报价都是 4 件，<em>怎么导出了 5 件？</em>")}</h1>
        <p>${t("Each edition lists four units. Choose where the client pauses for a single edit to all three lines.",
          "销售员一次改完三行。换个分页位置，看看客户端把哪些明细拼在了一起。")}</p>
      </div>
      <div class="amount"><span>${t("Incl. tax","含税合计")}</span>
        <strong>${money(sum(item.outputs))}</strong>
        <span>${glyph("pass")}${t(`${shares} of 6 shares match`,`${shares} 笔分摊全部相符`)}</span>
      </div>
    </section>`;
  }

  function tabs() {
    return `<div class="tabs" role="group" aria-label="${t("Reading schedule","读取顺序")}">
      ${Object.entries(caseNames()).map(([key,name]) => {
        const marks = cases[key].outputs[0].parts.map(p =>
          `<i class="${matches(p.facts,policies.either[0].facts[p.source]) ? "old" : "new"}"></i>`
        ).join("");
        return `<button id="case-${key}" type="button" data-case="${key}" aria-pressed="${key === state.case}">
          <span class="strips" aria-hidden="true">${marks}</span>${name}</button>`;
      }).join("")}
    </div>`;
  }

  function schedule(item) {
    if (item.reads.length === 1) {
      return state.case === "retry" ? t("Read all three lines together after the edit","编辑后，一次重取 A、B、C") :
        state.case === "restored" ? t("Read all three lines after the undo","恢复后，一次读取 A、B、C") :
        t("Read all three lines before the edit","编辑前，一次读取 A、B、C");
    }
    const split = ["mixed","reverse"].includes(state.case) ? 1 : 2;
    const undo = ["reverse","return"].includes(state.case);
    const read = group => t("Read " + group.join(" + "), "读 " + group.join("、"));
    return `${read(names.slice(0,split))} ${glyph("arrow")} <b>${undo ? t("Undo edit","恢复原价和数量") : t("Save all lines","保存整单")}</b> ${glyph("arrow")} ${read(names.slice(split))}`;
  }

  function terms(facts) {
    const rate = facts.discount_pct;
    return `<strong>${facts.quantity} <small>×</small> ${money(facts.unit_cents)}</strong>
      <span>${rate ? t(rate + "% off","优惠 " + rate + "%") : t("List price","无折扣")}</span>`;
  }

  function table(item, parts) {
    const editions = policies[state.policy];
    const body = parts.map(part => {
      const selected = editions.findIndex(plan => matches(part.facts,plan.facts[part.source]));
      const options = editions.map(({facts},i) =>
        `<td><div class="terms ${i ? "new" : "old"} ${i === selected ? "chosen" : ""}">
          ${terms(facts[part.source])}${i === selected ? glyph("pass") : ""}</div></td>`
      ).join("");
      const result = selected < 0 ? `<div class="unknown">? <span>${t("Unknown","未知")}</span></div>` :
        `<div class="${selected ? "new" : "old"}"><strong>${label(part.facts.quantity)}</strong><span>${edition(selected)}</span></div>`;
      return `<tr data-source="${part.source}"><th scope="row"><b>${part.source}</b></th>${options}
        <td class="delivered" data-edition="${selected}">${result}</td></tr>`;
    }).join("");
    return `<section class="comparison" aria-labelledby="path"><h2 id="path">${schedule(item)}</h2>
      <table class="matrix"><thead><tr><th scope="col">${t("Line","明细")}</th>
      ${editions.map(({active},i)=>`<th scope="col" class="${i ? "new" : "old"}">
        <span class="dot"></span>${edition(i)} ${active ? "" : `<small>${t("withdrawn","已撤回")}</small>`}</th>`).join("")}
        <th scope="col">${t("Export","导出")}</th></tr></thead>
      <tbody>${body}</tbody>
      <tfoot><tr><th scope="row">${t("Total","合计")}</th>
        ${editions.map(({facts})=>`<td>${label(Object.values(facts).reduce((n,f)=>n+f.quantity,0))}</td>`).join("")}
        <td id="count" class="${state.hide === "none" && item.units !== 4 ? "off" : ""}">${state.hide === "none" ? label(item.units) : t("Unknown","未知")}</td>
      </tr></tfoot></table>
      <p class="hint">${t("Highlighted terms match the writer’s quantity, price and discount. A match alone does not prove approval.",
        "色块标出与导出记录的数量、单价和折扣一致的条款。条款相符还需核对该版本是否有效。")}</p>
    </section>`;
  }

  function finding(report) {
    const other = report.candidates.map(c => c.conflict && names[c.conflict[1]]);
    if (report.reason === "NO_COMMON_SNAPSHOT") return [
      state.hide === "none" && cases[state.case].units === 4
        ? t("The count still matches.","件数也对，条款却对不上")
        : t("No single edition fits.","找不到相符的完整版本"),
      t(`Line ${other[0]} rules out the original. Line ${other[1]} rules out the edit. Read all three lines together and rebuild the export.`,
        `${other[0]} 行不符合编辑前的报价，${other[1]} 行不符合编辑后的报价。应整批重取，再重新分摊。`)
    ];
    if (report.reason === "NO_ACTIVE_MATCH") return [
      t("The original was withdrawn.","原报价已撤回"),
      t(`Line ${other[1]} contradicts the only active edition. Confirm approval before rebuilding the export.`,
        `只有编辑后的版本有效，${other[1]} 行却仍是旧条款。核实批准范围后再整批导出。`)
    ];
    if (report.verdict === "review") return [
      t("The evidence is incomplete.","缺少判断所需的字段"),
      t(`Missing terms for ${state.hide.split("").join(", ")}. Check the original writer trace. A later read cannot prove what it used.`,
        `${state.hide.split("").join("、")} 行缺少写入时的条款。需要核对原始记录，不能用事后重读补证。`)
    ];
    return [
      report.eligible[0] === 0 ? t("All three match the original.","三行都符合原报价") : t("All three match the edit.","三行都符合编辑后的报价"),
      state.case === "restored"
        ? t("Restoring the terms reproduces the original content. These fields cannot identify the transaction.",
          "恢复操作让内容与编辑前完全相同。凭这些字段无法分辨是哪一次读取。")
        : t("One active edition covers every line and all six shares. This checks the observed batch only.",
          "同一有效版本能解释三行条款和六笔分摊。结论仅覆盖这一批导出。")
    ];
  }

  function decision(report) {
    const [headline,reason] = finding(report);
    const retry = state.case !== "retry" || state.hide !== "none";
    const choice = (key, label) => `<button id="policy-${key}" data-policy="${key}" aria-pressed="${state.policy === key}">${label}</button>`;
    const shown = names.map(source => {
      const visible = !state.hide.includes(source);
      return `<button id="toggle-${source}" data-source="${source}" aria-pressed="${visible}"
        aria-label="${t("Keep terms for ","保留条款 ")+source}">${glyph(visible ? "eye" : "blind")}${source}</button>`;
    }).join("");
    return `<aside aria-labelledby="result">
      <div class="finding ${report.verdict}">
        <div class="status"><span id="decision" data-verdict="${report.verdict}">${glyph(report.verdict)} ${verdict(report.verdict)}</span>
          <span id="eligible">${t(report.eligible.length === 1 ? "1 edition left" : `${report.eligible.length} editions left`,`${report.eligible.length} 个候选版本`)}</span>
        </div>
        <h2 id="result">${headline}</h2><p>${reason}</p>
      </div>
      <div class="options">
        <div id="scopeLabel">${t("Approved at export","导出时允许的版本")}</div>
        <div class="policies" role="group" aria-labelledby="scopeLabel">${choice("either",t("Either edition","任一整版"))}${choice("edited",t("Edited only","仅编辑后"))}</div>
        <div class="visibility"><span id="keepLabel">${t("Show terms","显示条款")}</span>
          <div role="group" aria-labelledby="keepLabel">${shown}</div></div>
        <button id="compare">${retry ? t("Compare a complete retry","对照整批重取") : t("Compare the mixed pages","对照跨页导出")} ${glyph("arrow")}</button>
      </div>
    </aside>`;
  }

  function details(item, report) {
    const rows = names.map((source,i) => {
      const shares = item.outputs.map(row => row.parts[i]);
      return `<tr><th scope="row">${source}</th>${shares.map(x=>`<td>${money(x.amount)}</td>`).join("")}<td>${money(sum(shares))}</td></tr>`;
    }).join("");
    const trace = item.reads.map(i=>"#"+i).join(" + ");
    const supported = report.eligible.map(edition).join(t(" or "," 或 ")) || t("None","无");
    return `<details id="details">
      <summary><span>${glyph("open")}${t("Inspect all six shares","查看六笔分摊")}</span>
        <span>${t("North","北区")} ${money(item.outputs[0].amount)} <i></i> ${t("South","南区")} ${money(item.outputs[1].amount)}</span></summary>
      <div class="columns">
        <table class="shares"><thead><tr><th>${t("Line","明细")}</th><th>${t("North","北区")}</th><th>${t("South","南区")}</th><th>${t("Gross","含税")}</th></tr></thead>
        <tbody>${rows}</tbody><tfoot><tr><th>${t("Total","合计")}</th>
        ${item.outputs.map(row => `<td>${money(row.amount)}</td>`).join("")}<td>${money(sum(item.outputs))}</td></tr></tfoot></table>
        <div class="trace"><h3>${t("Possible active editions","尚未排除的有效版本")} · ${supported}</h3>
          <p>${t("North receives 60% of A, 40% of B and 50% of C after tax, rounded to cents. South receives the remainder. Every schedule preserves these amounts.",
            "含税金额按 A 的 60%、B 的 40%、C 的 50% 分给北区，四舍五入到美分。余数归南区。这些金额在七种读法下完全相同。")}</p>
          <p>${t("Trace positions, counting from zero","读取位置，从 0 开始")} <a href="observations.json">${trace}</a></p>
          <code id="reason">${report.reason}</code>
        </div>
      </div>
    </details>`;
  }

  function notes() {
    return `<div class="columns notes"><section><h2>${t("Why the pages disagree","两页为什么对不上")}</h2>
      <p>${t("We repeated the same synthetic edit in two fresh Odoo Sales databases with opposite insertion orders. Odoo returned the correct lines each time. The client combined pages read on opposite sides of a save.",
        "两次独立建库按相反顺序录入同一份合成报价。Odoo 返回的两版报价都是 4 件。两次分页读取之间发生一次保存，客户端才把不同版本的明细拼在了一起。")}</p>
      <p>${t("Reading all three lines again is a separate observation. It cannot fill earlier gaps or guarantee consistency with another request.",
        "整批重取是一次独立观测，不能补回早先缺失的证据，也不保证与另一次请求一致。")}</p>
      </section><section><h2>${t("Recheck this export","复核当前导出")}</h2>
      <p>${t("Save both example files in the project root. Run this command there with Python 3.11 or newer.",
        "将当前选择的两个合成文件下载到项目根目录。使用 Python 3.11 或更新版本在该目录运行。")}</p>
      <div class="downloads"><button id="policy" data-download="policy">${glyph("download")} policy.json</button>
      <button id="writer" data-download="writer">${glyph("download")} writer.json</button></div>
      <code>python3 -ISB run.py snapshots policy.json writer.json</code></section></div>`;
  }

  function download(kind) {
    const data = kind === "policy" ? {format:"rowprobekit/snapshot-policy-v1",snapshots:policies[state.policy]}
      : {format:"rowprobekit/snapshot-output-v1",outputs:writer()};
    const url = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)+"\n"],{type:"application/json"}));
    const link = document.createElement("a");
    link.href = url;
    link.download = kind + ".json";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  }

  function render() {
    if (lastHash === location.hash) return;
    lastHash = location.hash;
    state = route();
    const item = cases[state.case];
    const report = item.reports[state.policy][state.hide];
    const open = byId("details")?.open;
    document.documentElement.lang = t("en","zh-CN");
    document.title = t("Quotation snapshots","报价版本") + " · RowProbeKit";
    byId("language").lang = t("zh-CN","en");
    byId("home").href = "../../index.html#view=lab&lang=" + state.lang;
    byId("prior").href = "../odoo_allocations/index.html#lang=" + state.lang + "&case=swap";
    byId("sales").href = "../odoo_sales/index.html#lang=" + state.lang + "&case=mix&mode=kept&page=1&row=Q01&slot=3";
    for (const [id,en,zh] of [
      ["section","Quotation snapshots","报价版本"],["prior","Cost allocation","费用分摊"],["language","中文","English"],
      ["sales","Quotation lines","报价明细"],["guide","Reproduce","复现实验"],["protocol","Protocol","实验协议"],
      ["fixture","Ledger","合成账本"],["observations","Sales reads","报价观测"],["results","Results","判定结果"]
    ]) byId(id).textContent = t(en,zh);
    view.innerHTML = `${intro(item)}<article>${tabs()}<div class="board">${table(item,writer()[0].parts)}${decision(report)}</div></article>
      ${details(item,report)}${notes()}`;
    if (open) byId("details").open = true;
    byId("announce").textContent = [caseNames()[state.case],verdict(report.verdict),...finding(report)].join(" ");
  }

  byId("language").addEventListener("click",()=>move({lang:t("zh","en")},"language"));
  view.addEventListener("click",event=>{
    const button = event.target.closest("button");
    if (!button) return;
    const {id,dataset:d} = button;
    if (d.case) move({case:d.case},id);
    else if (d.policy) move({policy:d.policy},id);
    else if (d.source) {
      const hide = names.filter(k => state.hide.includes(k) !== (k === d.source)).join("") || "none";
      move({hide},id);
    } else if (id === "compare") {
      const name = state.case === "retry" && state.hide === "none" ? "mixed" : "retry";
      move({case:name,hide:"none"},id);
    } else if (d.download) download(d.download);
  });
  window.addEventListener("popstate",render);
  window.addEventListener("hashchange",render);
  render();
})();
