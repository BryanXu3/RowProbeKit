'use strict';

// Companion to the ordinary SQLite generator. Only row positions and equality
// flags cross into the page. The actual fixture goes in a private download.
function createSequenceBuilder(template, fixtureNow) {
  const choices=["shared","repeat","late","safe"];
  const names=()=>[tr("共用缓存","Shared key"),tr("重复后缓存","Cache after two"),tr("先读后验权","Late check"),tr("修复后","Repaired")];
  function options(fixture){
    const {records,match,omit,target,project:[field]}=fixture;
    const ids=Object.keys(records);
    const kept=match.filter(f=>!omit.includes(f));
    const candidates=ids.flatMap((id,i)=>id===target?[]:[{
      position:i,
      collision:kept.every(f=>records[target][f]===records[id][f]),
      same:records[id][field]===records[target][field]
    }]);
    const suggested=candidates.find(c=>c.collision&&c.same)||candidates.find(c=>c.collision)||candidates[0];
    return {target:ids.indexOf(target),candidates,first:suggested.position};
  }
  function hint(choice,method,target){
    const key=tr(`第 ${idx(choice.position)} 行 → 第 ${idx(target)} 行`,`Row ${idx(choice.position)} → Row ${idx(target)}`);
    let text;
    if(method==="late")text=tr("缓存命中能否绕过当前撤权？测试还包含重复目标再撤权的路径。","Check a repeated target followed by revocation. A cached reply must still respect access.");
    else if(method==="safe")text=tr("示例先检查权限，缓存键保留全部匹配列。","The example checks current access and keys the cache on every match column.");
    else if(!choice.collision)text=tr("按当前省略列，两行仍有不同的缓存键。这一对不能验证同键错用。","These rows still have different keys. This pair cannot exercise a shared-key mix-up.");
    else if(choice.same)text=tr("缓存键与回复都相同。测试会分别改动两行的返回值，暴露只靠原始回复看不出的差异。","Same key and same reply. Change one reply at a time to expose differences hidden in the original data.");
    else text=tr("缓存键相同，回复不同。原始数据本身就能区分这两行。","Same key, different replies. The originals already distinguish the two rows.");
    return `<b>${key}</b> · ${text}`;
  }
  function panel(fixture) {
    const {target,candidates,first}=options(fixture);
    const initial=candidates.find(c=>c.position===first);
    const label=c=>c.collision?(c.same?tr("同键同值","Same key and reply"):tr("同键异值","Same key")):tr("不同键","Different key");
    return `<details class="keyCard qSeq" id="qSeq">
      <summary>${icon("branch",18)}<span>${tr("用这份样本检查连续查询","Test successive calls on this fixture")}</span>${icon("select",17)}</summary>
      <div class="qSeqBody"><p>${tr("另生成一份只看回复和拒绝的测试。SQL 保留完整条件，省略列只影响示例缓存键。上方查询方式、查空和移除设置不参与。","Generate a separate reply and refusal test. SQL keeps every predicate. Omitted fields affect the sample cache key only. Query options above do not carry over.")}</p>
        <div class="qSeqControls">
          <label>${tr("先查哪一行","First lookup")}
            <select id="qSeqFirst">${candidates.map(c=>`<option value="${c.position}" ${c.position===first?"selected":""}>#${idx(c.position)} · ${label(c)}</option>`).join("")}</select>
          </label>
          <label>${tr("缓存方式","Cache behavior")}
            <select id="qSeqMethod">${choices.map((m,i)=>`<option value="${m}">${names()[i]}</option>`).join("")}</select>
          </label>
          <button class="solid" id="qSeqTest">${icon("download",16)}${tr("下载连续查询测试","Get sequence test")}</button>
        </div>
        <p id="qSeqHint" role="status">${hint(initial,"shared",target)}</p>
        <p>${tr("私有文件含所选的合成值。默认编辑值仅供演示，业务有固定枚举时请调整。将文件放在源码根目录运行。","The private file includes the selected values. Adjust the sample edits for closed domains. Run from the source directory.")}</p>
        <pre tabindex="0">PYTHONPATH=src python3 -B test_rowprobe_history.py --check-only --lang ${tr("zh","en")}</pre>
      </div>
    </details>`;
  }
  function read(){
    const fixture=fixtureNow();
    if(!fixture)return null;
    const pos=Number(document.getElementById("qSeqFirst").value);
    const method=document.getElementById("qSeqMethod").value;
    const {target,candidates}=options(fixture);
    const choice=candidates.find(c=>c.position===pos);
    return choice&&choices.includes(method)?{choice,method,target,fixture}:null;
  }
  function change(node) {
    if(!["qSeqFirst","qSeqMethod"].includes(node.id))return;
    const state=read();
    if(state)document.getElementById("qSeqHint").innerHTML=hint(state.choice,state.method,state.target);
  }
  function source(){
    const state=read();
    if(!state)return null;
    const {fixture,choice,method}=state;
    const ids=Object.keys(fixture.records), field=fixture.project[0];
    const alternate=v=>typeof v==="boolean"?!v:typeof v==="number"?(v?0:1):v==="edited"?"original":"edited";
    const edits=Object.fromEntries(ids.map(id=>[id,{[field]:alternate(fixture.records[id][field])}]));
    const input={fixture,prime:ids[choice.position],edits};
    const raw=JSON.stringify(input).replace(/[\u007f-\uffff]/g,c=>"\\u"+c.charCodeAt(0).toString(16).padStart(4,"0"));
    return template.replace("@@METHOD@@",JSON.stringify(method)).replace("@@INPUT@@",()=>JSON.stringify(raw));
  }
  function bind(){app.addEventListener('change',e=>change(e.target));}
  return {panel,source,bind};
}
