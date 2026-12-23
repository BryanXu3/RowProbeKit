'use strict';
(() => {
  const byId = id => document.getElementById(id);
  const chapters = Array.from(document.querySelectorAll('article[data-chapter]'));
  const toc = byId('toc'), drawer = byId('drawer'), search = byId('searchDialog'), viewer = byId('viewer');
  const query = byId('query'), matches = byId('matches'), note = byId('searchNote');
  const mobile = byId('mobileToc'), canvas = byId('canvas');
  let active, headings = [], pending = false;
  drawer.querySelector('nav').replaceChildren(...Array.from(byId('shelfNav').children, a => a.cloneNode(true)));

  // The search index remains in memory. A result links to the owning section.
  const sections=[];
  for (const article of chapters) {
    let section={id:article.id, name:article.dataset.chapter, title:article.querySelector('h1').textContent, text:[]};
    sections.push(section);
    for (const block of article.querySelector('.prose').children) {
      if (block.matches('h2,h3')) {
        section={id:block.id,name:article.dataset.chapter,title:block.textContent,text:[]};
        sections.push(section);
      } else {
        const rows = block.querySelectorAll('tr');
        const content = rows.length ? Array.from(rows, row => Array.from(row.cells, c=>c.textContent).join(' ')).join(' ') : block.textContent;
        section.text.push(content.replace(/\s+/g,' ').trim());
      }
    }
  }
  const node=(tag,content)=>{
    const n=document.createElement(tag);
    if(content!=null)n.textContent=content;
    return n;
  };
  function showMatches(){
    const term=query.value.trim().toLowerCase();
    const rank=[];
    for(const s of sections){
      const i=s.title.toLowerCase().indexOf(term);
      if(!term&&s.id.includes('-s'))continue;
      const hit=term?s.text.find(t=>t.toLowerCase().includes(term)):null;
      if(term&&i<0&&!hit&&!s.name.toLowerCase().includes(term))continue;
      rank.push({s,hit,score:i===0?0:i>0?1:hit?2:3});
    }
    rank.sort((a,b)=>a.score-b.score);
    matches.replaceChildren();
    for (const {s,hit} of rank) {
      const link=node('a');
      link.href='#'+s.id;
      link.append(node('small',s.name),node('b',s.title));
      if (hit) {
        const pos=hit.toLowerCase().indexOf(term), start=Math.max(0,pos-35), end=pos+term.length;
        const line=node('span');
        line.append((start?'…':'')+hit.slice(start,pos),node('mark',hit.slice(pos,end)),hit.slice(end,end+55)+(hit.length>end+55?'…':''));
        link.append(line);
      }
      matches.append(link);
    }
    matches.scrollTop=0;
    note.textContent=term?(rank.length?`找到 ${rank.length} 处相关章节。按回车打开第一项。`:'没有匹配的章节。试试“缓存”“权限”或“coverage”。'):'输入关键词，或选择一篇手册。';
  }
  function find(){
    if(document.querySelector('dialog[open]'))return;
    query.value='';
    showMatches();
    search.showModal();
    query.focus();
  }
  byId('find').addEventListener('click',find);
  if(!/Mac|iPhone|iPad/.test(navigator.platform||""))byId('find').querySelector('kbd').textContent='Ctrl K';
  query.addEventListener('input',showMatches);
  document.addEventListener('keydown',e=>{
    if(e.isComposing)return;
    if(search.open){
      const links=Array.from(matches.children);
      if(e.key==='Enter'&&e.target===query&&links.length){e.preventDefault();links[0].click();}
      if(['ArrowDown','ArrowUp'].includes(e.key)&&links.length){
        const target=links.indexOf(document.activeElement)+(e.key==='ArrowDown'?1:-1);
        e.preventDefault();
        if(target<0)query.focus();
        else links[Math.min(target,links.length-1)].focus();
      }
    }else if(((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k')||e.key==='/'){
      if(!e.altKey&&!document.querySelector('dialog[open]')){e.preventDefault();find();}
    }
  });
  byId('menu').addEventListener('click',()=>drawer.showModal());
  function highlight(){
    pending=false;
    let current=null;
    for(const h of headings)if(h.getBoundingClientRect().top<140)current=h.id;
    if(window.scrollY+innerHeight>=document.documentElement.scrollHeight-5)current=headings.at(-1)?.id;
    for(const a of document.querySelectorAll('#toc a,#mobileToc a')){
      const selected=a.hash==='#'+current;
      if(selected&&!a.hasAttribute('aria-current')){
        a.setAttribute('aria-current','location');
        if(toc.contains(a)){
          const rail=toc.parentNode, box=rail.getBoundingClientRect(), row=a.getBoundingClientRect();
          if(row.top<box.top+8 || row.bottom>box.bottom-8)rail.scrollTop+=row.top-box.top-52;
        }
      }else if(!selected)a.removeAttribute('aria-current');
    }
  }
  function route(focus=true){
    const hash=location.hash.slice(1), target=byId(hash);
    if(hash==='main'&&active){byId("main").focus();return;}
    const chapter=target?.closest('article[data-chapter]')||byId('history');
    if(active!==chapter){
      active=chapter;
      const launch=document.querySelector('header .launch');
      const dest=chapter.querySelector('.sourceLinks a:last-child');
      if(launch&&dest){
        launch.setAttribute('href',dest.getAttribute('href'));
        launch.setAttribute('aria-label','打开实验 · '+chapter.dataset.chapter);
      }
      for (const page of chapters)page.hidden=page!==chapter;
      document.title=chapter.dataset.chapter+' · RowProbeKit 手册';
      for(const a of document.querySelectorAll('#shelfNav a,#drawer nav a')){
        if(a.hash==='#'+chapter.id)a.setAttribute('aria-current','page');
        else a.removeAttribute('aria-current');
      }
      headings=Array.from(chapter.querySelectorAll('.prose h2,.prose h3'));
      toc.replaceChildren(node('strong','本篇目录'));
      for(const h of headings){
        const a=node('a',h.textContent);
        if(h.tagName==='H3')a.className='sub';
        a.href='#'+h.id;
        toc.append(a);
      }
      mobile.replaceChildren(...Array.from(toc.children,a=>a.cloneNode(true)));
      mobile.firstElementChild.className='tocLabel';
      toc.parentNode.scrollTop=0;
      const shelf=byId("shelfNav").parentNode, activeLink=shelf.querySelector('[aria-current="page"]');
      if(activeLink&&shelf.clientHeight){
        const y=activeLink.getBoundingClientRect().top-shelf.getBoundingClientRect().top;
        if(y<15||y>shelf.clientHeight-64)shelf.scrollTop+=y-80;
      }
    }
    const h=headings.includes(target)?target:null;
    if(h)h.scrollIntoView({block:'start'});
    else window.scrollTo(0,0);
    const dest=h||active.querySelector('h1');
    if(focus){dest.tabIndex=-1;dest.focus({preventScroll:true});}
    highlight();
  }
  document.addEventListener('scroll',()=>{
    if(!pending){pending=true;requestAnimationFrame(highlight);}
  },{passive:true});
  window.addEventListener('resize',highlight);
  window.addEventListener('hashchange',()=>route());
  document.addEventListener('click',event=>{
    const hit=event.target.closest('button,a,dialog');
    if(!hit)return;
    if(hit.matches('dialog')){
      const box=hit.getBoundingClientRect();
      if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)hit.close();
    }else if(hit.matches('[data-close]'))hit.closest('dialog').close();
    else if(hit.matches('[data-print]')){
      hit.closest('dialog')?.close();
      window.print();
    }else if(hit.matches('a[href^="#"]')){
      hit.closest('dialog')?.close();
      if(hit.hash===location.hash){event.preventDefault();route();}
    }else if(hit.matches('[data-preview]')){
      const img=hit.querySelector('img').cloneNode();
      img.loading='eager';
      byId('imageTitle').textContent=img.alt;
      canvas.replaceChildren(img);
      updateZoom(false);
      viewer.showModal();
      canvas.scrollTo(0,0);
    }
  });
  function updateZoom(on){
    canvas.classList.toggle('actual',on);
    byId('zoom').setAttribute('aria-pressed',String(on));
    byId('zoom').textContent=on?'适应窗口':'原始大小';
  }
  function toggleZoom(){updateZoom(!canvas.classList.contains('actual'));}
  byId('zoom').addEventListener('click',toggleZoom);
  canvas.addEventListener('click',toggleZoom);
  viewer.addEventListener('close',()=>canvas.replaceChildren());
  for(const panel of document.querySelectorAll('.guideCode')){
    const controls=node('div'), language=panel.dataset.language, code=panel.querySelector('code');
    const label=({sh:'Terminal',python:'Python',sql:'SQL'})[language]||language||'Text';
    const b=node('button'),msg=node('span','复制代码');
    let revert;
    b.className="copy";
    msg.setAttribute('aria-live','polite');
    b.append(byId('copyGlyph').content.cloneNode(true),msg);
    b.addEventListener('click',async()=>{
      clearTimeout(revert);
      try{
        await navigator.clipboard.writeText(code.textContent);
        msg.textContent='已复制';
      }catch{
        const selection=window.getSelection(),range=document.createRange();
        range.selectNodeContents(code);
        selection.removeAllRanges();
        selection.addRange(range);
        msg.textContent='已选中，请手动复制';
      }
      revert=setTimeout(()=>{msg.textContent='复制代码';},2500);
    });
    const wrap=node('button','自动换行');
    wrap.className='codeWrap';
    const updateWrap=enabled=>{
      panel.classList.toggle('wrapped',enabled);
      wrap.setAttribute('aria-pressed',String(enabled));
    };
    updateWrap(matchMedia('(max-width:680px)').matches);
    wrap.addEventListener('click',()=>updateWrap(!panel.classList.contains('wrapped')));
    controls.append(node('span',label),wrap,b);
    panel.prepend(controls);
  }
  document.documentElement.dataset.ready="yes";
  route(false);
})();

