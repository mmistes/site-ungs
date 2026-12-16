/* УНГС site · v2.2 · 2026-12-02 · единый каркас, без сдвигов, шапка-стекло */
(function(){
  'use strict';
  var EMAIL='ungs74@mail.ru';
  var PHONE='+7 904 819-51-71', PHONE_HREF='+79048195171';

  /* цены: держать в синхроне с таблицами на страницах */
  var PRICES={
    'П23':395,'П24':454,'П26':430,'П27':498,'П31':595,'П35':695,'П37':712,'П39':850,
    'П45':2275,'П46':2450,'П49':1750,'П50':3250,'П53':2750,'П54':3100,'П57':7500,'П65':null,
    'П66':null,'П73':null,'П74':null,'Пф1':412,'Пф2':475,'Пф3':2450,'Пф4':2650,'К2':450,
    'К3':450,'БХ152':255,'БХ153':489,'БХ154':636,'БХ155':1250,'БХ156':2675,'БХ157':null,'БХ158':null,
    'БХ159':null,'БХ160':null,'БХ162':null,'БХ163':null,'БХ164':null,'БХ165':null,'БХ166':null,'БХ167':null,
    'БХ168':null
  };
  /* Цены исполнения К1 (нержавеющая 12Х18Н9Т) — из файла остатков заказчика
     от 07.12.2026. Позиции, которых здесь нет, продаются только в У2. */
  var PRICES_K1={
    'Пф1':2035,'Пф4':8750,'П23':2200,'П24':2350,'П26':2100,'П27':2300,
    'П31':3180,'П35':3975,'П37':3950,'П39':5825,'П45':8250,'П46':9250,
    'П50':12850,'П53':17200,'БХ154':3600
  };
  /* Цена берётся из data/stock.json, если файл уже загрузился и там есть строка.
     Иначе — вшитая при сборке. Так правки в админке видны и в калькуляторе,
     и в корзине, а не только в таблице прайса. */
  function priceOf(code,steel){
    if(typeof window.stockPrice==='function'){
      var live=window.stockPrice(code,steel);
      if(typeof live==='number') return live;
    }
    return steel==='k1' ? PRICES_K1[code] : PRICES[code];
  }
  function steelName(steel){ return steel==='k1' ? 'К1' : 'У2'; }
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
  if(burger&&mnav){
    /* Меню не живёт само по себе: закрывается при прокрутке страницы, уходе курсора
       из области меню и шапки, по Escape и по клику мимо. Иначе оно висит поверх
       контента и мешает читать. */
    var menuClose=function(){
      if(!mnav.classList.contains('open')) return;
      mnav.classList.remove('open');
      burger.setAttribute('aria-expanded','false');
    };
    burger.setAttribute('aria-expanded','false');
    burger.addEventListener('click',function(){
      var open=mnav.classList.toggle('open');
      burger.setAttribute('aria-expanded',open?'true':'false');
    });
    window.addEventListener('scroll',menuClose,{passive:true});
    document.addEventListener('keydown',function(e){ if(e.key==='Escape') menuClose(); });
    document.addEventListener('click',function(e){
      if(!mnav.classList.contains('open')) return;
      if(mnav.contains(e.target)||burger.contains(e.target)) return;
      menuClose();
    });
    /* курсор ушёл с панели меню или из всей шапки — закрываем */
    mnav.addEventListener('pointerleave',menuClose);
    var hdr=document.querySelector('.hdr');
    if(hdr) hdr.addEventListener('pointerleave',menuClose);
  }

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

  /* ---------- прайс: тип + фильтр + поиск ---------- */
  var tbl=$('#priceBody');
  if(tbl){
    var trows=$$('tr',tbl), q=$('#priceSearch'), segs=$$('.tools .seg button[data-f]');
    var typeBar=$('#priceTypes'), typeBtns=typeBar?$$('button',typeBar):[];
    var steelBar=$('#priceSteel'), steelBtns=steelBar?$$('button',steelBar):[], steel='all';
    var empty=$('#priceEmpty'), type='all';
    /* счётчики на кнопках типов: считаем по разметке один раз, чтобы не врали */
    var counts={p:0,pf:0,bx:0}, seen={};
    trows.forEach(function(tr){
      var t=tr.dataset.type;
      if(t&&counts[t]!=null&&!seen[tr.dataset.code]){ seen[tr.dataset.code]=1; counts[t]++; }
    });
    counts.all=Object.keys(seen).length;
    typeBtns.forEach(function(b){
      var n=b.querySelector('i'); if(n) n.textContent=counts[b.dataset.type]||0;
    });
    /* Единая функция: тип, наличие и поиск одновременно. Только toggle класса —
       DOM не перестраивается, потому переключение без дёрганья и без прыжков. */
    function apply(){
      var term=(q&&q.value||'').toLowerCase().trim(), mode='all', shown=0;
      segs.forEach(function(b){if(b.getAttribute('aria-pressed')==='true')mode=b.dataset.f});
      trows.forEach(function(tr){
        var t=tr.dataset.code.toLowerCase(), st=tr.dataset.stock==='1';
        var okType=type==='all'||tr.dataset.type===type;
        var okT=!term||t.indexOf(term)>-1;
        var okM=mode==='all'||(mode==='in'&&st)||(mode==='order'&&!st);
        var okS=steel==='all'||(tr.dataset.steel||'u2')===steel;
        var show=okType&&okT&&okM&&okS;
        tr.classList.toggle('hide',!show);
        if(show) shown++;
      });
      if(empty) empty.hidden=shown>0;
    }
    if(q)q.addEventListener('input',apply);
    segs.forEach(function(b){b.addEventListener('click',function(){
      segs.forEach(function(x){x.setAttribute('aria-pressed',String(x===b))}); apply();
    })});
    steelBtns.forEach(function(b){b.addEventListener('click',function(){
      if(b.getAttribute('aria-pressed')==='true') return;
      steelBtns.forEach(function(x){x.setAttribute('aria-pressed',String(x===b))});
      steel=b.dataset.steel; apply();
    })});
    typeBtns.forEach(function(b){b.addEventListener('click',function(){
      if(b.getAttribute('aria-pressed')==='true') return;
      typeBtns.forEach(function(x){x.setAttribute('aria-pressed',String(x===b))});
      type=b.dataset.type;
      apply();
      /* если таблица ушла из вида при смене типа — возвращаем к её началу,
         чтобы человек не оказался в середине другого списка */
      if(tbl.getBoundingClientRect().top < 0) scrollToTarget(typeBar,'start');
    })});
    apply();
  }


  /* ---------- копирование почты (SITE-55) ---------- */
  /* Один обработчик на все кнопки [data-copy-mail]: адрес берём из атрибута,
     чтобы не дублировать строку в разметке. Если Clipboard API недоступен
     (или страница открыта по http), работает старый способ через textarea. */
  function copyText(text, done){
    function fallback(){
      try{
        var ta=document.createElement('textarea');
        ta.value=text; ta.setAttribute('readonly','');
        ta.style.position='fixed'; ta.style.left='-9999px';
        document.body.appendChild(ta); ta.select(); ta.setSelectionRange(0,text.length);
        var ok=false;
        try{ ok=document.execCommand('copy'); }catch(e){ ok=false; }
        ta.remove();
        if(ok) done(); else say('Не удалось скопировать — выделите адрес вручную');
      }catch(e){ say('Не удалось скопировать — выделите адрес вручную'); }
    }
    if(navigator.clipboard && window.isSecureContext){
      navigator.clipboard.writeText(text).then(done).catch(fallback);
    } else fallback();
  }
  document.addEventListener('click', function(e){
    var btn=e.target&&e.target.closest?e.target.closest('[data-copy-mail]'):null;
    if(!btn) return;
    e.preventDefault();
    var mail=btn.getAttribute('data-copy-mail');
    copyText(mail, function(){
      say('Почта скопирована: '+mail);
      btn.classList.add('is-done');
      setTimeout(function(){ btn.classList.remove('is-done'); }, 1600);
      var live=document.getElementById('toast');
      if(live){ live.setAttribute('role','status'); }
    });
  });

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
  var sel=$('#cSize'), steelSel=$('#cSteel');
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
    var qSteel=params.get('steel');
    if(qSteel&&steelSel&&(qSteel==='u2'||qSteel==='k1')) steelSel.value=qSteel;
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
    var steel=(steelSel&&steelSel.value)||'u2';
    var code=sel.value, price=priceOf(code,steel);
    var qty=Math.max(1,parseInt($('#cQty').value,10)||1);
    var mode=$('#cMode').value, zi=parseInt($('#czone').value,10)||0, z=ZONES[zi];
    $('#zoneWrap').style.display=(mode==='tk')?'':'none';
    out.qty.textContent=qty+' шт.';
    var ship=(mode==='tk')?z[1]:0, d1,d2;
    /* остаток с сервера (stock.json); если файла нет — прежняя вшитая отметка */
    var avail=(typeof window.stockQty==='function')?window.stockQty(code,steel):null;
    var inStockFlag=(avail!==null)?(avail>0):((steel==='u2')&&!!STOCK[code]);
    var toMake=(avail!==null&&qty>avail)?qty-avail:0;
    var stockRow=document.getElementById('oStock');
    if(!stockRow&&out.days&&out.days.parentNode){
      var daysRow=out.days.parentNode;          /* строка «Срок» */
      var box=daysRow.parentNode;               /* контейнер .out */
      stockRow=document.createElement('div');
      stockRow.className='out__row'; stockRow.id='oStock';
      stockRow.innerHTML='<span>Наличие</span><b id="oStockVal"></b>';
      box.insertBefore(stockRow, daysRow);
    }
    if(stockRow){
      var sv=document.getElementById('oStockVal');
      if(avail===null){ stockRow.hidden=true; }
      else{
        stockRow.hidden=false;
        sv.textContent=(avail>0?('на складе '+avail+' шт'):'под заказ')+
          (toMake>0?(' · '+toMake+' шт в изготовление'):'');
        sv.style.color=toMake>0?'var(--amber)':'';
      }
    }
    if(mode==='pickup'){d1=inStockFlag?1:5;d2=inStockFlag?2:12;}
    else {d1=z[2];d2=z[3]; if(!inStockFlag){d1+=4;d2+=8;}}
    /* часть партии идёт в изготовление — срок не может быть короче 5–12 дней */
    if(toMake>0){d1=Math.max(d1,5);d2=Math.max(d2,12);}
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
    /* после смены стали/размера перерисовываем и подписи цен в списке */
    ['cSize','cQty','cMode','czone','cSteel'].forEach(function(id){var e=document.getElementById(id); if(e){e.addEventListener('input',calc);e.addEventListener('change',function(){calc(); if(window.stockRefresh) window.stockRefresh();})}});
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

  /* Кириллица внутри mailto: на Windows превращается в кракозябры: почтовый клиент
     (Outlook и другие) читает адрес в системной кодировке, а не в UTF-8. Поэтому
     письмо открываем пустым, а текст заказа копируем в буфер — вставить его надёжнее,
     чем надеяться на encoding письма. */
  var MAILTO_BARE='mailto:'+EMAIL;

  function collect(form){
    var f=form.elements, d={page:location.pathname+location.search};
    ['name','inn','email','phone','city','product','message'].forEach(function(k){
      if(f[k]) d[k]=String(f[k].value||'').trim();
    });
    d.consent=!!(f.consent&&f.consent.checked);
    d.website=f.website?String(f.website.value||''):'';   /* поле-ловушка для ботов */
    if(form.hasAttribute('data-cart')) d.items=cartRead();
    return d;
  }

  function letterText(d){
    var L=['Заявка с сайта УНГС','---'];
    if(d.items&&d.items.length){L.push('Состав заказа:');d.items.forEach(function(it){L.push('  '+it.c+' ('+steelName(it.s)+') — '+it.q+' шт.')});L.push('---')}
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
        '<a class="btn btn--dark btn--sm" href="'+MAILTO_BARE+'" data-letter>Открыть письмо</a>'+
        '<button type="button" class="btn btn--line btn--sm" data-copy>Скопировать текст</button>'+
      '</div>'+
      '<div class="note" style="margin-top:8px">Нажмите «Открыть письмо» — текст заказа скопируется, вставьте его в письмо (Ctrl+V).</div>';
    var copy=box.querySelector('[data-copy]');
    if(copy) copy.addEventListener('click',function(){
      if(navigator.clipboard) navigator.clipboard.writeText(body).then(function(){say('Текст скопирован')});
    });
    /* клик по «Открыть письмо»: сразу копируем текст, чтобы оставалось только вставить */
    var letter=box.querySelector('[data-letter]');
    if(letter) letter.addEventListener('click',function(){
      if(navigator.clipboard) navigator.clipboard.writeText(body).then(function(){say('Текст заказа скопирован — вставьте в письмо')});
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
      /* заказ нельзя отправить без позиций */
      if(form.hasAttribute('data-cart') && !d.items.length){
        var bo=outBox(form);
        if(bo){bo.className='form-out form-out--err show';
          bo.innerHTML='<div class="form-out__t">В заказе нет позиций</div>'
            +'<div class="note" style="margin-top:6px">Добавьте размеры в <a href="price.html">прайс-листе</a> — кнопка «+» в строке.</div>';}
        return;
      }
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
          if(res&&res.ok){
            showOk(form,d,res.id||'');
            /* цель Метрики «заявка»: отправляется только если счётчик включён */
            if(window.UNG_METRIKA && typeof window.ym==='function'){
              try{ window.ym(window.UNG_METRIKA,'reachGoal','lead'); }catch(e){}
            }
            if(form.hasAttribute('data-cart')){cartWrite([]);}
          }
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
      if(e.target.closest('a,button')) return;   /* ссылка и кнопка «+» работают сами */
      var a=tr.querySelector('a.plink');
      if(a) location.href=a.getAttribute('href');
    });
  });


  /* ---------- тема: дневная (стальная) и ночная (золотая) ---------- */
  /* Стартовую тему ставит маленький скрипт в <head>, здесь только переключение
     и запоминание выбора. Системную тему слушаем, пока человек не выбрал сам. */
  var THEME_KEY='ungs_theme';

  function themeNow(){
    return document.documentElement.getAttribute('data-theme')==='day'?'day':'night';
  }
  function themePaint(t){
    document.documentElement.setAttribute('data-theme',t);
    var ico=document.getElementById('favicon-ico');
    if(ico) ico.href='assets/icons/'+(t==='day'?'steel':'gold')+'.ico';
    $$('[data-theme-toggle]').forEach(function(btn){
      var next=(t==='day')?'night':'day';
      btn.setAttribute('aria-pressed', t==='day'?'true':'false');
      btn.setAttribute('aria-label', next==='day'?'Включить дневную тему':'Включить ночную тему');
      var label=btn.querySelector('[data-theme-label]');
      if(label) label.textContent = (t==='day')?'Ночная тема':'Дневная тема';
    });
  }
  function themeSet(t){
    themePaint(t);
    try{ localStorage.setItem(THEME_KEY,t); }catch(e){}
  }

  themePaint(themeNow());

  document.addEventListener('click',function(e){
    var btn=e.target&&e.target.closest?e.target.closest('[data-theme-toggle]'):null;
    if(!btn) return;
    e.preventDefault();
    themeSet(themeNow()==='day'?'night':'day');
  });

  if(window.matchMedia){
    var mq=window.matchMedia('(prefers-color-scheme: dark)');
    var onSysChange=function(e){
      var saved=null;
      try{ saved=localStorage.getItem(THEME_KEY); }catch(err){}
      if(!saved) themePaint(e.matches?'night':'day');
    };
    if(mq.addEventListener) mq.addEventListener('change',onSysChange);
    else if(mq.addListener) mq.addListener(onSysChange);
  }

  /* ---------- отмена очистки заказа ---------- */
  /* Очистка не должна быть необратимой: показываем уведомление на 10 секунд
     с кнопкой «Вернуть». Закрыть можно крестиком, тогда заказ остаётся очищенным. */
  var UNDO_MS=10000, undoBox=$('#undo'), undoTimer=null, undoSaved=null;

  function undoHide(){
    if(undoTimer){clearTimeout(undoTimer);undoTimer=null}
    undoSaved=null;
    if(undoBox){undoBox.classList.remove('show');undoBox.setAttribute('hidden','')}
  }
  function undoShow(list){
    undoSaved=list.slice();
    if(!undoBox) return;
    undoBox.removeAttribute('hidden');
    requestAnimationFrame(function(){undoBox.classList.add('show')});
    if(undoTimer) clearTimeout(undoTimer);
    undoTimer=setTimeout(undoHide,UNDO_MS);
  }
  function undoRestore(){
    var saved=undoSaved||[], list=cartRead(), i, j;
    for(i=0;i<saved.length;i++){
      var found=null;
      for(j=0;j<list.length;j++) if(list[j].c===saved[i].c) found=list[j];
      if(found) found.q=(found.q||0)+(saved[i].q||0);
      else list.push({c:saved[i].c,q:saved[i].q||1});
    }
    undoHide();
    cartWrite(list);
    say('Заказ возвращён');
  }

  document.addEventListener('click',function(e){
    if(!e.target||!e.target.closest) return;
    if(e.target.closest('[data-undo]')){e.preventDefault();undoRestore();return}
    if(e.target.closest('[data-undo-close]')){e.preventDefault();undoHide();return}
  });

  /* ---------- корзина ---------- */
  /* Заказ живёт в браузере (localStorage): до отправки на сервер ничего не уходит,
     человек может собрать список позиций и вернуться к нему позже. */
  var CART_KEY='ungs_cart';
  /* Типовой заказ — партия, а не одна штука: из прайса кладём сразу 50 колец.
     Дальше количество меняется кнопками − и + с шагом 1. */
  var DEFAULT_QTY=50;

  function cartRead(){
    try{var a=JSON.parse(localStorage.getItem(CART_KEY)||'[]');return Array.isArray(a)?a:[]}
    catch(e){return []}
  }
  function cartWrite(list){
    try{localStorage.setItem(CART_KEY,JSON.stringify(list))}catch(e){}
    cartBadge();
    renderCart();
  }
  function cartCount(){return cartRead().reduce(function(n,it){return n+(it.q||0)},0)}
  function cartAdd(code,qty,steel){
    steel=steel||'u2';
    var list=cartRead(), found=null, i, add=(qty||DEFAULT_QTY);
    for(i=0;i<list.length;i++) if(list[i].c===code&&(list[i].s||'u2')===steel) found=list[i];
    if(found) found.q=(found.q||0)+add;
    else list.push({c:code,s:steel,q:add});
    cartWrite(list);
    say(code+' ('+steelName(steel)+') — в заказе');
  }
  /* Ключ позиции: «П35» для У2 и «П35|k1» для К1 — чтобы два исполнения
     одного размера жили в корзине как разные строки. */
  function itemKey(it){ return it.c + ((it.s==='k1')?'|k1':''); }
  function parseKey(key){ var a=String(key).split('|'); return {c:a[0],s:a[1]||'u2'}; }
  function cartSet(key,qty){
    var k=parseKey(key), list=cartRead(), i;
    for(i=0;i<list.length;i++){
      if(list[i].c===k.c && (list[i].s||'u2')===k.s){
        if(qty<=0) list.splice(i,1); else list[i].q=qty;
        break;
      }
    }
    cartWrite(list);
  }
  /* Кнопка «Заказ» в шапке (и пункт мобильного меню) ведёт туда, где человек сейчас работает:
     есть позиции — в корзину, пусто — в калькулятор. На самой корзине — к форме оформления,
     чтобы не перезагружать страницу впустую. */
  function updateOrderCta(){
    var n=cartRead().length;
    var here=location.pathname.split('/').pop()||'index.html';
    $$('[data-order-cta]').forEach(function(a){
      if(n>0){
        a.setAttribute('href', here==='cart.html' ? '#form' : 'cart.html');
        a.setAttribute('aria-label','В заказе '+n+' — перейти к оформлению');
      } else {
        a.setAttribute('href','order.html');
        a.removeAttribute('aria-label');
      }
    });
  }

  function cartBadge(){
    /* На значке — число позиций (строк в заказе), а не сумма штук:
       1 кольцо × 50 и 2 кольцо × 100 — это две позиции, а не 150. */
    var n=cartRead().length;
    $$('[data-cart-count]').forEach(function(el){
      el.textContent=n>99?'99+':String(n);
      if(n>0) el.removeAttribute('hidden'); else el.setAttribute('hidden','');
    });
    $$('[data-cart-link]').forEach(function(a){
      a.setAttribute('aria-label', n>0 ? 'В заказе '+n+' — перейти к оформлению' : 'Заказ пуст');
    });
    updateOrderCta();
  }
  function cartSum(list){
    var sum=0, unknown=0;
    list.forEach(function(it){
      var p=priceOf(it.c,it.s);
      if(typeof p==='number') sum+=p*(it.q||0); else unknown+=(it.q||0);
    });
    return {sum:sum,unknown:unknown};
  }

  /* файл остатков загрузился — пересчитываем калькулятор и корзину */
  window.addEventListener('stock:ready',function(){
    try{ calc(); }catch(e){}
    try{ renderCart(); }catch(e){}
  });

  document.addEventListener('click',function(e){
    var btn=e.target&&e.target.closest?e.target.closest('[data-add]'):null;
    if(!btn) return;
    e.preventDefault();
    e.stopPropagation();   /* иначе клик всплывёт до строки и уведёт на страницу заказа */
    cartAdd(btn.getAttribute('data-add'), null, btn.getAttribute('data-steel')||'u2');   /* количество по умолчанию — DEFAULT_QTY */
    btn.classList.add('is-added');
    setTimeout(function(){btn.classList.remove('is-added')},900);
  });

  function renderCart(){
    var box=document.getElementById('cartBox');
    if(!box) return;
    var list=cartRead();
    var wrap=document.getElementById('cartFormWrap');
    if(wrap){ if(list.length) wrap.removeAttribute('hidden'); else wrap.setAttribute('hidden',''); }
    if(!list.length){
      box.innerHTML='<div class="cart-empty"><div class="form-out__t">В заказе пока ничего нет</div>'+
        '<p class="muted" style="margin-top:6px">Откройте <a href="price.html">прайс-лист</a> и нажмите «+» у нужных размеров — '+
        'можно собрать сразу несколько позиций и отправить одним запросом.</p>'+
        '<a class="btn btn--amber" style="margin-top:8px" href="price.html">Перейти к прайсу</a></div>';
      return;
    }
    var rows=list.map(function(it){
      var p=priceOf(it.c,it.s), key=itemKey(it), sum=(typeof p==='number')?money(p*(it.q||0)):'по запросу';
      return '<tr data-code="'+esc(it.c)+'">'+
        '<td><a class="plink" href="order.html?size='+encodeURIComponent(it.c)+
          (it.s==='k1'?'&amp;steel=k1':'')+'">'+esc(it.c)+
          ' <span class="steel">'+steelName(it.s)+'</span></a></td>'+
        '<td class="r">'+((typeof p==='number')?money(p):'—')+
          (function(){ var a=(typeof window.stockQty==='function')?window.stockQty(it.c,it.s):null;
            if(a===null) return '';
            var m=(it.q||0)>a?(it.q-a):0;
            return m>0?'<div class="note" style="font-size:11.5px;color:var(--amber)">'+a+' в наличии,<br>'+m+' в изготовление</div>':''; })()+
        '</td>'+
        '<td><span class="qty">'+
          '<button type="button" data-dec="'+key+'" aria-label="Уменьшить количество '+it.c+'">−</button>'+
          '<input class="field qty__in" type="number" min="1" step="1" inputmode="numeric" '+
            'value="'+(it.q||1)+'" data-qty="'+key+'" aria-label="Количество '+it.c+'">'+
          '<button type="button" data-inc="'+key+'" aria-label="Увеличить количество '+it.c+'">+</button>'+
        '</span>'+
        '<span class="qty__presets">'+
          [100,500,1000].map(function(v){
            return '<button type="button" data-set="'+key+'" data-v="'+v+'" '+
              'aria-label="Поставить '+v+' штук для '+it.c+'">'+v+'</button>';
          }).join('')+
        '</span></td>'+
        '<td class="r"><b>'+sum+'</b></td>'+
        '<td class="r"><button type="button" class="del" data-del="'+key+'" aria-label="Убрать '+it.c+'">✕</button></td>'+
        '</tr>';
    }).join('');
    var t=cartSum(list);
    box.innerHTML='<div class="tw"><table class="dim"><thead><tr>'+
      '<th>Обозначение</th><th class="r">Цена с НДС</th><th>Количество</th><th class="r">Сумма</th><th></th>'+
      '</tr></thead><tbody>'+rows+'</tbody></table></div>'+
      '<div class="cart-sum"><span>Позиций: '+list.length+' · штук: '+cartCount()+'</span>'+
      '<b>Итого с НДС: '+money(t.sum)+'</b></div>'+
      (t.unknown?'<p class="note" style="margin-top:8px">Позиции без цены ('+t.unknown+' шт.) считаются по запросу — '+
        'стоимость подтвердит менеджер в КП.</p>':'')+
      '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:14px">'+
        '<a class="btn btn--line btn--sm" href="price.html">Добавить ещё</a>'+
        '<button class="btn btn--line btn--sm" type="button" data-clear>Очистить заказ</button>'+
      '</div>';

    box.onclick=function(e){
      var t2=e.target.closest('[data-inc],[data-dec],[data-del],[data-clear],[data-set]');
      if(!t2) return;
      if(t2.hasAttribute('data-clear')){
        var before=cartRead();
        cartWrite([]);
        if(before.length) undoShow(before); else say('Заказ пуст');
        return;
      }
      /* 100/500/1000 ставят количество, а не прибавляют — иначе непонятно, что произошло */
      if(t2.hasAttribute('data-set')){
        cartSet(t2.getAttribute('data-set'), parseInt(t2.getAttribute('data-v'),10)||1);
        return;
      }
      /* здесь в атрибутах лежит КЛЮЧ позиции: «П35» (У2) или «П35|k1» (К1) */
      var key=t2.getAttribute('data-inc')||t2.getAttribute('data-dec')||t2.getAttribute('data-del');
      var cur=0;
      cartRead().forEach(function(it){if(itemKey(it)===key)cur=it.q||0});
      if(t2.hasAttribute('data-inc')) cartSet(key,cur+1);
      else if(t2.hasAttribute('data-dec')) cartSet(key,Math.max(1,cur-1));
      else cartSet(key,0);
    };

    /* ручной ввод: срабатывает по Enter или когда ушли из поля */
    $$('[data-qty]',box).forEach(function(inp){
      inp.addEventListener('change',function(){
        var v=parseInt(inp.value,10);
        if(!isFinite(v)||v<1) v=1;
        cartSet(inp.getAttribute('data-qty'),v);
      });
    });
  }

  cartBadge();
  renderCart();

  /* ---------- выгрузки ---------- */
  /* Выгрузка (XLS/CSV) по правилу заказчика: строка на каждое исполнение,
     у которого есть цена. Позиции без цены в прайс не попадают. */
  function rows(){
    var out=[];
    ALL.concat(BX).forEach(function(c){
      if(PRICES[c]) out.push([c,'У2',PRICES[c],STOCK[c]?'в наличии':'под заказ']);
      if(PRICES_K1[c]) out.push([c,'К1',PRICES_K1[c],'под заказ']);
    });
    return out;
  }
  function save(content,name,mime){
    var b=new Blob(['\ufeff'+content],{type:mime}),u=URL.createObjectURL(b),a=document.createElement('a');
    a.href=u;a.download=name;document.body.appendChild(a);a.click();a.remove();
    setTimeout(function(){URL.revokeObjectURL(u)},1500); say('Файл сформирован');
  }
  $$('[data-dl]').forEach(function(btn){
    btn.addEventListener('click',function(e){
      e.preventDefault();
      var kind=btn.dataset.dl, now=new Date(), y=now.getFullYear(),
      stamp=('0'+(now.getDate())).slice(-2)+'.'+('0'+(now.getMonth()+1)).slice(-2)+'.'+y;
      if(kind==='csv'){
        var L=['"ООО «Уралнефтегазсервис» (УНГС) — прайс-лист на '+stamp+'"','"ГОСТ 28919-91; цены с НДС 22%; тел. +7 904 819-51-71; '+EMAIL+'"','','"Обозначение";"Исполнение";"Цена с НДС, руб.";"Наличие"'];
        rows().forEach(function(r){L.push('"'+r[0]+'";"'+r[1]+'";"'+r[2]+'";"'+r[3]+'"')});
        save(L.join('\r\n'),'УНГС_прайс-лист_'+stamp+'.csv','text/csv;charset=utf-8');
      } else {
        var t=rows().map(function(r){return '<tr><td>'+r[0]+'</td><td>'+r[1]+'</td><td>'+r[2]+'</td><td>'+r[3]+'</td></tr>'}).join('');
        save('<html><head><meta charset="utf-8"><style>td,th{border:1px solid #999;font-family:Arial;font-size:11pt;padding:5px 7px}th{background:#0E1216;color:#fff;text-align:left}</style></head><body>'+
          '<h2>ООО «Уралнефтегазсервис» (УНГС) — прайс-лист на '+stamp+'</h2>'+
          '<p>ГОСТ 28919-91. Все цены с НДС 22%. Исполнение У2 (сталь 20); К1 и К3 — по запросу.<br>'+
          'Тел. +7 904 819-51-71 · '+EMAIL+' · Челябинск, ул. Барбюса, 269, 1а</p>'+
          '<table><tr><th>Обозначение</th><th>Исполнение</th><th>Цена с НДС, ₽</th><th>Наличие</th></tr>'+t+'</table>'+
          '<p>Объём партии и условия доставки согласовываются по заказу. Сформировано: '+stamp+'</p></body></html>',
          'УНГС_прайс-лист_'+stamp+'.xls','application/vnd.ms-excel;charset=utf-8');
      }
    });
  });

  /* Помощники для других блоков файла: каждый блок — своя область видимости,
     и без этого блоку остатков не были доступны $$ и money (он молча падал). */
  window.siteHelpers={one:$,all:$$,money:money,esc:esc};
})();


