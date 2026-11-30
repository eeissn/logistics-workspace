import { monthReport, orderMargin } from './domain.mjs';

// Plain TSV for two Excel columns. Protect identifiers from formula execution
// and retain leading zeroes; unknown financial values stay empty, not zero.
export function monthlyMarginTsv(orders, month) {
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(month)) return '';
  return monthReport(orders, month).rows.map(order => {
    const number = "'" + String(order.number).replace(/[\x00-\x1f\x7f]/g, ' ');
    const margin = orderMargin(order);
    const amount = Number.isFinite(margin) ? margin.toFixed(2).replace('.', ',') : '';
    return number + '\t' + amount;
  }).join('\r\n');
}
