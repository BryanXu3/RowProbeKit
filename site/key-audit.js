'use strict';

// A small, independent implementation for offline use. Unlike the Python
// subset-sum implementation it enumerates the observed difference masks.
function readKeyPlan(text){
  if(new TextEncoder().encode(text).length>8388608)throw Error("size");
  const count=memberCount(text,25), plan=JSON.parse(text);
  if(memberCount(JSON.stringify(plan),25)!==count)throw Error("duplicate");
  const safe=(v,depth=0)=>{
    if(depth>24)throw Error("depth");
    if(typeof v==="string" && /[\ud800-\udfff]/u.test(v))throw Error("text");
    if(typeof v==="number"&&!Number.isSafeInteger(v))throw Error("integer");
    if(v && typeof v==="object")for(const [key,item] of Object.entries(v)){safe(key,depth+1);safe(item,depth+1);}
  };
  safe(plan);
  inspectKeys(plan);
  return plan;
}

// An omitted argument restores the saved selection. Explicit null clears it.
function inspectKeys(plan, omit){
  const check=(ok,why)=>{if(!ok)throw Error(why);};
  const object=v=>v!==null&&typeof v==="object"&&!Array.isArray(v);
  const id=s=>typeof s==="string"&&/^[A-Za-z][A-Za-z0-9_-]{0,47}$/.test(s);
  const aliases=(list,n)=>Array.isArray(list)&&list.length>=1&&list.length<=n&&
    list.every(id)&&new Set(list).size===list.length;
  check(object(plan)&&plan.format==="rowprobekit/keys-v1"&&
    Object.keys(plan).every(k=>["format","records","target","match","project","unique","omit"].includes(k)),"shape");
  const {records,target,match,unique=[match],project=[]}=plan;
  check(aliases(match,10)&&(!Object.hasOwn(plan,"project")||aliases(project,32)),"fields");
  check(object(records)&&id(target)&&Object.hasOwn(records,target),"target");
  const keys=Object.keys(records), width=match.length;
  check(aliases(keys,4096),"ids");
  const bits=(group,reason)=>{
    check(aliases(group,10)&&group.every(k=>match.includes(k)),reason);
    return group.reduce((v,k)=>v|(1<<match.indexOf(k)),0);
  };
  const fields=m=>match.filter((_,i)=>(1<<i)&m);
  check(Array.isArray(unique)&&unique.length>0&&unique.length<=16,"subset");
  const masks=unique.map(group=>bits(group,"subset"));
  check(new Set(masks).size===masks.length,"subset");
  let selected=null;
  if(Object.hasOwn(plan,"omit")){
    check(Array.isArray(plan.omit),"omit");
    if(plan.omit.length)selected=bits(plan.omit,"omit");
  }
  if(omit!==undefined)selected=omit===null?null:bits(omit,"omit");
  const tokenSets=unique.map(()=>new Set());
  const base=records[target], order=keys.indexOf(target);
  const projection=r=>canonicalReceipt(project.map(k=>r[k]));
  const selectedKeys=[...match,...project];
  for(const key of keys){
    const row=records[key];
    check(object(row)&&selectedKeys.every(k=>Object.hasOwn(row,k)),"columns");
    check(match.every(k=>["string","number","boolean"].includes(typeof row[k])),"type");
    unique.forEach((group,i)=>{
      const token=JSON.stringify(group.map(k=>row[k]));
      check(!tokenSets[i].has(token),"unique");tokenSets[i].add(token);
    });
  }
  const equal=projection(base), histogram=new Map();
  const rows=keys.map((key,pos)=>{
    let difference=0;
    match.forEach((field,i)=>{if(base[field]!==records[key][field])difference|=1<<i;});
    const same=!!project.length&&projection(records[key])===equal;
    if(difference){
      if(!histogram.has(difference))histogram.set(difference,{before:0,after:0,same:0});
      const hit=histogram.get(difference);
      hit[pos<order?"before":"after"]++;if(same)hit.same++;
    }
    return {pos,delta:fields(difference),target:target===key,same,
      eligible:selected!==null&&(difference&selected)===difference};
  });
  const feasible=m=>masks.every(k=>k&m);
  const describe=m=>{
    let before=0,after=0,same=0;
    for(const [diff,n] of histogram)if((diff&m)===diff){
      before+=n.before;after+=n.after;same+=n.same;
    }
    return {omit:fields(m),status:before+after?"witness":feasible(m)?"gap":"unique",
      before,after,...(project.length?{same_projection:same}:{})};
  };
  const counts={witness:0,gap:0,unique:0},minimum=[];
  for(let mask=1;mask<(1<<width);mask++){
    const item=describe(mask);counts[item.status]++;
    if(feasible(mask)&&!match.some((_,i)=>(mask&(1<<i))&&feasible(mask^(1<<i))))minimum.push(item);
  }
  return {rows,report:{format:"rowprobekit/key-audit-v1",verdict:counts.gap?"review":"pass",
    target,records:keys.length,match,unique:masks.map(fields),project,counts,minimum,
    unique_when_dropped:match.filter((_,i)=>!feasible(1<<i)),
    ...(selected?{focus:describe(selected)}:{})}};
}
