"""Replay 66af6c32 and b04320d5 section 1 with shipped scripts. No browser or provider."""
import json
import re
import subprocess
import unittest

import offer
import test_price_boundaries_1220 as boundary

# Both Dodo windows, including the start before the verdict's three future edges.
EDGES = ["2026-12-06T08:16:44Z", "2026-12-25T04:59:59Z",
         "2026-12-25T05:00:00Z", "2027-02-01T04:59:59Z"]

SETUP = r"""
const apps=["docket","outlier"];
const amounts=["$29.25","$19.50","$29.25","$26.13","$29.25"];
async function fixture(at,reverse,blocked=false,price=29.25,expiry={expires_at:"2027-03-01T04:59:00.000Z"},quotedByHub=false){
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
  // Hub 03d9cdbe6e sends q on priced links. Also exercise bare URLs below.
  if(quotedByHub){
    for(const o of offers)if(o.price_usd!==null)o.buy_url+="&q="+Math.round(o.price_usd*100);
  }
  if(reverse)offers.reverse();
  let calls=0;
  s.ctx.fetch=async()=>{calls++;return {status:200,json:async()=>({
    code:"OWNABCDEFGHJ",expires:"2027-03-01",...expiry,offers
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
    // New Year starts one second after HOLIDAY ends: a late wake lands in it.
    const late=event==="timer"?0:600001;
    for(const offset of i===1&&late?[500,late]:[late]){
      const s=await fixture(at,reverse);
      s.verify(amounts[i],"before "+i);
      s.set(at+offset);
      if(event==="timer")drain(s);else s.fire(event);
      s.verify(amounts[i===1&&offset===600001?i+2:i+1],event+" edge "+i+" +"+offset);
    }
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
  // 1193 checks q against the owner's current checkout (including a public sale).
  const target=s.offers.find(o=>o.app===app).buy_url+"&q="+[1950,2925,2613,2925][i];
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
  assert.deepEqual(shown.map(row=>row.children[0].getAttribute("href")),order.map(o=>o.buy_url+"&q="+Math.round(o.price_usd*100)));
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

# b04320d5:CHECK-VERDICT.md section 1. The long-running timer crosses both
# NEWYEAR edges. The hub stores milliseconds, independent of the UTC date.
EXPIRY = r"""
const end=Date.parse("2027-03-02T04:59:00.000Z");
const exact={expires:"2027-03-02",expires_at:new Date(end).toISOString()};
// In the one-second gap after HOLIDAY, so both NEWYEAR edges are still ahead.
const issued=edges[1]+500;
function ownerTab(reverse,blocked=false,at=end-1,expiry=exact){
  return fixture(at+1,reverse,blocked,29.25,expiry,true);
}
function quoted(href,app,cents){
  const u=new URL(href);
  assert.equal(u.origin,"https://kerr-affiliate-hub.kerrco.workers.dev");
  assert.deepEqual(u.searchParams.getAll("q"),[String(cents)]);
  if(cents===2925){
    assert.equal(u.pathname,"/owner/go");
    assert.equal(u.searchParams.get("payment_id"),"fixture");
    assert.equal(u.searchParams.get("app"),app);
  }else{
    assert.equal(u.pathname,"/buy/"+app);
    assert.equal(u.searchParams.has("payment_id"),false);
    assert.equal(u.searchParams.get("src"),"ty-owner-miss");
  }
}
"""

EXPIRY_ROWS = r"""
for(const reverse of [true,false]){
  const s=await ownerTab(reverse,false,issued);
  s.verify("$29.25","issued");
  for(const i of [2,3]){
    s.set(edges[i]);s.fire("pageshow");s.verify(amounts[i+1],"same tab "+i);
  }
  s.set(end-1);s.fire("visibilitychange");s.verify("$29.25","last ms");
  s.set(end);s.tick();s.verify("$39","expiry timer");
  // Also let the full 60 days run without a wake, including timer clamping.
  const open=await ownerTab(reverse,false,issued);
  let now=issued;
  for(const edge of [edges[2],edges[3],end]){
    while(now<edge){
      assert.equal(open.timeouts.size,1);
      const [[id,{d,f}]]=open.timeouts;
      assert.equal(d,Math.min(2147483647,edge-now));
      open.timeouts.delete(id);
      now+=d;open.set(now);f();
    }
    open.verify(edge===end?"$39":edge===edges[2]?"$26.13":"$29.25","timer only");
  }
  assert.equal(open.timeouts.size,0);
  for(const event of ["resume","visibilitychange","pageshow"]){
    const tab=await ownerTab(reverse,false,issued);
    tab.set(end+86400000);tab.fire(event);
    tab.verify("$39",event);
    for(const app of apps){
      const link=tab.visible(app).link;
      const clicks=tab.events.length;
      tab.fire("click",link);
      assert.equal(tab.events.length,clicks);
      assert.ok(tab.mount.note?.textContent.includes("$39"));
      tab.fire("click",link);
      assert.equal(tab.events.length,clicks+1);
      finish(tab,"callback");
      assert.equal(tab.nav.at(-1),link.href);
    }
    assert.equal(tab.nav.length,2);
  }
}
"""

EXPIRY_QUOTES = r"""
for(const reverse of [true,false]){
  for(const at of [end-1,end,end+599]){
    const s=await ownerTab(reverse,false,at);
    s.verify(at<end?"$29.25":"$39","initial "+at);
    if(at<end)for(const app of apps)quoted(s.visible(app).link.href,app,2925);
  }
}
"""

EXPIRY_UNKNOWN = r"""
for(const expiry of [{expires:"2027-03-02"},{expires:"2027-03-02",expires_at:"2027-03-02"},
    {...exact,expires_at:"2027-03-02T04:59:00"},{...exact,expires_at:"2027-02-30T04:59:00.000Z"}]){
  const s=await ownerTab(false,false,issued,expiry);
  s.verify("$39","unknown expiry "+JSON.stringify(expiry));
}
"""

EXPIRY_HUB = r"""
for(const app of apps){
  const ms=end+123;
  const s=await ownerTab(false,false,ms-1,{...exact,expires_at:new Date(ms).toISOString()});
  quoted(s.visible(app).link.href,app,2925);
  s.set(ms);s.tick();s.verify("$39","millisecond expiry");

  const legacy=await ownerTab(false);
  const oldLink=legacy.visible(app).link;
  legacy.fire("click",oldLink);
  // A prior inline script could return a cached winner without proof of expiry.
  legacy.ctx.crispOwnerOffer={render(){},winner:()=>({link:oldLink,cents:2925})};
  let prompt;
  legacy.ctx.confirm=m=>{prompt=m;return false};
  legacy.set(end);finish(legacy,"callback");
  check(!legacy.nav.length&&prompt?.includes("$39"),"trusted legacy owner");

  const unpriced=await fixture(end,false,false,{docket:null,outlier:null},exact,true);
  // CEO handoff 2026-12-20 11:34Z: a null quote cannot replace the public offer.
  unpriced.verify("$39","unquoted owner offer");
  const link=unpriced.visible(app).link;
  unpriced.fire("click",link);finish(unpriced,"timer");
  check(unpriced.nav.length===1&&unpriced.nav[0]===link.href&&link.href.includes("/buy/"+app),
        "unpriced owner link opened instead of the public checkout");
}
"""

EXPIRY_ACTIVATE = r"""
for(const reverse of [true,false])for(const app of apps)for(const blocked of [true,false]){
  for(const wake of [false,true]){
    const s=await ownerTab(reverse,blocked), old=s.visible(app).link;
    s.set(end);
    if(wake){s.fire("resume");s.set(end+86400000)}
    s.fire("click",old);
    check(!s.events.length&&!s.nav.length&&s.mount.note?.textContent.includes("$39"),
          "stale activation "+[app,blocked,wake]);
    s.verify("$39","activation");
  }
}
"""

EXPIRY_PRESS = r"""
for(const app of apps)for(const reverse of [true,false])for(const key of [false,true])
for(const blocked of [true,false])for(const offset of [-1,0,599]){
  const s=await ownerTab(reverse,blocked), a=s.visible(app).link;
  const down=key?"keydown":"pointerdown";
  const click=link=>s.fire("click",link,false,false,key?-1:17,key?0:1);
  s.fire(down,a);s.set(end+offset);
  if(key)s.fire("pageshow");else s.fire("pointerup",a);
  click(a);
  if(offset>=0){
    check(!s.nav.length&&!s.events.length&&s.mount.note?.textContent.includes("$39"),
          "crossed owner expiry "+[app,reverse,key,blocked,offset]);
    s.verify("$39","release");
    const retry=s.visible(app).link;
    s.fire(down,retry);click(retry);
  }
  if(!blocked)finish(s,"callback");
  assert.deepEqual(s.nav,[s.visible(app).link.href]);
}
"""

EXPIRY_PENDING = r"""
for(const app of apps)for(const reverse of [true,false])for(const first of ["timer","callback"])
for(const yes of [false,true])for(const offset of [-1,0,599]){
  const s=await ownerTab(reverse), a=s.visible(app).link, prompts=[];
  s.ctx.confirm=m=>{prompts.push(m);return yes};
  s.fire("pointerdown",a);s.fire("pointerup",a);s.fire("click",a);
  assert.deepEqual(s.nav,[]);
  s.set(end+offset);
  if(first==="timer"&&offset>=0)s.tick();
  finish(s,first);
  const changed=offset>=0;
  check(prompts.length===Number(changed)&&(!changed||prompts[0].includes("$39"))&&
        s.nav.length===Number(!changed||yes),"owner pending "+[app,first,yes,offset,prompts,s.nav]);
  s.verify(changed?"$39":"$29.25","after "+first);
  if(changed&&yes&&s.nav.length)quoted(s.nav[0],app,3900);
  if(!changed)assert.deepEqual(s.nav,[a.href]);
}
// The first confirmation can stay open through the code expiry.
for(const app of apps){
  const s=await ownerTab(false,false,issued), prompts=[];
  s.ctx.confirm=m=>{prompts.push(m);s.set(end);return prompts.length===1};
  s.fire("click",s.visible(app).link);
  s.set(edges[2]);finish(s,"callback");
  assert.equal(prompts.length,2);
  assert.ok(prompts[0].includes("$26.13")&&prompts[1].includes("$39"));
  assert.deepEqual(s.nav,[]);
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

    def test_expiry_rows_and_wake(self):
        self.replay(EXPIRY + EXPIRY_ROWS)

    def test_expiry_quotes(self):
        self.replay(EXPIRY + EXPIRY_QUOTES)

    def test_expiry_unknown(self):
        self.replay(EXPIRY + EXPIRY_UNKNOWN)

    def test_expiry_hub(self):
        self.replay(EXPIRY + EXPIRY_HUB)

    def test_expiry_activation(self):
        self.replay(EXPIRY + EXPIRY_ACTIVATE)

    def test_expiry_press(self):
        self.replay(EXPIRY + EXPIRY_PRESS)

    def test_expiry_pending(self):
        self.replay(EXPIRY + EXPIRY_PENDING)

    def test_banner_after_each_task(self):
        self.replay(BANNER)


if __name__ == "__main__":
    unittest.main()
