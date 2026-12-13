'use strict';
const $=id=>document.getElementById(id);
const labels={applicable:'Применим к условиям',undetermined:'Недостаточно сведений',incompatible:'Несовместим',pass:'Проверка пройдена',fail:'Найдены ошибки',incomplete:'Неполная проверка'};
let catalog=[];
let examples={};
let queryNote='';
// Small, explicit spelling correction in the demo UI; the experiment pipeline is unchanged.
function normalizeQuery(query){return query.replace(/(?<![а-яё])галлере(я|ю|и|е|й|ей|ям|ями|ях)(?![а-яё])/giu,(_,ending)=>'галере'+ending);}
function node(tag,text,className){const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(className)el.className=className;return el;}
function badge(status){return node('span',labels[status]||status,'badge '+(['undetermined','incomplete'].includes(status)?'unknown':['incompatible','fail'].includes(status)?'error':''));}
function error(err){$('notice').textContent=err.message;$('notice').hidden=false;}
async function api(path,body){const res=await fetch('/api/'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const data=await res.json();if(!res.ok)throw Error(data.message||data.code||'Запрос не выполнен');return data;}
function busy(form,value){form.querySelectorAll('button[type=submit]').forEach(b=>b.disabled=value);form.setAttribute('aria-busy',String(value));document.querySelectorAll(form.id==='search-form'?'[data-example]':'[data-document]').forEach(b=>b.disabled=value);}
function showTab(tab){closePreview();window.scrollTo({top:0});document.querySelectorAll('.page').forEach(p=>p.hidden=p.id!==tab);document.querySelectorAll('.nav').forEach(b=>{b.classList.toggle('active',b.dataset.tab===tab);if(b.dataset.tab===tab)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');});$('notice').hidden=true;}
document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>showTab(b.dataset.tab));
function componentDetails(d){const details=node('details');details.append(node('summary','Свойства и источник'));details.append(node('p',d.source_file+' '+d.source_pointer));const table=node('table');const tr=node('tr');['Свойство','Тип','Обязательно'].forEach(t=>tr.append(node('th',t)));table.append(tr);d.properties.forEach(p=>{const row=node('tr');[p.name,p.type_description,p.required?'Да':'Нет'].forEach(t=>row.append(node('td',t)));table.append(row);});details.append(table);return details;}
function renderCatalog(){const q=$('catalog-filter').value.trim().toLowerCase();const items=catalog.filter(d=>(d.label+' '+d.search_description).toLowerCase().includes(q));$('catalog-count').textContent=`Показано ${items.length} из ${catalog.length} компонентов`;$('catalog-list').replaceChildren();for(const d of items){const card=node('article',undefined,'result-card');card.append(node('h3',d.label),node('p',d.search_description),previewButton(d),componentDetails(d));$('catalog-list').append(card);}}
$('catalog-filter').oninput=renderCatalog;
document.querySelectorAll('[data-example]').forEach(b=>b.onclick=()=>{const type=b.dataset.example;if(type==='gallery'){$('query').value='Хочу чтобы исполнитель видел галлерею в приложении';$('capability').value='';$('platform').value='';$('variable').value='';$('unknown').checked=false;$('search-form').requestSubmit();return;}$('query').value=type==='multiple'?'Дать исполнителю отметить несколько складов для поиска подходящих смен':'Дать исполнителю написать причину отмены записи на смену';$('capability').value=type==='multiple'?'multiple-selection':'text-input';$('platform').value='';$('variable').value=type==='missing'?'cancellation_reason':'';$('present').checked=false;$('unknown').checked=type==='multiple';$('search-form').requestSubmit();});
$('search-form').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget;busy(form,true);$('notice').hidden=true;$('search-result').replaceChildren(node('p','Поиск и проверка условий…','hint'));try{const requirements=[];const cap=$('capability').value;const platform=$('platform').value;const variable=$('variable').value.trim();if(cap)requirements.push({requirement_id:'req-capability-v1',kind:'capability',expected:'https://example.org/divkit-capability#'+cap});if(platform)requirements.push({requirement_id:'req-platform-v1',kind:'platform',expected:platform});if(variable)requirements.push({requirement_id:'req-variable-presence-v1',kind:'variable',expected:variable});const context={variables:variable&&$('present').checked?[{name:variable,type:'string',scope:'global'}]:[]};if(platform)context.platform=platform;const originalQuery=$('query').value;const searchQuery=normalizeQuery(originalQuery);queryNote=searchQuery===originalQuery?'':'Учтена опечатка. Поисковый запрос: «'+searchQuery+'».';const data=await api('search',{query:searchQuery,requirements,context,include_undetermined:$('unknown').checked,top_k:5});const root=$('search-result');root.replaceChildren();const head=node('div',undefined,'results-heading');head.append(node('h2',`Найдено: ${data.candidates.length}`),node('span',`Проверено ${data.total_scored} · исключено ${data.excluded_count}`,'hint'));root.append(head);if(queryNote)root.append(node('p',queryNote,'hint'));root.append(node('p',`Кандидатов с неопределённым статусом: ${data.undetermined_count}. Оценка близости не является вероятностью правильного ответа.`,'hint'));if(!requirements.length)root.append(node('p','Вы не задали обязательных условий. Компоненты упорядочены по близости к описанию; совместимость с конкретной платформой не подтверждена.','hint'));if(!data.candidates.length)root.append(node('div','Нет кандидатов, прошедших заданную проверку. Это не доказывает отсутствие решения: проверьте ограничения и режим показа неопределённых результатов.','empty'));for(const r of data.candidates){const d=catalog.find(c=>c.definition_id===r.definition_id);const card=node('article',undefined,'result-card');const top=node('div',undefined,'card-top');top.append(node('h3',r.label),badge(r.decision.status==='applicable'&&!requirements.length?'Подобран по описанию':r.decision.status));card.append(top,node('p',d?.search_description||''),node('p',`Косинусная близость: ${r.score.toFixed(3)}`));r.decision.findings.forEach(f=>card.append(node('p',f.message)));if(d)card.append(previewButton(d),componentDetails(d));root.append(card);}if(data.candidates.length)openPreview(data.candidates[0].label,queryNote);}catch(e){error(e);$('search-result').replaceChildren(node('p','Поиск не завершён. Исправьте ошибку и повторите запрос.','hint'));}finally{busy(form,false);}};
document.querySelectorAll('[data-document]').forEach(b=>b.onclick=()=>{const kind=b.dataset.document;$('kind').value='component';$('semantics').checked=kind==='partial';$('document').value=JSON.stringify(kind==='invalid'?{type:'text'}:{type:'text',text:'Ближайшая смена'},null,2);$('validation-form').requestSubmit();});
$('validation-form').onsubmit=async event=>{event.preventDefault();const form=event.currentTarget;busy(form,true);$('notice').hidden=true;$('validation-result').replaceChildren(node('p','Выполняется проверка…','hint'));try{let doc;try{doc=JSON.parse($('document').value);}catch{throw Error('Некорректный JSON: проверьте кавычки, запятые и скобки.');}const result=await api('validate',{document:doc,document_kind:$('kind').value,levels:$('semantics').checked?['structure','semantics']:['structure'],context:{}});const box=validationFeedback(result);const details=node('details');details.append(node('summary','Технический отчёт'),node('pre',JSON.stringify(result,null,2)));box.append(details);if(result.status!=='fail'){const view=node('button','Показать в предпросмотре','preview-link');view.type='button';view.onclick=()=>{const kind=$('kind').value;const envelope=kind==='envelope'?doc:{card:kind==='card'?doc:{log_id:'user_document',states:[{state_id:0,div:doc}]}};openPreview('document','Ваш JSON; для отдельного компонента добавлен конверт card.',envelope);};box.append(view);}$('validation-result').replaceChildren(box);}catch(e){error(e);$('validation-result').replaceChildren();}finally{busy(form,false);}};
async function health(){try{const s=await api('status');$('health').textContent=s.ready?'● Все 3 сервиса работают':'● Один из сервисов недоступен';$('release').textContent=s.release_id;}catch{$('health').textContent='● Соединение потеряно';}}
(async()=>{await health();try{const response=await fetch('/examples.json');if(!response.ok)throw Error('Примеры JSON недоступны');examples=(await response.json()).examples;catalog=(await api('catalog')).items;renderCatalog();}catch(e){error(e);}setInterval(health,15000);})();

function validationFeedback(report){
 const result=UIModel.validationSummary(report);const box=node('article',undefined,'validation-feedback');
 box.append(node('h3',result.title),node('p',result.action));
 for(const [title,findings] of [['Что исправить',result.errors],['Что не проверено',result.unknown]]){
  if(!findings.length)continue;
  const group=node('div',undefined,title==='Что исправить'?'finding-errors':'finding-unknown');group.append(node('h4',title));
  const grouped=new Map();for(const f of findings){const key=f.code+'|'+f.message;if(!grouped.has(key))grouped.set(key,[]);grouped.get(key).push(f);}
  for(const entries of grouped.values()){const f=entries[0],row=node('div',undefined,'finding');row.append(node('strong',f.message));if(f.source_pointer)row.append(node('code',f.source_pointer));row.append(node('p',UIModel.findingAdvice(f)));if(entries.length>1){const more=node('details');more.append(node('summary','Все места: '+entries.length),node('pre',entries.map(x=>x.source_pointer||'/').join('\n')));row.append(more);}group.append(row);}box.append(group);
 }
 return box;
}
// The displayed JSON is the sole input to the official DivKit Web renderer.
let previewInstance=null,previewRevision=0,previewType='',previewDocument=null;
function clearPreview(){previewRevision++;if(previewInstance){previewInstance.$destroy();previewInstance=null;}$('mobile-component').replaceChildren();$('preview-report').hidden=true;$('preview-feedback').replaceChildren();}
function closePreview(){clearPreview();$('preview-panel').hidden=true;$('workspace').classList.remove('has-preview');}
function previewButton(d){const b=node('button','Настроить и посмотреть →','preview-link');b.type='button';b.onclick=()=>openPreview(d.label);return b;}
function openPreview(type,note='',document=null){previewType=type;previewDocument=document;$('preview-query-note').textContent=note;$('preview-panel').hidden=false;$('workspace').classList.add('has-preview');$('json-editor').open=false;loadExample();}
function loadExample(){
 clearPreview();const sample=previewDocument?{document:previewDocument,note:''}:examples[previewType];
 $('preview-heading').textContent=previewType==='document'?'Ваш JSON':previewType;
 $('preview-description').textContent=catalog.find(d=>d.label===previewType)?.search_description||'';$('preview-note').textContent=sample?.note||'';
 $('preview-json').value=sample?.document?JSON.stringify(sample.document,null,2):'';
 for(const id of ['preview-render','preview-copy','preview-download','preview-validate'])$(id).disabled=!sample?.document;
 $('preview-reset').disabled=!!previewDocument;$('preview-json').disabled=!sample?.document;
 $('input-settings-section').hidden=previewType!=='input';$('input-settings-section').open=false;$('input-settings-status').textContent='';
 if(previewType==='input'){$('input-placeholder').value='Напишите причину отмены';$('input-min').value='0';$('input-max').value='';$('input-required').checked=false;}
 if(sample?.document){setPreviewView($('device-stage').dataset.view);renderPreview();}else{$('preview-status').textContent='Готовый пример отсутствует. '+(sample?.note||'');$('mobile-component').append(node('p','Предпросмотр недоступен','preview-unavailable'));}
}
$('preview-close').onclick=closePreview;
$('preview-reset').onclick=loadExample;
$('preview-json').oninput=()=>{clearPreview();$('preview-status').textContent='JSON изменён. Нажмите «Проверить и отобразить» для обновления.';$('input-settings-status').textContent='JSON изменён вручную. Параметры применятся к полю в текущем документе.';};
$('input-settings').onsubmit=event=>{event.preventDefault();try{const configured=UIModel.configureInput(JSON.parse($('preview-json').value),{min:$('input-min').value,max:$('input-max').value,required:$('input-required').checked,placeholder:$('input-placeholder').value});$('preview-json').value=JSON.stringify(configured,null,2);$('input-settings-status').textContent='Параметры записаны в JSON. Попробуйте ввести значение в поле ниже.';$('input-settings-section').open=false;renderPreview();}catch(e){$('input-settings-status').textContent=e.message;}};
$('preview-render').onclick=renderPreview;
$('preview-validate').onclick=()=>{const document=$('preview-json').value;showTab('validate');$('document').value=document;$('kind').value='envelope';$('semantics').checked=true;$('validation-form').requestSubmit();};
$('preview-copy').onclick=async()=>{try{await navigator.clipboard.writeText($('preview-json').value);$('preview-status').textContent='JSON скопирован.';}catch{$('preview-status').textContent='Копирование недоступно. Выделите JSON и скопируйте вручную.';}};
$('preview-download').onclick=()=>{const url=URL.createObjectURL(new Blob([$('preview-json').value],{type:'application/json'}));const a=node('a');a.href=url;a.download='divkit-'+previewType+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
async function renderPreview(){
 clearPreview();const revision=previewRevision;const status=$('preview-status');status.textContent='Проверка структуры JSON…';let json;
 try{json=JSON.parse($('preview-json').value);if(!json||typeof json!=='object'||!json.card)throw Error('Ожидается конверт DivKit с объектом card.');}catch(e){status.textContent='JSON не отображён: '+e.message;return;}
 let report;try{report=await api('validate',{document:json,document_kind:'envelope',levels:['structure'],context:{}});}catch(e){if(revision===previewRevision)status.textContent='Не удалось проверить документ: '+e.message;return;}
 if(revision!==previewRevision)return;
 $('preview-feedback').replaceChildren(validationFeedback(report));$('preview-report-json').textContent=JSON.stringify(report,null,2);$('preview-report').hidden=false;
 if(report.status==='fail'){status.textContent='В JSON найдены структурные ошибки. Исправьте документ: подробности в отчёте.';return;}
 const messages=[];
 try{previewInstance=window.Ya.DivKit.render({id:'preview-'+revision,target:$('mobile-component'),json,onError:({error:e})=>{if(revision!==previewRevision)return;messages.push((e.level||'error')+': '+e.message+(e.additional?.expression?' — '+e.additional.expression:''));status.textContent='Сообщения DivKit Web: '+messages.join('; ');},onCustomAction:()=>{status.textContent='Для этого действия нужна реализация в хост-приложении.';}});if(!messages.length)status.textContent=report.status==='pass'?'Структура проверена. JSON передан DivKit Web.':'Предпросмотр обновлён. Структурных ошибок не найдено; часть условий не проверена.';}
 catch(e){$('mobile-component').replaceChildren();status.textContent='Ошибка отображения DivKit: '+e.message;}
}
function setPreviewView(view){
 $('device-stage').dataset.view=view;
 document.querySelectorAll('[data-view].platform-views button, .platform-views [data-view]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.view===view)));
 $('device-caption').textContent={ios:'iPhone 16 Pro · 402 × 874 · DivKit Web',android:'Android · условный экран 412 × 892 · DivKit Web',web:'Web · по ширине панели · DivKit Web'}[view];
}
document.querySelectorAll('.platform-views [data-view]').forEach(b=>b.onclick=()=>{setPreviewView(b.dataset.view);});

$('platform').onchange=()=>{if($('platform').value)$('unknown').checked=true;};
