"use strict";

// No network or ERP connection. All data is the immutable, independently checked replay.
(() => {
  const {pages, inventory, cases} = salesEvidence;
  const byId = id => document.getElementById(id);
  const money = cents => `$${(cents / 100).toFixed(2)}`;
  const view = byId("view");
  let state, renderedHash;
  const t = (en, zh) => state.lang === "zh" ? zh : en;

  function readRoute() {
    const query = new URLSearchParams(location.hash.slice(1));
    const pick = (key, options, fallback) => options.includes(query.get(key)) ? query.get(key) : fallback;
    const lang = pick("lang", ["zh", "en"], "en");
    const method = pick("case", Object.keys(cases), "swap");
    const mode = method === "native" ? "kept" : pick("mode", ["kept", "scalar"], "kept");
    const match = pages.findIndex(group => group.includes(query.get("row")));
    const page = pick("page", ["1", "2", "3", "4"], String(match >= 0 ? match + 1 : 1));
    const choices = pages[Number(page)-1];
    const row = pick("row", choices, choices[0] || "");
    const slot = pick("slot", ["1", "3"], "1");
    return {lang, case: method, mode, page, row, slot};
  }

  function move(key, value) {
    const next = {...state, [key]: value};
    if (key === "page") next.row = pages[Number(value)-1][0] || "";
    if (key === "case" && value === "native") next.mode = "kept";
    const suffix = new URLSearchParams(next).toString();
    if (location.hash.slice(1) === suffix) return;
    history.pushState(null, "", "#" + suffix);
    render();
    const control = view.querySelector(`[data-key="${key}"][data-choice="${value}"]`);
    if (control) control.focus({preventScroll: true});
    if (key === "case" && matchMedia("(max-width: 705px)").matches) byId("small-case")?.focus({preventScroll: true});
    if (key === "lang") byId("language").focus({preventScroll: true});
  }

  const option = (key, choice, text, detail="") =>
    `<button type="button" data-key="${key}" data-choice="${choice}" aria-pressed="${state[key] === choice}" ${detail}>${text}</button>`;
  const status = verdict => ({pass:t("Pass","通过"), fail:t("Fail","失败"), review:t("Review","需复核")})[verdict];
  const marker = verdict => `<span class="mark ${verdict}">${status(verdict)}</span>`;
  const names = () => ({
    native:t("Odoo total","Odoo 原始总额"), sum:t("Sum own lines","按本单重算"),
    swap:t("Swap equal totals","整单等额互换"), mix:t("Swap line 3","只换第 3 行"),
    unequal:t("Swap unequal totals","整单异额互换")
  });
  function describe() {
    return {
      native:t("Read amount_total directly from each original sale.order result.", "直接读取每张 sale.order 报价单的 amount_total。"),
      sum:t("Add each quotation’s three line totals in the local client.", "本地客户端汇总各自报价单的 3 条明细。"),
      swap:t("The client exchanges all three lines of the first two quotations on each page. Both totals stay unchanged.",
        "本地客户端互换每页前两张报价单的全部明细。两张单的总额都没有变化。"),
      mix:t("The client swaps only the matching third lines of each equal pair.",
        "本地客户端只互换每对同额报价的第 3 条明细。这条明细在两张单上的金额相同。"),
      unequal:t("The client exchanges all lines of the first and third quotations on each page. Their prices differ.",
        "本地客户端互换每页第 1、3 张报价单的全部明细。两张单的总额不同。")
    }[state.case];
  }

  function controls() {
    const labels = names(), native = state.case === "native";
    const group = t("Calculation", "计算方式");
    return `<div class="switches">
      <div class="methods" role="group" aria-label="${group}">
        ${Object.entries(labels).map(([key, label]) => option("case",key,label)).join("")}
      </div>
      <label class="small-method">${group}
        <select id="small-case">${Object.entries(labels).map(([key, label]) =>
          `<option value="${key}" ${key === state.case ? "selected" : ""}>${label}</option>`).join("")}</select>
      </label>
      <div class="settings">
        <p><b>${native ? t("Native RPC","原生读取") : t("Local control","本地对照")}</b>${describe()}</p>
        ${native ? "" : `<div class="seg" role="group" aria-label="${t("Source evidence","来源证据")}">
          ${option("mode","kept",t("Keep line IDs","保留明细标识"))}${option("mode","scalar",t("Total only","只留总额"))}
        </div>`}
      </div>
    </div>`;
  }

  function listPane(test, group) {
    const counts = test.totals[state.mode];
    return `<section class="list" aria-labelledby="listTitle">
      <div class="heading"><h2 id="listTitle">${t("Quotations","报价单")}</h2>
        <nav aria-label="${t("Page","页码")}">${pages.map((_,i) =>
          option("page",String(i+1),String(i+1),`aria-label="${t("Page","第 ")} ${i+1}${t(""," 页")}"`)).join("")}</nav>
      </div>
      <p class="meta">offset ${(Number(state.page)-1)*4} · limit 4 · ${group.length} ${t("returned","条返回记录")}</p>
      ${group.length ? `<div class="listhead"><span>${t("Quote","报价")}</span><span>${t("Shown","显示总额")}</span><span>${t("Combined","综合判定")}</span></div>
        <div class="rows">${group.map(key => {
          const cell = test.rows[key];
          return option("row",key,`<strong>${key}</strong><span>${money(cell.actual)}</span>${marker(cell[state.mode])}`);
        }).join("")}</div>` : `<p class="blank">${t("The fourth request returned zero quotations.","第 4 次分页请求返回 0 张报价单。")}</p>`}
      <div class="aggregate">
        <p>${t("All 11 quotations","全部 11 张报价单")}</p>
        <div class="bar" aria-hidden="true">${["pass","fail","review"].map(key =>
          `<i class="${key}" style="width:${counts[key]/11*100}%"></i>`).join("")}</div>
        <div class="legend">${["pass","fail","review"].map(key => `<span>${marker(key)} <strong>${counts[key]}</strong></span>`).join("")}</div>
        <p class="summary">${t(`${test.totals.amount_fail} of 11 fail on price alone.`, `只看金额，11 张中有 ${test.totals.amount_fail} 张失败。`)}</p>
      </div>
    </section>`;
  }

  function sourceNote(cell) {
    const key = state.row, native = state.case === "native", price = cell.actual === inventory[key].expected;
    if (native) return t("The returned quotation object supplied its own total. This check stops at the RPC result.",
      "总额来自该报价单的返回对象。证据只到 RPC 返回边界。");
    if (!price) return t("The amount differs from the fixture. That alone is enough to fail, even without a source.",
      "金额与参照账本不同。即使没有来源记录，也足以判定失败。");
    if (state.mode === "scalar") return t("The calculation kept only the total. Matching cents cannot identify the lines it used.",
      "求和后只留下总额。即使金额一致，也无法据此认定使用了哪些明细。");
    const changed = cell.sources.filter(source => !source.startsWith(key+"-"));
    if (changed.length) {
      const other = changed[0].split("-")[0];
      return changed.length === 1
        ? t(`The ${money(inventory[other].lines[2][2])} on line 3 came from ${other}. The total still matches.`,
          `第 3 行的 ${money(inventory[other].lines[2][2])} 来自 ${other}，总额却依然相同。`)
        : t(`All three lines came from ${other}. The label and total still match ${key}.`,
          `3 条明细全来自 ${other}。单号与总额却仍符合 ${key} 的预期。`);
    }
    return t("Every contributing line belongs to this quotation. Both runs reached the same total.",
      "参与求和的 3 条明细都属于本单。两轮计算的金额一致。");
  }

  function details(test) {
    const key = state.row;
    if (!key) return `<section class="details empty">
      <span class="kicker">04 / 04</span><h2>${t("End of the result set","已经读完全部报价")}</h2>
      <div class="page-sequence">4&nbsp; → &nbsp;4&nbsp; → &nbsp;3&nbsp; → &nbsp;<b>0</b></div>
      <p>${t("Both accounts used for the two sales replays saw the same 11 owned quotations. None of the three peer-owned records appeared. No detail request was issued for the empty page.",
        "两轮独立回放中，普通销售账号都只看到自己的 11 张报价单。3 张同事的报价没有出现。空页没有触发明细查询。")}</p>
      ${option("page","1",t("Return to page 1","返回第 1 页"))}</section>`;
    const order = inventory[key], cell = test.rows[key], verdict = cell[state.mode];
    const native = state.case === "native", kept = state.mode === "kept";
    const amountOK = cell.actual === order.expected;
    const terms = native ? [[1, order.expected, order.expected]] : order.lines;
    return `<section class="details" aria-labelledby="detailTitle">
      <div class="heading">
        <h2 id="detailTitle">${key} <span>${t("· Source check","· 来源核对")}</span></h2>
        ${marker(verdict)}
      </div>
      <div class="prices">
        <div><span>${t("Expected","参照总额")}</span><strong>${money(order.expected)}</strong></div>
        <span class="${amountOK ? "pass" : "fail"}">${amountOK ? "=" : "≠"}</span>
        <div><span>${t("Displayed","显示总额")}</span><strong>${money(cell.actual)}</strong></div>
        <span class="amount ${amountOK ? "pass" : "fail"}">${amountOK ? t("Price matches","金额相同") : t("Price differs","金额不同")}</span>
      </div>
      <table class="lines">
        <thead><tr><th>${t("Expected ID","预期来源")}</th><th>${t("Planned","预期金额")}</th><th>${t("Used ID","实际来源")}</th><th>${t("Used amount","实际金额")}</th></tr></thead>
        <tbody>${terms.map((term,i) => {
          const expected = native ? key : key+"-"+(i+1);
          const source = kept ? cell.sources[i] : null;
          const [parent,slot] = source ? source.split("-") : [];
          const used = source && !native ? inventory[parent].lines[Number(slot)-1] : null;
          return `<tr class="${!source ? "review" : expected !== source ? "fail" : ""}">
            <th scope="row">${expected}</th>
            <td>${money(term[2])}${native ? "" : `<small>${term[0]} × ${money(term[1])}</small>`}</td>
            <td>${source || t("Unknown","未知")}</td>
            <td>${kept ? money(used ? used[2] : cell.actual) : "—"}${used ? `<small>${used[0]} × ${money(used[1])}</small>` : ""}</td>
          </tr>`;
        }).join("")}</tbody>
      </table>
      <div class="finding ${verdict}"><p>${sourceNote(cell)}</p></div>
    </section>`;
  }

  function editPane(test) {
    const key = state.row;
    if (!key) return "";
    const row = test.rows[key], peer = inventory[key].peer, slot = state.slot;
    const heading = `<h2 id="probeTitle">${t("Which line gives it away?","改哪一行，才能看出错配？")}</h2>`;
    if (!peer) return `<section class="probe unpaired">
      <div>${heading}<p>${t(`${key} was outside the six quotations selected for edits. There is no one-cent test for this row.`,`${key} 不在预先选定的 6 张报价中。这一单没有改价测试记录。`)}</p></div>
      ${option("row",pages[Number(state.page)-1][0],t("Inspect a paired quotation","查看本页配对报价"))}
    </section>`;
    const edit = row.edits[slot], delta = test.totals.edit_fail;
    const pair = [key, peer];
    const explanation = state.case === "mix" ?
      (slot === "1" ? t("Line 1 stayed with the right quotation. This edit misses all six substitutions on line 3.",
        "第 1 行仍属于原单。只改它，会漏掉全部 6 处第 3 行错配。") :
        t("The total responds to the other quotation’s line 3. This edit exposes all six substitutions.",
          "总额跟着另一张报价单的第 3 行变化。改这一行，6 个错配全部显现。")) :
      state.case === "swap" ? t(`Only a change to ${peer} moves the displayed total for ${key}. The same reversal happens on either tested line.`,
        `只有改动 ${peer} 才会影响 ${key} 的显示总额。测试第 1 行和第 3 行都能看到这种颠倒。`) :
      state.case === "unequal" ? t("Three of the six edited quotations already have an incorrect starting total. The other three exchanged totals are outside the edit sample.",
        "6 张受测报价中，3 张在改价前就已金额错误。另外 3 张金额错误的报价不在改价样本内。") :
      t("The total changes only when its own line changes. This check cannot recover a missing source ID.",
        "只有改本单明细时，总额才会变化。这个测试无法还原已丢失的来源标识。");
    return `<section class="probe" aria-labelledby="probeTitle">
      <div class="probeIntro">
        <span class="kicker">${t("SEPARATE TEST", "独立改价测试")} · +$0.01</span>
        ${heading}
        <p>${t("Each edit changed one unit price in Odoo. We read the page, restored the price and verified it before the next edit.",
          "每次只在 Odoo 里把一条明细的单价调高一美分。读完该页后先恢复并核对，再做下一次改动。")}</p>
        <div class="probeChoices" role="group" aria-label="${t("Line to edit","要改动的明细")}">
          ${["1","3"].map(i => option("slot", i, `<span>${t("Line "+i,"第 "+i+" 行")}</span><b>${delta[i]} / 6</b><small>${t("fail","失败")}</small>`)).join("")}
        </div>
      </div>
      <div class="responses">
        <div class="heading"><h3>${t(`Watch ${key} after each edit`, `分别改价，观察 ${key}`)}</h3>${marker(edit.verdict)}</div>
        <table><thead><tr><th>${t("Edit","单价调整")}</th><th>${t("Expected","应显示")}</th><th>${t("Observed","实际显示")}</th></tr></thead>
          <tbody>${["own","peer"].map((field,i) => {
            const should = inventory[key].expected + (i ? 0 : 1);
            return `<tr><th scope="row">${pair[i]}-${slot} <small>+1¢</small></th>
              <td>${money(should)}</td><td class="${should === edit[field] ? "pass" : "fail"}">${money(edit[field])}</td></tr>`;
          }).join("")}</tbody>
        </table>
        <p>${explanation}</p>
      </div>
    </section>`;
  }

  function exportCell() {
    const {row, case: method, mode, slot} = state;
    if (!row) return;
    const entry = inventory[row], cell = cases[method].rows[row];
    const result = {
      format:"rowprobekit/odoo-cell-v1", case:method, mode, row, slot,
      expected:entry.expected, actual:cell.actual, sources:mode === "kept" ? cell.sources : null,
      verdict:cell[mode], peer:entry.peer, edit:cell.edits?.[slot] || null
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(result,null,2)+"\n"],{type:"application/json"}));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "sales-cell.json";
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  }

  function render() {
    if (location.hash === renderedHash) return;
    renderedHash = location.hash;
    state = readRoute();
    const {row, mode, page} = state, test = cases[state.case];
    document.documentElement.lang = t("en","zh-CN");
    document.title = t("Quotation sources","报价来源核对")+" · RowProbeKit";
    byId("language").textContent = t("中文","English");
    byId("language").lang = t("zh-CN","en");
    byId("section").textContent = t("Odoo Sales","Odoo 销售");
    byId("allocations").textContent = t("Compare cost allocations","核对费用分摊");
    byId("allocations").href = "../odoo_allocations/index.html#lang="+state.lang+"&case=swap";
    byId("home").href = "../../index.html#view=shop&page=reads&surface=api&lang="+state.lang;
    for (const [id,en,zh] of [["protocol","Study protocol","实验协议"],["fixture","Synthetic ledger","合成账本"],
      ["observations","Observations","原始观测"],["results","Results","判定结果"],["guide","Reproduce","复现实验"]]) {
      byId(id).textContent = t(en,zh);
    }
    view.innerHTML = `<div class="intro">
        <span class="kicker">ODOO COMMUNITY 18 · ${t("SALES","销售")} / ${t("LOCAL REPLAY","本地回放")}</span>
        <h1>${t("Which quotation supplied the total?","总额来自哪张报价单？")}</h1>
        <p>${t("Two quotations both show $42.00. Compare their lines, then replay a one-cent edit.",
          "两张报价单都是 42 美元。先对照各自的明细，再看单价变动一美分的结果。")}</p>
        ${row && inventory[row].peer ? `<button id="jump" type="button">${t("Compare edits to lines 1 and 3 ↓","对比改动第 1 行和第 3 行的结果 ↓")}</button>` : ""}
      </div>
      <article class="workspace">${controls()}<div class="split">${listPane(test,pages[Number(page)-1])}${details(test)}</div>${editPane(test)}</article>
      <div class="footnote">
        <div><h2>${t("How to read this replay","如何理解这组结果")}</h2>
          <p>${t("We seeded 14 synthetic quotations in each of two fresh databases. A regular salesperson read 11 quotations and 33 lines. Both passes used the same sample in opposite insertion orders. The substitutions run in our local client after the Odoo response.",
          "两次独立建库各写入同一批 14 张合成报价单，建账顺序相反。普通销售账号每轮读到 11 张报价、33 条明细。所有错配均由本地客户端在 Odoo 返回后人为设置。")}</p>
          <p>${t("The combined check requires matching cents and sources. A wrong value or source fails. Missing sources with a matching price require review. The one-cent test covers only the six equal-price quotations.",
          "金额和来源都正确才通过，任一明确错误就失败。金额相同但缺少来源时需复核。改价测试只覆盖 6 张配对的同额报价。")}</p>
        </div>
        <div class="verify"><h3>${t("Verify offline","离线复算")}</h3>
          <code>python3 -ISB integrations/odoo_sales/audit.py --check</code>
          ${row ? `<button id="download" type="button">${t("Download","下载")} ${row} · JSON ↓</button>
            <code>python3 -ISB integrations/odoo_sales/audit.py --verify sales-cell.json</code>` : ""}
        </div>
      </div>`;
    byId("announce").textContent = `${names()[state.case]}, ${row || t("Empty page","空页")} ${row ? status(test.rows[row][mode]) : ""}`;
  }

  byId("language").addEventListener("click", () => move("lang",t("zh","en")));
  view.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button) return;
    if (button.id === "jump") {
      const target = view.querySelector(".probeChoices [aria-pressed=true]");
      target?.focus({preventScroll: true});
      view.querySelector(".probe")?.scrollIntoView({block:"center"});
    } else if (button.id === "download") exportCell();
    else if (button.dataset.key) move(button.dataset.key, button.dataset.choice);
  });
  view.addEventListener("change", event => {
    if (event.target.id === "small-case") move("case",event.target.value);
  });
  window.addEventListener("popstate", render);
  window.addEventListener("hashchange", render);
  render();
})();
