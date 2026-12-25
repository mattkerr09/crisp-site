#!/usr/bin/env python3
"""Offline browser-tool regression tests. Uses Node only, never the Crisp engine."""
from __future__ import annotations

import ast
import contextlib
import hashlib
import io
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

SITE = Path(__file__).resolve().parents[1]
TOOL = SITE / 'tools/background-remover'


def node(code):
    assert shutil.which('node'), 'Node is required. Tests must not be skipped.'
    result = subprocess.run(['node', '-e', code], cwd=SITE, text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
    print(result.stdout.strip())


def main():
    assert (TOOL / 'index.html').is_file(), 'Background remover page is missing'
    node(r"""
const assert = require('node:assert/strict');
const c = require('./tools/background-remover/core.js');
assert.deepEqual(c.cappedSize(8000,6000),{width:5656,height:4242});
assert.deepEqual(c.cappedSize(8000,6000,Infinity,2048),{width:2048,height:1536});
assert.deepEqual(Array.from(c.upsample(new Float32Array([0,10]),2,1,4,1)),[0,2.5,7.5,10]);
assert.equal(c.sample(new Float32Array([0,2,4,6]),2,2,.5,.5),3);
assert.equal(c.MASK_THRESHOLD,0);
const under=new Float32Array(1000).fill(-1);under.fill(1,0,19);assert.ok(c.noPerson(under));
under[19]=1;assert.ok(!c.noPerson(under));assert.equal(c.coverage(under),.02);
assert.ok(c.noPerson(new Float32Array(100)));
const w=20,h=9,edge=Float32Array.from({length:w*h},(_,i)=>i%w>=10?1:0);
const guided=c.guidedFilter(edge,edge,w,h);
for(let i=0;i<edge.length;i++) assert.ok(Math.abs(guided[i]-edge[i])<.01);
const rgba=Uint8ClampedArray.from({length:w*h*4},(_,i)=>i%4===3?255:edge[Math.floor(i/4)]*255);
const logits=Float32Array.from(edge,v=>v?10:-10);
const refined=c.refine(rgba,w,h,logits,w,h,0),soft=c.refine(rgba,w,h,logits,w,h,3);
for(let i=0;i<edge.length;i++) assert.equal(refined[i*4+3]>127,edge[i]===1);
assert.ok(soft[9*4+3]>refined[9*4+3]);
const valid={pixels:new Uint8ClampedArray(16),settings:{action:'photo',id:1,width:2,height:2,soften:3}};
assert.equal(c.validateMessage(valid),valid);
for(const message of [{...valid,file:'bad'}, {...valid,settings:{...valid.settings,url:'bad'}}, {...valid,points:[[1,2,1]]}, {...valid,settings:{...valid.settings,action:'object'}}, {...valid,settings:{...valid.settings,soften:4}}, {settings:valid.settings}]) assert.throws(()=>c.validateMessage(message));
console.log('PASS: 24 MP cap, bilinear logits, threshold, guided edges, softening and message boundary');
""")
    node(r"""
const assert=require('node:assert/strict');
globalThis.crypto=require('node:crypto').webcrypto;
globalThis.location=new URL('https://crispvideo.app');
const l=require('./tools/background-remover/loader.js'), r=require('./tools/background-remover/resources.js');
(async()=>{
 const data=new Uint8Array([1,2,3,4,5]), hash=await l.digest(data);
 const model={bytes:data.length,sha256:hash,parts:[{name:'test.001.bin',bytes:2},{name:'test.002.bin',bytes:3}]};
 const runtime={bytes:data.length,sha256:hash,url:r.RUNTIME_URLS.mp};
 const modelKey=r.RUNTIME_URLS.models+'verified-'+hash+'.bin';
 const map=new Map();
 const cache={match:async k=>map.get(k)?.clone(),put:async(k,v)=>map.set(k,v.clone()),
  keys:async()=>Array.from(map.keys(),k=>new Request(new URL(k,location.origin))),
  delete:async k=>map.delete(typeof k==='string'?k:new URL(k.url).pathname)};
 const corrupt=new Uint8Array([9,2,3,4,5]);
 let requests=[];
 const fetcher=async (url,options)=>{
  requests.push(url);
  assert.equal(options.redirect,'error');
  assert.equal(options.cache,'no-cache');
  return new Response(url===runtime.url ? data : url.endsWith('001.bin') ? data.slice(0,2) : data.slice(2));
 };
 const noFetch=()=>{throw Error('A verified cache hit should make no request');};
 const progress=()=>{};
 const check=asset=>{assert.deepEqual(new Uint8Array(asset.bytes),data);assert.equal(asset.saved,true);};

 // Same-length stale cache entries must be rejected by hash.
 map.set(runtime.url,new Response(corrupt));
 map.set(modelKey,new Response(corrupt));
 check(await l.loadRuntime(runtime,progress,cache,fetcher));
 check(await l.loadModel(model,progress,cache,fetcher));
 assert.deepEqual(requests,[runtime.url,...model.parts.map(p=>r.RUNTIME_URLS.models+p.name)]);
 check(await l.loadRuntime(runtime,progress,cache,noFetch));
 check(await l.loadModel(model,progress,cache,noFetch));

 // A new manifest at the same runtime URL must also trigger a fetch.
 const newHash=await l.digest(corrupt);
 requests=[];
 const updated=await l.loadRuntime({...runtime,sha256:newHash},progress,cache,async url=>{
  requests.push(url);return new Response(corrupt);
 });
 assert.deepEqual(requests,[runtime.url]);
 assert.deepEqual(new Uint8Array(updated.bytes),corrupt);

 const newModel={...model,sha256:newHash};
 const newKey=r.RUNTIME_URLS.models+'verified-'+newHash+'.bin';
 const otherOldKey=r.RUNTIME_URLS.models+'verified-'+'a'.repeat(64)+'.bin';
 const unrelatedKey=r.RUNTIME_URLS.models+'verified-other-'+hash+'.bin';
 map.set(otherOldKey,new Response(data));
 map.set(unrelatedKey,new Response(data));
 const newModelFetcher=async url=>new Response(url.endsWith('001.bin')?corrupt.slice(0,2):corrupt.slice(2));
 await assert.rejects(()=>l.loadModel(newModel,progress,cache,fetcher),/model check failed/);
 assert.equal(map.has(newKey),false);
 const fullCache={...cache,put:async()=>{throw Error('storage full');}};
 assert.equal((await l.loadModel(newModel,progress,fullCache,newModelFetcher)).saved,false);
 check(await l.loadModel(model,progress,cache,noFetch));
 assert.equal(map.has(otherOldKey),true);
 assert.equal((await l.loadModel(newModel,progress,cache,newModelFetcher)).saved,true);
 assert.deepEqual([...map.keys()].sort(),[newKey,runtime.url,unrelatedKey].sort());
 const newHit=await l.loadModel(newModel,progress,cache,noFetch);
 assert.equal(newHit.saved,true);
 assert.deepEqual(new Uint8Array(newHit.bytes),corrupt);

 map.clear();
 await assert.rejects(()=>l.loadRuntime(runtime,progress,cache,async()=>new Response(corrupt)),/runtime check failed/);
 await assert.rejects(()=>l.loadModel(model,progress,cache,async url=>new Response(url.endsWith('001.bin')?corrupt.slice(0,2):data.slice(2))),/model check failed/);
 await assert.rejects(()=>l.loadModel(model,progress,cache,async()=>new Response(new Uint8Array([1]))),/size did not match/);
 assert.equal(map.size,0);
 for(const url of ['https://other.test/x','/tools/background-remover/models/../bad','/tools/background-remover/models/%2e%2e/bad','//other.test/x']) assert.throws(()=>r.localURL(url));

 const blocked={match:async()=>{throw Error('storage blocked');},put:async()=>{throw Error('storage full');}};
 for(const asset of [await l.loadRuntime(runtime,progress,blocked,fetcher),await l.loadModel(model,progress,null,fetcher)]){
  assert.deepEqual(new Uint8Array(asset.bytes),data);assert.equal(asset.saved,false);
 }
 console.log('PASS: model and runtime hash checks, stale model cleanup after save, same-URL runtime update, and loading without storage');
})().catch(e=>{console.error(e);process.exit(1)});
""")
    contract = json.loads((SITE / '_tools/bg_models/contract.json').read_text())
    assert contract['encoder']['inputs'] == {'image': [1, 3, 1024, 1024]}
    features = {'image_embed': [1, 256, 64, 64], 'high_res_feats_0': [1, 32, 256, 256],
                'high_res_feats_1': [1, 64, 128, 128]}
    assert contract['encoder']['outputs'] == features
    assert contract['decoder']['inputs'] == {**features, 'point_coords': [1, 'N', 2], 'point_labels': [1, 'N']}
    assert contract['decoder']['outputs'] == {'low_res_masks': [1, 3, 256, 256], 'iou_scores': [1, 3]}
    export = SITE / '_tools/bg_models/export_sam21_tiny.py'
    tree = ast.parse(export.read_text())
    decoder_class = next(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == 'Decoder')
    forward = next(n for n in decoder_class.body if isinstance(n, ast.FunctionDef) and n.name == 'forward')
    assert [a.arg for a in forward.args.args][1:] == list(contract['decoder']['inputs'])
    source = export.read_text()
    for text in ["contract[name]['inputs']", "contract[name]['outputs']", "contract['opset']", 'keep_io_types=True', "['MatMul', 'Gemm']"]:
        assert text in source
    assert 'pad=False' not in source  # Padding is supplied once, without reusing the padding encoder path.
    node(r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const c=require('./tools/background-remover/core.js');
const messages=[];
const w=20,h=300,guide=Float32Array.from({length:w*h},(_,i)=>i%w>=10?1:0);
const rgba=Uint8ClampedArray.from({length:w*h*4},(_,i)=>i%4===3?255:guide[Math.floor(i/4)]*255);
const votes=Float32Array.from(guide,v=>v?.99:.01);
const context={BGCore:c,BGResources:{},importScripts(){},self:{postMessage:m=>messages.push(m)},Uint8ClampedArray,Float32Array,
  ImageData:class {},OffscreenCanvas:class {getContext(){return {putImageData(){},drawImage(){}};}},
  fakeSegmenter:{segment(image,receive){receive({confidenceMasks:[{width:w,height:h,getAsFloat32Array:()=>votes}]});}}};
vm.createContext(context);vm.runInContext(fs.readFileSync('./tools/background-remover/worker.js','utf8'),context);
vm.runInContext('segmenter=fakeSegmenter',context);
async function run(action,id,soften){
 const settings={action,id,soften};
 const data=action==='photo' ? {settings:{...settings,width:w,height:h},pixels:rgba} : {settings};
 context.self.onmessage({data});
 await vm.runInContext('queue',context);
 return messages.at(-1);
}
(async()=>{
 for(const [action,id,soften] of [['photo',1,2.25],['people',2,3],['refine',3,1],['people',4,0]]){
  const result=await run(action,id,soften);
  assert.equal(result.id,id);assert.equal(result.type,'result');
  const expected=c.refine(rgba,w,h,Float32Array.from(votes,p=>Math.log(p/(1-p))),w,h,soften);
  for(let i=0;i<expected.length;i++) assert.ok(Math.abs(expected[i]-result.pixels[i])<=1,'strip seam or wrong softness at '+i);
 }
 votes.fill(.01);
 assert.equal((await run('people',5,3)).type,'no-person');
 assert.equal((await run('refine',6,3)).type,'no-person');
 console.log('PASS: worker applies softness on photo, People and Reset, keeps strip edges aligned, and reports no person');
})().catch(e=>{console.error(e);process.exit(1)});
""")
    # The people library reports its use to Google once a minute. The page says nothing leaves the device but the site's own files.
    node(r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const asked=[];
const self={location:{href:'https://crispvideo.app/tools/background-remover/worker.js',origin:'https://crispvideo.app'},
  fetch:async url=>{asked.push(String(url));return {ok:true};}};
const context={BGCore:{},BGResources:{},importScripts(){},self,URL,Promise,Error};
vm.createContext(context);
vm.runInContext(fs.readFileSync('./tools/background-remover/worker.js','utf8'),context);
(async()=>{
 const library=fs.readFileSync('./tools/background-remover/vendor/mediapipe/vision_bundle.mjs','utf8');
 const reports=[...library.matchAll(/https:\/\/[\w.-]*googleapis\.com[\w./-]*/g)].map(m=>m[0]);
 assert.ok(reports.length,'the library no longer reports: this wrap can go');
 for(const url of [...reports,'//example.com/x']) await assert.rejects(self.fetch(url,{method:'POST'}),/own site/);
 assert.equal(asked.length,0);
 for(const url of ['/tools/background-remover/models/manifest.json','blob:https://crispvideo.app/1']) await self.fetch(url);
 assert.equal(asked.length,2);
 console.log('PASS: the worker asks this site only; the library\'s usage reports go nowhere');
})().catch(e=>{console.error(e);process.exit(1)});
""")
    node(r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const core=require('./tools/background-remover/core.js');
const source=fs.readFileSync('./tools/background-remover/app.js','utf8');
function boot(register){
 const ids=new Map(), sent=[];
 const ctx=Object.fromEntries(['clearRect','drawImage','putImageData','save','beginPath','rect','clip','restore','moveTo','lineTo','stroke'].map(key=>[key,()=>{}]));
 ctx.getImageData=()=>({width:2,height:2,data:new Uint8ClampedArray(16)});
 const element=()=>({handlers:{},classList:{add(){},remove(){}},setAttribute(){},getContext:()=>ctx,
  addEventListener(name,fn){this.handlers[name]=fn;}});
 const get=id=>ids.get(id);
 for(const id of ['photo','view','status','progress','offline','people','reset','soften','soften-value','download','offer','editor','compare','backend','background']) ids.set(id,element());
 get('soften').value='0';
 let currentWorker;
 class Worker {
  constructor(){currentWorker=this;}
  postMessage(m){sent.push(m);}
  terminate(){}
 }
 const serviceWorker=register && {register,controller:null,addEventListener(name,handler){this[name]=handler;}};
 const document={getElementById:get,createElement:element};
 const context={document,navigator:{serviceWorker},window:{Worker,OffscreenCanvas:{},crypto:{subtle:{}}},Worker,
  BGCore:core,ImageData:class {},createImageBitmap:async file=>{
   if(file.name==='broken.png') throw Error('decode failed');return {width:2,height:2,close(){}};
  }};
 ids.set('drop',element());
 vm.runInNewContext(source,context);
 return {get,sent,worker:currentWorker,serviceWorker,
  choose:async name=>{
   get('photo').files=[{name,type:'image/png'}];
   await get('photo').handlers.change();
   await Promise.resolve();
  },
  reply(type,extra={}){
   currentWorker.onmessage({data:{id:sent.at(-1).settings.id,type,width:2,height:2,pixels:new Uint8ClampedArray(16),...extra}});
  }};
}
(async()=>{
 for(const register of [()=>new Promise(()=>{}),async()=>{throw Error('install failed');},null]){
  const page=boot(register);
  const {get,sent,choose,reply}=page;
  assert.equal(get('photo').disabled,false);
  assert.match(get('offline').textContent,/Offline use is not ready/);
  await choose('person.png');
  assert.equal(sent.at(-1).settings.action,'photo');
  reply('storage',{saved:true});
  assert.match(get('offline').textContent,/Offline use is not ready/);
  reply('result');assert.equal(get('download').disabled,false);
  if(page.serviceWorker){
   page.serviceWorker.controller={};
   page.serviceWorker.controllerchange();
   assert.match(get('offline').textContent,/Offline use is ready/);
  }

  get('soften').value='3';
  get('soften').handlers.input();
  get('people').handlers.click();
  assert.equal(sent.at(-1).settings.soften,3);
  reply('error',{message:'Processing failed.'});
  assert.equal(get('download').disabled,true);
  assert.equal(get('status').textContent,'Processing failed.');

  get('reset').handlers.click();
  assert.equal(sent.at(-1).settings.action,'people');
  assert.equal(sent.at(-1).settings.soften,0);
  assert.equal(get('soften').value,'0');
  assert.equal(get('soften-value').textContent,'0 px');
  reply('result');assert.equal(get('download').disabled,false);
  get('soften').handlers.change();
  reply('error',{message:'Edge update failed.'});
  assert.equal(get('download').disabled,true);

  await choose('person.png');reply('no-person');
  assert.equal(get('download').disabled,true);
  assert.equal(get('status').textContent,'No person found. This tool cuts out people.');
  await choose('person.png');reply('result');await choose('broken.png');
  assert.equal(get('download').disabled,true);
  await choose('person.png');reply('result');page.worker.onerror();
  assert.equal(get('download').disabled,true);
 }
 console.log('PASS: picker and online processing with failed, pending or absent service worker; status, Reset and failed downloads');
})().catch(e=>{console.error(e);process.exit(1)});
""")
    node(r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
(async()=>{
 const stores=new Map(),handlers={};
 let offline=false, failWrite=false, stalledSignal, onTimeout;
 const root='/tools/background-remover/';
 const currentFiles=new Map();
 function getStore(name){
  if(!stores.has(name))stores.set(name,new Map());
  const map=stores.get(name);
  return {
   match:async path=>map.get(path)?.clone(),
   addAll:async requests=>{for(const {path} of requests) map.set(path,new Response('installed '+path));},
   put:async(path,value)=>{if(failWrite)throw Error('cache full');map.set(path,value);},
   delete:async path=>map.delete(path)
  };
 }
 const context={URL,AbortController,Request:class{constructor(path,options){this.path=path;assert.equal(options.cache,'no-cache');}},
  setTimeout:(callback,ms)=>{assert.equal(ms,4000);onTimeout=callback;return 1;},
  clearTimeout:()=>{onTimeout=undefined;},
  fetch:async({path},{signal}={})=>{
   if(offline)throw Error('offline');
   if(!currentFiles.has(path)){stalledSignal=signal;return new Promise(()=>{});}
   return new Response(currentFiles.get(path));
  },
  caches:{open:async name=>getStore(name),keys:async()=>Array.from(stores.keys()),delete:async name=>stores.delete(name)},
  self:{location:{origin:'https://crispvideo.app'},addEventListener:(name,fn)=>handlers[name]=fn,skipWaiting:async()=>{},clients:{claim:async()=>{}}}};
 vm.createContext(context);
 context.importScripts=path=>vm.runInContext(fs.readFileSync('.'+path,'utf8'),context);
 vm.runInContext(fs.readFileSync('./tools/background-remover/sw.js','utf8'),context);
 let install;handlers.install({waitUntil:p=>install=p});await install;
 const name='crisp-background-verified-v1';
 const stale=root+'vendor/mediapipe/vision_wasm_internal.mjs';
 const saved=new Map([
  [root+'models/verified-'+'a'.repeat(64),new Response('saved model')],
  [root+'vendor/mediapipe/vision_wasm_internal.js',new Response('current loader')]
 ]);
 stores.set(name,new Map([...saved,[stale,new Response('old loader')]]));
 let activation;handlers.activate({waitUntil:p=>activation=p});await activation;
 assert.deepEqual(stores.get(name),saved);
 console.log('PASS: service worker activation removes the old loader and keeps the saved model and current loader');
 async function request(path){
  let response;
  handlers.fetch({request:{url:'https://crispvideo.app'+path,method:'GET'},respondWith:p=>response=p});
  assert.ok(response);
  return (await response).text();
 }
 const shell=['','index.html','app.js','core.js','worker.js','resources.js','loader.js','models/manifest.json'];
 for(const name of shell){
  const path=root+name;
  offline=true;assert.equal(await request(path),'installed '+path);
  offline=false;currentFiles.set(path,'updated '+path);
  assert.equal(await request(path),'updated '+path);
  offline=true;assert.equal(await request(path),'updated '+path);
 }
 offline=false;failWrite=true;currentFiles.set(root,'current page');
 assert.equal(await request(root),'current page');
 assert.equal(onTimeout,undefined);
 currentFiles.delete(root);
 const stalled=request(root);
 assert.equal(typeof onTimeout,'function');
 assert.equal(stalledSignal.aborted,false);
 onTimeout();
 const missedFallback=new Promise((_,reject)=>setImmediate(()=>reject(Error('No cached page after timeout.'))));
 assert.equal(await Promise.race([stalled,missedFallback]),'updated '+root);
 assert.equal(stalledSignal.aborted,true);
 assert.equal(onTimeout,undefined);
 console.log('PASS: returning visits get fresh page code and manifest, with fallback for offline and stalled requests');
})().catch(e=>{console.error(e);process.exit(1)});
""")
    manifest = json.loads((TOOL / 'models/manifest.json').read_text())
    for model in manifest['models']:
        parts = [(TOOL / 'models' / part['name']).read_bytes() for part in model['parts']]
        assert all(len(data) == part['bytes'] <= 40000000 for data, part in zip(parts, model['parts']))
        data = b''.join(parts)
        assert len(data) == model['bytes'] and hashlib.sha256(data).hexdigest() == model['sha256']
    assert manifest['object_ready'] is False
    assert [model['name'] for model in manifest['models']] == ['people']
    assert set(manifest['runtimes']) == {'people'}
    for files in manifest['runtimes'].values():
        for item in files:
            data = (SITE / item['url'].lstrip('/')).read_bytes()
            assert len(data) == item['bytes'] and hashlib.sha256(data).hexdigest() == item['sha256']
    spec = importlib.util.spec_from_file_location('split_models', SITE / '_tools/bg_models/split_and_manifest.py')
    split = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(split)
    with tempfile.TemporaryDirectory() as scratch:
        target = Path(scratch)
        photo = target / 'input'
        photo.write_bytes(bytes(range(100)))
        entry = split.split(photo, 'test', target, 40)
        assert [part['bytes'] for part in entry['parts']] == [40, 40, 20]
        assert hashlib.sha256(b''.join((target / part['name']).read_bytes() for part in entry['parts'])).hexdigest() == entry['sha256']
    assert split.runtime_manifest(TOOL, include_object=False) == manifest['runtimes']
    print('PASS: people model and runtime hashes and sizes, local SAM contract, and model splitting')
    page = (TOOL / 'index.html').read_text()
    assert '<title>Free Background Remover for People | Crisp</title>' in page
    assert '<h1>Remove the background from a photo of a person</h1>' in page
    assert re.search(r'<script src="/sale-bar\.js\?v=[0-9a-f]{8}" data-app="crisp" integrity="sha256-[A-Za-z0-9+/]{43}=" defer></script>', page)
    assert 'src=tools-background-remover-pbox-end' in page
    assert not re.search(r'\bobjects?\b|click to keep|ONNX|SAM 2', page, re.I)
    for old_id in ['objects', 'object-controls', 'point-help', 'remove', 'undo']:
        assert f'id="{old_id}"' not in page
    for text in ['MediaPipe Selfie Segmentation', 'Apache-2.0', 'MediaPipe Tasks',
                 'clear photo of a person', 'one photo at a time', '24 MP', '2048']:
        assert text in page, text
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S):
        data = json.loads(block)
        if data['@type'] == 'WebApplication':
            assert data['offers']['price'] == '0'
            assert data['name'] == 'Free Background Remover for People'
    assert 'role="status" aria-live="polite"' in page
    for name in ['models/LICENSE-mediapipe', 'vendor/mediapipe/LICENSE']:
        assert name in page and (TOOL / name).is_file()
    assert not (TOOL / 'vendor/onnxruntime').exists()
    assert not (TOOL / 'models/LICENSE-sam2').exists()
    for path in TOOL.glob('*.js'):
        js = path.read_text()
        assert not re.search(r'https?://|\b(?:XMLHttpRequest|sendBeacon|WebSocket)\b', js), path
        subprocess.run(['node', '--check', str(path)], check=True, capture_output=True)
    assert 'https://crispvideo.app/tools/background-remover/' in (SITE / 'sitemap.xml').read_text()
    entry, = [line for line in (SITE / 'llms.txt').read_text().splitlines()
              if 'https://crispvideo.app/tools/background-remover/' in line]
    assert 'for People' in entry and not re.search(r'\bobjects?\b', entry, re.I)
    print('PASS: people-only page and listing, free schema, current chrome and first-party model code')

    spec = importlib.util.spec_from_file_location('stage_public', SITE / '_tools/stage_public.py')
    stager = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stager)
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch).resolve() / 'source'
        out = root.parent / 'public'
        rel = TOOL.relative_to(SITE)
        shutil.copytree(TOOL, root / rel)
        assert stager.stage(root, out) == 0
        files = sorted(p.relative_to(TOOL) for p in TOOL.rglob('*') if p.is_file())
        assert files == sorted(p.relative_to(out / rel) for p in (out / rel).rglob('*') if p.is_file())
        for path in files:
            assert (TOOL / path).read_bytes() == (out / rel / path).read_bytes()

        refused = ['data.json', 'tools/other/x.json', 'tools/other/x.wasm', 'tools/other/LICENSE',
                   'tools/background-remover-other/manifest.json']
        for name in refused:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            assert stager.stage(root, None) == 1
        for name in refused:
            assert f'unknown kind, not published: {name} (' in errors.getvalue()
    print('PASS: stager publishes all tool files and still rejects those file kinds elsewhere')
    print('OK: background remover offline regressions passed')


if __name__ == '__main__':
    main()
