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
    display:tr('Which order set the price?', '卡片上的金额来自哪一单？'),
    orders:tr('A query ran. Did it fetch an order?','执行过查询，就取回了订单吗？'),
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
    if(data?.schema!=='trigger-view/8') return false;
    let hash=2166136261;
    for(const c of JSON.stringify(data)) hash=Math.imul(hash^c.charCodeAt(0),16777619);
    if((hash>>>0)!==snapshot.stamp) return false;
    return checkDisplay(data.display) && checkOrders(data.orders) && checkVisibility(data.visibility) && validateTransfer(data.transfer) && ids.every(k=>{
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
  const fragment=()=> '#'+key+(zh?'-zh':'')+(key==='display'?'-'+displayPick.join('-'):key==='orders'?'-'+orderPick.join('-'):key==='visibility'?'-'+selection.join('-')+enginePath():key==='transfer'?'-'+strategy:bits===full()?'':'-'+bits);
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
    const active=['orders','display'].includes(key)?'visibility':key;
    return `<div class="casebar"><nav aria-label="${tr('Recorded examples','切换记录')}">
      ${menuIds.map(k=>`<a href="#${k}${zh?'-zh':''}" ${k===active?'aria-current="page"':''}>${names()[k]}</a>`).join('')}
      </nav><label>${tr('Example','切换案例')}<select name="fixture">
        ${menuIds.map(k=>`<option value="${k}" ${active===k?'selected':''}>${names()[k]}</option>`).join('')}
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
  const engines=['wal','rc','rr','serial'];
  let dialect='wal',selection=['equal','clone','session'];
  const readRows=(v,k)=>k==='wal'?v.rows:v.postgres[k];
  const engineLabel=k=>({
    wal:'SQLite WAL',rc:tr('Read Committed','读已提交'),
    rr:tr('Repeatable Read','可重复读'),serial:tr('Serializable','可串行化')
  })[k];
  const dbLabel=k=>k==='wal'?'SQLite WAL':'PostgreSQL 17 · '+engineLabel(k);
  const enginePath=()=>dialect==='wal'?'':'-'+dialect;
  const matchesRow=(r,[c,q,t])=>r.case===c && r.query===q && r.transaction===t;
  function checkVisibility(v){
    if(v?.format!=='rowprobekit/visibility-v1'||v.rows.length!==18||v.initial_pence!==4200||
        v.passes!==2||v.cold_gates.pass!==36||v.counts.candidate.selects!==132||
        !equal(changes.map(k=>v.insert_pence[k]),[4200,5700,null]))return false;
    return engines.every(k=>readRows(v,k).length===18 && changes.every(c=>queries.every(q=>transactions.every(t=>{
      const r=readRows(v,k).find(entry=>matchesRow(entry,[c,q,t]));
      const last=c==='unchanged'?1:2,visible=t==='call'||k==='rc'?last:1,reuse=q==='reuse',order=reuse?1:visible;
      const old=order!==last,amountDiffers=old&&c==='different';
      if(k!=='wal'&&(!r||r.isolation!==k||r.finding!==(!old?'current':visible!==last?'reader_behind':'reuse_possible'))) return false;
      return r&&r.same_object===reuse&&equal(r.selects,[1,reuse?0:1])&&equal(r.orders,[1,order])&&
        r.reader===visible&&r.writer===last&&r.released===last&&r.commits===last-1&&
        r.reply===(amountDiffers?'different':'match')&&r.origin===(old?'different':'match')&&
        r.gate===(old?'fail':'pass')&&r.reply_gate===(amountDiffers?'fail':'pass');
    }))));
  }
  // The normal storefront and wrapper controls share the original Oscar view.
  const orderModes=['native','held','reuse','reuse_count','missing_origin'];
  let orderPick=['equal','reuse_count','rows'];
  const readTabs=()=>`<nav class="read-tabs" aria-label="${tr('Read experiment','选择读实验')}">
    <a href="#visibility${zh?'-zh':''}" ${key==='visibility'?'aria-current="page"':''}>Django QuerySet</a>
    <a href="#orders${zh?'-zh':''}" ${key==='orders'?'aria-current="page"':''}>${tr('Oscar order history','Oscar 订单历史')}</a>
    <a href="#display${zh?'-zh':''}" ${key==='display'?'aria-current="page"':''}>${tr('Order card','卡片显示')}</a></nav>`;
  // Both validators use independent replays. The marker is a held-out oracle.
  const cardModes=['normal','honest_old','wrong_display','wrong_claim','missing_rows','reuse','substitute','hidden','broken'];
  let displayPick=['equal','wrong_display'];
  function checkDisplay(d){
    const t=d.timing;
    if(t.launches!==5 || t.blocks_per_launch!==24 || !equal(t.queries,[2,3,3,6]))return false;
    for(const mode of ['normal','wrong_display']){
      const r=t.controls[mode],items=[...r.deltas,...r.medians];
      if(r.deltas.length!==5||r.medians.length!==4||!items.every(Number.isFinite)||
         r.medians.some(x=>x<=0))return false;
    }
    const cost=c=>[c.sessions,c.first,c.writer,c.lookup,c.probe,c.marker,c.marker_renders,c.total_selects];
    if(!equal(cost(d.costs.single),[36,72,36,64,28,0,0,200])||
       !equal(cost(d.costs.paired),[72,144,72,128,48,0,64,392]))return false;
    if(d.rows.length!==18||d.passed.declared!==2||d.passed.paired!==0||d.passed.observed!==0||
       d.moved.pass!==2||d.moved.fail!==1||d.moved.review!==3||d.indexing.length!==3)return false;
    if(!d.indexing.every((i,n)=>i.strategy===['index','rescan','preload'][n]&&i.selects===[2,3,2][n]&&
       i.page_rows===[1,3,2][n]&&i.equal===[null,true,true][n]&&i.identical===[null,false,true][n]))return false;
    return d.rows.every((r,i)=>{
      const mode=cardModes[i%9],change=i<9?'equal':'different';
      const claim=['honest_old','wrong_claim','reuse'].includes(mode)?'older':'latest';
      const displayed=({honest_old:'older',wrong_display:'older',hidden:'older',reuse:'reused',
        substitute:'detached',broken:'error'})[mode]||'latest';
      const binding=mode==='broken'?null:mode==='hidden'?'unbound_output':mode==='substitute'?'unbound_object':'bound';
      const reply=mode==='broken'?'unknown':change==='different'&&['older','reused'].includes(displayed)?'different':'match';
      const count=mode==='reuse'?0:2;
      const projection=(test,origin,observed)=>{
        const [gate,cause]=mode==='broken'?['error','lookup_error']:mode==='missing_rows'?['review','fetch_unknown']:
          observed&&binding!=='bound'?['review','lookup_unknown']:mode==='reuse'?['fail','reuse_possible']:
          origin==='older'?['fail','wrong_origin']:reply==='different'?['fail','wrong_reply']:['pass','current'];
        return test.verdict===gate&&test.finding===cause&&test.probe_selects===(['pass','fail'].includes(gate)?1:null);
      };
      const g=r.gate, selected=r.observed.finding==='lookup_unknown'?'selection_unknown':r.observed.finding;
      const finding=({wrong_display:'wrong_selection',wrong_claim:'wrong_claim',substitute:'selection_unknown',
        hidden:reply==='different'?'wrong_reply':'selection_unknown'})[mode]||r.declared.finding;
      return g.declared===r.declared.finding&&g.selected===selected&&g.single===r.paired&&g.finding===finding&&
        g.probe_selects===(r.fetched_rows===null?0:1)&&g.paired_selects===2*count&&
        g.paired_probes===((r.declared.probe_selects??0)+(r.observed.probe_selects??0))&&
        r.mode===mode&&r.case===change&&r.claim===claim&&r.displayed===displayed&&r.reply===reply&&
        r.binding===binding&&r.selects===count&&r.page_rows===count&&
        r.fetched_rows===(['broken','missing_rows'].includes(mode)?null:count)&&
        projection(r.declared,claim,false)&&projection(r.observed,displayed,true)&&
        r.paired===['error','fail','review','pass'].find(g=>[r.declared.verdict,r.observed.verdict].includes(g));
    });
  }
  function cardTimings(t){
    const {normal,wrong_display:wrong}=t.controls;
    const labels=[tr('Read only','仅业务查询'),tr('Claim only','只查声明'),tr('Both at once','同次核对'),tr('Two runs','分开重放')];
    const timingRow=(label,i)=>`<tr><th scope="row">${label}</th><td>${t.queries[i]}</td>
      <td>${normal.medians[i].toFixed(1)}</td><td>${wrong.medians[i].toFixed(1)}</td></tr>`;
    const extent=Math.max(10,Math.ceil(Math.max(...normal.deltas.map(Math.abs),...wrong.deltas.map(Math.abs))/10)*10);
    const delta=(list,label)=>{
      const mid=[...list].sort((a,b)=>a-b)[2];
      const formatted=v=>(v>0?'+':'')+v.toFixed(1);
      return `<div class="d-delta">
        <div><b>${label}</b><strong>${formatted(mid)} μs</strong></div>
        <div class="d-plot" aria-hidden="true">${list.map((v,i)=>
          `<i style="--y:${5+i*6}px;--x:${50+47.5*(v/extent)}%"></i>`).join('')}</div>
        <small>${list.map(formatted).join(' · ')}</small>
      </div>`;
    };
    const a=tr('Correct order','显示新单'), b=tr('Older order','显示旧单');
    return `<details class="card fold d-clocks" id="display-timing">
      <summary><span>${svg('next')}${tr('What does one more check cost?','再核对最终对象，多花多少时间？')}</span></summary>
      <p>${tr('Two separate £42 controls on SQLite. Each of five Python processes ran all 24 orderings of the four methods. Times cover the second read through its decision. Each column reports the median of the five process medians in microseconds.',
        '另取两组同价对照，每笔均为 £42。5 个 Python 进程分别跑完四种方法的 24 种先后顺序。计时从第二次读取到判定结束，每列取 5 个进程中位数的中位数，单位为微秒。')}</p>
      <table><thead><tr><th scope="col">${tr('Method','核对方式')}</th><th scope="col">SELECT</th>
        <th scope="col">${a}</th><th scope="col">${b}</th></tr></thead><tbody>${labels.map(timingRow).join('')}</tbody></table>
      <h3>${tr('Increment over checking the claim alone','同次核对与只查声明的耗时差')}</h3>
      <p>${tr('Subtract times within each matched block first. Each dot is one process median. Left of zero is faster, right is slower. The mixed signs suggest caution when interpreting small gaps.',
        '先在同一组中计算耗时差，再取中位数。每个点代表一个进程，竖线左侧为更快，右侧为更慢。两侧都有观测值，微小差异要谨慎解读。')}</p>
      <div class="d-pairs">${delta(normal.deltas,a)}${delta(wrong.deltas,b)}</div>
      <p>${tr(`Same scale, −${extent} to +${extent} μs. Timings exclude database setup, initial reads, writes and marker replays. The bare read gives no verdict. All runs used local synthetic records with no network.`,
        `两图范围相同，均为 −${extent} 至 +${extent} 微秒。仅查询时没有检查结论。计时不含建库、首次读取、写入及标记重放。实验使用本机 SQLite 合成数据，无网络链路。`)}</p>
      <a href="https://github.com/BryanXu3/RowProbeKit/tree/main/integrations/oscar_visibility/selection/cost">${tr('Timing method and observations','计时方法与原始观测')} ↗</a>
    </details>`;
  }

  function renderDisplay(){
    const [change,mode]=displayPick, d=data.display;
    const r=d.rows.find(row=>row.case===change&&row.mode===mode);
    const names={
      normal:tr('Both use the latest order','声明与显示都用新单'),
      wrong_display:tr('Show the older order','声明新单，显示旧单'),
      wrong_claim:tr('Declare the older order','声明旧单，显示新单'),
      honest_old:tr('Both use the older order','声明与显示都用旧单'),
      reuse:tr('Reuse the previous card','复用上次的订单对象'),
      missing_rows:tr('Withhold cursor evidence','不提供取行证据'),
      substitute:tr('Use a copy with the same key','换成同主键的新对象'),
      hidden:tr('Observe an unused expression','记录一次未显示的调用'),
      broken:tr('Raise a rendering error','模拟渲染异常')
    };
    const reasons={
      normal:tr('The page contains the chosen order. The controller declares it and the final filter displays it. Both checks agree with the independent receipt.',
        '选中的订单来自本次查询页，控制器声明的订单和最终格式化的订单都与写入回执一致。'),
      honest_old:tr('The controller and template agree with each other. Both point to the earlier order, which disagrees with the committed receipt.',
        '控制器和模板意见一致，却一起指向了旧单。独立的写入回执能发现两边都选错了。'),
      wrong_display:change==='equal'?tr('Both orders cost £42. A valid key in the fetch log and the correct amount let the declaration pass. The final price filter received the older object.',
        '两笔都是 £42。新单确实被取回，金额也正确，单看声明就会通过。最终格式化金额的过滤器拿到的却是旧单。'):
        tr('Now the two prices differ. Even the declaration check catches the stale total. Switch to the same price to see why the last object matters.',
        '改价后，旧单金额对不上，单看声明也会发现异常。切回同价，就能看到核对最终对象的作用。'),
      wrong_claim:tr('The card displays the right order. The controller still points to the old key. Checking just the final output would miss a false audit record.',
        '卡片确实显示了新单，但控制器留下的是旧单主键。只看最终显示会漏掉这条错误的审计记录。'),
      missing_rows:tr('The fixture knows which rows arrived, but it withheld that evidence from both checks. A correct price cannot fill the gap.',
        '样例记录了取回的行，但两次检查都没有拿到这份证据。金额正确也无法据此放行。'),
      reuse:tr('The card uses the previous object. The second lookup returned no fresh rows. The independent reader can already see the new order.',
        '卡片沿用了上一次的对象。第二次没有取回新行，独立读端已经能看到新订单。'),
      substitute:tr('A copy has the same key and price as the new order. It is a different Python object from every row in this page. The observer cannot bind it to this read.',
        '副本的主键和金额都和新单一致，却不是这批取回的 Python 对象之一。观察器无法确认它来自本次读取。'),
      hidden:tr('The filter sees the new order in an unused expression. A separate formatter supplies the visible price. The observer abstains. A later marker replay identifies the old order.',
        '过滤器在未使用的表达式里见过新单，实际金额由另一处输出。观察器无法确认来源，事后标记重放才认出旧单。'),
      broken:tr('Rendering stopped before a price reached the card. Neither check has a completed response to validate. The error stays separate from a wrong order.',
        '渲染在输出金额前中断，两次检查都没有完整响应可核对。这里单独记为运行异常。')
    };
    const gate=g=>({pass:tr('Pass','通过'),fail:tr('Fail','不通过'),review:tr('Review','需复核'),error:tr('Error','运行异常')})[g];
    const badge=g=>svg(g==='review'?'unknown':g==='pass'?'pass':'same')+gate(g);
    const latest=change==='equal'?'£42.00':'£57.00';
    const row=(label,id,style='')=>{
      const early=id==='older'||id==='reused',missing=id==='error';
      const item=missing?tr('No card','无输出'):id==='detached'?tr('Copy of #2','新单副本'):
        early?tr('Order #1','旧单 #1'):tr('Order #2','新单 #2');
      return `<div class="o-row ${style}"><span>${label}</span><b>${item}</b><strong>${missing?'—':early?'£42.00':latest}</strong></div>`;
    };
    const proof=(label,result)=>`<div class="d-proof" data-outcome="${result.verdict}"><span>${label}</span>
        <b>${badge(result.verdict)}</b><code>${result.finding}</code></div>`;
    const stat=(label,x,desc)=>`<div><dt>${label}</dt><dd>${x}</dd><p>${desc}</p></div>`;
    const shade=x=>x==='latest'?'o-match':x==='older'||x==='reused'?'o-wrong':'';
    const g=r.gate,costs=d.costs;
    const bar=(kind,label)=>{
      const c=costs[kind],fraction=c.total_selects/costs.paired.total_selects;
      return `<div class="d-bar" data-run="${kind}">
        <span>${label}</span><div aria-hidden="true"><i style="width:${100*fraction}%"></i></div>
        <strong>${c.total_selects}</strong></div>`;
    };
    const command=`python -IB integrations/oscar_visibility/selection/single/run.py --case ${change} ${mode}`;
    return `<div class="intro"><div class="kicker"><span>django-oscar 4.2.1</span><i></i>Django Template</div>
      <h1>${titles().display}</h1><p>${tr('A buyer places a second order. A local card should show the latest total. Compare the controller’s recorded key with the object passed to the price filter.',
      '顾客又下了一单，卡片应显示最新订单的金额。比较控制器记下的订单主键和模板最后用来显示金额的对象。')}</p></div>
      ${menu()}${readTabs()}
      <section class="card interactive v-lab d-lab">
        <div class="v-controls">
          <fieldset><legend>${tr('Price of the second order','第二笔订单金额')}</legend>
            <div>${['equal','different'].map((v,i)=>`<button data-display="${v}" aria-pressed="${v===change}">${i?tr('£57 · different','£57 · 改价'):tr('£42 · same','£42 · 同价')}</button>`).join('')}</div>
          </fieldset>
          <label for="d-mode">${tr('Card behavior','订单卡片行为')}</label>
          <select id="d-mode">${Object.entries(names).map(([k,v])=>`<option value="${k}" ${mode===k?'selected':''}>${v}</option>`).join('')}</select>
          <div class="d-checks">
            ${proof(tr('Controller key','核对控制器声明'),r.declared)}
            ${proof(tr('Final object','核对最终对象'),{...r.observed,finding:g.selected})}
          </div>
        </div>
        <div class="v-trace o-result" data-display-key="${change}-${mode}" data-verdict="${g.single}" data-finding="${g.finding}" aria-live="polite">
          <div class="panel-top"><h2>${tr('One read, two checks','同一次读取，核对两处来源')}</h2><span class="o-badge">${badge(g.single)}</span></div>
          <div class="o-rows">
            ${row(tr('Latest commit','最新提交'),'latest')}
            ${row(tr('Declared','声明来源'),r.claim,shade(r.claim))}
            ${row(tr('Display replay','显示重放'),r.displayed,shade(r.displayed))}
          </div>
          <div class="d-reason"><h2 class="o-title">${names[mode]}</h2><code>${g.finding}</code></div><p>${reasons[mode]}</p>
          <small>${tr('The reference run identifies the displayed order with a separate marker render. The single check never sees that answer.',
            '“显示重放”取自独立对照实验。单次核对不执行标记重放，也读不到这份答案。')}</small>
        </div>
      </section>
      <section class="card o-receipts d-counts">
        <div class="panel-top"><h2>${tr('What the second read recorded','第二次读取留下的证据')}</h2><span>${tr('Per session','每次独立运行')}</span></div>
        <dl class="o-numbers">
          ${stat('SELECT',r.selects,r.selects?'COUNT + SELECT':tr('Page reused','复用上次结果'))}
          ${stat(tr('Rows fetched','实际取回行数'),r.page_rows,tr('From the page query','分页查询'))}
          ${stat(tr('Rows reported','可核对行数'),r.fetched_rows??'—',tr('Available to the checker','观察器提供'))}
          ${stat(tr('Probe queries','独立探针查询'),g.probe_selects,g.probe_selects?tr('Shared by both checks','两处共用一次'):tr('Stopped early','提前停止'))}
        </dl>
        <p>${tr('Across 18 local controls, eight displayed an old order. Checking declarations let two of the eight pass. Checking both sides caught one and held the other for review.',
          '18 组本地对照里，有 8 组实际显示了旧单。只核对声明会放过其中 2 组。两边都查时，1 组明确失败，另 1 组留待复核。')}</p>
      </section>
      <section class="card o-receipts d-cost" aria-labelledby="d-cost-title">
        <div class="panel-top"><h2 id="d-cost-title">${tr('Does it need a second run?','需要把业务再跑一遍吗？')}</h2><span>${tr('Total SELECTs','SELECT 总数')}</span></div>
        ${bar('paired',tr('Separate runs','分开重放'))}
        ${bar('single',tr('Shared read','同次核对'))}
        <p>${tr('Both methods agreed on all 18 controls. Across two passes, sharing each read took 36 sessions instead of 72. Counts include the initial read, writer check, lookup and probe.',
          '18 组对照的结论全部一致。每组重复两轮，同一次读取核对两处来源共用 36 个会话，分开重放需要 72 个。统计包括首次读取、写端确认、再次查询和探针。')}</p>
      </section>
      ${cardTimings(d.timing)}
      <details class="card fold" id="display-notes"><summary><span>${svg('next')}${tr('Can an observer change the query?','观察器本身会改变查询吗？')}</span></summary>
        <p>${tr('Yes. Indexing the lazy Oscar page used two SELECTs and fetched one order. Scanning again after rendering took the total to three SELECTs and three rows. The same key now referred to another Python object. Loading the page up front took two SELECTs and two rows and preserved object identity.',
        '会。直接按下标访问 Oscar 惰性分页，执行 2 次 SELECT，取回 1 行。渲染后再遍历，总计 3 次 SELECT、3 行，同一主键对应的对象已经变了。先物化整页需 2 次 SELECT、2 行，随后按原对象核对。')}</p>
        <p>${tr('The unmodified Oscar view supplies the orders. The controller and template are local controls. The paired reference ran 64 extra marker renders without SQL. It assumes deterministic output from a fixed template. Single checks trust the cursor log and final formatter.',
        '原版 Oscar 视图提供订单，控制器与卡片均为本地对照。分开重放时，另做的 64 次标记渲染没有查询数据库。重放依赖固定模板和确定性输出，单次核对则依赖可信的游标记录与最终格式化函数。')}</p>
      </details>
      <details class="card fold" id="replay"><summary><span>${svg('terminal')}${tr('Reproduce this card','在本机复现这张卡片')}</span></summary>
        <p>${tr('Use the pinned Oscar environment from the source link below. Run from the repository root.','按页尾的源码与方法准备指定版本的 Oscar 环境，从仓库根目录运行。')}</p>
        <div class="command"><code id="cli">${command}</code><button data-op="copy">${svg('copy')}${tr('Copy','复制')}</button></div>
        <p class="copied" role="status"></p>
        <p>${tr('Expected exit code','当前案例预期退出码')} <code>${({pass:0,fail:1,review:3,error:2})[g.single]}</code> ·
          <a href="https://github.com/BryanXu3/RowProbeKit/blob/main/examples/django_selection.py">${tr('Minimal Django example','查看最小 Django 示例')} ↗</a></p></details>`;
  }


  function checkOrders(report) {
    const {rows,counts}=report;
    if(rows.length!==15||counts.sessions!==30||counts.updates!==20||counts.first_selects!==60||
        counts.selects!==42||counts.probe_selects!==24||counts.writer_selects!==30||counts.released_selects!==30)return false;
    return changes.every(change=>orderModes.every(mode=>{
      const r=rows.find(row=>row.case===change&&row.mode===mode);
      const cached=['reuse','reuse_count'].includes(mode),hidden=mode==='missing_origin';
      const inserted=change!=='unchanged',fresh=mode==='native'||hidden,stale=inserted&&!fresh;
      const diagnosis=hidden?'lookup_unknown':!stale?'current':mode==='held'?'reader_behind':
        mode==='reuse'?'reuse_possible':'wrong_origin';
      return r&&r.first_selects===2&&r.selects===(cached?Number(mode==='reuse_count'):2)&&
        r.updates===Number(inserted)&&equal(r.order_counts,[1,Number(mode!=='reuse')])&&
        equal(r.page_rows,[1,cached?0:1+Number(inserted&&fresh)])&&r.same_object===cached&&
        r.returned===(inserted&&fresh?'new':'prior')&&r.released===(inserted?'new':'prior')&&
        r.origin===(hidden?'unknown':stale?'different':'match')&&r.reply===(stale&&change==='different'?'different':'match')&&
        r.reader===(hidden?'unknown':inserted&&mode==='held'?'previous':'current')&&r.probe_selects===(hidden?null:1)&&
        r.verdict===(hidden?'review':stale?'fail':'pass')&&r.finding===diagnosis&&
        r.with_rows===(stale&&cached?'reuse_possible':diagnosis);
    }));
  }
  function renderOrders(){
    const [change,mode,evidence]=orderPick;
    const r=data.orders.rows.find(row=>row.case===change&&row.mode===mode);
    const full=evidence==='rows',finding=full?r.with_rows:r.finding;
    const labels={
      equal:tr('Same amount','同额新单'),different:tr('New amount','异额新单'),unchanged:tr('No insert','不插入'),
      native:tr('Original view','原版视图'),held:tr('Hold an outer transaction','共用外层读事务'),
      reuse:tr('Reuse the page','复用上次页面'),reuse_count:tr('Count, then reuse','只查总数，再用旧页面'),
      missing_origin:tr('Withhold the order key','隐藏订单来源'),
      statements:tr('Queries only','只计查询'),rows:tr('Include fetched rows','补充取行记录')
    };
    const title={
      current:tr('The latest order matches','订单与最新记录一致'),
      reader_behind:tr('The reader still sees the old order','读连接还停在旧订单'),
      wrong_origin:tr('The order key is wrong','返回的订单来源不符'),
      reuse_possible:tr('The result may have been reused','可能复用了旧结果'),
      lookup_unknown:tr('The selected order key is missing','没有提供选中订单的来源')
    }[finding];
    const why={
      current:!r.updates?tr('No new order was committed. The original order still answers the question, even if the page was reused.',
        '没有新单提交。原订单仍然是最新一笔，即使复用页面也能答对。'):tr('The original Oscar view counted orders and fetched the updated page. Its first order matches the independent writer check.',
        '原版 Oscar 视图先统计订单数，再取回更新后的页面。第一笔订单与写连接独立回查的结果一致。'),
      reader_behind:tr('The fresh page query and the independent reader probe both saw the prior order. After leaving the outer transaction a new read saw the insert.',
        '页面重新执行了查询，独立探针也只看见旧订单。退出外层读事务后再查，才能看到新单。'),
      wrong_origin:tr('The checker detected a different order with a current reader. A statement ran, but its count alone cannot tell whether any orders were loaded. Include row evidence to see what changed.',
        '读连接能看到新单，业务却返回旧单。执行过一次查询，单凭次数无法判断有没有取回订单。补充取行记录再看。'),
      reuse_possible:mode==='reuse_count'?tr('The only statement counted orders. A trusted cursor recorded zero order rows. The probe saw the new order. This points to reuse without proving which cache supplied it.',
        '唯一的查询只统计订单总数。独立游标没有取回订单行，探针却能读到新单。可以怀疑复用了旧结果，具体来自哪一层仍需排查。'):
        tr('No SELECT ran during the second lookup, yet the separate reader probe saw the latest order. Check for reuse outside the database.',
        '第二次查询没有执行 SELECT，读连接上的独立探针却能看到新单。先排查数据库外的结果复用。'),
      lookup_unknown:tr('The fixture knows what was returned, but the application withheld its source key. Even a complete list of fetched rows cannot tell the checker which one supplied the reply.',
        '实验记录知道页面返回了哪一笔。业务没有提供选中订单的来源，即使看见全部取回的行，检查器也不能代替它认定实际使用了哪一行。')
    }[finding];
    const field=(name,index,choices)=>`<fieldset><legend>${name}</legend><div>${choices.map(value=>
      `<button data-shop="${value}" aria-pressed="${orderPick[index]===value}">${labels[value]}</button>`).join('')}</div></fieldset>`;
    const sell=tr('Order ','订单 '),returned=r.returned==='new'?2:1,committed=r.updates?2:1;
    const price=n=>n===2&&change==='different'?'£57.00':'£42.00';
    const order=(n,tag,kind='')=>`<div class="o-row ${kind}"><span>${tag}</span><b>${sell+n}</b><strong>${price(n)}</strong></div>`;
    const verdict=({pass:tr('Pass','通过'),fail:tr('Fail','不通过'),review:tr('Review','需复核')})[r.verdict];
    const selected=orderPick.join('-');
    const code=`python -IB integrations/oscar_visibility/run.py --case ${change} ${mode}${full?' --with-rows':''}`;
    const stat=(name,value,copy)=>`<div><dt>${name}</dt><dd>${value}</dd><p>${copy}</p></div>`;
    const status=tr('Returned','实际返回');
    const statement=r.selects===2?'COUNT + SELECT':r.selects?'COUNT':tr('No query','没有执行');
    return `<div class="intro"><div class="kicker"><span>django-oscar 4.2.1</span><i></i>OrderHistoryView</div>
      <h1>${titles().orders}</h1>
      <p>${tr('The same customer opens order history twice. Compare the original view with four local controls. The first order on the second page load should match the latest committed order.',
      '同一位顾客两次打开历史订单。比较 Oscar 原版视图与四组本地对照，第二次打开时排在首位的订单应当是已提交的最新一笔。')}</p></div>
      ${menu()}${readTabs()}
      <section class="card interactive v-lab o-lab">
        <div class="v-controls">
          ${field(tr('Between page loads','两次打开之间'),0,changes)}
          ${field(tr('Lookup behavior','读取方式'),1,orderModes)}
          ${field(tr('Evidence for the checker','提供给检查器的证据'),2,['statements','rows'])}
        </div>
        <div class="v-trace o-result" data-order="${selected}" data-verdict="${r.verdict}" aria-live="polite">
          <div class="panel-top"><h2>${tr('Which order came back?','页面返回了哪笔订单？')}</h2>
          <span class="o-badge">${svg(r.verdict==='review'?'unknown':r.verdict==='pass'?'pass':'same')}${verdict}</span></div>
          <div class="o-rows">${order(1,tr('First visit','第一次打开'))}
            ${order(committed,tr('Expected now','本次应返回'))}
            ${order(returned,status,returned===committed?'o-match':'o-wrong')}</div>
          <h2 class="o-title">${title}</h2><p>${why}</p>
          <div class="o-finding"><code>${finding}</code><small>${r.reply==='match'?tr('Amount matches','金额相同'):tr('Amount differs','金额不同')}</small></div>
        </div>
      </section>
      <section class="card o-receipts">
        <div class="panel-top"><h2>${tr('What the second lookup read','第二次打开时实际读取了什么')}</h2>
          <span>${tr('Independent fixture log','实验端独立记录')}</span></div>
        <dl class="o-numbers">
          ${stat('SELECT',r.selects,statement)}
          ${stat(tr('Order rows fetched','订单取行'),r.page_rows[1],full?tr('Shared with the checker','已交给检查器'):tr('Hidden from the checker','未交给检查器'))}
          ${stat(tr('Same object','复用同一对象'),r.same_object?tr('Yes','是'):tr('No','否'),tr('Observed in the test','由测试代码观察'))}
          ${stat(tr('Fresh probe','独立探针'),r.reader==='unknown'?'—':sell+(r.reader==='previous'?1:committed),
            r.probe_selects===null?tr('Skipped','未执行'):tr('One extra SELECT','另用 1 次 SELECT'))}
        </dl>
        <p>${tr('Both runs check the selected source and amount. Adding row evidence changed the diagnosis in 2 of 15 cases. All pass, fail and review decisions stayed the same.',
          '两种设置都会核对业务选中的来源和金额。补充取行记录后，15 组里有 2 组改变了原因判断，是否通过的结论都没有改变。')}</p>
      </section>
      <details id="order-notes" class="card fold"><summary><span>${svg('next')}${tr('Test boundary and query cost','覆盖范围与查询成本')}</span></summary>
        <p>${tr('The unmodified Oscar order history view passed all three conditions. Holding a transaction, reusing a page or hiding a key are local controls. The test calls the view and evaluates its page without login, middleware or HTML rendering.',
        '未改动的 Oscar 历史订单视图在三种写入条件下都通过。共用读事务、复用页面和隐藏来源由本地对照引入。实验调用视图并读取分页结果，未覆盖登录、中间件与 HTML 渲染。')}</p>
        <p>${tr('Each evidence setting runs 15 conditions twice with a disposable SQLite WAL database. The 186 SELECTs cover 60 initial reads, 42 second reads, 24 probes, 30 writer checks and 30 final reads. Setup and fixture writes are excluded.',
        '每种证据设置都在临时 SQLite WAL 数据库上将 15 组条件各跑两次。186 次 SELECT 包括首查 60 次、再查 42 次、探针 24 次、写端核实 30 次和退出后的复核 30 次。不计建库与构造样例。')}</p>
      </details>
      <details id="replay" class="card fold"><summary><span>${svg('terminal')}${tr('Run this order view','在本机复现')}</span></summary>
        <p>${tr('Run from the checkout with the pinned Oscar environment. See the source link below for setup.','请在源码根目录使用项目指定的 Oscar 环境运行。安装方法见页尾的源码与方法。')}</p>
        <div class="command"><code id="cli">${code}</code><button data-op="copy">${svg('copy')}${tr('Copy','复制')}</button></div>
        <p class="copied" role="status"></p></details>`;
  }


  function renderVisibility(){
    const v=data.visibility,[change,query,tx]=selection,rows=readRows(v,dialect),r=rows.find(entry=>matchesRow(entry,selection));
    const labels={
      equal:tr('Same amount','同额新单'),different:tr('New amount','异额新单'),unchanged:tr('No insert','不插入'),
      reuse:tr('Reuse result','复用结果'),clone:'.all()',fresh:tr('New query','新建查询'),
      session:tr('One transaction','共享事务'),call:tr('One per call','每次独立')
    };
    const money=id=>'£'+((id===1?v.initial_pence:v.insert_pence[change])/100).toFixed(2);
    const order=id=>tr('Order ','订单 ')+id;
    const [old,after]=r.orders;
    const oldOrder=r.gate==='fail',reused=r.same_object,shared=tx==='session',olderProbe=r.reader!==r.writer;
    const controls=(name,index,values)=>`<fieldset><legend>${name}</legend><div>${values.map(k=>
      `<button data-vpick="${k}" aria-pressed="${selection[index]===k}">${labels[k]}</button>`).join('')}</div></fieldset>`;
    const step=(name,id,note,stale=false)=>`<li class="${stale?'v-old':''}"><span>${name}</span><b>${order(id)}</b>
      <em>${money(id)}</em><small>${note}</small></li>`;
    const code=dialect==='wal'?`python -IB research/trigger_sets/visibility/run.py --case ${selection.join(' ')}`:
      `python3 -ISB research/trigger_sets/visibility/postgres/run.py --case ${dialect} ${selection.join(' ')}`;
    const title=!r.commits?tr('No newer order exists','没有新订单'):
      reused?tr('No second SELECT','第二次没有执行 SELECT'):
      olderProbe?tr('New object, old snapshot','对象换了，读到的快照没变'):
      tr('The second call sees order 2','第二次看到了订单 2');
    const explain=!r.commits?
      tr('All six configurations return the only order. This control cannot show whether a later insert would become visible.',
        '六种设置都返回唯一的订单。没有写入时，单看金额和来源无法区分它们。'):
      reused?(olderProbe?
        tr('The evaluated QuerySet returned the very same object. A fresh query alone would still see the old snapshot. Compare a new transaction and a fresh query.',
          '查询集已求值，第二次沿用了同一个对象。只重新查询也会读到旧快照。试试同时换成独立事务和新查询。'):
        tr('The reader can see order 2. The tool reused the result of an evaluated QuerySet, so it never asked the database again.',
          '读连接已经能看到订单 2。工具沿用了已求值的 QuerySet，第二次没有再问数据库。')):
      olderProbe?tr('A second SELECT built another object from order 1. The read transaction kept its earlier snapshot until it closed. Compare a separate transaction per call.',
        '第二次 SELECT 构造了另一个对象，但它仍来自订单 1。两次读取共用一个事务，直到事务结束才看得到订单 2。'):
      shared?tr('The two calls share one transaction. At Read Committed the second SELECT sees the new order. Compare Repeatable Read with the same query.',
        '两次读取共用一个事务。在读已提交级别，第二条 SELECT 能看到新提交的订单。保持查询不变，切换到可重复读再看。'):
      tr('A new SELECT runs after the writer commits, in a new read transaction. Both the amount and order match.',
        '写连接提交后，工具在新的读事务中重新查询。金额和来源都与最新订单一致。');
    const check=(name,gate)=>`<div class="v-check ${gate}" data-result="${gate}"><span>${name}</span><b>${svg(gate==='fail'?'same':'pass')}${gate==='pass'?tr('Pass','通过'):tr('Fail','未通过')}</b></div>`;
    const probe=(label,id)=>`<div><dt>${label}</dt><dd>${order(id)}</dd></div>`;
    const group=rows.filter(o=>o.case===change),failed=group.filter(o=>o.gate==='fail');
    const matrix=transactions.map(t=>`<div><span>${labels[t]}</span>${queries.map(q=>{
      const sample=group.find(o=>o.query===q&&o.transaction===t);
      const name=labels[t]+' · '+labels[q];
      return `<button class="${sample.gate}" data-vpair="${q}-${t}" aria-label="${name} · ${order(sample.orders[1])}"
        aria-pressed="${sample===r}">${svg(sample.gate==='fail'?'same':'pass')}${order(sample.orders[1])}</button>`;
    }).join('')}</div>`).join('');
    const comparison=`<div class="v-engine-grid" role="group" aria-label="${tr('Read isolation','切换读隔离级别')}">${engines.map(k=>{
      const sample=readRows(v,k).find(o=>matchesRow(o,selection));
      return `<button data-engine="${k}" aria-pressed="${k===dialect}" aria-label="${dbLabel(k)}">
        <span>${k==='wal'?'SQLite':'PostgreSQL 17'}</span><b>${k==='wal'?'WAL':engineLabel(k)}</b>
        <span class="v-evidence ${sample.gate}">${svg(sample.gate==='pass'?'pass':'same')}${tr('Returned','返回')} ${order(sample.orders[1])}</span>
        <span>${tr('Reader','读连接')} · ${order(sample.reader)}</span></button>`;
    }).join('')}</div>`;
    const guidance=!r.commits?tr('Without an insert, the reader and tool agree in all four settings.',
      '没有新写入时，四种设置下工具与读连接都看到同一笔订单。'):
      reused?tr('All four return the same object again. A direct probe can still reveal a difference in what the connection can see.',
        '四种设置都复用了同一对象。直接查库才有机会分清读连接能否看到新订单。'):
      shared?tr('With these two calls in one transaction, only Read Committed returns the new order. Repeat the comparison with one transaction per call.',
        '在这个先读、再提交、再读的顺序下，共用读事务时只有读已提交返回新单。可以再切换到每次独立事务。'):
      tr('Each call starts a new transaction and runs a new query. All four reads now see the committed order.',
        '独立事务中重新执行查询，四组都读到了新提交的订单。');
    return `<div class="intro"><div class="kicker"><span>Django QuerySet</span><i></i>${dbLabel(dialect)}</div>
      <h1>${titles().visibility}</h1><p>${tr('One buyer, two calls. Each call should read the latest committed order. Change the write, the query or the transaction and check which order actually came back.',
        '同一个买家查两次，每次都应返回调用前已提交的最新订单。改变写入、查询或事务，看第二次究竟拿到哪一笔。')}</p></div>
      ${menu()}${readTabs()}
      <section class="card interactive v-lab">
        <div class="v-controls">
          <label for="v-db">${tr('Database and isolation','数据库与隔离级别')}</label>
          <select id="v-db">${engines.map(k=>`<option value="${k}" ${dialect===k?'selected':''}>${dbLabel(k)}</option>`).join('')}</select>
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
      <section class="card v-engines">
        <h2>${tr('Same query, four read settings','切换数据库与隔离级别')}</h2>
        <p>${guidance}</p>${comparison}
      </section>
      <div class="v-notes">
        <section class="card">
          <h2>${tr('What did each connection see?','直接查数据库，各自能读到哪笔？')}</h2>
          <p>${tr('The writer checks its commit. The reader is probed after the lookup, then again outside the transaction.',
            '写连接确认提交结果。读连接在工具查询后直接查库，确保事务结束后再查一次。')}</p>
          <dl class="v-probe">${probe(tr('Writer','写连接'),r.writer)}${probe(tr('Reader','读连接'),r.reader)}${probe(tr('After close','事务结束后'),r.released)}</dl>
          <p>${tr('If the contract requires one consistent snapshot for both calls, the earlier order may be correct.',
            '这里要求每次都读最新记录。如果业务要求整段流程使用同一个快照，返回旧单可能符合约定。')}</p>
        </section>
        <section class="card">
          <h2>${tr('Query and transaction pairs','查询与事务的六种组合')}</h2>
          <p>${tr(`${labels[change]}. ${failed.length} of 6 return an older order. Amount checks miss ${failed.filter(x=>x.reply_gate==='pass').length}. Select a cell to inspect it.`,
            `${labels[change]}时，6 种读法中有 ${failed.length} 种返回旧单，只看金额漏掉 ${failed.filter(x=>x.reply_gate==='pass').length} 种。点选格子可复核。`)}</p>
          <div class="v-matrix"><div><span></span>${queries.map(k=>`<span>${labels[k]}</span>`).join('')}</div>${matrix}</div>
        </section>
      </div>
      <details class="card fold" id="replay"><summary>${dialect==='wal'?tr('Replay this observation','在本机重跑这组对照'):tr('Check this recorded observation','核对这条实测记录')}<span>${dialect==='wal'?'Django 5.2':'Python 3.11+'} ${svg('next')}</span></summary>
        <p>${dialect==='wal'?tr('Use a fresh Python process with Django 5.2 in the source root. The command replays 18 local configurations and 36 cold controls, then prints the selected row.',
          '在安装了 Django 5.2 的独立环境中，从源码根目录运行。程序重建 18 组本地实验及 36 组冷启动对照，打印选中的结果。'):
          tr('This standard library command checks the 54 recorded PostgreSQL observations and prints the selected row. A live rerun requires a separate PostgreSQL 17 installation. See the source link below.',
          '这条标准库命令核对 54 条 PostgreSQL 记录并打印选中的一条。若要启动临时数据库重跑，需另备 PostgreSQL 17，详见页尾的源码与方法。')}</p>
        <div class="command"><code id="cli">${code}</code><button type="button" data-op="copy">${svg('copy')}${tr('Copy','复制')}</button></div>
        <p class="copied" role="status"></p></details>`;
  }

  function trusted(){
    try { if(snapshot===globalThis.TRIGGER_VIEW&&data===snapshot.data&&validate())return true; }catch{}
    view.hidden=true;
    $('#error').hidden=false;
    $('#lang').disabled=true;
    return false;
  }
  function render(focus,keepDetails=true){
    if(!trusted())return;
    const expanded=keepDetails?[...view.querySelectorAll('details[open]')].map(d=>d.id):[];
    const c=data.cases[key],current=c?find(bits):null;
    document.documentElement.lang=zh?'zh-CN':'en';
    document.title=titles()[key]+' · RowProbeKit';
    $('#crumb').textContent=tr('Session research','连续调用实验');
    $('#lang').textContent=tr('中文','English');
    $('#lang').lang=zh?'en':'zh-CN';
    $('#lab').textContent=tr('Workbench','回到工作台');
    $('#home').href=$('#lab').href='../../index.html#view='+(['orders','display'].includes(key)?'shop':'history')+'&lang='+(zh?'zh':'en');
    $('#foot').textContent=tr('Recorded examples · No connection to a live shop','离线实验 · 未连接在线商店');
    $('#source').textContent=tr('Source on GitHub ↗','源码与方法 ↗');
    $('#source').href=key==='display'?'https://github.com/BryanXu3/RowProbeKit/tree/main/integrations/oscar_visibility/selection/single':key==='orders'?'https://github.com/BryanXu3/RowProbeKit/tree/main/integrations/oscar_visibility':'https://github.com/BryanXu3/RowProbeKit/tree/main/research/trigger_sets'+(c?'':'/'+key)+(key==='visibility'&&dialect!=='wal'?'/postgres':'');
    const kind={order:tr('Order lookup','订单查询'),expense:tr('Expense lookup','报销查询'),constructed:tr('Constructed example','独立构造例')}[c?.kind];
    view.hidden=false;
    view.innerHTML=key==='display'?renderDisplay():key==='orders'?renderOrders():key==='visibility'?renderVisibility():key==='transfer'?renderTransfer():`<div class="intro">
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
    if(ownEdit(event)||!trusted())return;
    $('#route-warning').hidden=true;
    const display=/^#display(-zh)?(?:-(equal|different)-([a-z_]+))?$/.exec(location.hash);
    if(display&&(!display[3]||cardModes.includes(display[3]))){
      key='display';zh=!!display[1];displayPick=display[2]?display.slice(2):['equal','wrong_display'];
      render(null,false);return;
    }
    const orders=/^#orders(-zh)?(?:-(equal|different|unchanged)-(native|held|reuse|reuse_count|missing_origin)-(rows|statements))?$/.exec(location.hash);
    if(orders){
      key='orders';zh=!!orders[1];orderPick=orders[2]?orders.slice(2):['equal','reuse_count','rows'];
      render(null,false);return;
    }
    const observation=/^#visibility(-zh)?(?:-(equal|different|unchanged)-(reuse|clone|fresh)-(session|call)(?:-(rc|rr|serial))?)?$/.exec(location.hash);
    if(observation){
      key='visibility';zh=!!observation[1];selection=observation[2]?observation.slice(2,5):['equal','clone','session'];dialect=observation[5]||'wal';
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
    if(!button||!trusted()) return;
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
    if(key==='display'&&['equal','different'].includes(info.display)){
      displayPick[0]=info.display;
    }else if(key==='orders'&&info.shop){
      const idx=[changes,orderModes,['statements','rows']].findIndex(opts=>opts.includes(info.shop));
      if(idx<0)return;
      orderPick[idx]=info.shop;
    }else if(key==='visibility' && engines.includes(info.engine)){
      dialect=info.engine;
    }else if(key==='visibility' && info.vpick){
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
    if(key==='display'&&event.target.id==='d-mode'&&cardModes.includes(event.target.value)){
      displayPick[1]=event.target.value;paint('#d-mode');return;
    }
    if(key==='visibility' && event.target.id==='v-db' && engines.includes(event.target.value)){
      dialect=event.target.value;paint('#v-db');return;
    }
    if(event.target.name==='fixture') location.hash=event.target.value+(zh?'-zh':'');
  });
  $('#lang').addEventListener('click',()=>{
    if(view.hidden || !data) return;
    if(view.querySelector('.unavailable')){location.hash='v05-zh';return;}
    zh=!zh;paint('#lang');
  });
  if(!trusted())return;
  window.addEventListener('hashchange',read);
  read();
})();
