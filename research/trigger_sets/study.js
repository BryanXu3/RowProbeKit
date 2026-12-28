// Only the bundled synthetic labels enter this view. A URL identifies a case and kept positions.
(() => {
  'use strict';
  const $=sel=>document.querySelector(sel);
  const view=$('#view');
  const snapshot=globalThis.TRIGGER_VIEW;
  let zh=false, key='v05', bits='', budget='repeat', strategy='minimal';
  const tr=(en,cn)=>zh?cn:en;
  const num=n=>Number(n).toLocaleString('en-US');
  const equal=(a,b)=>a.length===b.length && a.every((v,i)=>b[i]===v);
  const glyphs={
    arrow:'M4 12h16m-6-6 6 6-6 6',next:'m10 6 6 6-6 6',plus:'M5 12h14M12 5v14',
    drop:'M5 12h14',reset:'M3 11a9 9 0 1 1 2 6M3 5v6h6',
    lock:'M6 10h12v10H6zM8 10V7a4 4 0 1 1 8 0v3',
    same:'M12 3 2.8 20h18.4L12 3ZM12 9v5m0 3v.1',
    pass:'m6 12 4 4 8-8M12 2a10 10 0 1 1 0 20 10 10 0 1 1 0-20Z',
    earlier:'M4 5v14m15-13-9 6 9 6V6Z',different:'m6 7 4 4-4 4m6-8 4 4-4 4',
    unknown:'M12 21a9 9 0 1 0 0-18 9 9 0 1 0 0 18ZM9 9a3 3 0 1 1 5 2c-1 1-2 1-2 3m0 3v.1',
    terminal:'m4 6 6 6-6 6m9 0h7',copy:'M9 8h11v13H9zM4 16V3h11'
  };
  const svg=name=>`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${glyphs[name]}"/></svg>`;
  const ids=['v05','v10','v13','repeat','constructed','uncertain'];
  const menuIds=[...ids,'transfer','visibility'];
  const names=()=>({
    visibility:tr('Read snapshot','读事务'),
    transfer:tr('Regression','回归测试'),
    v05:tr('After a denial','拒绝后串单'),v10:tr('Stale panel','面板未刷新'),v13:tr('Wrong rank','订单次序'),
    repeat:tr('Repeat cache','重复后缓存'),constructed:tr('Two minima','两种极小路径'),uncertain:tr('Missing trace','来源缺失')
  });
  const titles=()=>({
    visibility:tr('Why does the old order come back?','重新查询，为什么还是旧订单？'),
    transfer:tr('What do shorter tests miss?','把测试缩短，会漏掉什么？'),
    v05:tr('Same amount, wrong order','金额相同，订单却串了'),
    v10:tr('The previous buyer stays on screen','切换买家后，面板停在上一笔订单'),
    v13:tr('One extra lookup hides the error','加一次查询，错误反而消失了'),
    repeat:tr('The cache needs a second read','同一笔报销，第二次才写入缓存'),
    constructed:tr('A longer path can still be minimal','复现路径长，也可能一步都不能删'),
    uncertain:tr('A missing trace blocks the conclusion','缺一条来源记录，能下什么结论？')
  });
  const intro=()=>({
    v05:tr('A blocked request leaves an old order on the panel. The next allowed lookup returns that order once. Both buyers paid the same amount.',
      '一次被拒绝的查询会让面板保留旧订单。下一次获准的查询会沿用它，恰好两位买家支付的金额相同。'),
    v10:tr('When a different buyer asks for a cached order, the panel can keep showing the most recent lookup. The wrong row depends on the order of calls.',
      '换了买家却命中缓存时，面板可能保留上一次查询的结果。不同的调用顺序，会让最后一笔取到不同的错误记录。'),
    v13:tr('When buyers change, the handler reuses the previous order rank. The final request needs B’s previous order. Try leaving A’s previous order just before it.',
      '切换买家时，程序沿用了上一位买家的订单序号。最后一步要看 B 的上一单，试试让它前面紧挨着 A 的上一单。'),
    repeat:tr('North and South each have an expense with the same reference and total. The cache starts storing after a repeated lookup and omits the company from its key.',
      '南北区各有一笔编号和金额相同的报销。缓存从第二次读取开始写入，键里却漏掉了所属公司。'),
    constructed:tr('This constructed handler fails on three exact sequences. Any one deletion clears the original error, yet dropping several calls brings it back.',
      '这个构造例只在三条指定路径上出错。原路径删一步都能通过，但多删几步又能复现。'),
    uncertain:tr('In this constructed example, one shorter session loses its origin and another returns a different error. Neither proves the full path is minimal.',
      '这个构造例中，一条短路径缺少来源，另一条发生了不同的错误。已有记录不足以证明原路径不可再缩短。')
  });
  const outcome=()=>({
    pass:tr('Pass','通过'),same:tr('Same failure','复现原错误'),different:tr('Different failure','不同错误'),
    earlier:tr('Earlier failure','提前出错'),unknown:tr('Unresolved','证据不足')
  });
  const label=s=>`<span class="badge ${s}">${svg(s)}${outcome()[s]}</span>`;
  const word=p=>p.join(' ');
  const data=snapshot?.data;
  function validate() {
    if(data?.schema!=='trigger-view/3') return false;
    let hash=2166136261;
    for(const c of JSON.stringify(data)) hash=Math.imul(hash^c.charCodeAt(0),16777619);
    if((hash>>>0)!==snapshot.stamp) return false;
    return checkVisibility(data.visibility) && validateTransfer(data.transfer) && ids.every(k=>{
      const study=data.cases[k],n=study?.prefix.length;
      if(!Number.isInteger(n)||n<2||n>8||study.prefix.some(a=>!/^[a-zA-Z0-9]+$/.test(a))) return false;
      const counts=new Map();
      for(let i=0;i<2**(n-1);i++){
        const name=word(project(study.prefix,maskOf(i,n-1)));
        counts.set(name,(counts.get(name)||0)+1);
      }
      return counts.size===study.sequences.length && study.sequences.every(s=>
        counts.get(word(s.path))===s.positions && s.trace.length===s.path.length && Object.hasOwn(outcome(),s.outcome));
    });
  }
  function maskOf(i,length){return i.toString(2).padStart(length,'0');}
  function project(prefix,mask){return prefix.filter((_,i)=>i===prefix.length-1 || mask[i]==='1');}
  function maskFor(path) {
    const source=data.cases[key].prefix;
    let cursor=0;
    const mask=source.slice(0,-1).map(a=>{
      if(cursor<path.length-1 && path[cursor]===a){cursor++;return '1';}
      return '0';
    }).join('');
    if(!equal(project(source,mask),path)) throw Error('Invalid path');
    return mask;
  }
  function find(mask) {
    const c=data.cases[key], path=project(c.prefix,mask);
    return c.sequences.find(s=>equal(path,s.path));
  }
  const full=()=> '1'.repeat(data.cases[key].prefix.length-1);
  const fragment=()=> '#'+key+(zh?'-zh':'')+(key==='visibility'?'-'+selection.join('-'):key==='transfer'?'-'+strategy:bits===full()?'':'-'+bits);
  function textOf(a){
    if(!a) return tr('Denied','已拒绝');
    if(a==='missing') return tr('Missing','缺失');
    if(a==='north'||a==='south') return a==='north'?tr('North','北区'):tr('South','南区');
    if(a==='fixture') return tr('Fixture','样例记录');
    if(a==='other') return tr('Other','其他记录');
    return a;
  }
  function describe(a) {
    if(/^[AB][12][FD]$/.test(a)){
      const role=a[0],rank=a[1]==='1'?tr('newest','最新单'):tr('previous','上一单');
      return [tr('Buyer '+role+' · '+rank,'买家 '+role+' · '+rank),a[2]==='F'?tr('Allowed','获准'):tr('Blocked','拒绝')];
    }
    if(a==='north'||a==='south'||a==='revoked') return [a==='revoked'?tr('Revoked','已撤权'):textOf(a),
      a==='revoked'?tr('Blocked','拒绝'):tr('Expense','报销查询')];
    return [a==='z'?tr('Check','核对结果'):tr('Step '+a.toUpperCase(),'操作 '+a.toUpperCase()),tr('Fixture','构造动作')];
  }
  const tokens=path=>`<span class="tokens">${path.map(a=>`<code class="${a.endsWith('D')||a==='revoked'?'blocked':''}">${a}</code>`).join(svg('next'))}</span>`;
  function menu() {
    return `<div class="casebar"><nav aria-label="${tr('Recorded examples','切换记录')}">
      ${menuIds.map(k=>`<a href="#${k}${zh?'-zh':''}" ${k===key?'aria-current="page"':''}>${names()[k]}</a>`).join('')}
      </nav><label>${tr('Example','切换案例')}<select name="fixture">
        ${menuIds.map(k=>`<option value="${k}" ${key===k?'selected':''}>${names()[k]}</option>`).join('')}
      </select></label></div>`;
  }
  function stepBar(c){
    return `<div class="panel-top"><h2>${tr('Edit the session','删减会话步骤')}</h2>
        <button class="reset" type="button" data-op="reset">${svg('reset')}${tr('Restore all','全部还原')}</button>
      </div>
      <p>${tr('Click an earlier call to drop or restore it. The last request stays fixed.','点击前面的步骤即可移除或加回。最后一次请求保持不动。')}</p>
      <ol class="tape" style="--n:${c.prefix.length}">
      ${c.prefix.map((a,i)=>{
        const [line,permission]=describe(a);
        const last=i===bits.length, active=last||bits[i]==='1', cls=a.endsWith('D')||a==='revoked'?'denial':'';
        const body=`<span class="step-head"><span>${String(i+1).padStart(2,'0')}</span>${svg(last?'lock':active?'drop':'plus')}</span>
           <b>${a}</b><span class="meaning">${line}</span><small>${last?tr('Fixed target','固定终点'):
            !active?tr('Removed','已移除'):permission}</small>`;
        return `<li>${last?`<div class="step last">${body}</div>`:`<button type="button" data-step="${i}"
          aria-label="${tr('Keep call '+(i+1)+' ','保留第 '+(i+1)+' 步 ')+a}" aria-pressed="${active}" class="step ${cls}">${body}</button>`}</li>`;
      }).join('')}</ol>`;
  }
  function evidence(c,current) {
    const issue=current.trace.findIndex(([reply,want,got])=>!reply||want!==got);
    const pos=issue<0?current.path.length-1:issue;
    const [reply,want,got]=current.trace[pos];
    const minimal=c.minimal.some(p=>equal(p,current.path));
    const detail = {
      same: !reply?tr('The reply itself differs at the fixed target.','固定终点的回复内容与预期不符。'):
        tr('The reply matches. Its record comes from a different lookup.','回复内容正确，记录却来自另一笔查询。'),
      pass:tr('Every checked reply and origin matches on this sequence.','当前路径的所有回复和来源均符合预期。'),
      unknown:tr('The reply matches but its source was not recorded.','回复内容正确，实际记录来源没有被保存。'),
      earlier:tr('A different call fails before the target. This is the first discrepancy.','还未走到终点就已经出错。这里显示最早的差异。'),
      different:tr('The endpoint fails with a different reply or origin.','终点仍然出错，但回复或来源与原错误不同。')
    }[current.outcome];
    return `<aside class="answer ${current.outcome}" role="status">
      <div class="answer-top">${label(current.outcome)}<code>${current.path[pos]}</code></div>
      <div class="pair">
        <div><small>${tr('Expected origin','应取记录')}</small><strong>${textOf(want)}</strong></div>
        ${svg('arrow')}<div><small>${tr('Observed origin','实际来源')}</small><strong>${textOf(got)}</strong></div>
      </div>
      <p>${detail}</p>
      <div class="detail-bottom">${minimal?tr('Minimal reproduction','已证实为极小复现'):
          tr(current.path.length+' calls kept', '保留 '+current.path.length+' 步')}<span>${current.positions>1?
          tr(current.positions+' ways to spell it',current.positions+' 种位置选法'):tr('One position choice','1 种位置选法')}</span></div>
    </aside>`;
  }
  function whatChanged(c) {
    return `<section class="card edits"><h2>${tr('Change just one call','只动一步，会怎样？')}</h2>
      <p>${tr('Each row shows the result after one edit to your current selection.','每一行只改变当前路径中的一个位置，点选即可查看结果。')}</p>
      <div class="edit-list">${c.prefix.slice(0,-1).map((alias,i)=>{
        const drop=bits[i]==='1';
        const target=bits.slice(0,i)+(drop?'0':'1')+bits.slice(i+1);
        return `<button type="button" data-edit="${i}"><span>${svg(drop?'drop':'plus')}
         ${drop?tr('Drop','移除'):tr('Restore','加回')} ${i+1} <code>${alias}</code></span>${label(find(target).outcome)}</button>`;
      }).join('')}</div>
    </section>`;
  }

  function minima(c,current) {
    const common=c.required===null?tr('Evidence incomplete','证据不足'):c.required.length ? word(c.required):tr('None','无');
    const note={
      v05:tr('Both denials set the same flag. Replacing one with the other preserves the fault. Restore call 3 after choosing the first path to see it disappear.',
        '两次拒绝都会设置同一个暂停标记，任一次都能触发串单。选第一条，再加回第 3 步，错误就会消失。'),
      v10:tr('The B2 order must be cached before A1 is shown. Another order on screen can produce a different failure.',
        '先让 B2 进入缓存，再让面板显示 A1。如果面板停在另一单，就会得到不同的错误。'),
      v13:tr('A1F sets the wrong rank for B2F. Add call 2 after call 1 to restore the expected rank.',
        'A1F 留下了错误的订单序号。选最短路径后再加回第 2 步，就能让序号与目标一致。'),
      repeat:tr('Keep both North calls. Once is insufficient. The denial in between is optional.',
        '必须保留两次北区查询，只有一次无法写入缓存。中间的拒绝可以去掉。'),
      constructed:tr('Both paths are minimal. Only the first is shortest. No earlier call appears in every match.',
        '两条路径各自都无法再缩短，但最短的只有第一条。没有任何一步是所有复现路径共有的前置条件。'),
      uncertain:tr('The shorter a → z is unresolved. It could still be the trigger, so a → b → z cannot be called minimal.',
        '更短的 a → z 没有来源记录，仍可能触发原错误。因此不能说 a → b → z 已经不可再缩短。')
    }[key];
    const rows=c.minimal.map((p,i)=>{
      const isShortest=c.shortest.some(q=>equal(q,p));
      return `<button class="sample" data-min="${i}" type="button" aria-pressed="${equal(current.path,p)}">
        ${tokens(p)}<span>${isShortest?tr('Shortest','最短'):tr('Minimal','极小')} ${svg('arrow')}</span></button>`;
    }).join('');
    return `<section class="card minima">
      <div class="panel-top"><h2>${tr('Minimal reproductions','不可再缩短的复现路径')}</h2>
        <span class="count">${c.minimal.length}</span></div>
      <p>${rows?tr('Dropping any combination of earlier calls from one of these paths loses the exact failure.',
        '再从其中一条路径删除任意一个或多个前置请求，都无法复现同一个错误。'):
        tr('One shorter path has no origin. Inspect it before deciding whether the longer path is necessary.',
        '有一条更短的调用路径缺少来源。需要先补齐这条证据，才能判断较长路径是否必需。')}</p>
      <div class="samples">${rows||`<button type="button" class="sample pending" data-mask="10" aria-pressed="${bits==='10'}">
        ${tokens(['a','z'])}<span>${tr('Inspect the gap','检查缺证')} ${svg('arrow')}</span></button>`}</div>
      <p class="why">${note}</p>
      <div class="common"><span>${tr('Shared earlier calls','所有复现共有的前置请求')}</span><code>${common}</code></div>
    </section>`;
  }
  function trace(current){
    const timeline=current.path.map((alias,i)=>{
      const [match,expected,observed]=current.trace[i];
      const status=!match?'different':observed==='missing'?'unknown':expected===observed?'pass':'different';
      return `<tr><td>${i+1}</td><th scope="row"><code>${alias}</code></th>
        <td>${match?tr('Matches','相同'):tr('Differs','不同')}</td>
        <td>${textOf(expected)}</td><td class="origin ${status}">${textOf(observed)}</td></tr>`;
    }).join('');
    return `<details id="trace" class="card fold">
      <summary>${tr('Inspect each response','逐步查看回复与来源')}<span>${tr('Current selection','当前选中路径')} ${svg('next')}</span></summary>
      <div class="table-wrap" role="region" aria-label="${tr('Request trace','调用明细')}" tabindex="0">
        <table><thead><tr><th>#</th><th>${tr('Call','调用')}</th><th>${tr('Reply','回复')}</th>
          <th>${tr('Expected origin','应取记录')}</th><th>${tr('Observed origin','实际来源')}</th></tr></thead>
          <tbody>${timeline}</tbody></table></div></details>`;
  }
  function catalog(c,current) {
    const matches=c.sequences.filter(r=>r.outcome==='same').length;
    const entries=c.sequences.map((s,i)=>`<button type="button" data-row="${i}" aria-pressed="${s===current}">
      ${tokens(s.path)}${label(s.outcome)}</button>`).join('');
    const total=2**(c.prefix.length-1);
    return `<details class="card fold" id="catalog"><summary>
        ${tr('All recorded sequences','全部已测子序列')}
        <span>${tr(matches+' of '+c.sequences.length+' reproduce',c.sequences.length+' 条中有 '+matches+' 条复现')} ${svg('next')}</span>
      </summary>
      <p>${tr('The '+total+' position choices give '+c.sequences.length+' distinct sequences. Identical sequences share a result. Select one to keep its earliest possible positions.',
        '共有 '+total+' 种位置选法，去重后为 '+c.sequences.length+' 条序列。相同的调用顺序共用一个结果，点选时优先保留靠前的位置。')}</p>
      <div class="catalog-list">${entries}</div></details>`;
  }
  function costs(c) {
    if(c.kind==='expense'){
      const m=data.mcp, active=m[budget];
      const options={budget_4:tr('Cap 4','上限 4'),budget_6:tr('Cap 6','上限 6'),repeat:tr('Complete','完整搜索'),
        reply_only:tr('Replies only','只看回复'),untraced:tr('No origin','来源缺失')};
      const notes={
        repeat:tr('All seven distinct sequences ran. Both North calls are needed.','7 条不同序列都已核对，能证明两次北区查询都需要保留。'),
        budget_4:tr('Three sequences are untested. A smaller trigger is still possible.','还有 3 条未测，不能排除存在更短的复现路径。'),
        budget_6:tr('One minimum is proven. One untested sequence still blocks a claim about all triggers.',
          '已证明一条极小路径。还缺 1 条结果，不能断言所有路径都需要同样的前置请求。'),
        reply_only:tr('Both companies return the same visible fields. The original check passes when it ignores origins.',
          '两家公司的回复内容相同。忽略来源后，原检查通过，未进入路径搜索。'),
        untraced:tr('The separate untraced handler supplied no origin on a hit. The gate requests review.',
          '切换到另一个未记录来源的实现，缓存命中时缺少依据，原检查要求人工复核。')
      };
      return `<section class="card cost" id="cost">
        <h2>${tr('Set the search budget','比较搜索预算')}</h2>
        <p>${tr('Measured on a local MCP 2.1.1 client and in-memory server. Each choice replays the same original expense session. The cap counts distinct sequences per sweep, not calls.',
          '使用本机 MCP 2.1.1 客户端和内存服务实测。每组都从最初那条报销路径开始，上限约束的是每轮核对的不同序列数。')}</p>
        <div class="budget" role="group" aria-label="${tr('Search modes','搜索方式')}">${Object.entries(options).map(([k,v])=>
          `<button type="button" data-budget="${k}" aria-pressed="${k===budget}">${v}</button>`).join('')}</div>
        <div class="budget-metrics" role="status">${[[tr('Original gate','原判定'),active.verdict.toUpperCase()],
          [tr('Sessions','会话'),active.opened],[tr('Tool calls','工具调用'),active.calls],[tr('Tested','已测序列'),active.total?active.tested+' / '+active.total:'—']].map(([name,value])=>
          `<div><span>${name}</span><b>${value}</b></div>`).join('')}</div><p>${notes[budget]}</p></section>`;
    }
    const pair=data.oscar[key];
    const rows=[['shrink',tr('First shortest','首条最短路径'),c.shrink_calls],['trigger_sets',tr('All minima','全部极小路径'),c.calls]];
    return `<section class="card cost"><h2>${tr('What does the extra search cost?','多找几条路径要花多少代价？')}</h2>
      <p>${pair?tr('The first matched buyer pair in a local Django Oscar replay. These counts cover the full original session, both builds and confirmation. Only order lookups are counted as SELECTs.',
        '本地 Django Oscar 的第一对同额买家。这里对照完整原路径，包含新旧实现和独立确认。SQL 只计订单查询。'):
        tr('Constructed Python fixtures. The totals include the original run, fresh checks and confirmation on both builds.',
          'Python 构造示例。调用数包含原计划、两版实现的重放和独立确认。')}</p>
      <div class="cost-rows">${rows.map(([method,title,n])=>`<div><div><strong>${title}</strong><span>${num(n)} ${tr('calls','次调用')}${pair?' · '+pair[method].order_selects+' SELECT':''}</span></div>
        <div class="bar-track" aria-hidden="true"><i style="width:${100*n/Math.max(c.calls,c.shrink_calls)}%"></i></div></div>`).join('')}</div>
      ${!c.complete?`<p>${tr('Both searches leave unresolved evidence. Neither proves minimality.','两次搜索都存在未核实证据，均不能证明极小性。')}</p>`:''}</section>`;
  }
  function study(){
    const n=data.summary;
    return `<section class="card findings">
      <div class="panel-top"><h2>${tr('How often did we find another path?','找到另一条路径的情况多吗？')}</h2>
        <span class="stamp">${tr('Separate order study','独立订单实验')}</span></div>
      <p>${tr('A single matched buyer pair, '+num(n.paths)+' sessions and '+n.handlers+' local test handlers gave '+num(n.pairs)+' comparisons. These six examples are outside those counts.',
        '固定一对同额买家，交叉运行 '+num(n.paths)+' 条会话与 '+n.handlers+' 个本地测试实现，共 '+num(n.pairs)+' 组。上面 6 个教学案例单独计数。')}</p>
      <div class="facts">${[[n.fail,tr('Confirmed failures','确认有差异')],[n.multiple,tr('More than one minimum','多条极小路径')],
        [n.pooled_multiple,tr('After pooling denials','合并等价拒绝后仍有多条')],[n.masked,tr('An insertion hides the error','加回一步可隐藏错误')]].map(([value,k])=>
          `<div><strong>${num(value)}</strong><span>${k}</span></div>`).join('')}</div>
      <p>${tr('All '+n.multiple+' multiple-path cases involve one injected fault. That handler treats every blocked call alike. Distinct paths can therefore describe a single cause. An additional '+num(n.review)+' comparisons needed review and '+num(n.pass)+' passed.',
        '有多条极小路径的 '+n.multiple+' 组都来自同一种人为设置的错误。这个实现对所有拒绝请求的处理相同，多条路径可能指向同一原因。另有 '+num(n.review)+' 组需要复核，'+num(n.pass)+' 组通过。')}</p>
    </section>`;
  }
  function replay(){
    const cmd=`python3 -I -S -B research/trigger_sets/run.py --case ${key} --keep ${bits}`;
    return `<details class="card fold" id="replay"><summary>${tr('Reproduce this selection','在本机复现当前选择')}<span>Python 3.11+ ${svg('next')}</span></summary>
      <p>${tr('Run from main in a source checkout. Each 1 keeps one preceding call. The last call always stays. The command reruns the original comparison with fresh sessions and prints the selected outcome.',
        '在 main 分支源码根目录运行。1 表示保留该步，0 表示移除，终点始终保留。命令会用新会话重跑原对照，再显示当前路径的结果。')}</p>
      <div class="command"><code id="cli">${cmd}</code><button type="button" data-op="copy" aria-label="${tr('Copy command','复制命令')}">${svg('copy')}${tr('Copy','复制')}</button></div>
      <p class="copied" role="status"></p><p>${tr('Exit 0 means the experiment ran. “Original gate” applies to the full path. Compare “Selected path” with the verdict shown above.',
          '退出码 0 表示实验运行成功。original gate 对应完整原路径，Selected path 对应上方当前选择。')}</p></details>`;
  }
  const plans=()=>({
    original:tr('Full session','完整流程'),shortest:tr('First shortest','首条最短路径'),
    minimal:tr('All minima','所有极小路径'),combined:tr('Full + minima','完整流程与极小路径'),
    focused_trial:tr('Focused trial','最短路径，精简对照'),minimal_trial:tr('Minimal trial','极小路径，精简对照')
  });
  function validateTransfer(t){
    const e=t.example;
    if(!equal(e.session,['A1D','A2F','A1D','B1D','A1D','B1F','A1F']) ||
       ![e.training,e.held].every(k=>e.traces[k].length===e.session.length)) return false;
    return Object.keys(plans()).every(k=>{
      const row=t.policies[k],group=t.pooled[k],choice=e.results[k];
      return row.fail+row.review+row.pass===t.comparisons &&
        group.fail+group.review+group.pass===t.pooled_comparisons &&
        choice.selected.every(path=>path.every(a=>e.session.includes(a))) &&
        choice.gate===(choice.findings.length?'fail':'pass');
    });
  }
  function trialTable(e){
    const cell=([ok,expected,seen])=>{
      const same=ok && expected===seen;
      return `<td class="${same?'':'miss'}">${same?textOf(seen):`<b>${textOf(seen)}</b> <span>${tr('(expected '+expected+')','（应为 '+expected+'）')}</span>`}</td>`;
    };
    return `<div class="editor">
      <h2>${tr('Where the two implementations diverge','两版实现分别在哪一步出错？')}</h2>
      <p>${tr('A and B are buyers. 1 is the newest order and 2 the previous one. F allows the lookup and D blocks it. Cells show which order each call returned.',
        'A、B 代表买家，1 为最新单，2 为上一单。F 表示获准，D 表示拒绝。单元格显示实际取到的订单。')}</p>
      <table class="trial-table" aria-label="${tr('Original session, actual sources','完整流程的实际来源')}">
      <thead><tr><th>${tr('Request','请求')}</th><th>v05 · ${tr('Panel','面板')}</th><th>v01 · ${tr('Cache','缓存')}</th></tr></thead>
      <tbody>${e.session.map((a,i)=>`<tr><th scope="row"><span>${i+1}</span><code>${a}</code></th>${cell(e.traces[e.training][i])}${cell(e.traces[e.held][i])}</tr>`).join('')}</tbody></table>
      <p>${tr('In v05 a denial freezes the previous order on the panel. In v01 the cache uses rank alone. On step 7 buyer A gets B’s newest order. The total still matches.',
        'v05 在拒绝后沿用旧面板。v01 只按订单序号缓存，第 7 步把 B 的最新订单给了 A。两笔金额相同，只核对金额就看不出来。')}</p></div>`;
  }
  function trialSelection(e){
    const choice=e.results[strategy],hit=choice.gate==='fail';
    const why=hit?
      tr('The full path reaches A1F. Comparing its source catches B1, even with a matching total.',
        '保留完整流程才能走到 A1F。虽然金额相同，核对来源仍能发现取到了 B1。'):
      tr('The reduced tests stop at B1F. The call that exposes the new fault never runs after it.',
        '精简后的路径停在 B1F，后面暴露新错误的那次查询没有执行。');
    return `<div class="trial-choice"><h2>${tr('Choose a test for v01','换到 v01，保留哪些测试？')}</h2>
      <div class="plans">${Object.entries(plans()).map(([k,name])=>`<button type="button" data-policy="${k}" aria-pressed="${strategy===k}">${name}</button>`).join('')}</div>
      <div class="trial-result" role="status"><div class="trial-verdict"><span class="badge ${hit?'same':'pass'}" id="gate">${choice.gate.toUpperCase()}</span>
        <strong>${hit?tr('Caught at step 7','第 7 步检出'):tr('Missed the error','漏掉了错误')}</strong></div>
      <p>${why}</p></div>
      <div class="trial-paths">${choice.selected.map(tokens).join('')}</div>
      <div class="trial-counts"><span><b id="controls">${choice.controls}</b> ${tr('cold controls','个独立单步对照')}</span>
      <span><b id="calls">${choice.calls}</b> ${tr('calls','次调用')}</span></div>
      <p>${tr('Counts include two passes on each build. The last two plans also drop controls for unused requests.',
        '每版各重跑两次。最后两种方案还去掉了未使用请求的单步对照。')}</p></div>`;
  }
  function trialSummary(t){
    const s=t.policies[strategy],ref=t.policies.original,p=t.pooled[strategy];
    const delta=s.calls-ref.calls;
    const count=delta===0 ? tr('the same call count','调用次数相同') : delta>0 ?
      tr(num(delta)+' extra calls','多调用 '+num(delta)+' 次') : tr(num(-delta)+' fewer calls','少调用 '+num(-delta)+' 次');
    const cells=[[s.fail,tr('Failures','检出错误')],[s.review,tr('For review','需要复核')],[s.pass,tr('Passed','通过')],[s.calls,tr('Calls if run separately','分别运行的调用量')]];
    return `<section class="card findings"><div class="panel-top">
      <h2>${tr('What carries over to another handler?','换一个实现，原有测试还管用吗？')}</h2>
      <span class="stamp">${plans()[strategy]}</span></div>
      <p>${tr('For each of '+num(data.summary.fail)+' failing handler and session pairs, we selected tests on that handler and ran them on the other 13. The '+num(t.comparisons)+' comparisons share sessions and contain injected faults. They do not estimate a production miss rate.',
        '在 '+num(data.summary.fail)+' 组出错的实现与会话上各自选取测试，再分别换到其余 13 个实现。共 '+num(t.comparisons)+' 组对照，共享会话且含人为设置的错误，不能据此推算线上漏检率。')}</p>
      <div class="facts" id="transfer-metrics">${cells.map(([value,title])=>`<div><strong>${num(value)}</strong><span>${title}</span></div>`).join('')}</div>
      <div class="loss-chart">
        ${[[tr('Original failures','原流程检出'),ref.fail],[tr('Still detected','仍然检出'),ref.fail-s.fail_to_pass-s.fail_to_review]].map(([name,value])=>
          `<div><span>${name}</span><div class="bar-track" aria-hidden="true"><i style="width:${100*value/ref.fail}%"></i></div><b>${num(value)}</b></div>`).join('')}
      </div>
      <p id="lost">${tr('Compared with full sessions, '+num(s.fail_to_pass)+' failures and '+num(s.review_to_pass)+' reviews now pass, with '+count+'. Pooling paths once per handler pair, this plan catches '+p.fail+' of '+t.pooled_comparisons+' suites. The original catches '+t.pooled.original.fail+'.',
        '相对完整流程，'+num(s.fail_to_pass)+' 组错误和 '+num(s.review_to_pass)+' 组待复核变成通过，'+count+'。按实现对合并路径并去重后，共 '+t.pooled_comparisons+' 组测试套件，当前方案检出 '+p.fail+' 组，原流程检出 '+t.pooled.original.fail+' 组。')}</p>
      <p>${tr('Generated tests keep the original session and its controls. With complete evidence they add any missing minima. A short path helps diagnosis, but it can omit steps that matter after a change.',
        '自动生成的测试会保留原流程及其单步对照，证据充分时再补上缺失的极小路径。短路径方便排查旧错误，却可能删掉改动后才有用的步骤。')}</p>
    </section>`;
  }
  function renderTransfer(){
    const t=data.transfer,e=t.example;
    const cmd=`python3 -I -S -B research/trigger_sets/transfer/run.py --case ${e.training} ${e.held} --path ${word(e.session)}`;
    return `<div class="intro"><div class="kicker"><span>${tr('Regression tests','回归测试')}</span><i></i>v05 → v01</div>
      <h1>${titles().transfer}</h1><p>${tr('Two short tests reproduce the first failure at step 6. Swap in another implementation and both pass. Try keeping the original seventh call.',
        '两条短路径都能复现第 6 步的旧错误。换个实现后，两条都通过了。试试保留原流程的第 7 步。')}</p></div>
      ${menu()}<section class="card interactive transfer">${trialTable(e)}${trialSelection(e)}</section>
      ${trialSummary(t)}
      <details class="card fold" id="replay"><summary>${tr('Replay all six plans','本地重跑六种方案')}<span>Python 3.11+ ${svg('next')}</span></summary>
        <p>${tr('Run in the root of a main checkout. This local example uses a matched buyer pair. The comparison needs no shop, SDK or account.',
          '在 main 分支源码根目录运行。只使用本地同额买家样例，无需连接商店、安装 SDK 或登录账号。')}</p>
        <div class="command"><code id="cli">${cmd}</code><button type="button" data-op="copy">${svg('copy')}${tr('Copy','复制')}</button></div>
        <p class="copied" role="status"></p></details>`;
  }
  const changes=['equal','different','unchanged'],queries=['reuse','clone','fresh'],transactions=['session','call'];
  let selection=['equal','clone','session'];
  const matchesRow=(r,[c,q,t])=>r.case===c && r.query===q && r.transaction===t;
  function checkVisibility(v){
    if(v?.format!=='rowprobekit/visibility-v1'||v.rows.length!==18||v.initial_pence!==4200||
        v.passes!==2||v.cold_gates.pass!==36||v.counts.candidate.selects!==132||
        !equal(changes.map(k=>v.insert_pence[k]),[4200,5700,null]))return false;
    return changes.every(c=>queries.every(q=>transactions.every(t=>{
      const r=v.rows.find(entry=>matchesRow(entry,[c,q,t]));
      const last=c==='unchanged'?1:2,visible=t==='call'?last:1,reuse=q==='reuse',order=reuse?1:visible;
      const old=order!==last,amountDiffers=old&&c==='different';
      return r&&r.same_object===reuse&&equal(r.selects,[1,reuse?0:1])&&equal(r.orders,[1,order])&&
        r.reader===visible&&r.writer===last&&r.released===last&&r.commits===last-1&&
        r.reply===(amountDiffers?'different':'match')&&r.origin===(old?'different':'match')&&
        r.gate===(old?'fail':'pass')&&r.reply_gate===(amountDiffers?'fail':'pass');
    })));
  }
  function renderVisibility(){
    const v=data.visibility,[change,query,tx]=selection,r=v.rows.find(entry=>matchesRow(entry,selection));
    const labels={
      equal:tr('Same amount','同额新单'),different:tr('New amount','异额新单'),unchanged:tr('No insert','不插入'),
      reuse:tr('Reuse result','复用结果'),clone:'.all()',fresh:tr('New query','新建查询'),
      session:tr('One transaction','共享事务'),call:tr('One per call','每次独立')
    };
    const money=id=>'£'+((id===1?v.initial_pence:v.insert_pence[change])/100).toFixed(2);
    const order=id=>tr('Order ','订单 ')+id;
    const [old,after]=r.orders;
    const oldOrder=r.gate==='fail',reused=r.same_object,shared=tx==='session';
    const controls=(name,index,values)=>`<fieldset><legend>${name}</legend><div>${values.map(k=>
      `<button data-vpick="${k}" aria-pressed="${selection[index]===k}">${labels[k]}</button>`).join('')}</div></fieldset>`;
    const step=(name,id,note,stale=false)=>`<li class="${stale?'v-old':''}"><span>${name}</span><b>${order(id)}</b>
      <em>${money(id)}</em><small>${note}</small></li>`;
    const code=`python -IB research/trigger_sets/visibility/run.py --case ${selection.join(' ')}`;
    const title=!r.commits?tr('No newer order exists','没有新订单'):
      reused?tr('No second SELECT','第二次没有执行 SELECT'):
      shared?tr('New object, old snapshot','对象换了，读到的快照没变'):
      tr('The second call sees order 2','第二次看到了订单 2');
    const explain=!r.commits?
      tr('All six configurations return the only order. This control cannot show whether a later insert would become visible.',
        '六种设置都返回唯一的订单。没有写入时，单看金额和来源无法区分它们。'):
      reused?(shared?
        tr('The evaluated QuerySet returned the very same object. A fresh query alone would still see the old snapshot. Compare a new transaction and a fresh query.',
          '查询集已求值，第二次沿用了同一个对象。只重新查询也会读到旧快照。试试同时换成独立事务和新查询。'):
        tr('The reader can see order 2. The tool reused the result of an evaluated QuerySet, so it never asked the database again.',
          '读连接已经能看到订单 2。工具沿用了已求值的 QuerySet，第二次没有再问数据库。')):
      shared?tr('A second SELECT built another object from order 1. The read transaction kept its earlier snapshot until it closed. Compare a separate transaction per call.',
        '第二次 SELECT 构造了另一个对象，但它仍来自订单 1。两次读取共用一个事务，直到事务结束才看得到订单 2。'):
      tr('A new SELECT runs after the writer commits, in a new read transaction. Both the amount and order match.',
        '写连接提交后，工具在新的读事务中重新查询。金额和来源都与最新订单一致。');
    const check=(name,gate)=>`<div class="v-check ${gate}" data-result="${gate}"><span>${name}</span><b>${svg(gate==='fail'?'same':'pass')}${gate==='pass'?tr('Pass','通过'):tr('Fail','未通过')}</b></div>`;
    const probe=(label,id)=>`<div><dt>${label}</dt><dd>${order(id)}</dd></div>`;
    const group=v.rows.filter(o=>o.case===change),failed=group.filter(o=>o.gate==='fail');
    const matrix=transactions.map(t=>`<div><span>${labels[t]}</span>${queries.map(q=>{
      const sample=group.find(o=>o.query===q&&o.transaction===t);
      const name=labels[t]+' · '+labels[q];
      return `<button class="${sample.gate}" data-vpair="${q}-${t}" aria-label="${name} · ${order(sample.orders[1])}"
        aria-pressed="${sample===r}">${svg(sample.gate==='fail'?'same':'pass')}${order(sample.orders[1])}</button>`;
    }).join('')}</div>`).join('');
    return `<div class="intro"><div class="kicker"><span>Django QuerySet</span><i></i>SQLite WAL</div>
      <h1>${titles().visibility}</h1><p>${tr('One buyer, two calls. Each call should read the latest committed order. Change the write, the query or the transaction and check which order actually came back.',
        '同一个买家查两次，每次都应返回调用前已提交的最新订单。改变写入、查询或事务，看第二次究竟拿到哪一笔。')}</p></div>
      ${menu()}
      <section class="card interactive v-lab">
        <div class="v-controls">
          <h2>${tr('Run conditions','复现实验')}</h2>
          ${controls(tr('Between calls','两次调用之间'),0,changes)}
          ${controls(tr('Second QuerySet','第二次查询'),1,queries)}
          ${controls(tr('Read transaction','读事务边界'),2,transactions)}
        </div>
        <div class="v-trace" aria-live="polite" data-measurement="${selection.join('-')}">
          <div class="panel-top"><h2>${title}</h2><span>${tr('Expected','预期')} · ${order(r.writer)}</span></div>
          <ol class="v-path">${step(tr('First read','首次读取'),old,'1 SELECT')}
            ${step(tr('Writer','写连接'),r.writer,r.commits?'COMMIT':tr('No insert','未写入'))}
            ${step(tr('Second read','第二次读取'),after,r.selects[1]+' SELECT',oldOrder)}</ol>
          <div class="v-checks">${check(tr('Amount only','只核对金额'),r.reply_gate)}${check(tr('Amount + source','金额与来源'),r.gate)}</div>
          <p>${explain}</p>
        </div>
      </section>
      <div class="v-notes">
        <section class="card">
          <h2>${tr('What did each connection see?','直接查数据库，各自能读到哪笔？')}</h2>
          <p>${tr('Three direct reads after the second call. The last probe runs outside the read transaction.',
            '第二次调用完成后才进行三次独立查询。最后一次确保读事务已结束。')}</p>
          <dl class="v-probe">${probe(tr('Writer','写连接'),r.writer)}${probe(tr('Reader','读连接'),r.reader)}${probe(tr('After close','事务结束后'),r.released)}</dl>
          <p>${tr('If the contract requires one consistent snapshot for both calls, the earlier order may be correct.',
            '这里要求每次都读最新记录。如果业务要求整段流程使用同一个快照，返回旧单可能符合约定。')}</p>
        </section>
        <section class="card">
          <h2>${tr('Compare all six reads','对照六种读法')}</h2>
          <p>${tr(`${labels[change]}. ${failed.length} of 6 return an older order. Amount checks miss ${failed.filter(x=>x.reply_gate==='pass').length}. Select a cell to inspect it.`,
            `${labels[change]}时，6 种读法中有 ${failed.length} 种返回旧单，只看金额漏掉 ${failed.filter(x=>x.reply_gate==='pass').length} 种。点选格子可复核。`)}</p>
          <div class="v-matrix"><div><span></span>${queries.map(k=>`<span>${labels[k]}</span>`).join('')}</div>${matrix}</div>
        </section>
      </div>
      <details class="card fold" id="replay"><summary>${tr('Replay this observation','在本机重跑这组对照')}<span>Django 5.2 ${svg('next')}</span></summary>
        <p>${tr('Run from the source root in a fresh Python process with Django 5.2. It replays the 18 local cases and 36 cold controls, then prints the selected row. The buyer and amounts are synthetic.',
          '在安装了 Django 5.2 的独立 Python 环境中，从源码根目录运行。程序会重建 18 组本地实验及 36 组冷启动对照，打印选中的结果。买家与金额均为合成数据。')}</p>
        <div class="command"><code id="cli">${code}</code><button type="button" data-op="copy">${svg('copy')}${tr('Copy','复制')}</button></div>
        <p class="copied" role="status"></p></details>`;
  }

  function render(focus,keepDetails=true){
    const expanded=keepDetails?[...view.querySelectorAll('details[open]')].map(d=>d.id):[];
    const c=data.cases[key],current=c?find(bits):null;
    document.documentElement.lang=zh?'zh-CN':'en';
    document.title=titles()[key]+' · RowProbeKit';
    $('#crumb').textContent=tr('Session research','连续调用实验');
    $('#lang').textContent=tr('中文','English');
    $('#lang').lang=zh?'en':'zh-CN';
    $('#lab').textContent=tr('Workbench','回到工作台');
    $('#home').href=$('#lab').href='../../index.html#view=history&lang='+(zh?'zh':'en');
    $('#foot').textContent=tr('Recorded examples · No connection to a live shop','离线实验 · 未连接在线商店');
    $('#source').textContent=tr('Source on GitHub ↗','源码与方法 ↗');
    $('#source').href='https://github.com/BryanXu3/RowProbeKit/tree/main/research/trigger_sets'+(c?'':'/'+key);
    const kind={order:tr('Order lookup','订单查询'),expense:tr('Expense lookup','报销查询'),constructed:tr('Constructed example','独立构造例')}[c?.kind];
    view.hidden=false;
    view.innerHTML=key==='visibility'?renderVisibility():key==='transfer'?renderTransfer():`<div class="intro">
      <div class="kicker"><span>${kind}</span><i></i>${key.toUpperCase()}</div>
      <h1>${titles()[key]}</h1><p>${intro()[key]}</p></div>
      ${menu()}
      <section class="card interactive" aria-label="${tr('Interactive session','交互式会话')}">
        <div class="editor">${stepBar(c)}</div>${evidence(c,current)}
      </section>
      <div class="columns">${minima(c,current)}${whatChanged(c)}</div>
      ${trace(current)}${catalog(c,current)}${costs(c)}${study()}${replay()}`;
    for(const id of expanded) if($('#'+id)) $('#'+id).open=true;
    if(focus) $(focus)?.focus({preventScroll:true});
  }
  function paint(focus,keep=true){
    syncSelection(fragment());
    render(focus,keep);
  }
  // A rapid series of edits can exhaust the browser's history update budget.
  // Replacing just the fragment also dispatches hashchange. Keep the current
  // controls, focus and preview when the event reflects our own edit.
  const editedLinks=[];
  function syncSelection(hash){
    $('#route-warning').hidden=true;
    if(location.hash===hash)return;
    try { history.replaceState(history.state,'',hash); } catch { /* Same-document fallback below. */ }
    if(location.hash===hash)return;
    const oldURL=location.href;
    try { location.replace(hash); } catch { /* Some local viewers disable navigation. */ }
    if(location.hash===hash) editedLinks.push([oldURL,location.href]);
    else $('#route-warning').hidden=false;
  }
  function ownEdit(event){
    if(!event)return false;
    const i=editedLinks.findIndex(([a,b])=>event.oldURL===a && event.newURL===b);
    if(i<0)return false;
    editedLinks.splice(0,i+1);
    return true;
  }
  function read(event){
    if(ownEdit(event))return;
    $('#route-warning').hidden=true;
    const observation=/^#visibility(-zh)?(?:-(equal|different|unchanged)-(reuse|clone|fresh)-(session|call))?$/.exec(location.hash);
    if(observation){
      key='visibility';zh=!!observation[1];selection=observation[2]?observation.slice(2):['equal','clone','session'];
      render(null,false);return;
    }
    const alternate=/^#transfer(-zh)?(?:-(original|shortest|minimal|combined|focused_trial|minimal_trial))?$/.exec(location.hash);
    if(alternate){
      key='transfer';zh=!!alternate[1];strategy=alternate[2]||'minimal';render(null,false);return;
    }
    const match=/^#(v05|v10|v13|repeat|constructed|uncertain)(-zh)?(?:-([01]{1,7}))?$/.exec(location.hash||'#v05');
    if(!match || (match[3] && match[3].length!==data.cases[match[1]].prefix.length-1)){
      view.hidden=false;
      view.innerHTML='<section class="card unavailable"><h1>Unknown session · 未找到这组调用</h1><a href="#v05">Open the order example · 查看订单案例</a></section>';
      return;
    }
    key=match[1];zh=!!match[2];bits=match[3]||full();budget='repeat';
    render(null,false);
  }
  function flip(i){
    bits=bits.slice(0,i)+(bits[i]==='0'?'1':'0')+bits.slice(i+1);
  }
  view.addEventListener('click',async e=>{
    const button=e.target.closest('button');
    if(!button) return;
    const c=data.cases[key], info=button.dataset;
    if(info.op==='copy'){
      try{
        await navigator.clipboard.writeText($('#cli').textContent);
        if($('.copied')) $('.copied').textContent=tr('Copied','已复制');
      }catch{
        if(!$('#cli'))return;
        const r=document.createRange();r.selectNodeContents($('#cli'));
        getSelection().removeAllRanges();getSelection().addRange(r);
        $('.copied').textContent=tr('Command selected. Copy it with your keyboard.','已选中命令，请手动复制。');
      }
      return;
    }
    if(key==='visibility' && info.vpick){
      const field=[changes,queries,transactions].findIndex(options=>options.includes(info.vpick));
      if(field<0)return;
      selection[field]=info.vpick;
    }else if(key==='visibility' && info.vpair){
      const [query,tx]=info.vpair.split('-');
      if(!queries.includes(query)||!transactions.includes(tx))return;
      selection=[selection[0],query,tx];
    }else if(key==='transfer' && Object.hasOwn(plans(),info.policy)) strategy=info.policy;
    else if(info.op==='reset') bits=full();
    else if(info.step!==undefined||info.edit!==undefined) flip(Number(info.step??info.edit));
    else if(info.min!==undefined) bits=maskFor(c.minimal[+info.min]);
    else if(info.row!==undefined) bits=maskFor(c.sequences[+info.row].path);
    else if(info.mask!==undefined) bits=info.mask;
    else if(info.budget) budget=info.budget;
    else return;
    const keyName=Object.keys(info)[0];
    paint(`[data-${keyName}="${info[keyName]}"]`);
    if(info.vpair!==undefined) $('.v-trace').scrollIntoView({block:'nearest'});
    if(info.row!==undefined || ((info.mask||info.edit!==undefined||info.min!==undefined) &&
        $('.interactive').getBoundingClientRect().bottom<118)){
      $('.interactive').scrollIntoView({block:'start'});
    }
  });
  view.addEventListener('change',event=>{
    if(event.target.name==='fixture') location.hash=event.target.value+(zh?'-zh':'');
  });
  $('#lang').addEventListener('click',()=>{
    if(view.hidden || !data) return;
    if(view.querySelector('.unavailable')){location.hash='v05-zh';return;}
    zh=!zh;paint('#lang');
  });
  let ready=false;
  try{ready=validate();}catch{/* A partial projection is never a verdict. */}
  if(!ready){
    $('#error').hidden=false;
    $('#lang').disabled=true;
    return;
  }
  window.addEventListener('hashchange',read);
  read();
})();
