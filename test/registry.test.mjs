import assert from 'node:assert/strict';
import test from 'node:test';
import { blankOrder } from '../src/domain.mjs';
import { columnKeys, displayKey, readDisplayPreferences, safeColumnOrder, selectOrders } from '../src/registry.mjs';

const query = {query:'', filter:'', view:'all', today:'2026-11-13', sort:'date', ascending:false};

test('default order is newest application date then descending numeric number, with undated records last',()=>{
  const orders=[['9','2026-11-19'],['2','2026-11-20'],['10','2026-11-20'],['99',''],['1','2026-11-18']]
    .map(([number,date])=>({...blankOrder(),number,date}));
  assert.deepEqual(selectOrders(orders).map(o=>o.number),['10','2','9','1','99']);
  assert.deepEqual(selectOrders(orders,{sort:'number',ascending:true}).map(o=>o.number),['1','2','9','10','99']);
});
const makeOrder = (number, date, trip, etrn = {required:true}) => ({
  ...blankOrder(), number, date, trip, etrn,
});

test('«Не выгружены» uses the trip stage independently of dates and ETRN', () => {
  const orders = [
    makeOrder('прошлый', '2026-11-01', {loaded:true}),
    makeOrder('будущий', '2026-11-23', {}),
    makeOrder('сегодня', '2026-11-13', {stage:'signed'}, {manualComplete:true}),
    makeOrder('выгруженный', '2026-11-13', {stage:'unloaded'}),
    makeOrder('старый выгруженный', '2026-11-02', {unloaded:true}),
    makeOrder('сорванный', '2026-11-13', {stage:'failed'}),
    makeOrder('возобновлённый', '2026-11-03', {stage:'loaded', unloaded:true}),
  ];
  assert.deepEqual(selectOrders(orders, {...query, view:'not-unloaded'}).map(order => order.number),
    ['будущий', 'сегодня', 'возобновлённый', 'прошлый']);
  assert.equal(selectOrders(orders, query).length, orders.length);
});

test('registry filters compose with search and numeric sorting without changing the source', () => {
  const orders = ['10', '2', '1'].map(number => ({
    ...makeOrder(number, '2026-11-13', {stage:'loaded'}, {required:number !== '1'}),
    points:[{kind:'Выгрузка', address:'Москва', schedule:'13.11.2026'}],
  }));
  const result = selectOrders(orders, {
    ...query, view:'delivery', query:'  москва ', filter:'pending', sort:'number', ascending:true,
  });
  assert.deepEqual(result.map(order => order.number), ['2', '10']);
  assert.deepEqual(orders.map(order => order.number), ['10', '2', '1']);
});

test('display settings validate theme and layout independently and handle unreadable storage', t => {
  let stored = null;
  const storage = {getItem(key) {
    assert.equal(key, displayKey);
    return stored;
  }};
  const descriptor = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  Object.defineProperty(globalThis, 'localStorage', {configurable:true, value:storage});
  t.after(() => {
    if (descriptor) Object.defineProperty(globalThis, 'localStorage', descriptor);
    else delete globalThis.localStorage;
  });
  assert.deepEqual(readDisplayPreferences(), {sputnikPalette:'paper', theme:'sputnik', layout:'table', violetPalette:'violet', accents:{}, columnOrder:[...columnKeys]});
  stored = '{"theme":"sand","layout":"kanban"}';
  assert.deepEqual(readDisplayPreferences(), {sputnikPalette:'paper', theme:'sand', layout:'kanban', violetPalette:'violet', accents:{}, columnOrder:[...columnKeys]});
  stored = '{"theme":"constructor","layout":"split"}';
  assert.deepEqual(readDisplayPreferences(), {sputnikPalette:'paper', theme:'sputnik', layout:'split', violetPalette:'violet', accents:{}, columnOrder:[...columnKeys]});
  stored = '{"theme":"sand","accents":{"violet":"#54a080","sand":"invalid"}}';
  assert.deepEqual(readDisplayPreferences(), {sputnikPalette:'paper', theme:'sand', layout:'split', violetPalette:'violet', accents:{violet:'#54a080'}, columnOrder:[...columnKeys]});
  stored = '{"theme":"sand","layout":"timeline"}';
  assert.deepEqual(readDisplayPreferences(), {sputnikPalette:'paper', theme:'sand', layout:'split', violetPalette:'violet', accents:{}, columnOrder:[...columnKeys]});
  stored = '{"theme":"violet","violetPalette":"pink"}';
  assert.equal(readDisplayPreferences().theme, 'violet');
  assert.equal(readDisplayPreferences().violetPalette, 'pink');
  stored = '{"theme":"violet","violetPalette":"constructor"}';
  assert.equal(readDisplayPreferences().violetPalette, 'violet');
  stored = '{"theme":';
  assert.deepEqual(readDisplayPreferences(), {sputnikPalette:'paper', theme:'sputnik', layout:'table', violetPalette:'violet', accents:{}, columnOrder:[...columnKeys]});
});

