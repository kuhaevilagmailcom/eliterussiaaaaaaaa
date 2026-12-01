(()=>{'use strict';
const $=s=>document.querySelector(s),join=$('#join'),counter=$('#participant-count');
let deadline=Date.UTC(2026,11,31,19,0,0), offset=0, busy=false;
const fmt=new Intl.NumberFormat('ru-RU');
function tick(){
 const remaining=Math.max(0,Math.ceil((deadline-(Date.now()+offset))/1000));
 const vals=[Math.floor(remaining/86400),Math.floor(remaining/3600)%24,Math.floor(remaining/60)%60,remaining%60];
 ['days','hours','minutes','seconds'].forEach((id,i)=>{const el=document.getElementById(id);if(el){const v=String(vals[i]).padStart(2,'0');if(el.textContent!==v)el.textContent=v}});
 if(remaining===0){join.disabled=true;join.textContent='Розыгрыш завершён'}
}
async function refresh(){
 if(busy)return;busy=true;const sent=Date.now();
 try{
  const res=await fetch('/api/public/giveaway/status',{cache:'no-store',headers:{Accept:'application/json'}});
  if(!res.ok)throw Error('status');
  const data=await res.json(),now=Date.parse(data.server_time),end=Date.parse(data.end_at);
  if(Number.isFinite(now))offset=now-(sent+Date.now())/2;
  if(Number.isFinite(end))deadline=end;
  if(Number.isInteger(data.participants)&&data.participants>=0){const value=fmt.format(data.participants);if(counter.textContent!==value){counter.textContent=value;counter.classList.remove('count-pop');void counter.offsetWidth;counter.classList.add('count-pop')}}
  tick();
 }catch{}finally{busy=false}
}
window.GIVEAWAY_REFRESH=refresh;tick();refresh();setInterval(tick,250);
setInterval(()=>{if(!document.hidden)refresh()},10000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden){tick();refresh()}});
window.addEventListener('pageshow',()=>{tick();refresh()});
})();