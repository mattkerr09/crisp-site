"""Run each shipped inline script against the Python snapshot at every ordered instant pair."""
import json
import re
import subprocess

import offer
from test_offer import INSTANTS

PROBE = r"""
const vm=require('node:vm'), assert=require('node:assert/strict');
const {pages, edges, selector}=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
for(const {name, samples, script} of pages){
  const code=new vm.Script(script,{filename:name});
  for(const a of samples){
    const guard=new vm.Script(a.guard);
    for(const b of samples){
      let t=b.t, timer, delay, note;
      const listeners={}, stale=new Set();
      const nodes=a.nodes.map(([textContent,hidden,bar])=>({textContent,hidden,bar,
        hasAttribute:key=>key==='data-sale-bar'&&bar,
        set innerHTML(_){throw Error(name+' must use textContent')}}));
      const scripts=a.schema.map(textContent=>({type:"application/ld+json",textContent}));
      const document={scripts,
        documentElement:{classList:{add:k=>stale.add(k),remove:k=>stale.delete(k)}},
        querySelectorAll:q=>{assert.equal(q,selector);return nodes},
        querySelector:()=>null,
        createElement:tag=>({tag,setAttribute(k,v){this[k]=v}})
      };
      const context=vm.createContext({document, URL, Date:{now:()=>t},
        window:{addEventListener(k,f,capture){if(k==='click')assert.equal(capture,true);listeners[k]=f}},
        setTimeout(f,ms){timer=f;delay=ms;return 1},clearTimeout(){delay=timer=undefined}});
      guard.runInContext(context);
      assert.equal(stale.has('crisp-stale'),a.index!==b.index,name);
      code.runInContext(context);
      const verify=s=>{
        assert.deepEqual(nodes.map(n=>[n.textContent,n.hidden,n.bar]),s.nodes,name+' '+s.t);
        assert.deepEqual(scripts.map(el=>JSON.parse(el.textContent)),s.schema.map(v=>JSON.parse(v)),name+' JSON-LD '+s.t);
        assert(!stale.size);
        const edge=edges.find(e=>e>t);
        assert.equal(delay,edge?Math.min(2147483647,edge-t):undefined,name);
      };
      function click(stop){
        const buy={href:"https://crispvideo.app/buy/crisp?src=home-hero",insertAdjacentElement(pos,n){note=n}};
        let prevented=0, halted=0;
        listeners.click({target:{closest:q=>q==='a[href]'?buy:null},
          preventDefault(){prevented++},stopImmediatePropagation(){halted++}});
        assert.equal(prevented,+stop,name);
        assert.equal(halted,+stop,name);
        if(stop){
          assert.equal(note['aria-live'],'polite');
          assert.equal(note.textContent,'The price just changed to '+a.price+'. Press Buy again to confirm.');
        }
      }
      verify(b);click(false);
      t=a.t;listeners.pageshow();verify(a);
      const start=a.index?edges.filter(e=>samples.some(s=>s.t===e&&s.index===a.index))[0]:edges.at(-1);
      t=b.t;listeners.pageshow();t=start;listeners.pageshow();
      t+=14999;click(a.index!==b.index);
      click(false);
      t=b.t;listeners.pageshow();t=start;listeners.pageshow();t+=15000;click(false);
      t=b.t;listeners.pageshow();
      const next=edges.find(e=>e>t);
      if(next){
        while(t+delay<next){t+=delay;timer()}
        assert.equal(t+delay,next);
        t=next-1;timer();assert.equal(delay,1);verify(b);
        t=next;timer();verify(samples.find(s=>s.t===next));
      }
    }
  }
}
console.log(pages.length+' actual page scripts passed all instant pairs, timers, stale guards and click controls.');
"""


def main():
    pages = []
    times = sorted(set(map(offer.millis, INSTANTS)) | set(offer.edges()))
    for p in offer.files(offer.SITE):
        if p.suffix != '.html':
            continue
        src = p.read_text()
        if not offer.MARK.search(src):
            continue
        script, = re.findall('<script data-crisp-offer>(.*?)</script>', src, re.S)
        samples = []
        for t in times:
            html = offer.render_html(src, t)
            guard, = re.findall('<script data-crisp-offer-stale>(.*?)</script>', html, re.S)
            nodes = [(m[4], ' hidden' in m[2], m[3]=='sale-bar') for m in offer.MARK.finditer(html)]
            schema = [block.split('>', 1)[1].rsplit('<', 1)[0] for block in offer.LD.findall(html)]
            samples.append(dict(t=t, schema=schema, guard=guard, nodes=nodes, index=offer.index(t), price=offer.money(offer.amount(t))))
        pages.append(dict(name=str(p.relative_to(offer.SITE)), samples=samples, script=script))
    assert pages
    subprocess.run(['node', '-e', PROBE], input=json.dumps(dict(pages=pages, edges=offer.edges(), selector=offer.SELECTOR)),
                   text=True, check=True)


if __name__ == '__main__':
    main()
