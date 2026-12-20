"""Replay 66af6c32 section 1 with the shipped scripts. No browser or provider."""
import json
import re
import subprocess
import unittest

import offer
import test_price_boundaries_1220 as boundary

# Both Dodo windows, including the start before the verdict's three future edges.
EDGES = ["2026-12-06T08:16:44Z", "2026-12-25T04:59:59Z",
         "2027-01-01T05:00:00Z", "2027-02-01T04:59:59Z"]

SETUP = r"""
const apps=["docket","outlier"];
const amounts=["$29.25","$19.50","$29.25","$26.13","$29.25"];
async function fixture(at,reverse,blocked=false,price=29.25){
  const s=load(pages.ty,at-1,false,true,blocked);
  const mount=new Element({hidden:""}), rows={};
  for(const app of apps){
    const row=rows[app]=new Element({"data-xsell-app":app});
    row.append(s.nodes.find(n=>n.getAttribute("data-product")===app),
               new Element(pages.ty.links.find(a=>a.href.includes("/buy/"+app))));
  }
  mount.previousElementSibling={children:Object.values(rows)};
  s.ctx.document.querySelector=q=>q==="[data-owner-offer]"?mount:null;
  s.ctx.performance={now:()=>0};
  s.ctx.__crispReturn={payment_id:"fixture",status:"succeeded"};
  const offers=apps.map(app=>({app,price_usd:typeof price==="number"?price:price[app],
    buy_url:"https://kerr-affiliate-hub.kerrco.workers.dev/owner/go?payment_id=fixture&app="+app}));
  if(reverse)offers.reverse();
  let calls=0;
  s.ctx.fetch=async()=>{calls++;return {status:200,json:async()=>({
    code:"OWNABCDEFGHJ",expires:"2027-03-01",offers
  })}};
  await vm.runInContext(owner,s.ctx);
  function visible(app){
    const row=rows[app];
    const owners=mount.hidden?[]:mount.children.filter(n=>!n.hidden&&
      n.children[0]?.getAttribute("data-track")==="ty-crisp-owner-"+app);
    assert.equal(owners.length+Number(!row.hidden),1,app+" visible winners");
    const link=owners.length?owners[0].children[0]:row.children[1];
    link.href=link.getAttribute("href");
    return {link,price:(owners[0]||row.children[0]).textContent.match(/\$[\d.]+/)?.[0]};
  }
  function verify(amount,label){
    assert.equal(calls,1);
    for(const app of apps){
      const {link,price}=visible(app);
      check(price===amount&&link.href.includes(amount==="$29.25"||amount==="$12"?"/owner/go?":"/buy/"+app),
            label+" "+app+" expected "+amount+" got "+price);
    }
  }
  return Object.assign(s,{visible,verify,offers,mount});
}
function drain(s,reverse=false,after=()=>{}){
  const tasks=[...s.timeouts].filter(([,v])=>v.d===1);
  assert.ok(tasks.length);
  if(reverse)tasks.reverse();
  for(const [id,v] of tasks)if(s.timeouts.delete(id)){v.f();after(v.f.name)}
}
function finish(s,first){
  s.finish(first);
  s.finish(first==="timer"?"callback":"timer");
}
"""

ROWS = r"""
for(const [i,at] of edges.entries())for(const reverse of [false,true]){
  for(const event of ["timer","resume","pageshow","visibilitychange"]){
    const s=await fixture(at,reverse);
    s.verify(amounts[i],"before "+i);
    s.set(at+(event==="timer"?0:600001));
    if(event==="timer")drain(s);else s.fire(event);
    s.verify(amounts[i+1],event+" edge "+i);
  }
}
const s=await fixture(edges[0],true);
for(const [i,at] of edges.entries()){
  s.set(at);s.fire("pageshow");s.verify(amounts[i+1],"same tab "+i);
}
"""

PRESS = r"""
for(const [i,at] of edges.entries())for(const app of apps)for(const key of [false,true])
for(const blocked of [false,true])for(const reverse of [false,true]){
  const s=await fixture(at,reverse,blocked), a=s.visible(app).link;
  const down=key?"keydown":"pointerdown";
  const click=link=>s.fire("click",link,false,false,key?-1:17,key?0:1);
  s.fire(down,a);s.set(at);
  if(key)s.fire("pageshow");else s.fire("pointerup",a);
  click(a);
  const b=s.visible(app).link;
  const notice=[b.note,s.mount.note].find(n=>n&&!n.hidden);
  check(!s.nav.length&&!s.events.length&&notice?.textContent.includes(amounts[i+1]),
        "crossed press "+i+" "+app+" key="+key+" blocked="+blocked);
  if(s.events.length||s.nav.length)continue;
  s.fire(down,b);click(b);
  if(!blocked)finish(s,"callback");
  check(s.nav.length===1&&s.nav[0]===b.href,"visible retry "+i);
}
"""

