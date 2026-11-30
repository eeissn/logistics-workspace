"""Exercise selectable Sputnik palettes against a local synthetic preview only."""
import argparse
import json
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from demo.practicum import ACCOUNTS


def run(origin,folder):
 assert urlsplit(origin).hostname=='127.0.0.1' and urlsplit(origin).scheme=='https'
 measurements=[]
 names=['paper','stone','slate','graphite','indigo','sky','coral','amber','sage','crimson']
 with sync_playwright() as p:
  for engine,mobile in ((p.chromium,False),(p.webkit,True)):
   with closing(engine.launch()) as browser:
    context=browser.new_context(ignore_https_errors=True,reduced_motion='reduce',viewport={'width':393,'height':852} if mobile else {'width':1440,'height':960},**({'is_mobile':True,'has_touch':True} if mobile else {}))
    try:
     page=context.new_page();page.goto(origin,wait_until='domcontentloaded')
     page.locator('#sign-in-form [name="email"]').fill(ACCOUNTS[0][0]);page.locator('#sign-in-form [name="password"]').fill(ACCOUNTS[0][1]);page.locator('#sign-in-form [type="submit"]').click()
     expect(page.locator('#sync-status')).to_have_text('Сохранено')
     page.locator('#layout').select_option('compact')
     if mobile:page.locator('#workspace-menu > summary').click()
     page.locator('#settings').click()
     expect(page.locator('#theme-preview button')).to_have_count(10)
     expect(page.locator('#sputnik-palette option')).to_have_count(10)
     for name in names:
      page.locator('#sputnik-palette').select_option(name)
      expect(page.locator('html')).to_have_attribute('data-theme','sputnik')
      expect(page.locator('html')).to_have_attribute('data-sputnik-palette',name)
      expect(page.locator('#layout')).to_have_value('compact')
      assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
      page.locator('#settings-dialog [data-close]').first.click()
      for layout in ('table','compact','kanban','split'):
       page.locator('#layout').select_option(layout)
       expect(page.locator('#table')).to_contain_text('DEMO-001')
       assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
      page.locator('#layout').select_option('table')
      row=page.locator('#table .order').first
      def measured():
       return row.evaluate(r"""row => {
         const parse=c=>c.match(/[\d.]+/g).slice(0,3).map(Number);
         const lum=c=>parse(c).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0);
         const ratio=(a,b)=>(Math.max(lum(a),lum(b))+.05)/(Math.min(lum(a),lum(b))+.05);
         const background=el=>{while(el){const c=getComputedStyle(el).backgroundColor;if(c!=='rgba(0, 0, 0, 0)'&&c!=='transparent')return c;el=el.parentElement;}return 'rgb(255,255,255)'};
         return [...row.querySelectorAll('*')].filter(el=>el.getClientRects().length&&[...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim())).map(el=>({text:el.textContent,ratio:ratio(getComputedStyle(el).color,background(el))}));
       }""")
      for state in ('normal','hover','focus'):
       if state=='hover':row.hover()
       if state=='focus':row.locator('.order-link').focus()
       readings=measured()
       measurements.append({'engine':engine.name,'palette':name,'state':state,'minimum':min(item['ratio'] for item in readings)})
       failures=[item for item in readings if item['ratio']<4.5]
       assert not failures,(name,state,failures)
      if name=='graphite':
       selection=row.locator('.order-link').evaluate("el=>{const s=getComputedStyle(el,'::selection');return [s.color,s.backgroundColor]}")
       assert selection==['rgb(248, 247, 244)','rgb(85, 81, 72)'],selection
      if name in ('graphite','indigo','coral','amber','crimson'):
       row.hover()
       folder.mkdir(parents=True,exist_ok=True);page.screenshot(path=folder/f'{engine.name}-{name}-registry.png')
      if mobile and not page.locator('#settings').is_visible():page.locator('#workspace-menu > summary').click()
      page.locator('#settings').click()
      page.locator('#layout').select_option('compact')
      if name in ('graphite','coral'):
       folder.mkdir(parents=True,exist_ok=True);page.screenshot(path=folder/f'{engine.name}-{name}.png')
     page.locator('[data-palette="sky"]').click()
     expect(page.locator('#sputnik-palette')).to_have_value('sky')
     page.reload(wait_until='domcontentloaded')
     expect(page.locator('html')).to_have_attribute('data-sputnik-palette','sky')
     expect(page.locator('#layout')).to_have_value('compact')
     print(f'{engine.name}: ten palettes, swatches/dropdown, reload persistence and unchanged layout PASS',flush=True)
    finally:context.close()

 folder.mkdir(parents=True,exist_ok=True)
 (folder/'contrast-measurements.json').write_text(json.dumps(measurements,indent=2),encoding='utf-8')

if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('--origin',default='https://127.0.0.1:8445');parser.add_argument('--screenshots',type=Path,required=True)
 args=parser.parse_args();run(args.origin,args.screenshots)
