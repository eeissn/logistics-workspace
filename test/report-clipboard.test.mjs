import test from 'node:test';
import assert from 'node:assert/strict';
import {monthlyMarginTsv} from '../src/report-clipboard.mjs';
const order=(number,date,ledgerMargin)=>({number,date,ledgerMargin,trip:{stage:'failed'}});
test('month TSV aligns numbers and money, retains zero/negative and leaves unknown empty',()=>{
  const rows=[order('100','2026-11-02',-125.5),order('0002','2026-11-01',0),
    order('101','2026-11-03',null),order('other','2026-10-01',300)];
  assert.equal(monthlyMarginTsv(rows,'2026-11'),"'0002\t0,00\r\n'100\t-125,50\r\n'101\t");
  assert.equal(monthlyMarginTsv(rows,'2026-13'),'');
  assert.equal(monthlyMarginTsv([],'2026-11'),'');
});
test('untrusted identifiers cannot add cells/rows or become Excel formulas',()=>{
  const text=monthlyMarginTsv([order('=1+1\tX\nY','2026-11-01',12.345)],'2026-11');
  assert.equal(text,"'=1+1 X Y\t12,35");
});

test('all identifiers are text, including long integers, exponents, dates and quotes',()=>{
  for(const id of ['12345678901234567','2e3','12.11.2026','"=1+1"']) {
    assert.equal(monthlyMarginTsv([order(id,'2026-11-01',1)],'2026-11'),"'"+id+'\t1,00');
  }
});
