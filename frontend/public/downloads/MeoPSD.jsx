#target photoshop
// Meo PSD. GPL-2.0. Includes adapted LabelPlus PS-Script routines (Noodlefighter).
(function () {

// io.jsxinc
/* Strict ES3 JSON reader and non-recursive Meo/source matching. */
function meoDefaults() {
    return {json:'', mode:'psd', source:'', overlay:'', output:'', center:true, meo:true, history:true,
        ppi:72, lig:true, old:false, aa:'', leading:120, roman:'?!',
        tcy:'!!|!?|?!|??', tsume:'「」', percent:80, action:''};
}
function meoParseJSON(source) {
    var at = 0, length = source.length;
    if (source.charCodeAt(0) === 0xFEFF) at++;
    function fail() { throw new Error('JSON 格式錯誤，字元位置 ' + at); }
    function space() { while (at < length && /[\x20\t\r\n]/.test(source.charAt(at))) at++; }
    function string() {
        var out = '', ch, code, h;
        if (source.charAt(at++) !== '"') fail();
        while (at < length) {
            ch = source.charAt(at++);
            if (ch === '"') return out;
            if (ch === '\\') {
                ch = source.charAt(at++);
                if (ch === '"' || ch === '\\' || ch === '/') out += ch;
                else if (ch === 'b') out += '\b';
                else if (ch === 'f') out += '\f';
                else if (ch === 'n') out += '\n';
                else if (ch === 'r') out += '\r';
                else if (ch === 't') out += '\t';
                else if (ch === 'u') {
                    h = source.substr(at, 4); if (!/^[0-9a-fA-F]{4}$/.test(h)) fail();
                    out += String.fromCharCode(parseInt(h, 16)); at += 4;
                } else fail();
            } else { if (ch.charCodeAt(0) < 32) fail(); out += ch; }
        }
        fail();
    }
    function value(depth) {
        if (depth > 128) throw new Error('JSON 層數超過 128。');
        space(); var ch = source.charAt(at), out, key, match;
        if (ch === '"') return string();
        if (ch === '{') {
            at++; out = {}; space(); if (source.charAt(at) === '}') { at++; return out; }
            while (at < length) {
                space(); if (source.charAt(at) !== '"') fail(); key = string();
                if (key === '__proto__' || Object.prototype.hasOwnProperty.call(out, key)) throw new Error('JSON 含重複或不支援的鍵名 ' + key);
                space(); if (source.charAt(at++) !== ':') fail(); out[key] = value(depth + 1);
                space(); ch = source.charAt(at++); if (ch === '}') return out; if (ch !== ',') fail();
            }
            fail();
        }
        if (ch === '[') {
            at++; out = []; space(); if (source.charAt(at) === ']') { at++; return out; }
            while (at < length) {
                out.push(value(depth + 1)); space(); ch = source.charAt(at++);
                if (ch === ']') return out; if (ch !== ',') fail();
            }
            fail();
        }
        if (source.substr(at, 4) === 'true') { at += 4; return true; }
        if (source.substr(at, 5) === 'false') { at += 5; return false; }
        if (source.substr(at, 4) === 'null') { at += 4; return null; }
        match = /^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?/.exec(source.substring(at));
        if (match) { at += match[0].length; out = Number(match[0]); if (!isFinite(out)) fail(); return out; }
        fail();
    }
    var result = value(0); space(); if (at !== length) fail(); return result;
}
function readMeoJSON(file) {
    var f = file instanceof File ? file : new File(file), contents;
    f.encoding = 'UTF-8';
    if (!f.open('r')) throw new Error('無法開啟 Meo JSON。' + f.fsName);
    try { contents = f.read(); if (f.error) throw new Error('無法讀取 Meo JSON。' + f.error); }
    finally { f.close(); }
    var data = meoParseJSON(contents);
    if (!data || !data.transMap || typeof data.transMap !== 'object' || data.transMap instanceof Array || !(data.groupList instanceof Array)) throw new Error('檔案缺少 Meo transMap 或 groupList。');
    return data;
}
function meoStem(name) { return String(name).replace(/\.[^.]*$/, '').toLowerCase(); }
function meoNaturalCompare(a, b) {
    var x = a.toLowerCase().match(/\d+|\D+/g) || [], y = b.toLowerCase().match(/\d+|\D+/g) || [], i, left, right;
    for (i = 0; i < x.length && i < y.length; i++) {
        left = x[i]; right = y[i];
        if (left === right) continue;
        if (/^\d+$/.test(left) && /^\d+$/.test(right) && Number(left) !== Number(right)) return Number(left) - Number(right);
        return left < right ? -1 : 1;
    }
    return x.length - y.length || (a < b ? -1 : a > b ? 1 : 0);
}
function meoSourceIndex(path, mode) {
    var folder = new Folder(path), files, result = {}, i, f, key, name;
    if (!folder.exists) throw new Error('來源資料夾不存在。' + path);
    files = folder.getFiles();
    for (i = 0; i < files.length; i++) {
        f = files[i]; if (!(f instanceof File)) continue;
        try { name = decodeURI(f.name); } catch (decodeError) { name = f.name; }
        if (mode === 'psd' ? !/\.psd$/i.test(name) : !/\.(jpg|jpeg|png|tif|tiff|bmp)$/i.test(name)) continue;
        key = '$' + meoStem(name);
        if (!result[key]) result[key] = [];
        result[key].push(f);
    }
    return result;
}
function meoPages(opts) {
    var data = readMeoJSON(opts.json), source = meoSourceIndex(opts.source, opts.mode), overlay = null;
    if (opts.mode !== 'psd' && opts.mode !== 'image') throw new Error('請選擇 PSD 或圖片來源。');
    if (opts.mode === 'image' && opts.overlay) overlay = meoSourceIndex(opts.overlay, 'image');
    var pages = [], seen = {}, name, key, labels, matches, overlayMatches, i;
    pages.unmatched = [];
    for (name in data.transMap) {
        if (!Object.prototype.hasOwnProperty.call(data.transMap, name)) continue;
        if (name.indexOf("/")>=0 || name.indexOf("\\")>=0 || !name || name === '.' || name === '..') throw new Error('Meo 頁名須為單層檔名。' + name);
        key = '$' + meoStem(name);
        if (seen[key]) throw new Error('Meo 含相同主檔名，無法確定對應頁面。' + name);
        seen[key] = true;
        matches = source[key]; if (!matches) { pages.unmatched.push(name); continue; }
        if (matches.length !== 1) throw new Error('來源含多個同名候選檔，請先排除歧義。' + name);
        overlayMatches = overlay ? overlay[key] : null;
        if (overlayMatches && overlayMatches.length !== 1) throw new Error('塗白來源含多個同名候選檔。' + name);
        if (!(data.transMap[name] instanceof Array)) throw new Error('Meo 頁面文字須為陣列。' + name);
        labels = data.transMap[name].slice(0);
        labels.sort(function (a, b) { return Number(a.index || 0) - Number(b.index || 0); });
        pages.push({name:name, stem:name.replace(/\.[^.]*$/, ''), file:matches[0], overlay:overlayMatches ? overlayMatches[0] : null, labels:labels, groups:data.groupList});
    }
    pages.sort(function (a, b) { return meoNaturalCompare(a.name, b.name); });
    if (!pages.length) throw new Error('來源資料夾沒有與 Meo 匹配的頁面。');
    return pages;
}

// typography.jsxinc
// Adapted from LabelPlus PS-Script (GPL-2.0), annotations.ts and importer.ts.
function normalizedAnnotationInput(text, custom) {
    var normalized = text.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
    if (text.indexOf('\r\n') < 0 || !custom || !(custom.annotations instanceof Array))
        return { text: normalized.replace(/\n/g, '\r'), custom: custom };
    var copy = {};
    for (var key in custom)
        if (custom.hasOwnProperty(key))
            copy[key] = custom[key];
    copy.annotations = [];
    for (var i = 0; i < custom.annotations.length; i++) {
        var mark = custom.annotations[i];
        if (!mark || typeof mark.start !== 'number' || typeof mark.end !== 'number')
            continue;
        copy.annotations.push({ type: mark.type, text: mark.text,
            start: text.slice(0, mark.start).replace(/\r\n/g, '\n').length,
            end: text.slice(0, mark.end).replace(/\r\n/g, '\n').length });
    }
    return { text: normalized.replace(/\n/g, '\r'), custom: copy };
}
var annotationEligible = function (c) { return !!c && !/[\s\u0000-\u00ff\u2000-\u206f\u3000-\u303f\uff00-\uff0f\uff1a-\uff20\uff3b-\uff40\uff5b-\uff65\ud800-\udfff]/.test(c); };
function annotationFullWidth(text) { return text.replace(/[!-~]/g, function (c) { return String.fromCharCode(c.charCodeAt(0) + 0xfee0); }); }
// Returns a text/style plan. Coordinates and rotation remain the existing
// importer's responsibility. Source offsets refer to the original UTF-16 text.
function annotationPlan(text, custom) {
    if (!custom || !(custom.annotations instanceof Array))
        return null;
    var marks = [];
    for (var mi = 0; mi < custom.annotations.length; mi++) {
        var a = custom.annotations[mi];
        if (a && (a.type === 'emphasis' || a.type === 'ruby') && isFinite(a.start) && isFinite(a.end)
            && Math.floor(a.start) === a.start && Math.floor(a.end) === a.end && a.start >= 0 && a.start < a.end && a.end <= text.length
            && (a.type !== 'ruby' || (typeof a.text === 'string' && !!a.text.replace(/\s/g, ''))))
            marks.push(a);
    }
    if (!marks.length)
        return null;
    marks.sort(function (a, b) { return a.start - b.start || (a.type === b.type ? 0 : a.type === "ruby" ? -1 : 1); });
    var lines = text.split('\r'), starts = [], offset = 0;
    for (var i = 0; i < lines.length; i++) {
        starts.push(offset);
        offset += lines[i].length + 1;
    }
    var extras = [], any = false;
    for (var line = 0; line < lines.length; line++) {
        var tracks = [];
        for (var mi = 0; mi < marks.length; mi++) {
            var m = marks[mi], from = Math.max(starts[line], m.start), to = Math.min(starts[line] + lines[line].length, m.end);
            var chars = [];
            for (var i = from; i < to; i++)
                if (annotationEligible(text.charAt(i)))
                    chars.push(i);
            if (!chars.length)
                continue;
            var track = [];
            var widthBefore = 0;
            for (var i = starts[line]; i < chars[0]; i++)
                widthBefore += /[\u0000-\u00ff]/.test(text.charAt(i)) ? 500 : 1000;
            if (m.type === 'emphasis') {
                var previous = chars[0];
                for (var i = 0; i < chars.length; i++) {
                    if (chars[i] > previous)
                        track.push({ text: ' ', source: chars[i], tracking: (chars[i] - previous) * 1000 - 250 });
                    track.push({ text: '\u00b7', source: chars[i], font: 'AdobeFanHeitiStd-Bold' });
                    previous = chars[i] + 1;
                }
            }
            else {
                var all = 0, preceding = 0;
                for (var i = m.start; i < m.end; i++)
                    if (annotationEligible(text.charAt(i))) {
                        all++;
                        if (i < chars[0])
                            preceding++;
                    }
                var full = annotationFullWidth(m.text || '').replace(/\s/g, '');
                var begin = Math.round(full.length * preceding / all), end = Math.round(full.length * (preceding + chars.length) / all);
                var note = full.slice(begin, end);
                if (!note)
                    continue;
                var shrink = 2.5 + .33 * note.length / chars.length;
                var space = (1000 * chars.length - 1000 / shrink * note.length) / (note.length + 1);
                track.push({ text: ' ', source: chars[0], tracking: space - 250 });
                for (var i = 0; i < note.length; i++)
                    track.push({ text: note.charAt(i), source: chars[0], scale: 100 / shrink, tracking: space * shrink });
            }
            // Pack non-overlapping marks into one added line, as the original
            // script does. Overlapping dot/ruby spans occupy successive lines.
            var used = false;
            for (var ti = 0; ti < tracks.length; ti++) {
                var tail = tracks[ti][tracks[ti].length - 1];
                var advance = tail.advance || 0;
                if (widthBefore >= advance) {
                    if (widthBefore > advance)
                        tracks[ti].push({ text: ' ', source: chars[0], tracking: widthBefore - advance - 250 });
                    for (var ci = 0; ci < track.length; ci++)
                        tracks[ti].push(track[ci]);
                    tracks[ti][tracks[ti].length - 1].advance = widthBefore + chars.length * 1000;
                    used = true;
                    break;
                }
            }
            if (!used) {
                if (widthBefore)
                    track.unshift({ text: ' ', source: chars[0], tracking: widthBefore - 250 });
                track[track.length - 1].advance = widthBefore + chars.length * 1000;
                tracks.push(track);
            }
            any = true;
        }
        extras.push(tracks);
    }
    if (!any)
        return null;
    var result = [];
    for (var line = 0; line < lines.length; line++) {
        // Each annotation is an additional editable row/column in the same layer.
        for (var t = 0; t < extras[line].length; t++) {
            var track = extras[line][t];
            for (var j = 0; j < track.length; j++) {
                track[j].leading = .7 * .9;
                result.push(track[j]);
            }
            result.push({ text: '\r', source: starts[line], leading: .7 * .9 });
        }
        for (var j = 0; j < lines[line].length; j++) {
            var ch = { text: lines[line].charAt(j), source: starts[line] + j };
            if (extras[line].length || (line + 1 < lines.length && extras[line + 1].length))
                ch.leading = .7 / .9;
            result.push(ch);
        }
        if (line + 1 < lines.length)
            result.push({ text: '\r', source: starts[line] + lines[line].length,
                leading: extras[line + 1].length ? .7 / .9 : undefined });
    }
    return result;
}
function getTextLayerCenter(doc, layer, isActive) {
    if (layer.kind !== LayerKind.TEXT) {
        // A user action may have rasterized the text.
        var b = layer.bounds;
        return { x: (b[0].as("px") + b[2].as("px")) / 2,
            y: (b[1].as("px") + b[3].as("px")) / 2 };
    }
    if (!isActive) { app.activeDocument = doc; doc.activeLayer = layer; }
    var s2t = function (s) { return app.stringIDToTypeID(s); };
    var ref = new ActionReference();
    ref.putProperty(s2t("property"), s2t("textKey"));
    ref.putEnumerated(s2t("layer"), s2t("ordinal"), s2t("targetEnum"));
    var text = app.executeActionGet(ref).getObjectValue(s2t("textKey"));
    var box = text.getObjectValue(s2t("boundingBox"));
    var scale = doc.resolution / 72; // text boundingBox is in points
    var x = (box.getUnitDoubleValue(s2t("left")) + box.getUnitDoubleValue(s2t("right"))) * scale / 2;
    var y = (box.getUnitDoubleValue(s2t("top")) + box.getUnitDoubleValue(s2t("bottom"))) * scale / 2;
    var xx = 1, xy = 0, yx = 0, yy = 1;
    if (text.hasKey(s2t("transform"))) {
        var transform = text.getObjectValue(s2t("transform"));
        xx = transform.getDouble(s2t("xx"));
        xy = transform.getDouble(s2t("xy"));
        yx = transform.getDouble(s2t("yx"));
        yy = transform.getDouble(s2t("yy"));
    }
    // position is the document-space text origin and already includes translation.
    var origin = layer.textItem.position;
    return { x: origin[0].as("px") + xx * x + yx * y,
        y: origin[1].as("px") + xy * x + yy * y };
}
function parseHexColor(hex) {
    if (!hex)
        return null;
    var h = hex.replace(/^#/, "").replace(/^ *| *$/g, "");
    // 支援 3 位簡寫
    if (h.length === 3) {
        h = h.charAt(0) + h.charAt(0) + h.charAt(1) + h.charAt(1) + h.charAt(2) + h.charAt(2);
    }
    if (h.length !== 6 || /[^0-9a-fA-F]/.test(h)) {
        return null;
    }
    var c = new SolidColor();
    c.rgb.hexValue = h;
    return c;
}
// 為當前圖層套用「描邊」圖層樣式（透過 ActionDescriptor）
// 注意：因 ExtendScript 的 TextItem 沒有描邊屬性，必須用 Layer Style 實現
function applyStrokeLayerStyle(strokeColor, strokeWeightPx) {
    var color = parseHexColor(strokeColor);
    if (!color) {
        throw new Error("applyStrokeLayerStyle: invalid stroke color " + strokeColor);
        return;
    }
    try {
        var cTID = function (s) { return app.charIDToTypeID(s); };
        var ref = new ActionReference();
        ref.putProperty(cTID("Prpr"), cTID("Lefx"));
        ref.putEnumerated(cTID("Lyr "), cTID("Ordn"), cTID("Trgt"));
        var lefx = new ActionDescriptor();
        var scl = new ActionDescriptor();
        scl.putUnitDouble(cTID("Scl "), cTID("#Prc"), 100);
        lefx.putObject(cTID("Scl "), cTID("Scl "), scl);
        var frfx = new ActionDescriptor();
        frfx.putBoolean(cTID("enab"), true);
        frfx.putEnumerated(cTID("Styl"), cTID("FStl"), cTID("OutF")); // 位置：外側
        frfx.putEnumerated(cTID("PntT"), cTID("FrFl"), cTID("SClr")); // 填充：純色
        frfx.putEnumerated(cTID("Md  "), cTID("BlnM"), cTID("Nrml")); // 混合模式：正常
        frfx.putUnitDouble(cTID("Opct"), cTID("#Prc"), 100);
        frfx.putUnitDouble(cTID("Sz  "), cTID("#Pxl"), strokeWeightPx);
        var clr = new ActionDescriptor();
        clr.putDouble(cTID("Rd  "), color.rgb.red);
        clr.putDouble(cTID("Grn "), color.rgb.green);
        clr.putDouble(cTID("Bl  "), color.rgb.blue);
        frfx.putObject(cTID("Clr "), cTID("RGBC"), clr);
        lefx.putObject(cTID("FrFX"), cTID("FrFX"), frfx);
        var desc = new ActionDescriptor();
        desc.putReference(cTID("null"), ref);
        desc.putObject(cTID("T   "), cTID("Lefx"), lefx);
        app.executeAction(cTID("setd"), desc, DialogModes.NO);
    }
    catch (e) {
        throw new Error("applyStrokeLayerStyle failed: " + e.toString());
    }
}

// render.jsxinc
// Photoshop Action Manager. One make command per frame, including all style ranges.
var meoIDs = {};
function sid(k) { return meoIDs[k] || (meoIDs[k] = app.stringIDToTypeID(k)); }
function desc() { return new ActionDescriptor(); }
function putRange(list, kind, from, to, style) {
    var r = desc();
    r.putInteger(sid("from"), from);
    r.putInteger(sid("to"), to);
    r.putObject(sid(kind), sid(kind), style);
    list.putObject(sid(kind + "Range"), r);
}
// Traditional Meo IDs may point to the simplified W12 collection on another OS.
// Never override an installed exact match. Cache lookups across the batch.
var meoFontMap = {};
function fontAvailable(name) {
    try { return app.fonts.getByName(name).postScriptName === name; }
    catch (missing) { return false; }
}
function resolvedFont(name, group) {
    if (name !== "DFPuDing-UB-HKP-BF" || group.font_file !== "华康布丁体W12.TTC") return name;
    if (!meoFontMap[name]) {
        meoFontMap[name] = !fontAvailable(name) && fontAvailable("DFPBuDingW12") ? "DFPBuDingW12" : name;
    }
    return meoFontMap[name];
}
function planText(label, group, o) {
    var input = normalizedAnnotationInput(label.text, o.meo ? label.customStyles : null);
    var text = input.text, plan = annotationPlan(text, input.custom);
    var vertical = o.meo && label.orientation === "vertical";
    var patterns = vertical && o.tcy ? o.tcy.split("|") : [];
    patterns.sort(function(a,b) { return b.length - a.length; });
    var styles = [], output = "", runs = [], i, j, n, ch, pat, start;
    for (i = 0; i < text.length; i++) {
        ch = text.charAt(i);
        for (j = 0; j < patterns.length; j++) {
            pat = patterns[j];
            if (pat && text.substr(i,pat.length) === pat) break;
        }
        if (j < patterns.length) {
            for (n = 0; n < pat.length; n++) styles[i+n] = "pair" + i;
            i += pat.length - 1;
        } else styles[i] = vertical && o.roman.indexOf(ch) >= 0 ? "upright" :
            o.percent && o.tsume.indexOf(ch) >= 0 ? "tsume" : "";
    }
    for (i = 0; i < (plan ? plan.length : text.length); i++) {
        var item = plan ? plan[i] : null, flag = styles[item ? item.source : i] || "";
        start = output.length;
        output += item ? item.text : text.charAt(i);
        var prev = runs[runs.length-1];
        if (!item && prev && prev.flag === flag) prev.to = output.length;
        else runs.push({from:start, to:output.length, flag:flag, item:item});
    }
    return {text:output, runs:runs, vertical:vertical,
        font:resolvedFont((o.meo && (label["font-family"] || label.font)) || group.font || "",group),
        size:o.meo && label["font-size"] > 0 ? Number(label["font-size"]) : 18,
        color:o.meo && label.color || "#000000"};
}
function makeStyle(frame, run, label, o) {
    var style = desc(), a = run.item, rgb = desc(), size = frame.size;
    var hex = frame.color.replace(/^#/,"");
    if (/^[0-9a-f]{3}$/i.test(hex)) hex = hex.replace(/(.)/g,"$1$1");
    if (!/^[0-9a-f]{6}$/i.test(hex)) throw Error("無效文字顏色 " + frame.color);
    rgb.putDouble(sid("red"), parseInt(hex.substr(0,2),16));
    rgb.putDouble(sid("green"), parseInt(hex.substr(2,2),16));
    rgb.putDouble(sid("blue"), parseInt(hex.substr(4,2),16));
    style.putObject(sid("color"),sid("RGBColor"),rgb);
    var font = a && a.font || frame.font;
    if (font) style.putString(sid("fontPostScriptName"),font);
    style.putUnitDouble(sid("size"),sid("pointsUnit"),size * (a && a.scale !== undefined ? a.scale / 100 : 1));
    style.putBoolean(sid("syntheticBold"),!!(o.meo && /bold/i.test(label["font-style"] || "")));
    style.putBoolean(sid("syntheticItalic"),!!(o.meo && /italic/i.test(label["font-style"] || "")));
    style.putBoolean(sid("altligature"),o.lig);
    style.putBoolean(sid("oldStyle"),o.old);
    style.putBoolean(sid("autoLeading"),true);
    if (run.flag === "tsume") style.putDouble(sid("mojiZume"),o.percent/100);
    if (run.flag === "upright" || run.flag.indexOf("pair") === 0)
        style.putEnumerated(sid("baselineDirection"),sid("baselineDirection"),
            run.flag === "upright" ? sid("withStream") : app.charIDToTypeID("Crs "));
    if (a && a.tracking !== undefined) style.putInteger(sid("tracking"),Math.round(a.tracking));
    if (a && a.leading !== undefined) {
        style.putBoolean(sid("autoLeading"),false);
        style.putUnitDouble(sid("leading"),sid("pointsUnit"),size * (frame.vertical ? a.leading : 1.12));
    }
    return style;
}
function makeText(label, frame, o) {
    var d = desc(), ref = new ActionReference(), key = desc(), point = desc();
    ref.putClass(sid("textLayer"));
    d.putReference(sid("null"),ref);
    key.putString(sid("textKey"),frame.text);
    point.putUnitDouble(sid("horizontal"),sid("percentUnit"),label.x*100);
    point.putUnitDouble(sid("vertical"),sid("percentUnit"),label.y*100);
    key.putObject(sid("textClickPoint"),sid("point"),point);
    var shape = desc(), shapes = new ActionList();
    shape.putEnumerated(sid("textType"),sid("textType"),sid("point"));
    shape.putEnumerated(sid("orientation"),sid("orientation"),sid(frame.vertical ? "vertical" : "horizontal"));
    shapes.putObject(sid("textShape"),shape);
    key.putList(sid("textShape"),shapes);
    if (o.aa) key.putEnumerated(sid("antiAlias"),sid("antiAliasType"),sid(o.aa));
    var styles = new ActionList(), i;
    for (i=0;i<frame.runs.length;i++) {
        var run = frame.runs[i];
        putRange(styles,"textStyle",run.from,run.to,makeStyle(frame,run,label,o));
    }
    key.putList(sid("textStyleRange"),styles);
    var para = desc(), paragraphs = new ActionList();
    para.putEnumerated(sid("align"),sid("alignmentType"),sid("left"));
    if (o.leading) para.putDouble(sid("autoLeadingPercentage"),o.leading/100);
    putRange(paragraphs,"paragraphStyle",0,frame.text.length,para);
    key.putList(sid("paragraphStyleRange"),paragraphs);
    d.putObject(sid("using"),sid("textLayer"),key);
    app.executeAction(sid("make"),d,DialogModes.NO);
}

// batch.jsxinc
// Never edit a source document, including a source already open in the user's session.
function meoOpen(file) {
    var path = file.fsName.toLowerCase(), i, doc;
    for (i=0; i<app.documents.length; i++) {
        doc = app.documents[i];
        try { if (doc.fullName.fsName.toLowerCase() === path) return {doc:doc,owned:false}; }
        catch (unsaved) {}
    }
    var count = app.documents.length;
    doc = app.open(file);
    return {doc:doc,owned:app.documents.length>count};
}
function meoWorkspace(page,o) {
    var src = meoOpen(page.file), doc, overlay;
    try { doc = src.doc.duplicate(page.stem, false); }
    finally { if (src.owned) src.doc.close(SaveOptions.DONOTSAVECHANGES); }
    try {
        app.activeDocument = doc;
        if (o.mode === "image") {
            if (doc.mode !== DocumentMode.RGB) doc.changeMode(ChangeMode.RGB);
            doc.activeLayer.name = "bg";
            if (page.overlay) {
                overlay = meoOpen(page.overlay);
                try {
                    app.activeDocument = overlay.doc;
                    if (overlay.doc.width.as("px") !== doc.width.as("px") || overlay.doc.height.as("px") !== doc.height.as("px"))
                        throw Error("塗白圖尺寸不符");
                    var layer = overlay.doc.activeLayer.duplicate(doc,ElementPlacement.PLACEATBEGINNING);
                    app.activeDocument = doc;
                    layer.name = "overlay-manual";
                } finally { if (overlay.owned) overlay.doc.close(SaveOptions.DONOTSAVECHANGES); }
                app.activeDocument = doc;
            }
        }
        if (o.ppi && Math.abs(doc.resolution-o.ppi)>.001)
            doc.resizeImage(undefined,undefined,o.ppi,ResampleMethod.NONE);
        return doc;
    } catch(e) { doc.close(SaveOptions.DONOTSAVECHANGES); throw e; }
}
function actionNames(setName) {
    var names = {}, i, j, r, d;
    if (!setName) return names;
    for(i=1; ; i++) {
        r = new ActionReference();
        r.putIndex(app.charIDToTypeID("ASet"),i);
        try { d = app.executeActionGet(r); } catch(end) { throw Error("找不到動作組 " + setName); }
        if (d.getString(app.charIDToTypeID("Nm  ")) !== setName) continue;
        var count = d.getInteger(app.charIDToTypeID("NmbC"));
        for(j=1;j<=count;j++) {
            r = new ActionReference();
            r.putIndex(app.charIDToTypeID("Actn"),j);
            r.putIndex(app.charIDToTypeID("ASet"),i);
            names["$"+app.executeActionGet(r).getString(app.charIDToTypeID("Nm  "))] = true;
        }
        return names;
    }
}
function renderPage(doc,page,o,actions) {
    function action(name,whole) {
        if (!actions["$"+name]) return;
        if (whole) doc.activeLayer = doc.layers[doc.layers.length-1];
        app.doAction(name,o.action);
        if (app.activeDocument !== doc) throw Error("動作切換了工作文件 " + name);
    }
    var groups = {}, i, label, group, layer, frame, bucket, last, count=0;
    var used = {};
    for(i=0;i<page.labels.length;i++) if (page.labels[i].text) used["$"+page.labels[i].groupId]=true;
    for(i=0;i<page.groups.length;i++) if (used["$"+i]) {
        bucket = doc.layerSets.add();
        bucket.name = page.groups[i].name;
        bucket.blendMode = BlendMode.NORMAL;
        var top = doc.layers[0];
        if (top.id !== bucket.id) bucket.move(top,ElementPlacement.PLACEBEFORE);
        groups["$"+i] = bucket;
    }
    action("_start",true);
    var w = doc.width.as("px"), h = doc.height.as("px");
    for (i=0;i<page.labels.length;i++) {
        label = page.labels[i];
        if (label.text === "") continue;
        group = page.groups[label.groupId];
        if (!group || typeof label.text !== "string" || !isFinite(label.x) || !isFinite(label.y))
            throw Error("第 "+(i+1)+" 框的分組、文字或座標無效");
        frame = planText(label,group,o);
        bucket = groups["$"+label.groupId];
        if (last !== label.groupId || o.action) doc.activeLayer = bucket;
        makeText(label,frame,o);
        layer = doc.activeLayer;
        if ((last !== label.groupId || o.action) && (layer.parent.typename !== "LayerSet" || layer.parent.id !== bucket.id))
            layer.move(bucket,ElementPlacement.PLACEATBEGINNING);
        last = label.groupId;
        if (o.meo && label.rotation % 360) layer.rotate(-label.rotation,AnchorPosition.MIDDLECENTER);
        if (o.meo && label["stroke-weight"]>0)
            applyStrokeLayerStyle(label["stroke-color"] || "#FFFFFF",label["stroke-weight"]);
        action(group.name,false);
        if (o.center) {
            var center = getTextLayerCenter(doc,layer,!o.action);
            var dx = w*label.x-center.x, dy = h*label.y-center.y;
            if (Math.abs(dx)>.001 || Math.abs(dy)>.001) layer.translate(UnitValue(dx,"px"),UnitValue(dy,"px"));
        }
        count++;
    }
    action("_end",true);
    return count;
}
function meoTarget(page,o) {
    var folder = new Folder(o.output);
    if (!o.output || folder.fsName.toLowerCase() === new Folder(o.source).fsName.toLowerCase())
        throw Error("請使用獨立的輸出資料夾");
    if (!page.stem || page.stem.indexOf("/")>=0 || page.stem.indexOf("\\")>=0 || page.stem.indexOf(":")>=0) throw Error("無效檔名 " + page.name);
    var dest = new File(folder.absoluteURI+"/"+File.encode(page.stem)+".psd");
    if (dest.parent.fsName !== folder.fsName || dest.alias || dest.fsName.toLowerCase() === page.file.fsName.toLowerCase())
        throw Error("無效輸出路徑 " + dest.fsName);
    return dest;
}
function meoRun(pages,o,progress,inspect) {
    var folder = new Folder(o.output), previous = app.documents.length ? app.activeDocument : null;
    var saved = app.displayDialogs, units = app.preferences.rulerUnits;
    var actions = actionNames(o.action), rows = [], i, target, doc, t, row;
    if (!folder.exists && !folder.create()) throw Error("無法建立輸出目錄");
    try {
        app.displayDialogs = DialogModes.NO;
        app.preferences.rulerUnits = Units.PIXELS;
        for(i=0;i<pages.length;i++) {
            var page = pages[i];
            if (progress) {
                if (progress.cancelled) break;
                progress.update(i,page.name);
                if (progress.cancelled) break;
            }
            row = {name:page.name,count:0,open:0,text:0,save:0,error:""};
            rows.push(row);
            doc = null;
            try {
                target = meoTarget(page,o);
                if (target.exists && !o.replace) throw Error("輸出檔案已存在");
                t = +new Date();
                doc = meoWorkspace(page,o);
                row.open = +new Date()-t;
                t = +new Date();
                if (o.history === false) row.count = renderPage(doc,page,o,actions);
                else {
                    // Photoshop evaluates suspendHistory in the global scope.
                    var err = null, completed = false;
                    $.global.meoQuickRenderPage = function() {
                        try { row.count = renderPage(doc,page,o,actions); completed = true; }
                        catch(e) { err = e; }
                    };
                    try { doc.suspendHistory("Meo " + page.name,"$.global.meoQuickRenderPage()"); }
                    finally { delete $.global.meoQuickRenderPage; }
                    if (err) throw err;
                    if (!completed) throw Error("未完成排版");
                }
                row.text = +new Date()-t;
                if (inspect) inspect(doc,page,row);
                t = +new Date();
                var psd = new PhotoshopSaveOptions();
                psd.layers = true;
                doc.saveAs(target,psd,false,Extension.LOWERCASE);
                doc.close(SaveOptions.DONOTSAVECHANGES);
                doc = null;
                row.save = +new Date()-t;
            } catch(e) {
                row.error = String(e) + " @ " + e.line;
                if (e.number === 8007 || e.number === -128) break;
            } finally {
                if (doc) try { doc.close(SaveOptions.DONOTSAVECHANGES); } catch(ignore) {}
            }
        }
    } finally {
        app.displayDialogs = saved;
        app.preferences.rulerUnits = units;
        if (previous) try { app.activeDocument = previous; } catch(ignore2) {}
    }
    return rows;
}

// ui.jsxinc
/* Meo PSD ScriptUI. ES3, no external dependencies. */
function meoUIActions() {
    var names = [], i = 1, ref, d;
    while (true) {
        try {
            ref = new ActionReference();
            ref.putIndex(charIDToTypeID('ASet'), i++);
            d = executeActionGet(ref);
            names.push(d.getString(charIDToTypeID('Nm  ')));
        } catch (e) { break; }
    }
    return names;
}
function meoUIPreferences(opts, save) {
    var id = stringIDToTypeID('meoPSDQuickUIV1'), d, key, value;
    try {
        if (!save) {
            d = app.getCustomOptions(id);
            for (key in opts) {
                if (!opts.hasOwnProperty(key) || !d.hasKey(stringIDToTypeID(key))) continue;
                if (typeof opts[key] === 'boolean') opts[key] = d.getBoolean(stringIDToTypeID(key));
                else if (typeof opts[key] === 'number') opts[key] = d.getDouble(stringIDToTypeID(key));
                else opts[key] = d.getString(stringIDToTypeID(key));
            }
        } else {
            d = new ActionDescriptor();
            for (key in opts) {
                if (!opts.hasOwnProperty(key)) continue;
                value = opts[key];
                if (typeof value === 'boolean') d.putBoolean(stringIDToTypeID(key), value);
                else if (typeof value === 'number') d.putDouble(stringIDToTypeID(key), value);
                else if (typeof value === 'string') d.putString(stringIDToTypeID(key), value);
            }
            app.putCustomOptions(id, d, true);
        }
    } catch (e) { /* New installs have no saved settings. */ }
}
function showMeoUI() {
    var opts = meoDefaults();
    meoUIPreferences(opts, false);
    if (opts.json) {
        var initialParent = new File(opts.json).parent;
        if (!opts.source || !new Folder(opts.source).exists) {
            var initialPSD = new Folder(initialParent.fsName + '/inpainted_psds');
            opts.mode = initialPSD.exists ? 'psd' : 'image';
            opts.source = initialPSD.exists ? initialPSD.fsName : initialParent.fsName;
        }
        if (!opts.output) opts.output = initialParent.fsName + '/output';
    }
    var w = new Window('dialog', 'Meo PSD 快速生成'), result = null, pages = [];
    w.orientation = 'column'; w.alignChildren = 'fill'; w.spacing = 6; w.margins = 12;
    function pathRow(parent, label, value, chooseFile) {
        var row = parent.add('group'); row.alignChildren = ['left', 'center'];
        var title = row.add('statictext', undefined, label); title.preferredSize.width = 82;
        var input = row.add('edittext', undefined, value); input.preferredSize.width = 556;
        var pick = row.add('button', undefined, '…'); pick.preferredSize.width = 36;
        pick.onClick = function () {
            var filter = typeof $ !== 'undefined' && /windows/i.test($.os) ? '*.json' : function (candidate) {
                if (candidate instanceof Folder) return true;
                var candidateName = candidate.name;
                try { candidateName = decodeURI(candidateName); } catch (e) {}
                return /\.json$/i.test(candidateName);
            };
            var selected = chooseFile ? File.openDialog('選擇 Meo JSON', filter) : Folder.selectDialog('選擇' + label, input.text ? new Folder(input.text) : undefined);
            if (selected) { input.text = selected.fsName; if (input.onChange) input.onChange(); }
        };
        return {row:row, title:title, input:input};
    }
    var json = pathRow(w, 'Meo JSON', opts.json, true);
    var sourcePanel = w.add('panel', undefined, '來源'); sourcePanel.alignChildren = 'fill'; sourcePanel.margins = 8; sourcePanel.spacing = 3;
    var modes = sourcePanel.add('group');
    var psd = modes.add('radiobutton', undefined, '已有 PSD');
    var image = modes.add('radiobutton', undefined, '圖片＋可選塗白圖');
    psd.value = opts.mode !== 'image'; image.value = !psd.value;
    var source = pathRow(sourcePanel, psd.value ? 'PSD 資料夾' : '圖片資料夾', opts.source, false);
    source.input.preferredSize.width = 528;
    var overlay = pathRow(sourcePanel, '塗白資料夾', opts.overlay, false); overlay.input.preferredSize.width = 528;
    var hint = sourcePanel.add('statictext', undefined, '');
    var output = pathRow(w, '輸出資料夾', opts.output, false);
    var body = w.add('group'); body.alignChildren = ['fill', 'fill'];
    var pagePanel = body.add('panel', undefined, '選擇頁面'); pagePanel.alignChildren = 'fill'; pagePanel.margins = 10;
    var list = pagePanel.add('listbox', undefined, [], {multiselect:true}); list.preferredSize = [215, 205];
    var pageButtons = pagePanel.add('group');
    var all = pageButtons.add('button', undefined, '全選'), invert = pageButtons.add('button', undefined, '反選');
    all.preferredSize.width = 56; invert.preferredSize.width = 56;
    var reload = pageButtons.add('button', undefined, '重讀'); reload.preferredSize.width = 56;
    var summary = pagePanel.add('statictext', undefined, '選擇 Meo JSON 後載入頁面'); summary.characters = 26;
    var styles = body.add('panel', undefined, '文字與輸出'); styles.alignChildren = 'left'; styles.margins = 9; styles.spacing = 3;
    function check(label, initial) { var c = styles.add('checkbox', undefined, label); c.value = initial; return c; }
    var center = check('居中對齊', opts.center), meo = check('使用 Meo 文字樣式（含著重號、注釋）', opts.meo);
    function option(label, enabled, value, suffix) {
        var row = styles.add('group'), toggle = row.add('checkbox', undefined, label);
        toggle.preferredSize.width = 124; toggle.value = enabled;
        var input = row.add('edittext', undefined, String(value)); input.preferredSize.width = 165;
        if (suffix) row.add('statictext', undefined, suffix);
        input.enabled = toggle.value; toggle.onClick = function () { input.enabled = toggle.value; };
        return {toggle:toggle, input:input};
    }
    var ppi = option('設定輸出 PPI', opts.ppi > 0, opts.ppi || 72, '');
    var ot = styles.add('group'), otTitle = ot.add('statictext', undefined, 'OpenType'); otTitle.preferredSize.width = 118;
    var lig = ot.add('checkbox', undefined, '自由連字'), old = ot.add('checkbox', undefined, '舊樣式'); lig.value = opts.lig; old.value = opts.old;
    var aaRow = styles.add('group'), aaOn = aaRow.add('checkbox', undefined, '消除鋸齒'); aaOn.preferredSize.width = 124;
    var aa = aaRow.add('dropdownlist', undefined, ['無', '銳利', '清晰', '強烈', '平滑']); aa.preferredSize.width = 165;
    var aaValues = ['antiAliasNone', 'antiAliasSharp', 'antiAliasCrisp', 'antiAliasStrong', 'antiAliasSmooth'], ai;
    aa.selection = 4; for (ai = 0; ai < aaValues.length; ai++) if (opts.aa === aaValues[ai]) aa.selection = ai;
    aaOn.value = opts.aa !== ''; aa.enabled = aaOn.value; aaOn.onClick = function () { aa.enabled = aaOn.value; };
    var leading = option('行距', opts.leading > 0, opts.leading || 120, '%');
    var roman = option('直排直立字符', !!opts.roman, opts.roman || '?!', '');
    var tcy = option('直排內橫排', !!opts.tcy, opts.tcy || '!!|!?|?!|??', '');
    var tsume = option('比例間距字符', !!opts.tsume, opts.tsume || '「」', '');
    var tsRow = styles.add('group'); tsRow.add('statictext', undefined, '比例間距');
    var percent = tsRow.add('edittext', undefined, String(opts.percent)); percent.characters = 5; tsRow.add('statictext', undefined, '%');
    var actionRow = w.add('group'); actionRow.add('statictext', undefined, '執行動作組');
    var actions = meoUIActions(), actionList = actionRow.add('dropdownlist', undefined, ['不執行動作'].concat(actions)); actionList.preferredSize.width = 310; actionList.selection = 0;
    var mergeHistory = actionRow.add('checkbox', undefined, '合併歷史記錄');
    mergeHistory.value = opts.history !== false;
    mergeHistory.helpTip = '每頁排版合併成一次復原。若動作需要回到中間步驟，請取消勾選。';
    for (ai = 0; ai < actions.length; ai++) if (actions[ai] === opts.action) actionList.selection = ai + 1;
    w.add('statictext', undefined, '動作依序執行 _start、文字分組同名動作、_end。缺少的動作略過。');
    var buttons = w.add('group'); buttons.alignment = 'right';
    var run = buttons.add('button', undefined, '開始生成', {name:'ok'}); buttons.add('button', undefined, '取消', {name:'cancel'});
    var activeMode = psd.value ? 'psd' : 'image';
    var cachedPSD = psd.value ? opts.source : '', cachedImage = image.value ? opts.source : '';
    function sourceVisibility() {
        source.title.text = psd.value ? 'PSD 資料夾' : '圖片資料夾';
        overlay.row.visible = image.value;
        overlay.row.minimumSize = [0, 0];
        overlay.row.maximumSize = image.value ? [10000, 10000] : [0, 0];
        hint.text = psd.value ? '保留 PSD 原有圖層及蒙版，另存生成結果。' : '以圖片為底圖，塗白資料夾可留空。';
        w.layout.layout(true);
    }
    function modeChanged(toPSD) {
        var nextMode = toPSD ? 'psd' : 'image';
        if (nextMode === activeMode) return;
        if (activeMode === 'psd') cachedPSD = source.input.text; else cachedImage = source.input.text;
        activeMode = nextMode; psd.value = toPSD; image.value = !toPSD;
        source.input.text = toPSD ? cachedPSD : cachedImage;
        sourceVisibility(); loadPages(false);
    }
    function collect() {
        opts.json = json.input.text; opts.mode = psd.value ? 'psd' : 'image'; opts.source = source.input.text;
        opts.overlay = image.value ? overlay.input.text : ''; opts.output = output.input.text;
        opts.center = center.value; opts.meo = meo.value; opts.ppi = ppi.toggle.value ? Number(ppi.input.text) : 0;
        opts.lig = lig.value; opts.old = old.value; opts.aa = aaOn.value ? aaValues[aa.selection.index] : '';
        opts.leading = leading.toggle.value ? Number(leading.input.text) : 0;
        opts.roman = roman.toggle.value ? roman.input.text : ''; opts.tcy = tcy.toggle.value ? tcy.input.text : '';
        opts.tsume = tsume.toggle.value ? tsume.input.text : ''; opts.percent = Number(percent.text);
        opts.history = mergeHistory.value;
        opts.action = actionList.selection.index ? actions[actionList.selection.index - 1] : '';
    }
    function loadPages(report) {
        collect(); list.removeAll(); pages = []; run.enabled = false;
        if (!opts.json || !opts.source) { summary.text = '選擇 Meo JSON 及來源後載入頁面'; return; }
        try {
            pages = meoPages(opts);
            var i; for (i = 0; i < pages.length; i++) { var item = list.add('item', pages[i].name); item.selected = true; }
            if (pages.length && list.revealItem) list.revealItem(0);
            summary.text = '已匹配 ' + pages.length + ' 頁，未匹配 ' + (pages.unmatched ? pages.unmatched.length : 0) + ' 頁'; run.enabled = pages.length > 0;
        } catch (e) { summary.text = '無法載入頁面'; if (report) alert(String(e)); }
    }
    psd.onClick = function () { modeChanged(true); }; image.onClick = function () { modeChanged(false); };
    json.input.onChange = function () {
        var f = new File(json.input.text), parent = f.parent;
        var inferredPSD = new Folder(parent.fsName + '/inpainted_psds');
        cachedImage = parent.fsName; cachedPSD = inferredPSD.exists ? inferredPSD.fsName : '';
        if (!inferredPSD.exists) { activeMode = 'image'; psd.value = false; image.value = true; }
        source.input.text = psd.value ? cachedPSD : cachedImage; output.input.text = parent.fsName + '/output';
        overlay.input.text = ''; sourceVisibility(); loadPages(true);
    };
    source.input.onChange = function () { loadPages(true); }; overlay.input.onChange = function () { loadPages(true); }; reload.onClick = function () { loadPages(true); };
    all.onClick = function () { var i; for (i = 0; i < list.items.length; i++) list.items[i].selected = true; };
    invert.onClick = function () { var i; for (i = 0; i < list.items.length; i++) list.items[i].selected = !list.items[i].selected; };
    run.onClick = function () {
        collect();
        if (!opts.output) { alert('請選擇輸出資料夾。'); return; }
        if ((ppi.toggle.value && !(opts.ppi > 0)) || (leading.toggle.value && !(opts.leading > 0)) || !(opts.percent >= 0 && opts.percent <= 100)) { alert('請檢查 PPI、行距及比例間距數值。'); return; }
        var selected = [], i; for (i = 0; i < list.items.length; i++) if (list.items[i].selected) selected.push(pages[i]);
        if (!selected.length) { alert('請選擇至少一頁。'); return; }
        meoUIPreferences(opts, true); result = {pages:selected, options:opts}; w.close(1);
    };
    sourceVisibility(); loadPages(false); w.center(); w.show(); return result;
}
function showProgress(total) {
    var w = new Window('palette', 'Meo PSD 生成中'), api = {cancelled:false};
    w.orientation = 'column'; w.alignChildren = 'fill'; w.margins = 16;
    var label = w.add('statictext', undefined, '準備生成'); label.characters = 58;
    var bar = w.add('progressbar', undefined, 0, Math.max(1, total)); bar.preferredSize = [430, 16];
    var cancel = w.add('button', undefined, '完成本頁後停止');
    cancel.onClick = function () { api.cancelled = true; cancel.enabled = false; label.text = '將於本頁完成後停止'; };
    w.onClose = function () { api.cancelled = true; };
    api.update = function (index, message) { bar.value = index; label.text = index + '/' + total + '  ' + message; w.update(); };
    api.close = function () { w.close(); }; w.show(); return api;
}

// main.jsxinc
function main() {
    var job = showMeoUI();
    if (!job) return;
    var o = job.options, pages = job.pages, i, existing=0;
    for(i=0;i<pages.length;i++) if(meoTarget(pages[i],o).exists) existing++;
    if (existing) {
        if (!confirm("輸出資料夾已有 "+existing+" 份同名 PSD。覆蓋這些輸出檔案？",true)) return;
        o.replace = true;
    }
    var progress=showProgress(pages.length), rows, start=+new Date();
    try { rows=meoRun(pages,o,progress); }
    finally { progress.close(); }
    var count=0, failed=[], times=["頁面\t文字框\t開檔ms\t排版ms\t存檔ms\t錯誤"];
    for(i=0;i<rows.length;i++) {
        var r=rows[i];
        if (r.error) failed.push(r.name+"  "+r.error);
        else count+=r.count;
        times.push([r.name,r.count,r.open,r.text,r.save,r.error].join("\t"));
    }
    var report = new File(o.output+"/Meo-"+start+".tsv");
    report.encoding = "UTF-8";
    if (report.open("w")) { report.write("\uFEFF"+times.join("\n")); report.close(); }
    alert("已生成 "+(rows.length-failed.length)+" / "+pages.length+" 頁，共 "+count+" 框，用時 "+((+new Date()-start)/1000).toFixed(1)+" 秒。"+
        "\n"+o.output+(failed.length ? "\n失敗 "+failed.length+" 頁\n"+failed.slice(0,4).join("\n") : ""));
}
try { main(); } catch(e) { alert("Meo PSD 生成失敗\n"+String(e)+"\n行號 "+e.line); }

}());
