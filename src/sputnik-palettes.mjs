// Colour systems share the Sputnik layout. These values come from the owner's
// ten swatches; dark ink and readable foregrounds are chosen per surface.
export const sputnikPalettes = {
  paper: {name:'Paper',canvas:'#F3F1EC',surface:'#EDEBE6',paper:'#FFFFFF',ink:'#1F1E1C',muted:'#54524E',accent:'#1F1E1C',text:'#FFFFFF'},
  stone: {name:'Stone',canvas:'#EFEBE2',surface:'#DAD6CD',paper:'#FBF6ED',ink:'#27241D',muted:'#56524B',accent:'#89867E',text:'#000000'},
  slate: {name:'Slate',canvas:'#E7EBF3',surface:'#D3D8E0',paper:'#F3F7FE',ink:'#21242A',muted:'#4F5359',accent:'#6B6F76',text:'#FFFFFF'},
  graphite: {name:'Graphite',canvas:'#1F1E1C',surface:'#3B3A38',paper:'#252420',ink:'#F8F7F4',muted:'#BFBDBB',accent:'#C7C2B7',text:'#1F1E1C'},
  indigo: {name:'Indigo',canvas:'#F2F2F4',surface:'#E4E5E9',paper:'#FCFCFD',ink:'#282A30',muted:'#595D66',accent:'#5B657D',text:'#FFFFFF'},
  sky: {name:'Sky',canvas:'#F0F2F3',surface:'#E2E7E9',paper:'#FCFDFD',ink:'#293136',muted:'#56636B',accent:'#586F7D',text:'#FFFFFF'},
  coral: {name:'Coral',canvas:'#F5F1EE',surface:'#EAE1DB',paper:'#FEFCFA',ink:'#342E2B',muted:'#6A5C55',accent:'#8B665A',text:'#FFFFFF'},
  amber: {name:'Amber',canvas:'#F4F1EA',surface:'#E8E2D4',paper:'#FEFDF9',ink:'#332F25',muted:'#655D4C',accent:'#7B6B45',text:'#FFFFFF'},
  sage: {name:'Sage',canvas:'#EBFDE8',surface:'#DEF2DB',paper:'#FFFFFF',ink:'#1A2818',muted:'#445941',accent:'#6E8A6A',text:'#000000'},
  crimson: {name:'Crimson',canvas:'#F4F0F0',surface:'#E9E0E1',paper:'#FEFCFC',ink:'#352E2F',muted:'#6A5B5D',accent:'#875E63',text:'#FFFFFF'},
};
export const safeSputnikPalette = value => Object.hasOwn(sputnikPalettes,value) ? value : 'paper';

function mix(a,b,weight) {
  const channels=hex=>hex.slice(1).match(/../g).map(c=>parseInt(c,16));
  const first=channels(a),second=channels(b);
  return '#'+first.map((v,i)=>Math.round(v*(1-weight)+second[i]*weight).toString(16).padStart(2,'0')).join('');
}
export function sputnikPaletteTokens(name) {
  const p=sputnikPalettes[safeSputnikPalette(name)];
  const dark=name==='graphite';
  return {canvas:p.canvas,surface:p.surface,paper:p.paper,ink:p.ink,muted:p.muted,
    line:p.surface,'control-line':'#89867E','nav-surface':p.surface,
    'nav-active':dark?'#45433E':mix(p.paper,p.accent,.10),
    hover:dark?'#343330':mix(p.paper,p.surface,.65),
    'row-focus':dark?'#3B3935':mix(p.paper,p.accent,.08),
    'selection-bg':dark?'#555148':'#DAD6CD','selection-ink':p.ink,
    'theme-accent':p.accent,'theme-outline':dark?p.accent:p.muted,'palette-accent-text':p.text,
    'palette-accent-hover':mix(p.accent,p.ink,.12),
    'success-ink':dark?'#C0D6B8':'#355731','success-surface':dark?'#303E2D':'#EDF3EA',
    'warning-ink':dark?'#E8D2A4':'#6B4C1C','warning-surface':dark?'#413A2B':'#F6F0E5',
    'info-ink':dark?'#C2D2DD':'#3B596B','info-surface':dark?'#2D3941':'#EDF1F4',
    'danger-ink':dark?'#EDB9B5':'#8A3735','danger-surface':dark?'#442E2E':'#F8EEED',
    'schedule-ink':p.ink,'progress-track':dark?'#625F58':'#B5B4B0'};
}
const tokens=Object.keys(sputnikPaletteTokens('paper'));
export function applySputnikPalette(root, name, enabled) {
  if (!root) return;
  for (const token of tokens) root.style.removeProperty('--'+token);
  root.style.removeProperty('color-scheme');
  if (!enabled) { delete root.dataset.sputnikPalette; return; }
  root.dataset.sputnikPalette=safeSputnikPalette(name);
  root.style.setProperty('color-scheme',name==='graphite'?'dark':'light');
  for (const [key,value] of Object.entries(sputnikPaletteTokens(name))) root.style.setProperty('--'+key,value);
}
