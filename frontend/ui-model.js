/* Pure presentation helpers shared by the browser and targeted Node checks. */
(function(root){
  function findingAdvice(f){
    const pointer=f.source_pointer||'';
    const field=pointer.split('/').pop().replace(/~1/g,'/').replace(/~0/g,'~');
    const advice={
      REQUIRED:`Добавьте обязательное поле «${field||'указанное поле'}» в объект по этому пути. Его тип указан в каталоге компонентов.`,
      TYPE_MISMATCH:'Замените значение на тип, указанный в сообщении: например, число записывается без кавычек.',
      ENUM:'Выберите одно из допустимых значений свойства из каталога компонентов.',
      UNKNOWN_COMPONENT:'Проверьте type. Для шаблона передайте полный конверт с разделом templates.',
      FORMAT_NOT_CHECKED:'Это ограничение проверки, а не найденная ошибка. Формат значения нужно проверить отдельно в SDK.',
      SEMANTIC_CHECKS_PENDING:'Ошибок по этому сообщению нет. Проверка поведения SDK и остальных семантических условий ещё не реализована; исправлять JSON только из-за этого статуса не нужно.',
      EXPRESSION_NOT_EVALUATED:'Статический анализ не вычисляет это выражение. Проверьте его результат с нужными переменными в предпросмотре или SDK.',
      ALTERNATIVES_INCOMPLETE:'Выбор варианта схемы проверен не полностью. Посмотрите следующие сообщения о непроверенных значениях.',
      UNRESOLVED_VARIABLE:'Объявите переменную подходящего типа в card.variables или передайте её через контекст хост-приложения.'
    };
    if(f.code==='REQUIRED'&&field==='text')return 'Добавьте в этот объект строковое поле, например: "text": "Ваш текст". Затем повторите проверку.';
    return advice[f.code]||(f.severity==='error'?'Исправьте значение по указанному пути согласно сообщению и повторите проверку.':'Это условие не удалось проверить. Уточните контекст и проверьте его в целевом SDK.');
  }
  function validationSummary(report){
    const errors=report.findings.filter(f=>f.severity==='error');
    const unknown=report.findings.filter(f=>f.severity!=='error');
    return {errors,unknown,title:errors.length?`Нужно исправить: ${errors.length}`:unknown.length?'Ошибок не найдено; проверка ограничена':'Ошибок в выполненных проверках не найдено',
      action:errors.length?'Исправьте поля ниже и нажмите «Проверить JSON» ещё раз.':unknown.length?'JSON не требуется менять только из-за статуса «Неполная проверка». Ниже указано, что система пока не смогла подтвердить.':'Можно перейти к предпросмотру. Поведение на целевом устройстве проверяется отдельно.'};
  }
  function configureInput(document,settings){
    const min=Number(settings.min),max=settings.max===''?null:Number(settings.max);
    if(!Number.isSafeInteger(min)||min<0||max!==null&&(!Number.isSafeInteger(max)||max<1)||max!==null&&min>max)throw Error('Минимум должен быть целым числом от 0, максимум — положительным и не меньше минимума.');
    const copy=JSON.parse(JSON.stringify(document));
    if(!copy||typeof copy!=='object'||!copy.card||!Array.isArray(copy.card.states))throw Error('Для настройки нужен конверт с card.states.');
    const inputs=[];
    function visit(x){if(Array.isArray(x)){x.forEach(visit);}else if(x&&typeof x==='object'){if(x.type==='input')inputs.push(x);Object.values(x).forEach(visit);}}
    visit(copy.card.states);
    if(inputs.length!==1)throw Error('Панель параметров поддерживает JSON с одним полем input. Для нескольких полей используйте редактор JSON.');
    const input=inputs[0];input.hint_text=settings.placeholder;
    if(max===null)delete input.max_length;else input.max_length=max;
    const label='ui_input_validation_message',variable='ui_input_valid';
    const lower=Math.max(min,settings.required?1:0);
    input.validators=(input.validators||[]).filter(v=>v.label_id!==label);
    input.validators.push({type:'regex',pattern:`^(.|\n){${lower},${max===null?'':max}}$`,allow_empty:!settings.required,label_id:label,variable});
    const variables=copy.card.variables||(copy.card.variables=[]);
    const existing=variables.find(v=>v.name===variable);
    if(existing&&existing.type!=='boolean')throw Error('Имя ui_input_valid занято переменной другого типа. Переименуйте её в JSON.');
    if(!existing)variables.push({name:variable,type:'boolean',value:!settings.required});
    const message={type:'text',id:label,text:(settings.required?'Обязательное поле. ':'')+`Введите ${min?`не менее ${min}`:'любое количество'} символов${max!==null?`, не более ${max}`:''}.`,font_size:13,text_color:'#B23932',height:{type:'wrap_content'},margins:{top:8},visibility:`@{${variable} ? 'gone' : 'visible'}`};
    function insert(x){if(Array.isArray(x)){for(let i=x.length-1;i>=0;i--){if(x[i]?.id===label)x.splice(i,1);}const i=x.indexOf(input);if(i>=0){x.splice(i+1,0,message);return true;}return x.some(insert);}if(x&&typeof x==='object')return Object.values(x).some(insert);return false;}
    if(!insert(copy.card.states)){for(const state of copy.card.states)if(state.div===input)state.div={type:'container',orientation:'vertical',height:{type:'wrap_content'},items:[input,message]};}
    return copy;
  }
  const api={findingAdvice,validationSummary,configureInput};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.UIModel=api;
})(typeof window==='undefined'?{}:window);
