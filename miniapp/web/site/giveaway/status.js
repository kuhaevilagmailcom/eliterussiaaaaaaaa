(()=>{'use strict';
const $=s=>document.querySelector(s),join=$('#join'),counter=$('#participant-count');
let deadline=Date.UTC(2026,11,31,19,0,0), offset=0, busy=false, drawn=false, testing=false, lastData=null;
const fmt=new Intl.NumberFormat('ru-RU');
const plural=new Intl.PluralRules('ru-RU');
const participantLabel=$('#participant-label');
const participantForms={one:'участник',few:'участника',many:'участников',other:'участников'};
function tick(){
 const remaining=Math.max(0,Math.ceil((deadline-(Date.now()+offset))/1000));
 const vals=[Math.floor(remaining/86400),Math.floor(remaining/3600)%24,Math.floor(remaining/60)%60,remaining%60];
 ['days','hours','minutes','seconds'].forEach((id,i)=>{const el=document.getElementById(id);if(el){const v=String(vals[i]).padStart(2,'0');if(el.textContent!==v)el.textContent=v}});
 const finalDay=!testing&&!drawn&&remaining>0&&remaining<=86400;$('.countdown').classList.toggle('last-day',finalDay);$('#last-day').hidden=!finalDay;
 const closed=testing||drawn||remaining===0,wasClosed=Boolean(window.GIVEAWAY_CLOSED);window.GIVEAWAY_CLOSED=closed;
 $('.countdown-head').hidden=closed;$('.countdown-digits').hidden=closed;$('#finished-copy').hidden=!closed;
 if(closed){join.disabled=true;join.querySelector('.join-text').textContent=testing?'Тестовый режим':'Розыгрыш завершён';$('#chance').hidden=true;$('#finished-title').textContent=testing?'Тестовые итоги':drawn?'Итоги подведены':'Розыгрыш завершён';$('#finished-note').textContent=testing?'Проверка отображения победителей':drawn?'Победители указаны на карточках призов':'Ожидаем итоги';}
 else if(wasClosed){join.disabled=false;join.querySelector('.join-text').textContent=join.classList.contains('is-registered')?'Ты участвуешь':'Участвовать';}
}
function renderWinners(data){
 const label=$('#results-label'),heading=$('#prize-heading'),search=$('#winner-search');
 if(!data.drawn||!Array.isArray(data.winners)){
  label.hidden=true;search.hidden=true;heading.textContent='Все призы';$('#winner-search-status').textContent='';
  for(const card of document.querySelectorAll('.prize[data-drawn]')){
   card.querySelector('.winner-ribbon')?.remove();card.classList.remove('has-winner','no-winner','winner-reveal','winner-found');
   delete card.dataset.drawn;delete card.dataset.winner;delete card.dataset.revision;
   card.setAttribute('aria-label','Приз '+card.dataset.place+': '+card.querySelector('strong').textContent);
  }
  return;
 }
 label.hidden=false;label.textContent=testing?'ТЕСТ · вымышленные победители':'Предварительные итоги · проверка подписок';search.hidden=false;
 heading.textContent=testing?'Тестовые итоги':'Итоги розыгрыша';
 for(const item of data.winners){
  if(!Number.isInteger(item.place)||item.place<1||item.place>(window.GIVEAWAY?.prizes?.length||32))continue;
  const card=document.querySelector('.prize[data-place="'+item.place+'"]');if(!card)continue;
  const winner=typeof item.username==='string'&&/^[A-Za-z0-9_]{5,32}$/.test(item.username)?item.username:'';
  const revision=(testing?'test:':'real:')+String(item.revision||0);
  if(card.dataset.drawn==='1'&&card.dataset.winner===winner&&card.dataset.revision===revision)continue;
  card.dataset.drawn='1';card.dataset.winner=winner;card.dataset.revision=revision;
  card.classList.toggle('has-winner',Boolean(winner));card.classList.toggle('no-winner',!winner);
  let ribbon=card.querySelector('.winner-ribbon');if(!ribbon){ribbon=document.createElement('span');ribbon.className='winner-ribbon';card.append(ribbon)}
  const name=testing?'ТЕСТ · '+(winner||'Нет победителя'):winner?'@'+winner:'Нет победителя';
  const text=document.createElement('span');text.className='winner-ribbon-text';text.textContent=name;ribbon.replaceChildren(text);ribbon.title=name;ribbon.classList.toggle('is-long',name.length>18);
  card.setAttribute('aria-label','Приз '+item.place+' · '+name);
  ribbon.classList.remove('winner-changed');card.classList.remove('winner-reveal');void ribbon.offsetWidth;ribbon.classList.add('winner-changed');card.style.setProperty('--reveal-delay',Math.min(item.place-1,15)*45+'ms');card.classList.add('winner-reveal');
 }
}
async function refresh(){
 if(busy)return;busy=true;const sent=Date.now();
 try{
  const res=await fetch('/api/public/giveaway/status',{cache:'no-store',headers:{Accept:'application/json'}});
  if(!res.ok)throw Error('status');
  const data=await res.json(),now=Date.parse(data.server_time),end=Date.parse(data.end_at);
  if(Number.isFinite(now))offset=now-(sent+Date.now())/2;
  if(Number.isFinite(end))deadline=end;
  if(Number.isInteger(data.participants)&&data.participants>=0){const value=fmt.format(data.participants);if(participantLabel)participantLabel.textContent=participantForms[plural.select(data.participants)];if(counter.textContent!==value){counter.textContent=value;counter.classList.remove('count-pop');void counter.offsetWidth;counter.classList.add('count-pop')}}
  if(Array.isArray(data.prizes))window.GIVEAWAY_SET_PRIZES?.(data.prizes);
  lastData=data;
  applyView();
 }catch{}finally{busy=false}
}
function applyView(){
 if(!lastData)return;
 const data=lastData,preview=data.test_preview;
 const active=!data.drawn&&preview&&Array.isArray(preview.winners)&&Date.parse(preview.expires_at)>Date.now()+offset&&deadline>Date.now()+offset;
 const next=Boolean(active),changed=testing!==next;
 testing=next;drawn=Boolean(data.drawn);window.GIVEAWAY_TEST=testing;
 $('#test-banner').hidden=!testing;
 if(changed){
  if($('#prize-dialog').open)$('#prize-dialog').close();
  if($('#join-dialog').open)$('#join-dialog').close();
  $('#winner-search-status').textContent='';
  for(const c of document.querySelectorAll('.winner-found'))c.classList.remove('winner-found');
 }
 const view=testing?{...data,drawn:true,winners:preview.winners,test_mode:true}:{...data,test_mode:false};
 renderWinners(view);tick();
 window.dispatchEvent(new CustomEvent('giveaway:status',{detail:view}));
}
window.GIVEAWAY_REFRESH=refresh;tick();refresh();setInterval(()=>{if(testing&&lastData?.test_preview&&Math.min(deadline,Date.parse(lastData.test_preview.expires_at))<=Date.now()+offset)applyView();else tick()},250);
setInterval(()=>{if(!document.hidden)refresh()},10000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden){tick();refresh()}});
window.addEventListener('pageshow',()=>{tick();refresh()});
})();