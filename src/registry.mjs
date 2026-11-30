import { safeSputnikPalette } from './sputnik-palettes.mjs';
import { dateRange, etrnStatus, scheduledToday, tripStatus } from './domain.mjs';

export const columnKeys = ['number','date','customer','carrier','route',
  'pickup','delivery','etrn','trip','contacts'];
export const columnTitles = {
  number:'№ заявки',date:'Дата',customer:'Заказчик',carrier:'Перевозчик',
  route:'Маршрут',pickup:'Загрузка',delivery:'Выгрузка',
  etrn:'ЭТРН',trip:'Статус рейса',contacts:'Водитель / контакты',
};
export function safeColumnOrder(value) {
  return Array.isArray(value) && value.length === columnKeys.length &&
    new Set(value).size === columnKeys.length &&
    value.every(key=>columnKeys.includes(key)) ? value : [...columnKeys];
}
export const layoutLabels = {
  table: 'Таблица',
  compact: 'Компактный список',
  kanban: 'Канбан',
  split: 'Список + детали',
};
export const themeLabels = {sputnik: 'Sputnik', violet: 'Violet', sand: 'Sand', graphite:'Graphite'};
export const violetPalettes = {
  violet: 'Фиолетовая',
  gray: 'Серая',
  graphite: 'Графитовая',
  yellow: 'Жёлтая',
  blue: 'Голубая',
  pink: 'Розовая',
  red: 'Красная',
};
export const defaultAccents = {sputnik:'#3a4fd1', violet:'#6035c6', sand:'#252525', graphite:'#32445b'};
export const statusColors = {new:'#9695a8', signed:'#e3ad39', loaded:'#7544da', unloaded:'#369658', failed:'#cd575a'};
export const validAccent = value => typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value);
export const displayKey = import.meta.env?.VITE_EXCEL_LAB === 'true'
  ? 'logistics-workspace:excel-lab:display:v1'
  : import.meta.env?.VITE_UX_PREVIEW === 'true'
    ? 'logistics-workspace:ux-preview:display:v1' : 'logistics-workspace:display:v1';

export function readDisplayPreferences() {
  try {
    const saved = JSON.parse(globalThis.localStorage.getItem(displayKey));
    return {
      sputnikPalette: safeSputnikPalette(saved?.sputnikPalette),
      theme: Object.hasOwn(themeLabels, saved?.theme) ? saved.theme : 'sputnik',
      layout: Object.hasOwn(layoutLabels, saved?.layout) ? saved.layout : saved?.theme === 'sand' ? 'split' : 'table',
      columnOrder:safeColumnOrder(saved?.columnOrder),
      violetPalette: Object.hasOwn(violetPalettes, saved?.violetPalette) ? saved.violetPalette : 'violet',
      accents: Object.fromEntries(Object.keys(themeLabels)
        .filter(theme => validAccent(saved?.accents?.[theme]))
        .map(theme => [theme, saved.accents[theme]])),
    };
  } catch {
    return {sputnikPalette:'paper', theme:'sputnik', layout:'table', violetPalette:'violet', accents:{}, columnOrder:[...columnKeys]};
  }
}

export function readStatusColors() {
  try {
    const saved = JSON.parse(globalThis.localStorage.getItem(displayKey))?.statusColors;
    return Object.fromEntries(Object.keys(statusColors).filter(stage => validAccent(saved?.[stage]))
      .map(stage => [stage, saved[stage]]));
  } catch {
    return {};
  }
}

export function readThemeLayouts() {
  try {
    const saved = JSON.parse(globalThis.localStorage.getItem(displayKey))?.themeLayouts;
    return Object.fromEntries(Object.keys(themeLabels).filter(theme => Object.hasOwn(layoutLabels, saved?.[theme]))
      .map(theme => [theme, saved[theme]]));
  } catch {
    return {};
  }
}

export const pendingEtrn = order => ['К созданию', 'Заказ-заявка создана', 'В работе'].includes(etrnStatus(order.etrn));

export function routeText(order) {
  if (order.route?.trim()) return order.route;
  const places = order.points.map(point => point.address.split(' · ').at(-1).split(',')[0].replace(/\s+(?:д|г|п)\.$/u,'').trim());
  return [...new Set(places.filter(Boolean))].join(' → ');
}

const scheduleKinds = {pickup:'Погрузка', delivery:'Выгрузка'};

function windowStart(order, kind) {
  const starts = [];
  for (const point of order.points) {
    if (point.kind !== kind) continue;
    const schedule = point.schedule || '';
    const [first, next] = schedule.matchAll(/\b(?:\d{4}-\d{2}-\d{2}(?=\b|T)|\d{1,2}\.\d{1,2}(?:\.\d{4})?\b)/g);
    if (!first) continue;
    const date = first[0].includes('-') ? first[0] : dateRange(schedule.slice(first.index), order.date)[0];
    if (!date) continue;
    const instant = new Date(date);
    if (!Number.isFinite(instant.valueOf()) || instant.toISOString().slice(0, 10) !== date) continue;
    const opening = schedule.slice(first.index + first[0].length, next?.index);
    const time = opening.match(/(?:^|[^\d])([01]?\d|2[0-3]):([0-5]\d)\b/);
    starts.push(time ? date + 'T' + time[1].padStart(2,'0') + ':' + time[2] : date);
  }
  return starts.sort()[0] ?? '';
}

const sorts = {
  date: order => order.date || '',
  number: order => order.number,
  customer: order => order.customer || '',
  carrier: order => order.carrier || '',
  route: routeText,
  trip: tripStatus,
  etrn: order => etrnStatus(order.etrn),
};
const collator = new Intl.Collator('ru', {numeric:true});

export function matchesTripView(order, view, today) {
  const stage = tripStatus(order);
  switch (view) {
    case 'not-unloaded': return stage !== 'unloaded' && stage !== 'failed';
    case 'planned': return stage === 'new' || stage === 'signed';
    case 'loaded': return stage === 'loaded';
    case 'completed': return stage === 'unloaded';
    case 'failed': return stage === 'failed';
    default: return !scheduleKinds[view] || scheduledToday(order, scheduleKinds[view], today);
  }
}

export const defaultRegistrySort = Object.freeze({sort:'date', ascending:false});

export function selectOrders(orders, {query='', filter, view='all', today, sort='date', ascending=false, from, to} = {}) {
  const search = query.trim().toLocaleLowerCase('ru');
  const scheduleKind = scheduleKinds[sort];
  const key = scheduleKind ? order => windowStart(order, scheduleKind) : sorts[sort];
  return orders.filter(order => {
    const text = [order.number, order.customer, order.carrier, order.driver, order.vehicle, order.etrn?.number,
      routeText(order), ...order.points.map(point => point.address)].join(' ').toLocaleLowerCase('ru');
    return text.includes(search)
      && matchesTripView(order, view, today)
      && (!(from || to) || (order.date && (!from || order.date >= from) && (!to || order.date <= to)))
      && (!filter || (filter === 'pending' ? pendingEtrn(order) : etrnStatus(order.etrn) === filter));
  }).map(order => ({order, value:key(order)})).sort((a, b) => {
    if (scheduleKind && Boolean(a.value) !== Boolean(b.value)) return a.value ? -1 : 1;
    return (ascending ? 1 : -1) * collator.compare(a.value, b.value)
      || collator.compare(b.order.date || '', a.order.date || '')
      || collator.compare(b.order.number, a.order.number);
  }).map(({order}) => order);
}
