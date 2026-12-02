/* УНГС site · v2.2 · 2026-12-02 · единый каркас, без сдвигов, шапка-стекло */
(function(){
  'use strict';
  var EMAIL='ungs74@mail.ru';
  var PHONE='+7 904 819-51-71', PHONE_HREF='+79048195171';

  /* цены: держать в синхроне с таблицами на страницах */
  var PRICES={
    'П23':412,'П24':412,'П31':412,'П35':412,'П37':412,'П39':412,'П45':412,'П46':412,
    'П50':412,'П53':412,'П54':412,'П57':412,
    'П34':null,'П26':null,'П27':null,'П49':null,'П65':null,'П66':null,'П73':null,'П74':null,
    'Пф1':450,'К2':450,'К3':450
  };
  var STOCK={'П23':1,'П24':1,'П31':1,'П35':1,'П37':1,'П39':1,'П45':1,'П46':1,'П50':1,'П53':1,'П54':1,'П57':1,'Пф1':1};
  var ALL=['П23','П24','П26','П27','П31','П35','П37','П39','П45','П46','П49','П50','П53','П54','П57','П65','П66','П73','П74','Пф1','Пф2','Пф3','Пф4','К2','К3'];
  var BX=['БХ152','БХ153','БХ154','БХ155','БХ156','БХ157','БХ158','БХ159','БХ160','БХ162','БХ163','БХ164','БХ165','БХ166','БХ167','БХ168'];
  var ZONES=[['Челябинск, самовывоз со склада',0,0,1],['Челябинская область',900,1,2],
    ['Екатеринбург, Тюмень, Курган, Магнитогорск',1200,2,3],['Москва, Санкт-Петербург',1800,2,4],
    ['Другие регионы России',2400,3,7],['Беларусь, Казахстан',3900,4,8],
    ['Армения, Азербайджан, Грузия, Молдова, Узбекистан',4900,6,12]];
  var VAT=0.22;

  function $(s,r){return (r||document).querySelector(s)}
  function $$(s,r){return [].slice.call((r||document).querySelectorAll(s))}
  function money(n){return Math.round(n).toLocaleString('ru-RU')+' ₽'}
  function esc(s){return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')}

  /* toast */
  var toast=$('#toast'),tt;
  function say(m){ if(!toast)return; toast.textContent=m; toast.classList.add('show'); clearTimeout(tt); tt=setTimeout(function(){toast.classList.remove('show')},2400); }

  /* menu */
  var burger=$('#burger'),mnav=$('#mnav');
  if(burger&&mnav){burger.addEventListener('click',function(){mnav.classList.toggle('open')});}

  /* ---------- плавная прокрутка: только якоря внутри страницы ---------- */
  /* scroll-behavior:smooth с html снят — иначе браузер анимирует восстановление
     позиции прокрутки при переходе между страницами (видимый рывок). */
  var reduceMotion=window.matchMedia?window.matchMedia('(prefers-reduced-motion: reduce)'):{matches:false};
  function scrollToTarget(el,block){
    if(!el||!el.scrollIntoView) return;
    try{ el.scrollIntoView({behavior:reduceMotion.matches?'auto':'smooth',block:block||'start'}); }
    catch(err){ el.scrollIntoView(true); }
  }
  document.addEventListener('click',function(e){
    var a=e.target&&e.target.closest?e.target.closest('a[href^="#"]'):null;
    if(!a) return;
    var href=a.getAttribute('href');
    if(!href||href.length<2) return;
    var el=null;
    try{ el=document.querySelector(href); }catch(err){ return; }
    if(!el) return;
    e.preventDefault();
    scrollToTarget(el,'start');
    if(history&&history.pushState){ try{ history.pushState(null,'',href); }catch(err){} }
  });

  /* ---------- прайс: фильтр/поиск ---------- */
  var tbl=$('#priceBody');
  if(tbl){
    var rows=$$('tr',tbl), q=$('#priceSearch'), segs=$$('.seg button');
    function apply(){
      var term=(q&&q.value||'').toLowerCase().trim(), mode='all';
      segs.forEach(function(b){if(b.getAttribute('aria-pressed')==='true')mode=b.dataset.f});
      rows.forEach(function(tr){
        var t=tr.dataset.code.toLowerCase(), st=tr.dataset.stock==='1';
        var okT=!term||t.indexOf(term)>-1;
        var okM=mode==='all'||(mode==='in'&&st)||(mode==='order'&&!st);
        tr.classList.toggle('hide',!(okT&&okM));
      });
    }
    if(q)q.addEventListener('input',apply);
    segs.forEach(function(b){b.addEventListener('click',function(){
      segs.forEach(function(x){x.setAttribute('aria-pressed',String(x===b))}); apply();
    })});
  }

  /* ---------- табы превью на главной ---------- */
  var pv=$('#pv');
  if(pv){
    var tabs=$$('.seg button',pv), panes=$$('.pane',pv);
    tabs.forEach(function(b,i){b.setAttribute('aria-pressed',String(i===0));
      b.addEventListener('click',function(){
        tabs.forEach(function(x,j){x.setAttribute('aria-pressed',String(x===b)); panes[j].hidden=x!==b;});
      });
    });
  }

  /* ---------- калькулятор ---------- */
  var sel=$('#cSize');
  function sizeList(){return ALL.concat(BX)}
  if(sel){
    var inStock=ALL.filter(function(c){return STOCK[c]}).filter(function(c){return PRICES[c]});
    var order=ALL.filter(function(c){return PRICES[c]&&!STOCK[c]});
    var req=ALL.filter(function(c){return PRICES[c]===null});
    function opts(list){return list.map(function(c){return '<option value="'+c+'">'+c+(PRICES[c]?' — '+PRICES[c]+' ₽':' — по запросу')+'</option>'}).join('')}
    sel.innerHTML='<optgroup label="В наличии">'+opts(inStock)+'</optgroup>'+
      '<optgroup label="Под заказ">'+opts(order)+'</optgroup>'+
      '<optgroup label="Цена по запросу">'+opts(req)+'</optgroup>'+
      '<optgroup label="Тип БХ — по запросу">'+opts(BX)+'</optgroup>';
    var zn=$('#czone');
    if(zn) zn.innerHTML=ZONES.map(function(z,i){return '<option value="'+i+'">'+z[0]+'</option>'}).join('');

    var params=new URLSearchParams(location.search);
    var qUrl=params.get('size');
    if(qUrl&&sizeList().indexOf(qUrl)>-1) sel.value=qUrl;
    /* пришли по кнопке «запросить цену» — сразу подставляем текст запроса в форму */
    if(params.get('ask')){
      var f0=$('#orderForm');
      var code0=sel.value;
      if(f0&&f0.message&&!f0.message.value){
        f0.message.value='Прошу сообщить цену и срок изготовления на '+code0+'.';
      }
      var sel2=$('#orderForm')&&f0.product;
      if(sel2){for(var k=0;k<sel2.options.length;k++){if(sel2.options[k].value===code0){sel2.selectedIndex=k;break}}}
    }
  }

  function calc(){
    var out={unit:$('#oUnit'),qty:$('#oQty'),goods:$('#oGoods'),vat:$('#oVat'),ship:$('#oShip'),days:$('#oDays'),total:$('#oTotal')};
    if(!out.total) return;
    var code=sel.value, price=PRICES[code]!==undefined?PRICES[code]:null;
    var qty=Math.max(1,parseInt($('#cQty').value,10)||1);
    var mode=$('#cMode').value, zi=parseInt($('#czone').value,10)||0, z=ZONES[zi];
    $('#zoneWrap').style.display=(mode==='tk')?'':'none';
    out.qty.textContent=qty+' шт.';
    var ship=(mode==='tk')?z[1]:0, d1,d2, inStockFlag=!!STOCK[code];
    if(mode==='pickup'){d1=inStockFlag?1:5;d2=inStockFlag?2:12;} else {d1=z[2];d2=z[3]; if(!inStockFlag){d1+=4;d2+=8;}}
    out.ship.textContent=ship?money(ship):'бесплатно';
    out.days.textContent=d1+'–'+d2+' дн.'+(inStockFlag?'':' (под заказ)');
    if(!price){
      out.unit.textContent='по запросу'; out.goods.textContent='—'; out.vat.textContent='—'; out.total.textContent='по запросу';
      return;
    }
    var goods=price*qty, vat=goods*VAT/(1+VAT);
    out.unit.textContent=money(price); out.goods.textContent=money(goods);
    out.vat.textContent=money(vat); out.total.textContent=money(goods+ship);
  }
  if(sel){
    ['cSize','cQty','cMode','czone'].forEach(function(id){var e=document.getElementById(id); if(e){e.addEventListener('input',calc);e.addEventListener('change',calc)}});
    calc();
    var toOrder=$('#cToOrder');
    if(toOrder) toOrder.addEventListener('click',function(){
      var f=$('#orderForm'); if(!f) return;
      var code=sel.value;
      if(f.product){for(var i=0;i<f.product.options.length;i++){if(f.product.options[i].value===code){f.product.selectedIndex=i;break}}}
      var q=Math.max(1,parseInt($('#cQty').value,10)||1);
      f.message.value='Обозначение: '+code+' · количество: '+q+' шт. · сумма: '+$('#oGoods').textContent+' (в т.ч. НДС 22%: '+$('#oVat').textContent+')\nДоставка: '+$('#oShip').textContent+' · итого: '+$('#oTotal').textContent;
      scrollToTarget(f,'start');
      say('Расчёт перенесён в заявку');
    });
  }

  /* ---------- формы заявок ---------- */
  /* Заявка уходит POST-запросом на send.php, а не через mailto: — у половины
     снабженцев почтовая программа не настроена, и заявка терялась на этом шаге.
     Если сервер недоступен, человек всё равно может отправить письмо вручную:
     текст письма собирается здесь же. */
  var SEND_URL='send.php';

  function mailto(subject,body){return 'mailto:'+EMAIL+'?subject='+encodeURIComponent(subject)+'&body='+encodeURIComponent(body)}

  function collect(form){
    var f=form.elements, d={page:location.pathname+location.search};
    ['name','inn','email','phone','city','product','message'].forEach(function(k){
      if(f[k]) d[k]=String(f[k].value||'').trim();
    });
    d.consent=!!(f.consent&&f.consent.checked);
    d.website=f.website?String(f.website.value||''):'';   /* поле-ловушка для ботов */
    return d;
  }

  function letterText(d){
    var L=['Заявка с сайта УНГС','---'];
    if(d.inn)L.push('ИНН: '+d.inn);
    L.push('Организация / ФИО: '+d.name,'E-mail: '+d.email);
    if(d.phone)L.push('Телефон: '+d.phone);
    if(d.city)L.push('Город: '+d.city);
    if(d.product)L.push('Обозначение: '+d.product);
    if(d.message)L.push('','Комментарий: '+d.message);
    L.push('','Дата: '+new Date().toLocaleString('ru-RU'));
    return L.join('\n');
  }

  function outBox(form){
    var box=form.querySelector('.form-out');
    if(box&&!box.hasAttribute('aria-live')) box.setAttribute('aria-live','polite');
    return box;
  }

  function showError(form,d,text){
    var box=outBox(form); if(!box) return;
    var body=letterText(d);
    box.className='form-out form-out--err show';
    box.innerHTML='<div class="form-out__t">Не получилось отправить</div>'+
      '<div class="note" style="margin:6px 0 10px">'+esc(text)+'</div>'+
      '<div style="display:flex;gap:8px;flex-wrap:wrap">'+
        '<a class="btn btn--dark btn--sm" href="tel:'+PHONE_HREF+'">Позвонить '+PHONE+'</a>'+
        '<a class="btn btn--line btn--sm" href="'+mailto('Заявка с сайта УНГС — '+(d.product||d.name),body)+'">Открыть письмо</a>'+
        '<button type="button" class="btn btn--line btn--sm" data-copy>Скопировать текст</button>'+
      '</div>';
    var copy=box.querySelector('[data-copy]');
    if(copy) copy.addEventListener('click',function(){
      if(navigator.clipboard) navigator.clipboard.writeText(body).then(function(){say('Текст скопирован')});
    });
    scrollToTarget(box,'nearest');
  }

  function showOk(form,d,id){
    var box=outBox(form); if(!box) return;
    box.className='form-out form-out--ok show';
    box.innerHTML='<div class="form-out__t">Заявка отправлена</div>'+
      '<div class="note" style="margin-top:6px">Номер '+esc(id)+'. Ответим на '+esc(d.email)+
      ' в рабочее время. Если нужно срочно — '+PHONE+'.</div>';
    form.reset();
    scrollToTarget(box,'nearest');
  }

  $$('form[data-send]').forEach(function(form){
    var btn=form.querySelector('[type=submit]');
    var idle=btn?btn.textContent:'';
    form.addEventListener('submit',function(e){
      e.preventDefault();
      var d=collect(form);
      if(!d.name||d.name.length<2){say('Укажите имя или организацию');if(form.elements.name)form.elements.name.focus();return}
      if(!d.email||d.email.indexOf('@')<1){say('Проверьте e-mail');if(form.elements.email)form.elements.email.focus();return}
      if(form.elements.consent&&!d.consent){say('Нужно согласие на обработку данных');form.elements.consent.focus();return}

      if(btn){btn.disabled=true;btn.textContent='Отправляем…'}

      fetch(SEND_URL,{
        method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify(d)
      }).then(function(r){return r.json().catch(function(){return {ok:false,error:'Сервер ответил непонятно'}})})
        .then(function(res){
          if(res&&res.ok){ showOk(form,d,res.id||''); }
          else { showError(form,d,(res&&res.error)||'Сервер не принял заявку'); }
        })
        .catch(function(){ showError(form,d,'Нет связи с сервером'); })
        .then(function(){ if(btn){btn.disabled=false;btn.textContent=idle} });
    });
  });

  /* ---------- строка прайса целиком ведёт на заказ ---------- */
  /* Ссылка уже стоит в первой ячейке: работает без JS и с клавиатуры.
     Здесь расширяем зону клика на всю строку — на телефоне попасть по тексту сложно. */
  $$('tr[data-code]').forEach(function(tr){
    tr.addEventListener('click',function(e){
      if(e.target.closest('a')) return;          /* по самой ссылке — обычный переход */
      var a=tr.querySelector('a.plink');
      if(a) location.href=a.getAttribute('href');
    });
  });

  /* ---------- выгрузки ---------- */
  function rows(){
    return ALL.concat(BX).map(function(c){
      var p=PRICES[c];
      return [c, p?p:'по запросу', STOCK[c]?'в наличии':'под заказ'];
    });
  }
  function save(content,name,mime){
    var b=new Blob(['\ufeff'+content],{type:mime}),u=URL.createObjectURL(b),a=document.createElement('a');
    a.href=u;a.download=name;document.body.appendChild(a);a.click();a.remove();
    setTimeout(function(){URL.revokeObjectURL(u)},1500); say('Файл сформирован');
  }
  $$('[data-dl]').forEach(function(btn){
    btn.addEventListener('click',function(e){
      e.preventDefault();
      var kind=btn.dataset.dl, y=new Date().getFullYear();
      if(kind==='csv'){
        var L=['"ООО «Уралнефтегазсервис» (УНГС) — прайс-лист '+y+'"','"ГОСТ 28919-91; цены с НДС 22%; тел. +7 904 819-51-71; '+EMAIL+'"','','"Обозначение";"Цена с НДС, руб.";"Наличие"'];
        rows().forEach(function(r){L.push('"'+r[0]+'";"'+r[1]+'";"'+r[2]+'"')});
        save(L.join('\r\n'),'УНГС_прайс-лист_'+y+'.csv','text/csv;charset=utf-8');
      } else {
        var t=rows().map(function(r){return '<tr><td>'+r[0]+'</td><td>'+r[1]+'</td><td>'+r[2]+'</td></tr>'}).join('');
        save('<html><head><meta charset="utf-8"><style>td,th{border:1px solid #999;font-family:Arial;font-size:11pt;padding:5px 7px}th{background:#0E1216;color:#fff;text-align:left}</style></head><body>'+
          '<h2>ООО «Уралнефтегазсервис» (УНГС) — прайс-лист '+y+'</h2>'+
          '<p>ГОСТ 28919-91. Все цены с НДС 22%. Исполнение У2 (сталь 20); К1 и К3 — по запросу.<br>'+
          'Тел. +7 904 819-51-71 · '+EMAIL+' · Челябинск, ул. Барбюса, 269, 1а</p>'+
          '<table><tr><th>Обозначение</th><th>Цена с НДС, ₽</th><th>Наличие</th></tr>'+t+'</table>'+
          '<p>Объём партии и условия доставки согласовываются по заказу. Сформировано: '+new Date().toLocaleDateString('ru-RU')+'</p></body></html>',
          'УНГС_прайс-лист_'+y+'.xls','application/vnd.ms-excel;charset=utf-8');
      }
    });
  });
})();
