"use strict";
const $=s=>document.querySelector(s), root=$("#root"), sheet=$("#sheet"), base=location.pathname;
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const unique=a=>[...new Set(a)], money=c=>esc(me.currency||"$")+" "+(c/100).toFixed(2);
const colors=["#f8d8d9","#dceede","#f9e5c2","#e5ddf6","#d8e9f5"];
let paused=[],draft=null,last=null;
let me={}, menu=[], cart={}, pending=null, key="", busy=false, timer, category="", lastQuery="";
function art(n=0){
  const c=["#2563eb","#0f766e","#7c3aed","#b45309","#0369a1"][n%5];
  return '<svg class="mark" viewBox="0 0 100 100" aria-hidden="true"><g stroke="#1e293b" stroke-width="3" stroke-linejoin="round">'+
   '<path d="M23 31h54l7 55H16z" fill="'+c+'"/><path d="M37 35V25a13 13 0 0 1 26 0v10" fill="none"/>'+
   '<path d="M34 55h32M34 67h23" stroke="white" stroke-linecap="round"/></g></svg>';
}
function logo(){return me.logo?'<img class="mark" src="'+base+'/logo" alt="">':art()}
function notice(s){
  const n=$("#toast");n.textContent=s;n.hidden=false;clearTimeout(timer);timer=setTimeout(()=>n.hidden=true,4500);
}
function error(s){
  const target=sheet.open?sheet.querySelector(".error"):root.querySelector(".error");
  if(target){target.textContent=s;target.scrollIntoView({block:"nearest"})}else notice(s)
}
async function api(action,body){
  const ctrl=new AbortController(),t=setTimeout(()=>ctrl.abort(),18000);
  try{
    const r=await fetch(base+"/api/"+action,{method:body?"POST":"GET",signal:ctrl.signal,
      headers:body?{"Content-Type":"application/json","X-ERP-Request":"1"}:{},body:body?JSON.stringify(body):undefined});
    const result=await r.json();
    if(!r.ok)throw Object.assign(new Error(result.error),{status:r.status});
    return result;
  }catch(e){if(e.status)throw e;throw new Error("Sin respuesta del local. Revisa el Wi-Fi y vuelve a intentar.")}
  finally{clearTimeout(t)}
}
async function once(task){
  if(busy)return;busy=true;document.body.setAttribute("aria-busy","true");
  try{await task()}catch(e){if(e.status===401){sheet.close();login()}error(e.message)}
  finally{busy=false;document.body.removeAttribute("aria-busy")}
}
function save(){sessionStorage.setItem(key,JSON.stringify({cart,pending,draft,last}))}
function entry(html){
  root.innerHTML='<section class="entry"><div class="art">'+logo()+'</div><div class="pad"><div class="eyebrow">'+esc(me.name||"Small Business ERP")+' · Equipo</div>'+html+'<div class="error" role="alert"></div></div></section>';
}
function login(){
  entry('<h1>Hola, ¿cómo estás?</h1><p>Ingresa con tu cuenta de vendedor.</p><form><label>Correo<input name="user" type="email" required autocomplete="username" placeholder="usuario@example.test"></label><label>Contraseña<input name="password" type="password" autocomplete="current-password" required placeholder="Tu contraseña"></label><button class="primary">Iniciar sesión</button></form><small>Usa el Wi-Fi del negocio.</small>');
  $("form").onsubmit=e=>{e.preventDefault();once(async()=>{await api("login",Object.fromEntries(new FormData(e.target)));await load()})};
}
function entrance(){
  entry('<h1>Hola, '+esc(me.person)+'</h1><p>Registra tu entrada cuando estés listo para atender. Se abrirá el punto de venta.</p><button class="primary" id="begin">Registrar entrada</button><button class="plain full" id="signout">Cambiar de cuenta</button>');
  $("#begin").onclick=()=>once(async()=>{await api("entrada",{});await load()});
  $("#signout").onclick=()=>once(async()=>{await api("logout",{});await load()});
}
async function load(){
  sheet.close();
  try{
    me=await api("state");
    document.title=me.name+" · Equipo";
    const style=document.documentElement.style;
    style.setProperty("--green",me.accent);
    const rgb=me.accent.match(/[a-f\d]{2}/gi).map(v=>parseInt(v,16));
    style.setProperty("--on",rgb[0]*.299+rgb[1]*.587+rgb[2]*.114>151?"#112c22":"white");
    style.setProperty("--bg","color-mix(in srgb, "+me.background+" 33%, #f8fafc)");
    document.body.style.fontFamily=({"Moderna":"Verdana,sans-serif","Serif":"Georgia,serif","Monoespaciada":"monospace"})[me.font]||"system-ui,sans-serif";
    if(!me.person){menu=[];return login()}
    if(!me.duty)return entrance();
    const newKey="pedido-"+me.duty;
    if(key!==newKey){
      key=newKey;const saved=JSON.parse(sessionStorage.getItem(key)||"{}");
      cart=saved.cart||{};pending=saved.pending||null;draft=saved.draft||null;last=saved.last||null;lastQuery=category="";
    }
    if(pending)return retry();
    [menu,paused]=await Promise.all([api("catalog"),api("pausas")]);
    if(draft&&!paused.some(d=>d.id===draft)){draft=null;cart={};save();notice("El pedido ya se procesó en otra pantalla.")}
    pos();
  }catch(e){
    entry('<h1>Conexión pendiente</h1><p>'+esc(e.message)+'</p><button class="primary" id="reload">Volver a conectar</button>');
    $("#reload").onclick=()=>once(load);
  }
}
const find=id=>menu.find(x=>x.id==id), ids=()=>Object.keys(cart);
const total=()=>ids().reduce((sum,id)=>sum+(find(id)?.price||0)*cart[id],0);
const count=()=>Object.values(cart).reduce((a,b)=>a+b,0);
function pos(){
  sheet.close();
  root.innerHTML='<header><div class="row">'+logo()+'<div><strong>'+esc(me.name)+'</strong><small>'+esc(me.person)+'</small></div></div><button id="exit">Salida</button></header>'+
    '<div class="row"><h1>'+esc(draft?paused.find(d=>d.id===draft)?.label:"Nuevo pedido")+'</h1><button class="plain" id="sync">Actualizar ↻</button></div>'+
    '<div class="tools"><button id="holds">En pausa · '+paused.length+'</button>'+(last?'<button id="ask">Solicitar anulación</button>':'')+'</div>'+
    '<input id="search" type="search" placeholder="Buscar producto o variante" aria-label="Buscar producto o variante" value="'+esc(lastQuery)+'">'+
    '<div class="chips"></div><div class="grid"></div><div class="bottom"><button class="primary" id="basket"></button></div>';
  $("#holds").onclick=()=>once(listPaused);
  if(last)$("#ask").onclick=requestCancellation;
  $("#search").oninput=e=>{lastQuery=e.target.value;grid()};
  $("#sync").onclick=()=>once(load);$("#basket").onclick=checkout;
  $("#exit").onclick=()=>{
    if(ids().length)return notice("Cobra o vacía el pedido antes de salir.");
    openSheet("¿Terminas tu turno?",'<p>Se registrará tu salida y se cerrará la sesión en este equipo.</p><button class="primary" id="leave">Registrar salida</button><button class="full" id="lock">Bloquear sin marcar salida</button><button class="plain full" id="back">Seguir vendiendo</button>');
    $("#lock").onclick=()=>once(async()=>{await api("logout",{});await load();notice("Sesión bloqueada. Tu entrada sigue abierta.")});
    $("#back").onclick=()=>sheet.close();
    $("#leave").onclick=()=>once(async()=>{await api("salida",{duty:me.duty});sessionStorage.removeItem(key);key="";await load();notice("Salida registrada. ¡Hasta pronto!")});
  };
  const cats=["",...unique(menu.map(x=>x.category))];if(!cats.includes(category))category="";
  $(".chips").innerHTML=cats.map((c,i)=>'<button data-cat="'+i+'" class="'+(category===c?"active":"")+'">'+esc(c||"Todos")+'</button>').join("");
  $(".chips").onclick=e=>{if(e.target.dataset.cat){category=cats[e.target.dataset.cat];$(".chips .active").classList.remove("active");e.target.classList.add("active");grid()}};
  grid();bar();
}
function bar(){
  $("#basket").disabled=!count();
  $("#basket").innerHTML=count()?'<span>Ver pedido · '+count()+'</span><span>'+money(total())+' →</span>':"Elige un producto";
}
function grid(){
  const norm=s=>s.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();
  const items=menu.filter(x=>(!category||x.category===category)&&norm([x.name,x.flavor,x.size].join(" ")).includes(norm(lastQuery.trim())));
  const products=unique(items.map(x=>x.product));
  $(".grid").innerHTML=products.map((id,i)=>{
    const variants=menu.filter(x=>x.product===id),v=variants[0],prices=variants.filter(x=>x.available).map(x=>x.price);
    return '<button class="item" data-id="'+id+'" '+(!prices.length?"disabled":"")+'><div class="thumb" data-tone="'+i%5+'">'+
     (v.photo?'<img src="'+base+'/photo/'+id+'" loading="lazy" alt="">':art(i))+'</div><div class="tile"><b>'+esc(v.name)+'</b><span>'+
     (prices.length?(unique(prices).length>1?"Desde ":"")+money(Math.min(...prices)):"Agotado")+'</span></div></button>';
  }).join("")||'<p>'+(menu.length?"Sin resultados.":"Aún no hay productos. Avisa al administrador.")+'</p>';
  document.querySelectorAll(".thumb").forEach(el=>el.style.background=colors[el.dataset.tone]);
  $(".grid").onclick=e=>{const b=e.target.closest("button");if(b)product(+b.dataset.id)};
}
function openSheet(title,html){
  sheet.innerHTML='<div class="row"><h2>'+esc(title)+'</h2><button class="close" aria-label="Cerrar">×</button></div>'+html+'<div class="error" role="alert"></div>';
  $(".close").onclick=()=>sheet.close();
  if(!sheet.open)sheet.showModal();sheet.scrollTop=0;
}
function counter(n,k){
  return '<div class="quantity" data-item="'+k+'"><button aria-label="Restar">−</button><input aria-label="Cantidad" inputmode="numeric" maxlength="3" value="'+n+'"><button aria-label="Sumar">+</button></div>';
}
function counters(change){
  document.querySelectorAll(".quantity").forEach(el=>{
    const input=el.querySelector("input"),id=el.dataset.item;
    const adjust=n=>{n=Math.max(id==="new"?1:0,Math.min(999,Math.floor(Number(n)||0)));input.value=n;change(id,n)};
    input.onchange=()=>adjust(input.value);input.onfocus=()=>input.select();
    el.firstChild.onclick=()=>adjust(+input.value-1);el.lastChild.onclick=()=>adjust(+input.value+1);
  });
}
function product(id){
  const list=menu.filter(x=>x.product===id),valid=list.filter(x=>x.available);
  let size=valid[0].size,current=null,n=1;
  openSheet(list[0].name,'<h3>Tamaño</h3><div class="choices" id="sizes"></div><h3>Variante</h3><div class="choices" id="flavors"></div><div class="row"><b>Cantidad</b>'+counter(1,"new")+'</div><button class="primary" id="add"></button>');
  const sizes=unique(list.map(x=>x.size));
  function update(){
    const flavors=list.filter(x=>x.size===size);
    if(!current&&flavors.filter(x=>x.available).length===1)current=flavors.find(x=>x.available);
    $("#sizes").innerHTML=sizes.map((s,i)=>'<button data-i="'+i+'" class="'+(s===size?"active":"")+'" '+(valid.some(x=>x.size===s)?"":"disabled")+'>'+esc(s)+'</button>').join("");
    $("#flavors").innerHTML=flavors.map(x=>'<button data-v="'+x.id+'" class="'+(current===x?"active":"")+'" '+(x.available?"":"disabled")+'>'+esc(x.flavor)+(x.available?"":" · Agotado")+'</button>').join("");
    $("#add").disabled=!current;$("#add").innerHTML=current?"Agregar · "+money(n*current.price):"Elige una variante";
  }
  $("#sizes").onclick=e=>{if(e.target.dataset.i){size=sizes[e.target.dataset.i];current=null;update()}};
  $("#flavors").onclick=e=>{if(e.target.dataset.v){current=find(e.target.dataset.v);update()}};
  counters((_,v)=>{n=v;update()});update();
  $("#add").onclick=()=>{if(!current)return;const value=(cart[current.id]||0)+n;if(value>999)return error("Máximo 999 por presentación.");cart[current.id]=value;save();sheet.close();bar();notice("Agregado · "+current.name+" · "+current.flavor)};
}
function checkout(){
  if(!count())return pos();
  openSheet("Tu pedido",ids().map(id=>{
    const v=find(id);
    return '<div class="line"><div class="row"><div><b>'+esc(v?.name||"Producto retirado")+'</b><small>'+esc(v?v.size+" · "+v.flavor:"Quita este producto")+'</small></div><b>'+money((v?.price||0)*cart[id])+'</b></div><div class="row">'+counter(cart[id],id)+'<button class="plain" data-delete="'+id+'">Quitar</button></div></div>';
  }).join("")+'<div class="row large line"><b>Total</b><b id="sum">'+money(total())+'</b></div><button class="primary" id="pay">Ir a cobrar</button><button class="full" id="pause">Suspender venta</button><button class="plain full" id="more">Agregar más productos</button><button class="plain full danger" id="cancel">Descartar pedido</button>');
  function change(id,n){
    if(!n)delete cart[id];else cart[id]=n;
    if(!count()){draft=null;notice("Carrito vacío. Si retomaste una pausa, su copia original sigue en la lista.")}
    save();bar();checkout();
  }
  counters(change);sheet.querySelectorAll("[data-delete]").forEach(b=>b.onclick=()=>change(b.dataset.delete,0));
  $("#pause").onclick=pauseSale;
  $("#cancel").onclick=()=>discard(draft,true);
  $("#more").onclick=()=>sheet.close();
  $("#pay").disabled=ids().some(id=>!find(id));
  $("#pay").onclick=payment;
}
function payment(){
  const methods=["Efectivo","Billetera digital","Pago QR","Tarjeta","Transferencia","Efectivo + Transferencia","Otro"];
  let method=methods[0];
  openSheet("Cobrar "+(me.currency||"$")+" "+(total()/100).toFixed(2),
    '<div class="choices" id="methods">'+methods.map((m,i)=>'<button data-m="'+i+'">'+m+'</button>').join("")+
    '</div><div id="cash"></div><p id="split"></p><label class="check"><input type="checkbox" id="prepare">Dejar en cola de preparación</label><small>Confirma solo cuando hayas recibido el pago.</small><button class="primary" id="confirm">Confirmar venta</button><button class="full" id="edit">Revisar pedido</button>');
  $("#edit").onclick=checkout;
  function amount(){
    const text=($("#amount")?.value||"").trim().replace(",",".");
    if(!text&&method===methods[0])return total();
    return /^\d{1,9}(\.\d{1,2})?$/.test(text)?Math.round(Number(text)*100):NaN;
  }
  function calc(){
    const n=amount(),mix=method===methods[5],simple=method===methods[0];
    const ok=mix?n>0&&n<total():!simple||n>=total();
    $("#confirm").disabled=!ok;
    $("#split").innerHTML=mix?(ok?"Transferencia · "+money(total()-n):"Escribe la parte en efectivo. Calculamos el saldo."):simple?(ok?"Vuelto · "+money(n-total()):"Verifica el monto recibido."):"Verifica el pago en "+esc(method)+".";
  }
  function select(i){
    method=methods[i];sheet.querySelectorAll("[data-m]").forEach(b=>b.classList.toggle("active",+b.dataset.m===i));
    $("#cash").innerHTML=(i===0||i===5)?'<label>'+(i?"Parte en efectivo":"Recibido en efectivo")+' ('+esc(me.currency)+')<input id="amount" inputmode="decimal" placeholder="'+(i?"0.00":"Pago exacto")+'"></label>':"";
    if($("#amount"))$("#amount").oninput=calc;calc();
  }
  $("#methods").onclick=e=>{if(e.target.dataset.m)select(+e.target.dataset.m)};select(0);
  $("#confirm").onclick=()=>once(async()=>{
    const token=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,"0")).join("");
    pending={cart:{...cart},draft,total:total(),token,method,duty:me.duty,pending:$("#prepare").checked};
    if(method===methods[5])pending.cash=amount();
    save();await send();
  });
}
function retry(){
  sheet.close();
  if(pending.action==="pause"){
    entry('<h1>Pausa por verificar</h1><p>Recupera la conexión y reintenta guardar este pedido. Todavía no se ha cobrado.</p><button class="primary" id="retry">Reintentar pausa</button>');
    $("#retry").onclick=()=>once(send);return;
  }
  entry('<h1>Pago por verificar</h1><p>Falta la confirmación del local para '+money(pending.total)+'. Conservamos el pedido en esta pestaña.</p><p>Vuelve a conectarte. Reintenta el mismo envío sin cobrar de nuevo al cliente.</p><button class="primary" id="retry">Verificar y reintentar</button>');
  $("#retry").onclick=()=>once(send);
}
async function send(){
  sheet.close();entry('<h1>Confirmando…</h1><p>Mantén abierta esta pestaña.</p>');
  const holding=pending.action==="pause";
  try{await api(holding?"pausar":"sale",pending)}
  catch(e){
    if(e.status===401){login();return error("Vuelve a entrar para verificar el pago.")}
    if(e.status===409){pending=null;save();await load();return notice(e.message)}
    retry();return error(e.message);
  }
  if(!holding)last=pending.token;
  cart={};draft=null;pending=null;save();lastQuery=category="";
  await load();notice(holding?"Pedido en pausa · Sin cobrar":"Venta registrada ✓");
}
// La pérdida de señal o el cierre de una pestaña no registran una salida.
setInterval(async()=>{
  if(busy||document.hidden||!me.person)return;
  try{
    const state=await api("state");
    if(!busy&&(state.person!==me.person||state.duty!==me.duty))await once(load);
  }catch(e){if(e.status&&!busy)await once(load)}
},30000);
window.onoffline=()=>notice("Sin conexión. El pedido se mantiene en esta pestaña.");
window.ononline=()=>notice("Comprueba que estés en el Wi-Fi del negocio.");
window.addEventListener("pageshow",e=>{if(e.persisted)once(load)});
once(load);

