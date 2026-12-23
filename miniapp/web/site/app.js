(function(){
  var config=window.MGN_SITE_CONFIG||{};
  var bot=String(config.botUsername||'mgnvpn_bot').replace(/^@/,'');
  var support=String(config.supportUsername||bot).replace(/^@/,'');

  document.querySelectorAll('[data-bot-link]').forEach(function(link){
    link.href='https://t.me/'+bot+'?startapp';
    link.target='_blank'; link.rel='noopener noreferrer';
  });
  document.querySelectorAll('[data-support-link]').forEach(function(link){
    link.href='https://t.me/'+support;
    link.target='_blank'; link.rel='noopener noreferrer';
  });
}());
