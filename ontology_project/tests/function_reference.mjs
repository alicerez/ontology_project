// Execute the pinned overload matcher. Callback bodies and renderers are not run.
import {readFileSync} from 'node:fs';
import {stripTypeScriptTypes} from 'node:module';
import vm from 'node:vm';
const path=new URL('../../design/sources/divkit/client/web/divkit/src/expressions/funcs/funcs.ts',import.meta.url);
const source=stripTypeScriptTypes(readFileSync(path,'utf8')).replace(/^import[\s\S]*?;\s*$/gm,'').replace(/^export /gm,'');
const api=vm.runInNewContext(source+'\n({findBestMatchedFuncList,registerFunc,funcByArgs});',{INTEGER:'integer',NUMBER:'number'});
const fixtures=JSON.parse(readFileSync(0,'utf8'));
const results=fixtures.map(f=>{
    const defs=f.definitions.map((d,i)=>({...d,cb:()=>{},fixtureId:d.id||String(i)}));
    let r;
    if(f.exact_cache){
        api.funcByArgs.clear();
        defs.forEach(d=>api.registerFunc('f',d.args,d.cb));
        const exact=api.funcByArgs.get('f:'+f.types.join('#'));
        if(exact){r={func:defs.find(d=>d.cb===exact.cb),conversions:0};}
    }
    r=r||api.findBestMatchedFuncList(defs,f.types.map(type=>({type,value:0})));
    return r.func?{status:'resolved',id:r.func.fixtureId,conversions:r.conversions}:{status:'no_match'};
});
process.stdout.write(JSON.stringify(results));
