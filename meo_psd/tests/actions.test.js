const vm = require('node:vm');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const calls = [];
const group = {id:5,typename:'LayerSet'};
const bottom = {id:0};
const dim = {as:()=>100};
const doc = {width:dim,height:dim,layers:[group,bottom],layerSets:{add:()=>group}};
const layer = {parent:group,rotate:deg=>calls.push('rotate '+deg),translate:()=>calls.push('move')};
const app = {activeDocument:doc,doAction(name,set){
    assert.equal(set,'test');
    assert.equal(doc.activeLayer,name[0]==='_' ? bottom : layer);
    calls.push(name);
}};
const ctx = {app,BlendMode:{NORMAL:0},AnchorPosition:{MIDDLECENTER:1},UnitValue:x=>x,
    planText:()=>({}),makeText(){app.activeDocument.activeLayer=layer;calls.push('make');},
    getTextLayerCenter(){calls.push('measure');return {x:0,y:0};}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('meo_psd/src/batch.jsxinc','utf8'),ctx);
const label = {groupId:0,text:'文字',x:.5,y:.5,rotation:15};
const page = {labels:[label],groups:[{name:'黑體'}]};
const o = {action:'test',meo:true,center:true};
assert.equal(ctx.renderPage(doc,page,o,{'$_start':true,'$黑體':true,'$_end':true}),1);
assert.deepEqual(calls,['_start','make','rotate -15','黑體','measure','move','_end']);
calls.length=0;
ctx.renderPage(doc,page,o,{});
assert.deepEqual(calls,['make','rotate -15','measure','move']);
console.log('Action ordering, layer targets, missing action handling passed.');

// Run the real batch branch with and without an action set, including pre-option preferences.
for (const history of [undefined,true,false]) for (const action of ['', 'test']) {
    let suspended=0;
    const work={...doc,saveAs(){},close(){},suspendHistory(title,code){
        suspended++; vm.runInContext(code,ctx);
    }};
    Object.assign(ctx,{$:{global:{}},Folder:function(){this.exists=true;},DialogModes:{NO:0},
        PhotoshopSaveOptions:function(){},Extension:{LOWERCASE:0},SaveOptions:{DONOTSAVECHANGES:0},
        Units:{PIXELS:0},actionNames:name=>name?{'$黑體':true}:{},
        meoTarget:()=>({exists:false}),meoWorkspace:()=>work});
    Object.assign(app,{preferences:{},documents:[],activeDocument:work});
    calls.length=0;
    const rows=ctx.meoRun([page],{...o,history,action});
    assert.equal(rows[0].error,'');
    assert.equal(rows[0].count,1);
    assert.equal(suspended,history===false?0:1);
    assert.equal(calls.includes('黑體'),!!action);
    assert.equal(ctx.$.global.meoQuickRenderPage,undefined);
}
console.log('History on/off and legacy defaults passed with and without actions.');
