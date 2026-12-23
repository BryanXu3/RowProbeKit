'use strict';

// This page previews three fixed lookup rules. Python owns the real check.
// No query parameter, response payload, or imported report enters a script.
function createBuilder(template, glyph) {
  const presets = [
    {field:"tier",before:"silver",after:"gold",kind:"text"},
    {field:"renewals",before:"1",after:"0",kind:"int"},
    {field:"ready",before:"true",after:"false",kind:"bool"}
  ];
  const snippets = {
    last:"return {FIELD: rows[next(reversed(rows))][FIELD]}",
    stale:"return {FIELD: ORIGINAL}",
    exact:"return {FIELD: rows[key][FIELD]}"
  };
  const attributes = ["field","before","after"];
  let chosen=0, input={...presets[0]}, rule="last";

  function verify(){
    if(!/^[A-Za-z][A-Za-z0-9_]{0,31}$/.test(input.field)){
      return {key:"field",hint:tr("用英文字母开头，后面可跟字母、数字或下划线，最多 32 位。","Start with a letter. Use up to 32 ASCII letters, digits or underscores.")};
    }
    const values=[];
    for (const key of ["before","after"]){
      const value=input[key];
      if(input.kind==="text"){
        if(!/^[\p{L}\p{M}\p{N} _./-]{1,24}$/u.test(value)||value.trim()!==value){
          return {key,hint:tr("填 1 至 24 个字母、汉字或数字。可用中间空格及 _ . / -。","Use 1–24 letters or digits. Internal spaces and _ . / - are allowed.")};
        }
        values.push(value);
      }else if(input.kind==="int"){
        if(!/^-?(?:0|[1-9][0-9]{0,8})$/.test(value)){
          return {key,hint:tr("填不超过 9 位的整数，去掉多余的前导零。","Enter an integer up to nine digits with no leading zeros.")};
        }
        values.push(Number(value));
      }else{
        if(!["true","false"].includes(value))return {key,hint:tr("请选择布尔值。","Choose a Boolean.")};
        values.push(value==="true");
      }
    }
    if(values[0]===values[1]){
      return {key:"after",hint:tr("修改后要和原值不同，否则无法检验查询有没有跟着变化。","Use a different value to check whether the lookup follows the change.")};
    }
    return {field:input.field,before:values[0],after:values[1]};
  }

  // Only validated, typed literals and a closed choice of functions are substituted.
  function script(model){
    const literal=v=>typeof v==="boolean"?(v?"True":"False"):JSON.stringify(v);
    return template.replace("@@FIELD@@",()=>literal(model.field))
      .replace("@@ORIGINAL@@",()=>literal(model.before))
      .replace("@@EDITED@@",()=>literal(model.after))
      .replace("@@CANDIDATE@@",()=>snippets[rule]);
  }

  // Token colors are presentation only. Preserve every original character
  // when the user copies or downloads the file.
  function showCode(text){
    const tokens=/(""".*?"""|#[^\n]*|"[^"\n]*"|\b(?:import|from|as|def|return|class|try|except|if|for|in|True|False|None)\b)/gs;
    return text.split(tokens).map((token,i)=>{
      if(i%2===0)return esc(token);
      const kind=token.startsWith("#")||token.startsWith('"""')?"comment":token.startsWith('"')?"string":"keyword";
      return `<span class="code-${kind}">${esc(token)}</span>`;
    }).join("");
  }

  const radio=(name,items,which,title)=>`<div class="simSwitch buildPick" role="group" aria-label="${title}">${
    items.map(([key,label])=>`<button data-${name}="${key}" aria-pressed="${key===which}">${label}</button>`).join("")
  }</div>`;

  function entry(key,title){
    const value=input[key],keyField=key==="field";
    const type=keyField?"text":input.kind;
    const control=type==="bool"?
      `<select id="build-${key}" data-param="${key}" aria-describedby="buildError">${
        ["true","false"].map(v=>`<option value="${v}"${v===value?" selected":""}>${v}</option>`).join("")
      }</select>`:
      `<input type="text" id="build-${key}" data-param="${key}" aria-describedby="buildError" value="${esc(value)}" autocomplete="off" autocapitalize="none" spellcheck="false" maxlength="${keyField?32:type==="int"?10:24}">`;
    return `<label for="build-${key}"><span>${title}</span>${control}</label>`;
  }

  function controls(){
    const labels=[tr("会员等级","Tier"),tr("续借次数","Renewals"),tr("领取资格","Pickup")];
    const type={text:tr("文本","Text"),int:tr("整数","Integer"),bool:tr("布尔值","Boolean")}[input.kind];
    return `<section class="buildSettings" aria-labelledby="configTitle">
      <div class="buildHead">
        <h2 id="configTitle">${tr("两条同值记录","Two matching records")}</h2>
        <button class="linkbtn" id="builderReset">${tr("重置","Reset")}</button>
      </div>
      ${radio("preset",labels.map((l,i)=>[i,l]),chosen,tr("数据示例","Sample fixture"))}
      <div class="buildFields">
        ${entry("field",tr("查询字段","Lookup field"))}
        <span class="fieldType">${type}</span>
        ${entry("before",tr("共同原值","Shared value"))}
        ${entry("after",tr("修改后","Edited value"))}
      </div>
      <p id="buildError" role="alert">${esc(verify().hint||"")}</p>
      <div class="buildRule">
        <h3>${tr("候选查询怎么取值？","How does the candidate read?")}</h3>
        ${radio("rule",[["last",tr("取末行","Last row")],["stale",tr("读旧值","Stale")],["exact",tr("按编号","By ID")]],rule,tr("候选查询","Candidate query"))}
        <p>${{
          last:tr("忽略请求里的编号，直接拿最后插入的那条记录。","Ignore the requested ID and use the most recently inserted record."),
          stale:tr("始终返回初始值。甲的记录变了，返回值也不会更新。","Always return the original value, even after Ava’s record changes."),
          exact:tr("按请求里的编号取甲的记录，与插入顺序无关。","Use Ava’s requested ID, regardless of insertion order.")
        }[rule]}</p>
      </div>
    </section>`;
  }

  function matrix(m){
    if(m.hint)return `<div class="draftEmpty">${glyph("rows",24)}<b>${tr("等待有效的测试数据","Waiting for valid values")}</b><p>${esc(m.hint)}</p></div>`;
    const cell=(value,goal)=>`<td class="${value===goal?'matches':'misses'}">
      <div><code>${esc(JSON.stringify(value))}</code><span aria-label="${value===goal?tr("符合","Matches"):tr("不符","Mismatch")}" role="img">${icon(value===goal?"ok":"cross",15)}</span></div>
    </td>`;
    const rows=[
      [tr("原始数据","Original"),m.before,m.before],
      [tr("只改乙","Edit Bo"),m.before,m.after],
      [tr("只改甲","Edit Ava"),m.after,m.before]
    ];
    const run=(a,b,lastIsTarget)=>rule==="last"?(lastIsTarget?a:b):rule==="stale"?m.before:a;
    const result=rows.map(([name,a,b])=>[name,a,run(a,b,false),run(a,b,true)]);
    const valid=offset=>result.every(item=>item[1]===item[offset]);
    const outcome=offset=>valid(offset)?pill("pass",tr("符合","Match")):pill("fail",tr("失败","Fail"));
    const note={
      last:[tr("甲排最后时，三组检查都能碰巧通过","When Ava comes last, every check happens to pass"),
        tr("把乙放到最后，只改乙就能改变甲的结果。两个顺序合起来看，能发现查询依赖了无关记录。","With Bo last, changing Bo affects Ava. Reverse the order and all three checks happen to match.")],
      stale:[tr("改别人没事，改自己也没用","No change, even for Ava"),
        tr("只检查无关记录会放过旧值。还需要改甲，确认工具确实读到了新值。","Editing Bo alone misses stale data. Edit Ava too, and check the answer updates.")],
      exact:[tr("结果只跟着甲变化","Only Ava’s change affects the result"),
        tr("两种顺序下，三组返回值都符合预期。这里没有核对数据库实际读过哪些行。","All three responses match in both orders. This test does not observe the rows read by a database.")]
    }[rule];
    return `<div class="orderStrip">
        <div><span class="identity">${tr("甲","A")}</span><span><b>${tr("始终查询甲","Always query Ava")}</b><small>${tr("目标编号","Target ID")} · A</small></span></div>
        <span class="buildDots"></span>
        <code>${esc(m.field)}</code>
      </div>
      <table class="buildMatrix">
        <thead><tr><th scope="col">${tr("测试条件","Edit")}</th><th scope="col">${tr("预期","Expected")}</th>
          <th scope="col">${tr("甲 → 乙","A → B")}</th><th scope="col">${tr("乙 → 甲","B → A")}</th></tr></thead>
        <tbody>${result.map(([title,a,first,second])=>`<tr>
          <th scope="row">${title}</th><td><code>${esc(JSON.stringify(a))}</code></td>${cell(first,a)}${cell(second,a)}
        </tr>`).join("")}</tbody>
        <tfoot><tr><th scope="row" colspan="2">${tr("按插入顺序判定","Verdict by order")}</th><td>${outcome(2)}</td><td>${outcome(3)}</td></tr></tfoot>
      </table>
      <div class="buildConclusion">${glyph("swap",19)}<div><b>${note[0]}</b><p>${note[1]}</p></div></div>`;
  }

  function status(m){
    return m.hint?tr("请先补全数据","Complete the fixture first"):
      (rule==="exact"?tr("预计通过 · 退出 0","Expected pass · exit 0"):tr("预计失败 · 退出 1","Expected failure · exit 1"));
  }
  function invalid(m){return m.hint?" disabled":"";}

  function page(modes=""){
    document.title=tr("生成测试 · RowProbeKit","Test builder · RowProbeKit");
    const m=verify();
    return `<main class="wrap studio builder" id="builder">
      <section class="buildIntro">
        <div>
          <div class="keyTop"><div class="flag"><span></span>${tr("生成测试","Test builder")}</div>${modes}</div>
          <h1>${tr("换个顺序，还能查对吗？","Does the lookup survive a reorder?")}</h1>
          <p>${tr("设定两条合成记录，分别改甲和乙。先在页面试算，再用 Python 运行同一组检查。","Edit two synthetic records, one at a time. Preview a lookup here, then run its test in Python.")}</p>
        </div>
      </section>
      <div class="buildDesk">
        ${controls()}
        <section class="buildPreview" aria-labelledby="previewTitle">
          <div class="buildHead">
            <h2 id="previewTitle">${tr("规则试算","Preview")}</h2>
            <span>${tr("箭头表示插入顺序","Arrows show insertion order")}</span>
          </div>
          <div id="buildResults">${matrix(m)}</div>
        </section>
      </div>
      <section class="buildFile" aria-label="${tr('下载测试','Download test')}">
        <div class="buildFileHeader">
          <span class="fileBadge">${icon("file",23)}</span>
          <div><b>test_rowprobe.py</b>
            <small>Python 3.11+ <em>·</em> <span id="buildStatus" role="status">${status(m)}</span></small>
          </div>
        </div>
        <div class="buildButtons">
          <button class="outline" id="seeCode"${invalid(m)}>${icon("eye")}${tr("看代码","View code")}</button>
          <button class="solid" id="saveTest"${invalid(m)}>${icon("download")}${tr("下载测试","Download test")}</button>
        </div>
      </section>
      <details id="builderHelp" open>
        <summary>${tr("如何运行与接入自己的查询","Run the test and connect your lookup")}${icon("select",16)}</summary>
        <div>
          <p>${tr("将下载文件放到源码根目录，用下方命令执行。若已安装 RowProbeKit，在下载目录执行 python3 -B test_rowprobe.py 即可。","Place the downloaded file in the source root and run this command on macOS or Linux. With RowProbeKit installed, use python3 -B test_rowprobe.py in the download directory.")}</p>
          <div class="buildCommand"><code id="builderCommand">PYTHONPATH=src python3 -B test_rowprobe.py</code>
            <button class="linkbtn" id="copyBuilder" aria-label="${tr('复制运行命令','Copy run command')}">${glyph("copy",16)}${tr("复制","Copy")}</button></div>
          <p>${tr("终端会打印报告地址。打开该页，或把同目录的 report.json 载入“回归报告”。尝试用自己的只读函数替换 candidate，仍从传入的两条记录中取值。","The terminal prints the report path. Open that file or load its report.json in Reports. Replace candidate with your read-only function, using the two supplied records.")}</p>
          <p class="buildPrivacy">${tr("仅用合成值。测试文件保留你填写的内容，页面不会把它写入链接或本地存储。","Use synthetic values only. Your inputs are included in the test file and kept out of the URL and browser storage.")}</p>
          <span id="builderMessage" role="status"></span>
        </div>
      </details>
      <dialog id="codeDialog" class="siteDialog" aria-labelledby="codeTitle">
        <div class="dialogTitle"><h2 id="codeTitle">test_rowprobe.py</h2><button class="square" data-close aria-label="${tr('关闭','Close')}">${icon('cross')}</button></div>
        <p>${tr("两种顺序，每种三个条件。基准和候选分别重复两轮，共调用 24 次。直接运行会在 artifacts 下新建报告目录。","Two orders and three conditions. Two attempts on each build give 24 calls. Direct execution creates a new report directory in artifacts.")}</p>
        <pre id="testSource" tabindex="0"></pre>
        <div class="buttons"><span role="status" id="codeStatus"></span><button id="copyCode" class="linkbtn">${glyph("copy",16)}${tr("复制代码","Copy code")}</button><button id="saveCode" class="solid">${icon("download")}${tr("下载测试","Download test")}</button></div>
      </dialog>
    </main>`;
  }

  function update(){
    const model=verify();
    const $=id=>document.getElementById(id);
    $("buildResults").innerHTML=matrix(model);
    $("buildError").textContent=model.hint||"";
    $("buildStatus").textContent=status(model);
    for(const key of attributes)$("build-"+key).setAttribute("aria-invalid",String(key===model.key));
    for(const key of ["seeCode","saveTest"])$(key).disabled=Boolean(model.hint);
  }

  function bind(){
    const changed=e=>{
      const key=e.target.dataset.param;
      if(!attributes.includes(key)||!e.target.closest("#builder"))return;
      input[key]=e.target.value;
      update();
    };
    app.addEventListener("input",changed);
    app.addEventListener("change",changed);
  }
  function download(text){
    const url=URL.createObjectURL(new Blob([text],{type:"text/plain;charset=utf-8"}));
    const a=document.createElement("a");
    a.href=url;a.download="test_rowprobe.py";
    document.body.appendChild(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }
  async function copy(full=false){
    const code=document.getElementById(full?"testSource":"builderCommand"),msg=document.getElementById(full?"codeStatus":"builderMessage");
    try{
      await navigator.clipboard.writeText(code.textContent);
      msg.textContent=tr("已复制","Copied");
    }catch{
      const selection=window.getSelection(),r=document.createRange();
      r.selectNodeContents(code);selection.removeAllRanges();selection.addRange(r);
      msg.textContent=tr("已选中，请按 ⌘C 或 Ctrl+C","Selected. Press ⌘C or Ctrl+C.");
    }
  }
  function handle(b) {
    const d=b.dataset;
    if(d.preset!=null||b.id==="builderReset"){
      if(d.preset!=null)chosen=Number(d.preset);
      else {chosen=0;rule="last";}
      input={...presets[chosen]};
      render(d.preset!=null?`[data-preset="${chosen}"]`:"#builderReset");
    }else if(d.rule){
      rule=d.rule;render(`[data-rule="${rule}"]`);
    }else if(b.id==="seeCode"){
      const model=verify();if(model.hint)return true;
      const pre=document.getElementById("testSource");
      pre.innerHTML=showCode(script(model));
      document.getElementById("codeStatus").textContent="";
      pre.scrollTop=pre.scrollLeft=0;
      document.getElementById("codeDialog").showModal();
    }else if(b.id==="copyBuilder")copy();
    else if(b.id==="copyCode")copy(true);
    else if(b.id==="saveTest"||b.id==="saveCode"){
      const model=verify();if(!model.hint)download(script(model));
    }else return false;
    return true;
  }
  return {page,bind,handle};
}
