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
