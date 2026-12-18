#!/usr/bin/env python3
"""Create an isolated Photoshop JSX timing run from the installed legacy build.

Generation never starts Photoshop. Run /tmp/meo-old/run.jsx in Photoshop explicitly.
Inputs are read only and outputs must be in a separate folder.
"""
from pathlib import Path
import argparse
import json

REPO = Path.home() / 'Documents/Sourcetree/PS-Script'

HOOK = r'''
    LabelPlus.runLegacyBench = function(config) {
        var started = +new Date(), previous = app.documents.length ? app.activeDocument : null;
        var savedDialogs = app.displayDialogs, savedUnits = app.preferences.rulerUnits;
        var owned = null, report = {engine:'legacy-dom', pages:[], errors:[], config:config};
        function writeReport() {
            var f = new File(config.output + '/report.json'); f.encoding='UTF-8';
            if (!f.open('w')) throw new Error('Cannot write report');
            f.write(jamJSON.stringify(report)); f.close();
        }
        try {
            app.displayDialogs = DialogModes.NO;
            app.preferences.rulerUnits = Units.PIXELS;
            var out = new Folder(config.output); if (!out.exists && !out.create()) throw new Error('Cannot create output directory');
            if (out.fsName === new Folder(config.source).fsName) throw new Error('Output equals source');
            var t = +new Date(), parsed = LabelPlus.meoTextParser(config.json);
            if (!parsed) throw new Error('Could not parse Meo');
            report.parse_ms = +new Date()-t;
            opts = new LabelPlus.CustomOptions();
            opts.psdSource=config.source; opts.target=config.output; opts.lpTextFilePath=config.json;
            opts.groupSelected=parsed.groups; opts.docTemplate=LabelPlus.OptionDocTemplate.No;
            opts.useMeoFontSize=true; opts.centerAlign=true; opts.ppi=72;
            opts.textLeading=120; opts.actionGroup=''; opts.notClose=false;
            var keys=config.pages;
            if (!keys.length) { keys=[]; for(var k in parsed.images) if(parsed.images.hasOwnProperty(k))keys.push(k); }
            for(var p=0;p<keys.length;p++) {
                var key=keys[p], filename=key.replace(/\.[^.]+$/,'.psd'), ws=null;
                var row={page:key,source:filename,layers:[],timings:{}};
                try {
                    if (!parsed.images[key]) throw new Error('Page missing from Meo: '+key);
                    if (!(new File(config.source+'/'+filename)).exists) throw new Error('PSD missing: '+filename);
                    t=+new Date(); ws=openPsdWorkspace(filename);
                    if(!ws) throw new Error('Open failed: '+filename);
                    owned=ws.doc; row.timings.open_ms=+new Date()-t;
                    var img={ws:ws,name:filename,name_pair:key+' -> '+filename,labels:parsed.images[key]};
                    t=+new Date();
                    if(!importImage(img))throw new Error('Import failed');
                    row.timings.text_ms=+new Date()-t;
                    row.expected_count=img.labels.length;
                    // Readback is excluded from build and save timings.
                    t=+new Date();
                    for(var g in ws.groups) {
                        var group=ws.groups[g].layerSet;
                        if(!group)continue;
                        var layerCount=0;try{layerCount=group.artLayers.length;}catch(removed){continue;}
                        for(var li=0;li<layerCount;li++) {
                            var l=group.artLayers[li]; if(l.kind!==LayerKind.TEXT)continue;
                            ws.doc.activeLayer=l;
                            var ti=l.textItem, center=getTextLayerCenter(ws.doc,l);
                            row.layers.push({name:l.name,group:g,text:ti.contents,font:ti.font,
                                size_pt:ti.size.as('pt'),direction:String(ti.direction),
                                position_px:[ti.position[0].as('px'),ti.position[1].as('px')],
                                center_px:[center.x,center.y],width_px:ws.doc.width.as('px'),height_px:ws.doc.height.as('px')});
                        }
                    }
                    row.timings.readback_ms=+new Date()-t;
                    t=+new Date(); closeImage(img,LabelPlus.OptionOutputType.PSD); owned=null;
                    row.timings.save_close_ms=+new Date()-t;
                } catch(e) {
                    row.error=String(e); row.line=e.line;
                    report.errors.push({page:key,error:String(e),line:e.line});
                    if(owned) {try{owned.close(SaveOptions.DONOTSAVECHANGES);}catch(ignore){}} owned=null;
                }
                report.pages.push(row); report.elapsed_ms=+new Date()-started; writeReport();
            }
        } catch(e) { report.errors.push({error:String(e),line:e.line}); }
        finally {
            if(owned) {try{owned.close(SaveOptions.DONOTSAVECHANGES);}catch(ignore){}}
            app.displayDialogs=savedDialogs; app.preferences.rulerUnits=savedUnits;
            if(previous) {try{app.activeDocument=previous;}catch(ignore){}}
            report.elapsed_ms=+new Date()-started; writeReport();
        }
        return report;
    };
'''

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture',type=Path,default=Path('/tmp/meo-fixture'))
    parser.add_argument('--output',type=Path,default=Path('/tmp/meo-old'))
    parser.add_argument('--build',type=Path,default=REPO/'build/LabelPlus_Ps_Script_ZS.jsx')
    parser.add_argument('--pages',nargs='*',default=['2.jpg','9.jpg','20.jpg'])
    parser.add_argument('--all',action='store_true',help='Run every Meo page with a matching PSD')
    args=parser.parse_args()
    fixture=args.fixture.resolve(); output=args.output.resolve()
    source=fixture/'inpainted_psds'; meo=fixture/'input.json'
    if output==source or source in output.parents:
        parser.error('Output must be outside the source PSD directory')
    data=json.loads(meo.read_text())
    keys=[k for k in data['transMap'] if (source/Path(k).with_suffix('.psd')).is_file()] if args.all else args.pages
    for key in keys:
        if key not in data['transMap'] or not(source/Path(key).with_suffix('.psd')).is_file():
            parser.error('Missing input page '+key)
    text=args.build.read_text()
    if text.count('var ui = new LabelPlusInput();')!=1 or text.count('function closeImage(')!=1:
        parser.error('Legacy build changed; refusing an ambiguous instrumentation patch')
    text=text.replace('var ui = new LabelPlusInput();','').replace('ui.exec();','')
    text=text.replace('    function closeImage(',HOOK+'\n    function closeImage(',1)
    config={'source':str(source),'json':str(meo),'output':str(output),'pages':keys}
    text+='\nLabelPlus.runLegacyBench('+json.dumps(config,ensure_ascii=False)+');\n'
    output.mkdir(parents=True,exist_ok=True)
    path=output/'run.jsx';path.write_text(text)
    print(path)
    print(json.dumps({'pages':keys,'count':sum(len(data['transMap'][k]) for k in keys)},ensure_ascii=False))

if __name__=='__main__':main()
