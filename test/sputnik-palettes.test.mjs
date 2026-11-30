import test from 'node:test';
import assert from 'node:assert/strict';
import {sputnikPalettes,safeSputnikPalette,applySputnikPalette} from '../src/sputnik-palettes.mjs';
test('ten reference palettes are distinct and invalid saved values have a safe fallback',()=>{
 assert.equal(Object.keys(sputnikPalettes).length,10);
 assert.equal(new Set(Object.values(sputnikPalettes).map(p=>p.accent)).size,10);
 assert.equal(safeSputnikPalette('constructor'),'paper');
 assert.equal(safeSputnikPalette('coral'),'coral');
});
test('switching to legacy clears palette tokens without deleting custom user colours',()=>{
 const values=new Map([['--custom-accent','#123456']]);
 const root={dataset:{},style:{setProperty:(k,v)=>values.set(k,v),removeProperty:k=>values.delete(k)}};
 applySputnikPalette(root,'graphite',true);
 assert.equal(values.get('--canvas'),'#1F1E1C');
 applySputnikPalette(root,'paper',false);
 assert.equal(values.get('--canvas'),undefined);
 assert.equal(values.get('--custom-accent'),'#123456');
 assert.equal(root.dataset.sputnikPalette,undefined);
});
import {sputnikPaletteTokens} from '../src/sputnik-palettes.mjs';
const luminance=hex=>hex.slice(1).match(/../g).map(c=>parseInt(c,16)/255).map(c=>c<=.04045?c/12.92:((c+.055)/1.055)**2.4).reduce((v,c,i)=>v+c*[.2126,.7152,.0722][i],0);
const contrast=(a,b)=>(Math.max(luminance(a),luminance(b))+.05)/(Math.min(luminance(a),luminance(b))+.05);
test('all palette states keep readable paired foregrounds, including dark hover and selection',()=>{
 for(const name of Object.keys(sputnikPalettes)) {
  const t=sputnikPaletteTokens(name);
  for(const bg of ['canvas','surface','paper','hover','row-focus','nav-active']) {
   assert.ok(contrast(t.ink,t[bg])>=4.5,`${name}: ink/${bg}`);
   assert.ok(contrast(t.muted,t[bg])>=4.5,`${name}: muted/${bg}`);
  }
  assert.ok(contrast(t['selection-ink'],t['selection-bg'])>=4.5,name+' selection');
  assert.ok(contrast(t['palette-accent-text'],t['theme-accent'])>=4.5,name+' primary');
  for(const state of ['success','warning','info','danger']) assert.ok(contrast(t[state+'-ink'],t[state+'-surface'])>=4.5,`${name}: ${state}`);
 }
});