test('pickup and delivery sort by the earliest valid window and put missing dates last in both directions', () => {
  const records = [
    ['A', ['12.11.2026 09:00'], ['15.11.2026 9:00', '13.11.2026 18:00']],
    ['B', ['14.11.2026'], ['13.11.2026 8:30–11:00']],
    ['C', ['32.11.2026'], ['Без даты']],
    ['D', ['11.11.2026'], ['13.11–14.11.2026 до 23:00']],
    ['E', ['2026-11-12T10:00'], ['2026-11-13T12:15']],
  ].map(([number, pickups, deliveries]) => ({
    ...makeOrder(number, '2026-11-01', {}),
    points:[...pickups.map(schedule => ({kind:'Погрузка', schedule, address:''})),
      ...deliveries.map(schedule => ({kind:'Выгрузка', schedule, address:''}))],
  }));
  const numbers = (sort, ascending) => selectOrders(records, {...query, sort, ascending}).map(order => order.number);
  assert.deepEqual(numbers('delivery', true), ['D', 'B', 'E', 'A', 'C']);
  assert.deepEqual(numbers('delivery', false), ['A', 'E', 'B', 'D', 'C']);
  assert.deepEqual(numbers('pickup', true), ['D', 'A', 'E', 'B', 'C']);
});


test('sort dates use the explicitly stated destination year, not the order year', () => {
  const records = [
    ['next-year', '13.11–14.11.2027'],
    ['this-year', '13.12.2026'],
    ['new-year', '31.12–01.01.2027'],
    ['invalid', '31.04.2027'],
  ].map(([number, schedule]) => ({
    ...makeOrder(number, '2026-11-01', {}),
    points: [{kind: 'Выгрузка', address: 'Тест', schedule}],
  }));
  assert.deepEqual(
    selectOrders(records, {...query, sort: 'delivery', ascending: true}).map(o => o.number),
    ['this-year', 'new-year', 'next-year', 'invalid'],
  );
});

test('погрузки сегодня включают даты ISO, совпадающие с сортировкой по окну', () => {
  const records = [
    ['iso-today', '2026-11-13T09:30'],
    ['iso-tomorrow', '2026-11-14T09:30'],
    ['pdf-today', '13.11.2026 08:00'],
  ].map(([number, schedule]) => ({
    ...makeOrder(number, '2026-11-01', {}),
    points:[{kind:'Погрузка', address:'Тест', schedule}],
  }));
  assert.deepEqual(selectOrders(records, {...query, view:'pickup', sort:'pickup', ascending:true})
    .map(record => record.number), ['pdf-today', 'iso-today']);
});

test('table column preference rejects duplicates and unknown keys',()=>{
  assert.deepEqual(safeColumnOrder(undefined),columnKeys);
  assert.deepEqual(safeColumnOrder(['number','number']),columnKeys);
  assert.deepEqual(safeColumnOrder([...columnKeys.slice(1),'nonexistent']),columnKeys);
  const reverse=[...columnKeys].reverse();
  assert.deepEqual(safeColumnOrder(reverse),reverse);
});