function pauseSale(){
  const current=paused.find(x=>x.id===draft);
  openSheet("Suspender venta",'<p>Este pedido quedará guardado en tu cuenta. No reserva insumos ni registra pagos.</p>'+
    '<label>Referencia del pedido<input id="label" maxlength="60" placeholder="Ej. Mesa 3" value="'+esc(current?.label||"")+'"></label>'+
    '<button id="hold" class="primary">Guardar en pausa</button>');
  $("#hold").onclick=()=>once(async()=>{
    const token=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,"0")).join("");
    const label=$("#label").value.trim()||"Pedido "+token.slice(0,4).toUpperCase();
    pending={action:"pause",token,label,cart:{...cart},draft,duty:me.duty};
    save();await send();
  });
}
async function listPaused(){
  [menu,paused]=await Promise.all([api("catalog"),api("pausas")]);
  if(draft&&!paused.some(x=>x.id===draft))return load();
  pos();
  const body=paused.map((d,i)=>{
    const lines=Object.keys(d.cart).map(id=>{const v=find(id);return d.cart[id]+" × "+esc(v?v.name+" · "+v.size+" · "+v.flavor:"Producto retirado")});
    return '<div class="held"><b>'+esc(d.label)+'</b><small>'+lines.join("<br>")+'</small><div class="row"><button data-drop="'+i+'" class="plain danger">Descartar</button><button class="active" data-use="'+i+'" '+(count()&&draft!==d.id?'disabled':'')+'>'+(d.id===draft?"Ver pedido":"Retomar")+'</button></div></div>';
  }).join("");
  openSheet("Pedidos en pausa",(count()?'<p>Suspende o termina tu pedido actual para retomar otro.</p>':'<p>Al retomar, revisa los precios y la disponibilidad actuales.</p>')+(body||'<small>No tienes pedidos en pausa.</small>'));
  sheet.querySelectorAll("[data-use]").forEach(b=>b.onclick=()=>{
    const item=paused[+b.dataset.use];
    if(count()&&draft!==item.id)return;
    if(draft!==item.id){draft=item.id;cart={...item.cart};save();lastQuery=category=""}
    pos();checkout();
  });
  sheet.querySelectorAll("[data-drop]").forEach(b=>b.onclick=()=>discard(paused[+b.dataset.drop].id));
}
function discard(id,active=false){
  const label=paused.find(x=>x.id===id)?.label||"Pedido actual";
  openSheet("¿Descartar el pedido?",'<p>'+esc(label)+'. Esta acción elimina el carrito sin registrar un cobro.</p>'+
    (id?'<label>Motivo<input id="why" maxlength="200" placeholder="Ej. El cliente canceló"></label>':'')+
    '<button class="primary" id="drop">Sí, descartar</button><button class="full" id="keep">Conservar pedido</button>');
  $("#keep").onclick=()=>sheet.close();
  $("#drop").onclick=()=>once(async()=>{
    if(id)await api("descartar",{draft:id,duty:me.duty,reason:$("#why").value.trim()});
    if(active||draft===id){cart={};draft=null;save()}
    await load();notice("Pedido descartado");
  });
}
function requestCancellation(){
  openSheet("Solicitar anulación",'<p>Solo para el último cobro de esta pestaña. La venta seguirá vigente hasta que el administrador la revise.</p><label>Motivo<input id="why" maxlength="250" placeholder="Ej. Se cobró dos veces"></label><button class="primary" id="request">Enviar al administrador</button><button class="full" id="back">Volver</button>');
  $("#back").onclick=()=>sheet.close();
  $("#request").onclick=()=>once(async()=>{
    await api("solicitar",{token:last,duty:me.duty,reason:$("#why").value.trim()});
    last=null;save();pos();notice("Solicitud enviada al administrador");
  });
}
