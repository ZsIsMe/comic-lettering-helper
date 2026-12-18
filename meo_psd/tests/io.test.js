const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');
class File {
 constructor(p){this.fsName=p;this.name=path.basename(p);this.error='';this.exists=fs.existsSync(p);}
 open(){try {this.content=fs.readFileSync(this.fsName,'utf8');return true;}catch(e){return false;}}
 read(){return this.content;}close(){}
}
class Folder {
 constructor(p){this.fsName=p;this.exists=fs.existsSync(p);}
 getFiles(){return fs.readdirSync(this.fsName).map(n=>{const p=path.join(this.fsName,n);return fs.statSync(p).isDirectory()?new Folder(p):new File(p);});}
}
const ctx={File,Folder};vm.createContext(ctx);vm.runInContext(fs.readFileSync('meo_psd/src/io.jsxinc','utf8'),ctx);
const valid=['null','true','false','1','-1.5e+3','["\\uD834\\uDD1E","\\n",{}]','{"中文":"＼ｍ１","__source":[1,2]}'];
for(const s of valid)assert.equal(JSON.stringify(ctx.meoParseJSON(s)),JSON.stringify(JSON.parse(s)));
for(const s of ['','01','NaN','Infinity','1e999','{"a":1,}','[1,]','{"a":1,"a":2}','{"__proto__":{}}','"\n"','"\\u123g"','function(){}','true false'])assert.throws(()=>ctx.meoParseJSON(s),undefined,s);
const tmp=fs.mkdtempSync('/tmp/meo-io-test-');fs.mkdirSync(tmp+'/source');fs.mkdirSync(tmp+'/overlay');
const fixture={groupList:[{name:'字體'}],transMap:{'10.jpg':[{index:2,text:'二'},{index:1,text:'一'}],'2.jpg':[],'missing.jpg':[]}};
fs.writeFileSync(tmp+'/input.json',JSON.stringify(fixture));fs.writeFileSync(tmp+'/source/10.PSD','');fs.writeFileSync(tmp+'/source/2.psd','');
let opts={json:tmp+'/input.json',source:tmp+'/source',overlay:'',mode:'psd'};
let pages=ctx.meoPages(opts);assert.equal(pages.length,2);assert.equal(pages[0].name,'2.jpg');assert.equal(pages[1].labels[0].index,1);assert.equal(pages[0].overlay,null);assert.equal(pages.unmatched[0],'missing.jpg');
const originalGetFiles=Folder.prototype.getFiles;Folder.prototype.getFiles=function(){const files=originalGetFiles.call(this);files.push(new File(tmp+'/source/2.PSD'));return files;};assert.throws(()=>ctx.meoPages(opts),/候選/);Folder.prototype.getFiles=originalGetFiles;
fs.writeFileSync(tmp+'/source/2.png','');fs.writeFileSync(tmp+'/overlay/2.jpg','');opts.mode='image';opts.overlay=tmp+'/overlay';pages=ctx.meoPages(opts);assert.equal(pages.length,1);assert.equal(pages[0].overlay.name,'2.jpg');
fixture.transMap['2.png']=[];fs.writeFileSync(tmp+'/input.json',JSON.stringify(fixture));assert.throws(()=>ctx.meoPages(opts),/主檔名/);
opts={json:'/tmp/meo-fixture/input.json',source:'/tmp/meo-fixture/inpainted_psds',overlay:'',mode:'psd'};
if(fs.existsSync(opts.json)){pages=ctx.meoPages(opts);assert.equal(pages.length,27);console.log('Actual test4 fixture: '+pages.length+' PSD pages, '+pages.reduce((n,p)=>n+p.labels.length,0)+' labels.');}
console.log('IO checks passed: strict JSON, natural order, stem matching, missing pages, ambiguity and optional overlay.');
