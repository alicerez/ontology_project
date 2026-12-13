// Focused oracle: pinned eval.ts and utils.ts, without renderer or function calls.
import {readFileSync} from 'node:fs';
import {stripTypeScriptTypes} from 'node:module';
import vm from 'node:vm';
const source = new URL('../../design/sources/divkit/client/web/divkit/src/expressions/', import.meta.url);
function stripped(name) {
    return stripTypeScriptTypes(readFileSync(new URL(name, source), 'utf8'))
        .replace(/^import[\s\S]*?;\s*$/gm, '').replace(/^export /gm, '');
}
const sandbox = {INTEGER:'integer',NUMBER:'number',STRING:'string',BOOLEAN:'boolean',DATETIME:'datetime',
    MAX_INT: 2n**63n-1n, MIN_INT: -(2n**63n), toBigInt: BigInt,
    register:()=>{}, variableToValue:v=>v};
const evaluate = vm.runInNewContext(stripped('utils.ts')+'\n'+stripped('eval.ts')+'\nevalExpression;', sandbox);
function ast(node) {
    if(node.kind==='literal') {
        const text=node.lexical;
        if(text==='true'||text==='false')return {type:'BooleanLiteral',value:text==='true'};
        if(text.startsWith("'"))return {type:'StringLiteral',value:text.slice(1,-1).replace(/\\(['\\])/g,'$1')};
        return /^\d+$/.test(text)?{type:'IntegerLiteral',value:BigInt(text)}:{type:'NumberLiteral',value:Number(text)};
    }
    if(node.kind==='variable')return {type:'Variable',id:{name:node.name}};
    if(node.kind==='unary')return {type:'UnaryExpression',operator:node.operator,argument:ast(node.argument)};
    if(node.kind==='binary')return {type:['&&','||'].includes(node.operator)?'LogicalExpression':'BinaryExpression',operator:node.operator,left:ast(node.left),right:ast(node.right)};
    throw Error('Oracle fixture outside operator subset');
}
const fixtures=JSON.parse(readFileSync(0,'utf8'));
const results=fixtures.map(f=>{
    const vars=new Map(Object.entries(f.variables||{}).map(([name,v])=>[name,{type:v.type,value:v.type==='integer'?BigInt(v.value):v.value}]));
    const result=evaluate(vars,undefined,undefined,ast(f.ast)).result;
    return {type:result.type,value:typeof result.value==='bigint'?result.value.toString():result.value};
});
process.stdout.write(JSON.stringify(results));
