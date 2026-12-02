(()=>{'use strict';
const $=s=>document.querySelector(s),join=$('#join'),counter=$('#participant-count');
let deadline=Date.UTC(2026,11,31,19,0,0), offset=0, busy=false, drawn=false;
const fmt=new Intl.NumberFormat('ru-RU');
const plural=new Intl.PluralRules('ru-RU');
const participantLabel=$('#participant-label');
const participantForms={one:'участник',few:'участника',many:'участников',other:'участников'};
function tick(){
 const remaining=Math.max(0,Math.ceil((deadline-(Date.now()+offset))/1000));
 const vals=[Math.floor(remaining/86400),Math.floor(remaining/3600)%24,Math.floor(remaining/60)%60,remaining%60];
 ['days','hours','minutes','seconds'].forEach((id,i)=>{const el=document.getElementById(id);if(el){const v=String(vals[i]).padStart(2,'0');if(el.textContent!==v)el.textContent=v}});
 const finalDay=remaining>0&&remaining<=86400;$('.countdown').classList.toggle('last-day',finalDay);$('#last-day').hidden=!finalDay;
 const closed=drawn||remaining===0,wasClosed=Boolean(window.GIVEAWAY_CLOSED);window.GIVEAWAY_CLOSED=closed;
 $('.countdown-head').hidden=closed;$('.countdown-digits').hidden=closed;$('#finished-copy').hidden=!closed;
 if(closed){join.disabled=true;join.querySelector('.join-text').textContent='Розыгрыш завершён';$('#chance').hidden=true;$('#finished-title').textContent=drawn?'Итоги подведены':'Розыгрыш завершён';$('#finished-note').textContent=drawn?'Победители указаны на карточках призов':'Ожидаем итоги';}
 else if(wasClosed){join.disabled=false;join.querySelector('.join-text').textContent=join.classList.contains('is-registered')?'Ты участвуешь':'Участвовать';}
}
function renderWinners(data){
 if(!data.drawn||!Array.isArray(data.winners))return;
 const label=$('#results-label');if(label)label.hidden=false;$('#winner-search').hidden=false;
 const heading=$('#prize-heading');if(heading)heading.textContent='Итоги розыгрыша';
 for(const item of data.winners){
  if(!Number.isInteger(item.place)||item.place<1||item.place>(window.GIVEAWAY?.prizes?.length||32))continue;
  const card=document.querySelector('.prize[data-place="'+item.place+'"]');if(!card)continue;
  const winner=typeof item.username==='string'&&/^[A-Za-z0-9_]{5,32}$/.test(item.username)?item.username:'';
  const revision=String(item.revision||0);
  if(card.dataset.drawn==='1'&&card.dataset.winner===winner&&card.dataset.revision===revision)continue;
  card.dataset.drawn='1';card.dataset.winner=winner;card.dataset.revision=revision;
  card.classList.toggle('has-winner',Boolean(winner));card.classList.toggle('no-winner',!winner);
  let ribbon=card.querySelector('.winner-ribbon');if(!ribbon){ribbon=document.createElement('span');ribbon.className='winner-ribbon';card.append(ribbon)}
  const name=winner?'@'+winner:'Нет победителя';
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
  drawn=Boolean(data.drawn);
  renderWinners(data);
  tick();
  window.dispatchEvent(new CustomEvent('giveaway:status',{detail:data}));
 }catch{}finally{busy=false}
}
window.GIVEAWAY_REFRESH=refresh;tick();refresh();setInterval(tick,250);
setInterval(()=>{if(!document.hidden)refresh()},10000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden){tick();refresh()}});
window.addEventListener('pageshow',()=>{tick();refresh()});
})();