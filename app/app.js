"use strict";
const $ = s => document.querySelector(s);
const pages = ["拣料工作台","总线通信","实时监测","故障调试","生产记录"];
const icons = [
'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
'M9 3h6v5H9z M3 16h6v5H3z M15 16h6v5h-6z M12 8v4 M6 16v-4h12v4',
'M2 12h5l3-8 4 16 3-8h5',
'M12 3 2 20h20Z M12 9v4 M12 16v.5',
'M5 3h14v18H5z M9 8h6 M9 12h6 M9 16h4'];
const colors=['#245eea','#0f936e','#a15be0','#cf7411','#0e96b0','#c74760'];
const clock = ms => [Math.floor(ms/3600000),Math.floor(ms/60000)%60,Math.floor(ms/1000)%60].map(x=>String(x).padStart(2,'0')).join(':');
const fmt = n => n == null ? '—' : n.toFixed(1);
const text = n => n ?? '—';
const btn = (op,label,i=0,val='',cls='',disabled=false) =>
  `<button data-do="${op}" data-i="${i}" data-v="${val}" class="${cls}" ${disabled?'disabled':''}>${label}</button>`;
const pill = r => `<span class="pill l${r.light}"><i></i>${r.state}</span>`;
const table = (headers,rows) => `<div class="scroll"><table><thead><tr>${headers.map(h=>'<th>'+h+'</th>').join('')}</tr></thead>
<tbody>${rows.join('') || '<tr><td class="empty" colspan="'+headers.length+'">暂无记录</td></tr>'}</tbody></table></div>`;
const tr = (...cells) => '<tr>'+cells.map(c=>'<td>'+c+'</td>').join('')+'</tr>';
const stats = values => '<div class="stats">'+values.map(([name,v,u=''])=>`<div class="stat">${name}<b>${v} <em>${u}</em></b></div>`).join('')+'</div>';
let state, socket, page=0, selection=0, channel=0, filter=-1, frozen=null, timer, pending;
const figures=[];
$('nav').innerHTML=pages.map((p,i)=>btn('page',`<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="${icons[i]}"/></svg>${p}`,i)).join('');

