// Известные призы; остальные позиции заполняются после получения списка.
const announcedPrizes = [
  {title:'50 звёзд Telegram',icon:'star'},
  {title:'NFT-подарок',subtitle:'Коллекционный подарок',icon:'gift'},
  {title:'Мигка',icon:'card'}
];
window.GIVEAWAY={
  endAt:'2027-01-01T00:00:00+05:00',joinUrl:null,channels:[],rules:null,
  prizes:Array.from({length:52},(_,i)=>announcedPrizes[i]||{title:'Приз №'+(i+1),subtitle:'Скоро объявим',icon:'more',pending:true})
};
