const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
let events;
class Control {
 constructor(type,text,config) { this.type=type; this.text=text||''; this.children=[]; this.layout={layout(){}}; this.preferredSize={}; this.items=[]; this.value=false; this.enabled=true; this.index=0; this._selection=null; if(Array.isArray(text))text.forEach(t=>this.add('item', t)); }
 add(type,bounds,text,config) { if(type==='item'){ const c=new Control(type,bounds); c.index=this.items.length; this.items.push(c);return c;} const c=new Control(type,text,config); this.children.push(c); return c; }
 get selection(){return typeof this._selection==='number'?this.items[this._selection]:this._selection;}
 set selection(v){this._selection=v;}
 removeAll(){this.items=[];}
 show(){if(this.type==='dialog')events(this);}
 center(){} update(){} close(){}
}
function all(root){return [root].concat(...root.children.map(all));}
function get(w,label,type){const found=all(w).find(c=>c.text===label&&(!type||c.type===type));assert.ok(found,label);return found;}
const defaults=()=>({json:'',mode:'psd',source:'',overlay:'',output:'',center:true,history:true,meo:true,ppi:72,lig:true,old:false,aa:'',leading:120,roman:'?!',tcy:'!!|!?|?!|??',tsume:'「」',percent:80,action:''});
const seen=[];let stored=0,saved;
const context={Window:function(type,title){return new Control(type,title);},meoDefaults:defaults,meoPages:o=>{seen.push({...o});const p=[{name:'1.psd'},{name:'2.psd'}];p.unmatched=['3.jpg'];return p;},File:function(path){this.parent={fsName:path.slice(0,path.lastIndexOf('/'))};},Folder:function(path){this.fsName=path;this.exists=path.indexOf('/missing')<0;},app:{getCustomOptions(){if(!saved)throw Error('none');return saved;},putCustomOptions(id,d){saved=d;stored++;}},stringIDToTypeID:x=>x,charIDToTypeID:x=>x,ActionDescriptor:function(){const values={};this.putString=this.putBoolean=this.putDouble=(k,v)=>{values[k]=v;};this.hasKey=k=>k in values;this.getString=this.getBoolean=this.getDouble=k=>values[k];},ActionReference:function(){this.putIndex=()=>{};},executeActionGet(){throw Error('end');},alert(message){throw Error(message);}};
vm.createContext(context);vm.runInContext(fs.readFileSync('meo_psd/src/ui.jsxinc','utf8'),context);
events=w=>{
 const json=all(w).filter(c=>c.type==='edittext')[0];json.text='/data/test4/meo.json';json.onChange();
 assert.equal(seen.at(-1).mode,'psd'); assert.equal(seen.at(-1).source,'/data/test4/inpainted_psds');assert.equal(seen.at(-1).output,'/data/test4/output');
 assert.equal(all(w).some(c=>c.text==='已匹配 2 頁，未匹配 1 頁'),true);
 const overlayRow=all(w).find(c=>c.type==='group'&&c.children.some(ch=>ch.text==='塗白資料夾'));
 assert.equal(overlayRow.visible,false);
 assert.equal(get(w,'自由連字').value,true);assert.equal(get(w,'舊樣式').value,false);
 get(w,'圖片＋可選塗白圖').onClick();assert.equal(seen.at(-1).source,'/data/test4');assert.equal(seen.at(-1).mode,'image');
 assert.equal(overlayRow.visible,true);
 const overlayInput=overlayRow.children.find(c=>c.type==='edittext');overlayInput.text='/data/whites';overlayInput.onChange();assert.equal(seen.at(-1).overlay,'/data/whites');
 get(w,'已有 PSD').onClick();assert.equal(seen.at(-1).source,'/data/test4/inpainted_psds');
 get(w,'已有 PSD').onClick();get(w,'圖片＋可選塗白圖').onClick();assert.equal(seen.at(-1).source,'/data/test4');
 json.onChange();assert.equal(overlayInput.text,'');
 json.text='/missing/new/meo.json';json.onChange();assert.equal(seen.at(-1).mode,'image');assert.equal(seen.at(-1).source,'/missing/new');
 assert.equal(overlayRow.visible,true);
 let chosenFilter;context.File.openDialog=(label,filter)=>{chosenFilter=filter;return null;};
 const jsonRow=all(w).find(c=>c.children.indexOf(json)>=0);jsonRow.children.find(c=>c.type==='button').onClick();
 assert.equal(typeof chosenFilter,'function');assert.equal(chosenFilter({name:'Meo.JSON'}),true);assert.equal(chosenFilter({name:'bad.txt'}),false);
 context.$={os:'Windows 11'};jsonRow.children.find(c=>c.type==='button').onClick();assert.equal(chosenFilter,'*.json');delete context.$;
 get(w,'反選').onClick();get(w,'全選').onClick();
 const merge=get(w,'合併歷史記錄');assert.equal(merge.value,true);merge.value=false;
 get(w,'開始生成').onClick();
};
let result=context.showMeoUI();assert.equal(result.pages.length,2);assert.equal(stored,1);assert.equal(result.options.center,true);
assert.equal(result.options.history,false);
events=w=>{assert.equal(get(w,'合併歷史記錄').value,false);};assert.equal(context.showMeoUI(),null);
saved=null;
context.meoDefaults=()=>Object.assign(defaults(),{json:'/missing/new/meo.json',mode:'psd',source:'/missing/new/inpainted_psds'});
events=w=>{assert.equal(get(w,'圖片＋可選塗白圖').value,true);assert.equal(seen.at(-1).source,'/missing/new');};assert.equal(context.showMeoUI(),null);
let p=context.showProgress(2);p.update(1,'1.psd');assert.equal(p.cancelled,false);p.close();
console.log('UI mocks passed: source modes, JSON inference, defaults, pages, preference save and cancel.');
