// Colour systems share the Sputnik layout. These values come from the owner's
// ten swatches; dark ink and readable foregrounds are chosen per surface.
export const sputnikPalettes = {
  paper: {name:'Paper',canvas:'#F3F1EC',surface:'#EDEBE6',paper:'#FFFFFF',ink:'#1F1E1C',muted:'#54524E',accent:'#1F1E1C',text:'#FFFFFF'},
  stone: {name:'Stone',canvas:'#EFEBE2',surface:'#DAD6CD',paper:'#FBF6ED',ink:'#27241D',muted:'#56524B',accent:'#89867E',text:'#000000'},
  slate: {name:'Slate',canvas:'#E7EBF3',surface:'#D3D8E0',paper:'#F3F7FE',ink:'#21242A',muted:'#4F5359',accent:'#6B6F76',text:'#FFFFFF'},
  graphite: {name:'Graphite',canvas:'#1F1E1C',surface:'#3B3A38',paper:'#252420',ink:'#F8F7F4',muted:'#BFBDBB',accent:'#F3F1EC',text:'#1F1E1C'},
  indigo: {name:'Indigo',canvas:'#F4F7FF',surface:'#E4EBFE',paper:'#FFFFFF',ink:'#10175F',muted:'#3245AC',accent:'#3A4FD1',text:'#FFFFFF'},
  sky: {name:'Sky',canvas:'#F0F8FE',surface:'#DBEEFE',paper:'#FFFFFF',ink:'#01263F',muted:'#1E5780',accent:'#4C93C9',text:'#000000'},
  coral: {name:'Coral',canvas:'#FFF4F1',surface:'#FFE4DE',paper:'#FFFFFF',ink:'#470A01',muted:'#8D2E1A',accent:'#E2664B',text:'#000000'},
  amber: {name:'Amber',canvas:'#FFF5E8',surface:'#FFEC7C',paper:'#FFFFFF',ink:'#332001',muted:'#6F4A03',accent:'#E0A23A',text:'#000000'},
  sage: {name:'Sage',canvas:'#EBFDE8',surface:'#DEF2DB',paper:'#FFFFFF',ink:'#1A2818',muted:'#445941',accent:'#6E8A6A',text:'#000000'},
  crimson: {name:'Crimson',canvas:'#FEF4F3',surface:'#FFE4E1',paper:'#FFFFFF',ink:'#4A0107',muted:'#912727',accent:'#C23B3B',text:'#FFFFFF'},
};
export const safeSputnikPalette = value => Object.hasOwn(sputnikPalettes,value) ? value : 'paper';
const tokens = ['canvas','surface','paper','ink','muted','line','control-line','nav-surface','nav-active','theme-accent','theme-outline','palette-accent-text','palette-accent-hover','success-ink','warning-ink','info-ink','danger-ink'];
export function applySputnikPalette(root, name, enabled) {
  if (!root) return;
  for (const token of tokens) root.style.removeProperty('--'+token);
  if (!enabled) { delete root.dataset.sputnikPalette; return; }
  const p=sputnikPalettes[safeSputnikPalette(name)];
  root.dataset.sputnikPalette=safeSputnikPalette(name);
  const values={canvas:p.canvas,surface:p.surface,paper:p.paper,ink:p.ink,muted:p.muted,
    line:p.surface,'control-line':'#89867E','nav-surface':p.surface,'nav-active':p.surface,
    'theme-accent':p.accent,'theme-outline':p.accent,'palette-accent-text':p.text,
    'palette-accent-hover':`color-mix(in srgb, ${p.accent} 88%, ${p.ink})`};
  if(name==='graphite') Object.assign(values,{'success-ink':'#AECB9C','warning-ink':'#E0A23A','info-ink':'#8EC4F1','danger-ink':'#FFA099'});
  for (const [key,value] of Object.entries(values)) root.style.setProperty('--'+key,value);
}