PENDING = r"""
for(const [i,at] of edges.entries())for(const app of apps)for(const reverse of [false,true])
for(const first of ["callback","timer"])for(const yes of [false,true]){
  const s=await fixture(at,reverse), a=s.visible(app).link, prompts=[];
  s.ctx.confirm=m=>{prompts.push(m);return yes};
  s.fire("pointerdown",a);s.fire("pointerup",a);s.fire("click",a);
  assert.equal(s.nav.length,0);
  s.set(at+599);
  if(first==="timer")drain(s);
  finish(s,first);
  const target=s.offers.find(o=>o.app===app).buy_url;
  check(prompts.length===1&&prompts[0].includes(amounts[i+1])&&
        s.nav.length===Number(yes)&&(!yes||s.nav[0]===target),
        "pending "+i+" "+app+" "+first+" "+yes+" "+prompts+" nav="+s.nav);
}
const s=await fixture(edges[2],true), a=s.visible("outlier").link, prompts=[];
s.ctx.confirm=m=>{prompts.push(m);s.set(edges[3]);return prompts.length===1};
s.fire("click",a);s.set(edges[2]);finish(s,"callback");
assert.equal(prompts.length,2);
assert.ok(prompts[0].includes("$26.13")&&prompts[1].includes("$29.25"));
assert.deepEqual(s.nav,[]);
"""

MIXED = r"""
for(const [i,at] of edges.entries())for(const reverse of [false,true]){
  const s=await fixture(at,reverse,false,{docket:12,outlier:29.25});
  const a=s.visible("docket").link;
  s.fire("keydown",a);
  const replace=s.mount.replaceChildren.bind(s.mount);
  s.mount.replaceChildren=(...nodes)=>{
    check(!s.mount.children.includes(a.parentNode),"detached unchanged focused link "+i);
    replace(...nodes);
  };
  s.set(at);drain(s);
  check(s.visible("docket").link===a&&a.parentNode.parentNode===s.mount,"lost unchanged link "+i);
  const shown=s.mount.children.slice(1,-1).filter(row=>!row.hidden);
  const order=s.offers.filter(o=>o.app==="docket"||amounts[i+1]==="$29.25");
  assert.deepEqual(shown.map(row=>row.children[0].getAttribute("href")),order.map(o=>o.buy_url));
  assert.equal(s.visible("outlier").price,amounts[i+1]);
  s.fire("click",a,false,false,-1,0);finish(s,"timer");
  assert.deepEqual(s.nav,[a.href]);
}
"""

UNCHANGED = r"""
for(const [i,at] of edges.entries())for(const app of apps)for(const first of ["callback","timer"]){
  const s=await fixture(at,false,false,12), a=s.visible(app).link;
  s.ctx.confirm=()=>assert.fail("unchanged owner");
  s.fire("pointerdown",a);s.set(at);drain(s);s.verify("$12","unchanged");
  s.fire("pointerup",a);s.fire("click",a);finish(s,first);
  assert.deepEqual(s.nav,[a.href]);
}
"""

BANNER = r"""
const hero=["$19","$9.50","$19","$12.73","$19"];
for(const [i,at] of edges.entries())for(const compact of [false,true])for(const reverse of [false,true]){
  const s=load(fresh,at-1,compact);
  vm.runInContext(bars.current,s.ctx);
  s.fire("DOMContentLoaded");
  function verify(slot,label){
    const text=s.nodes.find(n=>n.hasAttribute("data-launch-price")).textContent;
    const bar=s.body.querySelector(".kc-sale")?.children[0].textContent;
    check(text.includes(hero[slot])&&(slot%2?bar?.includes(hero[slot]):!bar),
          label+" edge "+i+" hero "+text+" banner "+bar);
  }
  verify(i,"initial");
  s.set(at);
  drain(s,reverse,name=>verify(i+1,"after "+name));
  verify(i+1,"settled");
}
"""


class Astra1143(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        site = offer.SITE
        ty = (site / "thank-you/index.html").read_text()
        owner, = [s for s in re.findall(r"<script>(.*?)</script>", ty, re.S) if "[data-owner-offer]" in s]
        cls.payload = json.dumps(dict(pages=dict(ty=boundary.controls(ty)), owner=owner,
                                      fresh=boundary.controls((site / "index.html").read_text()),
                                      bars=dict(current=(site / "sale-bar.js").read_text()),
                                      track=(site / "track.js").read_text(),
                                      edges=[offer.millis(boundary.sale_clock.parse(t)) for t in EDGES]))

    def replay(self, script):
        code = boundary.VM + SETUP + "(async()=>{\n" + script + """
          console.log({tested,errors});
          assert.equal(errors,0);
        })().catch(e=>{console.error(e);process.exitCode=1});
        """
        result = subprocess.run(["node", "-e", code], input=self.payload, text=True)
        self.assertEqual(result.returncode, 0)

    def test_visible_rows(self):
        self.replay(ROWS)

    def test_crossed_press(self):
        self.replay(PRESS)

    def test_pending_redirect(self):
        self.replay(PENDING)

    def test_unchanged_owner(self):
        self.replay(UNCHANGED)

    def test_mixed_owner(self):
        self.replay(MIXED)

    def test_banner_after_each_task(self):
        self.replay(BANNER)


if __name__ == "__main__":
    unittest.main()