// 参数化绘制六种零件，离线运行，无外部图片。
function part(i){
 if(figures[i])return figures[i];
 const metal='url(#metal'+i+')',face='url(#face'+i+')';
 const shaft=(x,y,w,h)=>`<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="4" fill="${metal}"/>`;
 const hole=(x,y,rx,ry)=>`<ellipse cx="${x}" cy="${y}" rx="${rx}" ry="${ry}" fill="#475973"/><ellipse cx="${x+1}" cy="${y+2}" rx="${rx-2}" ry="${ry-2}" fill="#152b48"/>`;
 let shape;
 if(i<2){
  let h=i?28:20;
  shape=`<g transform="rotate(29 74 48)">${shaft(34,48-h/2,93,h)}
   ${Array.from({length:13},(_,j)=>`<path d="M${47+j*6} ${48-h/2}l-5 ${h}" stroke="#495f7d" stroke-width="3"/><path d="M${49+j*6} ${48-h/2}l-5 ${h}" stroke="#e5edf9"/>`).join('')}
   ${shaft(20,25,25,46)}<ellipse cx="44" cy="48" rx="7" ry="22" fill="none" stroke="#637996"/>
   <ellipse cx="21" cy="48" rx="10" ry="23" fill="${face}"/><path fill="#324763" d="M15 41 22 36 27 42 27 54 21 60 15 54Z"/></g>`;
 }else if(i==2){
  shape=`<path fill="${metal}" d="M29 36 80 60 116 44 116 68 80 83 43 74 29 59Z"/><path d="M43 51v23l37 9V60Z" fill="#7b91ad"/><path d="M80 60 116 44 116 68 80 83Z" fill="#455c78"/>
  <path d="M29 36 62 17 101 22 118 42 80 60 43 52Z" fill="${face}"/>${hole(73,38,24,13)}
  <path d="M52 36q20-12 42 0M52 40q20-12 42 0M54 44q20-12 38 0" stroke="#899db8" fill="none"/>`;
 }else if(i==3){
  shape=[0,1].map(j=>`<g transform="translate(${j*22-10} ${12-24*j}) rotate(-12 74 50)"><ellipse cx="74" cy="54" rx="43" ry="20" fill="#546985"/><ellipse cx="74" cy="49" rx="43" ry="20" fill="${face}"/><ellipse cx="74" cy="49" rx="23" ry="10" fill="#687f9e"/><ellipse cx="74" cy="52" rx="21" ry="8" fill="${j?'#a2b5cb':'#eef3fb'}"/></g>`).join('');
 }else if(i==4){
  shape=`<g transform="rotate(-29 75 50)">${shaft(22,34,102,32)}<ellipse cx="23" cy="50" rx="9" ry="16" fill="${face}"/><ellipse cx="123" cy="50" rx="7" ry="16" fill="#738aa6"/><path d="M32 34Q15 48 32 66 M38 34Q21 48 38 66" fill="none" stroke="#516582" stroke-width="2"/></g>`;
 }else{
  shape=`<path d="M24 45 82 16 126 39 66 70Z" fill="${face}"/><path d="M24 45 66 70V85L24 60Z" fill="#899db5"/><path d="M66 70 126 39V54L66 85Z" fill="#465e7e"/>${hole(53,45,10,6)}${hole(80,31,10,6)}${hole(72,56,10,6)}${hole(100,42,10,6)}`;
 }
 return figures[i]=`<svg viewBox="0 0 150 100" aria-hidden="true"><defs>
 <linearGradient id="metal${i}" x2="0" y2="1"><stop stop-color="#6d88a9"/><stop offset=".28" stop-color="#f4f8ff"/><stop offset=".55" stop-color="#acbfd9"/><stop offset=".88" stop-color="#425975"/><stop offset="1" stop-color="#95aac1"/></linearGradient>
 <linearGradient id="face${i}" x2=".6" y2="1"><stop stop-color="#7994b4"/><stop offset=".55" stop-color="#e7f0fc"/><stop offset="1" stop-color="#a5b7cf"/></linearGradient>
 <radialGradient id="shade${i}"><stop stop-color="#2b5179" stop-opacity=".22"/><stop offset="1" stop-color="#395b83" stop-opacity="0"/></radialGradient></defs>
 <ellipse cx="76" cy="82" rx="66" ry="12" fill="url(#shade${i})"/><g stroke="#657e9d" stroke-width=".65" stroke-linejoin="round">${shape}</g></svg>`;
}
function bench(s){
 const need=s.rows.filter(r=>r.goal), done=need.filter(r=>r.ok).length;
 const problem=s.rows.filter(r=>r.light>=3);
 const info=s.pair!=null?'A、B 合计 '+s.pair+' g，符合总重要求，但两盒数量有误':problem.length?problem.map(r=>r.letter+' 盒'+r.state).join(' · '):
 s.cap===0&&!s.active?'库存不足，重置仿真后可重新演示':s.ready?'全部料盒复核通过，可以完成任务':s.active?'按目标取料，重量稳定后自动复核':'选择产品配方，启动后按各料盒目标取料';
 return `<div class="pan control">
 <div class="label"><strong>产品配方</strong><div class="tabs">${Object.keys(s.bom).map(p=>btn('product',p,0,p,p===s.product?'selected':'',s.active)).join('')}</div></div>
 <div class="progress"><div class="row"><small>拣料进度</small><b>${done} / ${need.length} 盒</b></div><div class="track"><b style="width:${done/need.length*100}%"></b></div></div>
 <div class="buttons">${s.active?btn('cancel','取消任务')+btn('poll','复核')+btn('finish','完成任务',0,'','primary',!s.ready):btn('start','启动任务',0,'','primary',!s.cap||s.rows.some(r=>!r.valid))}</div></div>
 <div class="bar"><h2>智能料架 <small class="${problem.length?'error':'muted'}">${info}</small></h2>
 <span class="muted">库存可供 <strong>${text(s.cap)}</strong> 件 ${s.limit?' · '+s.limit+' 盒限制':''}</span></div>
 <div class="grid">${s.rows.map(r=>{
 let off=!s.active, left=r.goal-(r.count??0);
 return `<article class="tile t${r.light}"><div class="row"><div class="label"><span class="code">${r.letter}</span><h3>${r.name}</h3></div>${pill(r)}</div>
 <div class="part"><div><small>已取 / 目标</small><div class="num">${off?'0':text(r.count)} <span>/ ${r.goal}</span></div><small>单重 ${r.unit} g</small></div>${part(r.id)}</div>
 <div class="measure"><span>毛重<b>${fmt(r.weight)} g</b></span><span>库存<b>${text(r.stock)} 件</b></span></div>
 <div class="actions">${btn('move','放回 1',r.id,-1,'',off)}${btn('move','取出 1',r.id,1,'',off)}${btn('fill','取齐',r.id,'','soft',off||!r.valid||left<=0)}</div></article>`}).join('')}</div>
 <div class="pan strip row"><span><b>最近动作</b>　${s.events.slice(-1).map(e=>clock(e.time)+'　'+e.kind+' · '+e.msg).join('')||'等待启动'}</span><span class="muted">第 ${s.rounds} 轮　${s.cycle.toFixed(1)} ms</span></div>`;
}
function bus(s){
 const log=frozen||s.log;
 const rows=log.filter(x=>filter<0||x.addr===filter+1).slice().reverse();
 return `${metrics(s)}
 <div class="pan"><div class="row"><h2>主站轮询 · RS-485</h2><small>${s.baud} bit/s　8N1　半双工　蓝色慢放最近一轮的访问顺序</small></div>
 <div class="bus">${s.rows.map(r=>`<div class="${r.fails?'bad':''}" id="node${r.id}"><b>0${r.id+1}　${r.letter} 盒</b><br>${r.fails?r.state:fmt(r.weight)+' g'}</div>`).join('')}</div></div>
 <div class="pan"><div class="row"><h2>请求与应答</h2><div class="chips">${btn('filter','全部',-1,'',filter===-1?'selected':'')}${s.rows.map(r=>btn('filter',r.letter,r.id,'',filter===r.id?'selected':'')).join('')}${btn('freeze',frozen?'继续刷新':'暂停列表')}${btn('csv','导出帧')}</div></div>
 ${table(['仿真时间','站号','功能','方向与帧数据 · HEX','CRC','往返','结果'],rows.map(x=>tr(clock(x.time)+'.'+String(Math.floor(x.time)%1000).padStart(3,'0'),'0'+x.addr,x.fn===3?'03 读':'06 写',`<div class="mono"><span class="blue">TX</span> ${x.tx}<br>RX ${x.rx||'—'}</div>`,x.crc==null?'—':x.crc?'通过':'失败',x.ms+' ms',`<span class="${x.error?'error':''}">${x.attempt===2?'重试 · ':''}${x.error||'成功'}</span>`)))}
 <small>显示最近 60 次事务，可暂停列表核对。往返时间按仿真字节长度及帧间隔计算。</small></div>`;
}
function metrics(s){
 return stats([['在线节点',s.rows.filter(r=>r.online).length,'/ 6'],['本轮耗时',s.cycle.toFixed(1),'ms'],['通信成功率',((1-s.errors/s.total)*100).toFixed(2),'%'],['异常事务',s.errors,'/ '+s.total]]);
}
function chart(s){
 let a=s.history, values=a.map(p=>p[channel+1]).filter(v=>v!=null);
 if(!values.length)return '<div class="empty">当前窗口没有有效重量</div>';
 const hi=Math.max(...values)+1,lo=Math.min(...values)-1;
 const x=t=>65+(t-a[0][0])/Math.max(1,a.at(-1)[0]-a[0][0])*880, y=v=>22+(hi-v)/(hi-lo)*175;
 let pen='M', path='', grid='';
 for(const p of a){
  if(p[channel+1]==null){pen='M';continue}
  path+=pen+x(p[0]).toFixed(1)+' '+y(p[channel+1]).toFixed(1)+' ';pen='L';
 }
 for(let j=0;j<=4;j++){
  let t=a[0][0]+(a.at(-1)[0]-a[0][0])*j/4,v=hi-(hi-lo)*j/4;
  grid+=`<path d="M65 ${y(v)}H945" stroke="#e0e7f1"/><text x="4" y="${y(v)+5}">${v.toFixed(1)}</text><text x="${x(t)}" y="222" text-anchor="middle">${clock(t)+'.'+String(Math.floor(t/10)%100).padStart(2,'0')}</text>`;
 }
 return `<div class="chartwrap"><svg viewBox="0 0 990 236" class="graph" fill="#65758d" font-size="13">${grid}<path d="${path}" fill="none" stroke="${colors[channel]}" stroke-width="2.6" stroke-linejoin="round"/></svg></div>`;
}
const choose=(s,index,op)=>`<div class="chips">${s.rows.map(r=>btn(op,r.letter+' 盒',r.id,'',r.id===index?'selected':'')).join('')}</div>`;
function monitor(s){
 return metrics(s)+`<div class="pan"><div class="row"><h2>${s.rows[channel].name} · 毛重趋势（g）</h2>${choose(s,channel,'channel')}</div>
 ${chart(s)}<small>最近 150 轮 · 横轴为仿真时间 · 无效重量在曲线上留空</small></div>
 <div class="pan"><div class="row"><h2>${s.product} 物料明细</h2><b>剩余库存可供 ${text(s.cap)} 件　${s.limit?s.limit+' 盒限制':''}</b></div>
 ${table(['料盒','物料','基准 g','当前 g','已取 / 目标','库存','状态'],s.rows.map(r=>tr(r.letter,r.name,fmt(r.baseline),fmt(r.weight),text(r.count)+' / '+r.goal,text(r.stock),pill(r))))}</div>`;
}
const expect={shake:'暂停计数，持续波动 1 秒后橙闪',sensor:'故障位置位，重量无效',range:'超量程，停止计数',cal:'标定无效，禁止完成',offline:'连续 3 轮失败判离线，3 秒后看门狗橙闪',crc:'拒收损坏应答并重试',lost:'等待 100 ms 后重试',address:'返回异常码 02 并重试'};
function faults(s){
 const r=s.rows[selection];
 return `<div class="pan row"><h2>选择注入节点</h2>${choose(s,selection,'selection')}${btn('recover','解除全部故障',0,'','soft')}</div>
 <div class="dual"><div class="pan"><h2>故障注入</h2><p>同一节点一次模拟一种故障，切换后持续生效。</p>
 <div class="faults">${Object.keys(expect).map(k=>btn('fault',s.faults[k]+'<small>'+expect[k]+'</small>',selection,k,r.fault===k?'selected':'')).join('')}</div>
 ${btn('fault','恢复 '+r.letter+' 盒',selection,'','primary',!r.fault)}
 <div class="note"><h3>等重量错料 · T05</h3><p>启动 P01 后，尚未取料时，模拟从 A 取 2 件、B 取 3 件。两盒取出量合计仍为 40 g。</p>
 ${btn('mismatch','模拟错料并查看工作台',0,'','soft',!s.active||s.product!=='P01'||s.rows[1].stock<3||s.rows.some(x=>!x.valid||x.count!==0))}</div></div>
 <div class="pan"><div class="row"><h2>0${selection+1}　${r.name}</h2>${pill(r)}</div>
 <div class="note"><b>已注入 · ${s.faults[r.fault]}</b><p>预期　${expect[r.fault]||'读数稳定后按配方复核'}</p>
 <p>实际　${r.state} · ${r.online?'在线':'离线'} · 连续失败 ${r.fails} 轮</p>
 <p>看门狗　${r.watchdog?'已触发 · 橙闪':'未触发'}　任务　${s.ready?'可完成':s.active?'禁止完成':'未启动'}</p></div>
 <div class="bar"><h3>节点本地寄存器</h3><small>调试直读 · 不参与主站判定</small></div>
 ${table(['编号','字段','原始值'],['重量 × 10','稳定标志','故障位','目标件数','指示灯模式','蜂鸣器'].map((k,j)=>tr(40001+j,k,r.registers[j])))}</div></div>
 <div class="pan"><h2>最近异常事务</h2>${table(['时间','节点','错误','尝试','往返'],s.recentErrors.slice().reverse().map(x=>tr(clock(x.time),'0'+x.addr,x.error,x.attempt,x.ms+' ms')))}</div>`;
}
function records(s){
 return stats([['完成任务',s.completed,'件'],['平均用时',text(s.average),'s'],['首次取料正确率',s.completed?(s.first/s.completed*100).toFixed(1):'—','%'],['报警次数',s.alarms,'次']])+
 `<div class="pan"><div class="row"><h2>各料盒误取次数</h2>${btn('archive','导出全部记录',0,'','soft')}<small>同一次错误持续至纠正只计一次 · 首次正确指任务期间无已检出的取料错误</small></div>
 <div class="bus">${s.rows.map(r=>`<div>${r.letter} · ${r.name}<h2>${r.mistakes} 次</h2></div>`).join('')}</div></div>
 <div class="dual"><div class="pan"><h2>完成记录</h2>${table(['仿真时间','产品','用时','首次正确','A–F 件数'],s.jobs.slice().reverse().map(j=>tr(clock(j.time),j.product,j.seconds+' s',j.first?'是':'否',j.counts.join(' / '))))}</div>
 <div class="pan"><h2>操作与报警</h2>${table(['仿真时间','类别','内容'],s.events.slice().reverse().map(e=>tr(clock(e.time),e.kind,e.msg)))}</div></div>
 <small>本次运行最近 100 条完成记录及 150 条事件 · 汇总按本次全部记录计算 · 重置或停止服务后清空</small>`;
}
// 保留正在操作的按钮、滚动位置和焦点。稳定的卡片与零件图不重复插入。
function patch(a,b){
 if(a.isEqualNode(b))return;
 if(a.nodeName!==b.nodeName||a.nodeName==='svg'){a.replaceWith(b);return}
 if(a.nodeType===3){a.data=b.data;return}
 for(const attr of [...a.attributes])if(!b.hasAttribute(attr.name))a.removeAttribute(attr.name);
 for(const attr of b.attributes)if(a.getAttribute(attr.name)!==attr.value)a.setAttribute(attr.name,attr.value);
 const nodes=[...b.childNodes];
 while(a.childNodes.length>nodes.length)a.lastChild.remove();
 nodes.forEach((n,i)=>a.childNodes[i]?patch(a.childNodes[i],n):a.append(n));
}
function render(){
 if(!state)return;
 const s=state;
 $('#baud').textContent=s.baud;
 $('#clock').textContent=clock(s.time);
 $('#online').textContent='节点在线 '+s.rows.filter(x=>x.online).length+' / 6';
 $('#heading').textContent=pages[page];
 document.querySelectorAll('nav button').forEach((b,i)=>b.classList.toggle('on',i===page));
 const tmp=document.createElement('div');tmp.id='view';
 tmp.innerHTML=[bench,bus,monitor,faults,records][page](s);
 patch($('#view'),tmp);
 if(page===1)highlight();
}
let cursor=0;
function highlight(){
 if(page!==1||!state)return;
 document.querySelectorAll('.lit').forEach(n=>n.classList.remove('lit'));
 const reads=state.log.filter(l=>l.fn===3&&l.attempt===1).slice(-6);
 const x=reads[cursor%reads.length];if(x)$('#node'+(x.addr-1))?.classList.add('lit');
}
setInterval(()=>{cursor++;highlight()},380);
function toast(msg){
 $('#toast').textContent=msg;$('#toast').hidden=false;
 clearTimeout(timer);timer=setTimeout(()=>$('#toast').hidden=true,3000);
}
function send(cmd){
 if(!state||socket.readyState!==1||!$('#offline').hidden)return toast('请等待重新连接');
 socket.send(JSON.stringify({session:state.session,task:state.task,...cmd}));
}
$('dialog').onclose=()=>{
 if($('dialog').returnValue==='yes'){
  if(pending.op==='reset' && pending.session===state.session){frozen=null;filter=-1}
  send(pending);
 }
};
document.addEventListener('click',e=>{
 const b=e.target.closest('button[data-do]');if(!b||b.disabled)return;
 const {do:op,v}=b.dataset,i=Number(b.dataset.i||0);
 if(op==='page'){page=i;window.scrollTo(0,0);$('#view').replaceChildren()}
 else if(op==='selection')selection=i;
 else if(op==='channel')channel=i;
 else if(op==='filter')filter=i;
 else if(op==='freeze')frozen=frozen?null:state.log;
 else if(op==='archive'){
  const a=document.createElement('a');a.href='/records.json';a.download='SmartPick-records.json';a.click();
 }else if(op==='csv'){
  let list=(frozen||state.log).filter(x=>filter<0||x.addr===filter+1);
  if(!list.length)return toast('没有可导出的记录');
  const rows=[Object.keys(list[0]),...list.map(Object.values)];
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob(['\ufeff'+rows.map(r=>r.join(',')).join('\r\n')],{type:'text/csv'}));
  a.download='SmartPick-RTU.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
 }else if(op==='reset'||op==='cancel'){
  if(!state)return;
  pending={op,session:state.session,task:state.task}; $('#question').textContent=op==='reset'?'重置整个仿真？':'取消本次任务？';
  $('#warning').textContent=op==='reset'?'恢复初始库存，清除本次运行的任务、故障和记录。':'已取出的物料不会自动放回。下一次任务将重新记录基准重量。';
  $('dialog').returnValue='';$('dialog').showModal();return;
 }else{
  if(op==='mismatch'){page=0;window.scrollTo(0,0)}
  send({op,i,value:op==='move'?Number(v):v});return;
 }
 render();
});
function connect(){
 socket=new WebSocket('ws://'+location.host+'/ws');
 socket.onmessage=e=>{
  const next=JSON.parse(e.data);
  if(state&&next.session!==state.session){frozen=null;filter=-1;$('#toast').hidden=true}
  if(state&&state.session===next.session&&next.completed>state.completed)toast('已完成 '+next.product+' 拣料，记录已保存至本次仿真');
  state=next;if(state.message)toast(state.message);
  $('#view').inert=false;$('#reset').disabled=false;$('#offline').hidden=true;$('#connect').textContent='仿真运行中';
  render();
 };
 socket.onclose=()=>{
  $('#view').inert=true;$('#reset').disabled=true;$('#offline').hidden=false;$('#connect').textContent='连接断开';setTimeout(connect,1300);
 };
}
connect();