/* ---------- Остатки с сервера (SITE-50, вариант 1) ----------
   Файл data/stock.json лежит на хостинге. Обновление остатков = заменить файл,
   пересобирать сайт не нужно. Если файла нет или он недоступен — сайт работает
   на данных, вшитых при сборке (ничего не ломается). */
(function(){
  'use strict';
  var LIVE=null, pending=false;

  /* локальные ссылки на общие помощники: блок живёт в своей области видимости */
  var H=window.siteHelpers||{};
  var $$=H.all||function(){return []};
  var $=H.one||function(){return null};
  var money=H.money||function(n){return String(n)+' ₽'};

  function num(v){ return (typeof v==='number' && isFinite(v)) ? v : null; }

  /* счётчик остатка по позиции и исполнению: null — данных нет */
  window.stockQty=function(code,steel){
    if(!LIVE) return null;
    var it=LIVE[code+'|'+(steel==='k1'?'k1':'u2')];
    return it && num(it.qty)!==null ? it.qty : null;
  };
  /* цена из файла — чтобы калькулятор и корзина не расходились с прайсом */
  window.stockPrice=function(code,steel){
    if(!LIVE) return null;
    var it=LIVE[code+'|'+(steel==='k1'?'k1':'u2')];
    return it && num(it.price)!==null ? it.price : null;
  };
  window.stockDate=function(){ return LIVE && LIVE.__updated || null; };

  function paintSheet(){
    if(!LIVE) return;
    /* 1) таблицы: статус наличия и цена — по данным файла */
    $$('tr[data-code]').forEach(function(tr){
      var code=tr.getAttribute('data-code'), steel=tr.getAttribute('data-steel')||'u2';
      var it=LIVE[code+'|'+steel];
      if(!it) return;
      var qty=num(it.qty), price=num(it.price);
      var tagCell=tr.querySelector('.tag');
      if(tagCell && qty!==null){
        var has=qty>0;
        tagCell.className='tag '+(has?'tag--in':'tag--order');
        tagCell.textContent=has?'в наличии':'под заказ';
      }
      if(price!==null){
        var pc=tr.querySelector('td.r b');
        if(pc) pc.textContent=money(price);
      }
      tr.setAttribute('data-stock', (qty!==null && qty>0) ? '1' : '0');
    });
    /* 2) селект калькулятора — пересобрать подписи цен */
    var sel=document.getElementById('cSize');
    if(sel && sel.options.length){
      [].forEach.call(sel.options,function(o){
        var st=(document.getElementById('cSteel')||{}).value||'u2';
        var it=LIVE[o.value+'|'+st];
        if(it && num(it.price)!==null){
          o.textContent=o.value+' — '+num(it.price)+' ₽';
        }
      });
    }
  }

  function load(){
    if(pending||LIVE) return; pending=true;
    try{
      fetch('data/stock.json',{cache:'no-store'}).then(function(r){
        return r.ok?r.json():null;
      }).then(function(d){
        pending=false;
        if(!d||!d.items) return;
        LIVE=d.items; LIVE.__updated=d.updated||null;
        paintSheet();
        /* пересчитать калькулятор и корзину, если они на странице */
        window.dispatchEvent(new Event('stock:ready'));
      }).catch(function(){ pending=false; });
    }catch(e){ pending=false; }
  }

  window.addEventListener('load', function(){ setTimeout(load, 60); });
  window.stockRefresh=paintSheet;
})();

/* Предзагрузка соседних страниц: только ПОСЛЕ полной загрузки страницы и
   только в нормальной сети. Раньше это был <link rel="prefetch"> в head —
   качал сразу и на медленном интернете отнимал полосу у CSS и шрифтов. */
(function(){
  'use strict';
  function start(){
    var m=document.querySelector('meta[name="x-prefetch"]');
    if(!m) return;
    var urls=(m.getAttribute('content')||'').split(/\s+/).filter(function(u){return u});
    if(!urls.length) return;
    var c=navigator.connection;
    if(c){
      if(c.saveData) return;                       // «экономия трафика» — не качаем лишнего
      var et=c.effectiveType;
      if(et==='slow-2g'||et==='2g'||et==='3g') return; // слабая сеть — тоже не качаем
    }
    urls.forEach(function(u){
      var l=document.createElement('link');
      l.rel='prefetch'; l.href=u;
      document.head.appendChild(l);
    });
  }
  function idle(fn){
    if(window.requestIdleCallback) window.requestIdleCallback(fn, {timeout:4000});
    else setTimeout(fn, 1600);
  }
  if(document.readyState==='complete') idle(start);
  else window.addEventListener('load', function(){ idle(start); });
})();
