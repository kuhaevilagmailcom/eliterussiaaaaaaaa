(()=>{'use strict';
const $=s=>document.querySelector(s),join=$('#join'),form=$('#join-form'),input=$('#username'),submit=$('#submit-join'),formStatus=$('.form-status'),change=$('#change-username'),key='mgn-giveaway-2027-receipt';
let receipt='',lastStatus=null,activeFilter='all',searched=false;
try{receipt=localStorage.getItem(key)||''}catch{}
if(!/^[A-Za-z][A-Za-z0-9_]{3,30}[A-Za-z0-9]$/.test(receipt))receipt='';
const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
function applyReceipt(){
 if(!receipt)return;
 input.value=receipt;input.readOnly=true;submit.disabled=true;submit.textContent='Заявка отправлена';change.hidden=false;
 formStatus.classList.add('success');formStatus.textContent='Заявка @'+receipt+' сохранена на этом устройстве.';
 if(!window.GIVEAWAY_CLOSED){const label=join.querySelector('.join-text');if(label)label.textContent='Ты участвуешь';join.classList.add('is-registered')}
 if(!$('#winner-name').value)$('#winner-name').value=receipt;
}
function resetReceipt(){receipt='';try{localStorage.removeItem(key)}catch{}input.readOnly=false;input.value='';submit.disabled=false;submit.textContent='Отправить заявку';change.hidden=true;formStatus.textContent='';formStatus.classList.remove('success');const label=join.querySelector('.join-text');if(label)label.textContent='Участвовать';join.classList.remove('is-registered');input.focus();renderChance()}
change.addEventListener('click',resetReceipt);
function confetti(){
 if(reduced)return;
 const layer=document.createElement('div');layer.className='giveaway-confetti';layer.setAttribute('aria-hidden','true');const colors=['#ff3297','#ffcf54','#9d73ff','#62dfff','#fff'];
 for(let i=0;i<28;i++){const p=document.createElement('i');p.style.setProperty('--x',((Math.random()-.5)*Math.min(innerWidth,520))+'px');p.style.setProperty('--y',(-80-Math.random()*240)+'px');p.style.setProperty('--r',(Math.random()*800-400)+'deg');p.style.setProperty('--d',(Math.random()*180)+'ms');p.style.background=colors[i%colors.length];layer.append(p)}
 document.body.append(layer);setTimeout(()=>layer.remove(),2000)
}
window.addEventListener('giveaway:registered',e=>{receipt=e.detail.username;try{localStorage.setItem(key,receipt)}catch{}applyReceipt();renderChance();if(!e.detail.already){const dialog=$('#join-dialog');if(dialog.open)dialog.close();confetti()}});
applyReceipt();
const share=$('#share-giveaway'),shareStatus=$('#share-status'),shareUrl='https://mgnvpn.ru/giveaway';
share.addEventListener('click',async()=>{shareStatus.hidden=true;try{if(navigator.share){await navigator.share({title:'Новогодний розыгрыш от Лимузинова',text:'Новогодние подарки — участвуй!',url:shareUrl});return}}catch(e){if(e.name==='AbortError')return}try{await navigator.clipboard.writeText(shareUrl);shareStatus.textContent='Ссылка скопирована';shareStatus.hidden=false}catch{window.prompt('Скопируй ссылку на розыгрыш:',shareUrl)}});
const filters=[...document.querySelectorAll('[data-filter]')];
function filter(value){activeFilter=value;for(const b of filters)b.setAttribute('aria-pressed',String(b.dataset.filter===value));for(const c of document.querySelectorAll('.prize'))c.hidden=value!=='all'&&c.dataset.category!==value}
for(const b of filters)b.addEventListener('click',()=>filter(b.dataset.filter));
window.addEventListener('giveaway:catalog',()=>filter(activeFilter));
const percent=new Intl.NumberFormat('ru-RU',{style:'percent',maximumFractionDigits:2});
function renderChance(){
 const n=lastStatus?.participants,box=$('#chance');if(window.GIVEAWAY_CLOSED||lastStatus?.drawn||!Number.isInteger(n)||n<0){box.hidden=true;return}
 // A visitor who has not submitted a receipt is estimated as one additional entry.
 const count=n+(receipt?0:1);const p=Math.min(1,(window.GIVEAWAY?.prizes?.length||32)/Math.max(1,count));$('#chance-value').textContent=percent.format(p);$('#chance-fill').style.width=(p*100)+'%';box.hidden=false
}
function searchWinner(scroll){
 if(!lastStatus?.drawn)return;
 const field=$('#winner-name'),out=$('#winner-search-status'),name=field.value.trim().replace(/^@/,'').toLowerCase();
 for(const c of document.querySelectorAll('.winner-found'))c.classList.remove('winner-found');
 if(!/^[a-z0-9_]{5,32}$/.test(name)){out.textContent='Введи корректный Telegram-юзернейм.';return}
 const match=[...document.querySelectorAll('.prize[data-winner]')].find(c=>c.dataset.winner.toLowerCase()===name);
 if(!match){out.textContent='В текущем списке победителей этот юзернейм не найден.';return}
 if(scroll){filter('all');match.scrollIntoView({behavior:reduced?'auto':'smooth',block:'center'});match.focus({preventScroll:true})}
 match.classList.add('winner-found');out.textContent=(lastStatus.test_mode?'ТЕСТ: найдено место №':'Поздравляем! Твой юзернейм на месте №')+match.dataset.place+' — '+match.querySelector('strong').textContent+'.';
}
$('#winner-search').addEventListener('submit',e=>{e.preventDefault();searched=true;searchWinner(true)});
$('#winner-name').addEventListener('input',()=>{searched=false;$('#winner-search-status').textContent='';document.querySelectorAll('.winner-found').forEach(c=>c.classList.remove('winner-found'))});
window.addEventListener('giveaway:status',e=>{if(Boolean(lastStatus?.test_mode)!==Boolean(e.detail.test_mode)){searched=false;$('#winner-search-status').textContent=''}lastStatus=e.detail;renderChance();if(searched&&lastStatus.drawn)searchWinner(false)});
if(!reduced){const snow=document.createElement('div');snow.className='giveaway-snow';snow.setAttribute('aria-hidden','true');for(let i=0;i<10;i++){const dot=document.createElement('i');dot.style.setProperty('--left',(Math.random()*100)+'%');dot.style.setProperty('--size',(2+Math.random()*3)+'px');dot.style.setProperty('--duration',(9+Math.random()*12)+'s');dot.style.setProperty('--delay',(-Math.random()*22)+'s');snow.append(dot)}document.querySelector('.hero').append(snow)}
})();