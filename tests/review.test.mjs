import test from 'node:test';
import assert from 'node:assert/strict';
import '../tools/catalog/engine/csv.js';
import '../tools/catalog/engine/check.js';

const {review,example,share,parseCSV}=globalThis.PageKit;
const first=(reference,draft)=>review([{sku:'PRIVATE_SKU',reference,draft}]).items[0];

test('mixed-script settings, reordered claims, exact unit conversion and human summaries',()=>{
  const source='開啟 ANC 續航 6 小時，關閉 ANC 續航 10 小時。';
  const item=first(source,'開啟 ANC 續航 10 小時，關閉 ANC 續航 6 小時。');
  assert.equal(item.status,'flag');
  assert.equal(first(source,'關閉 ANC 續航 10 小時，開啟 ANC 續航 6 小時。').status,'clear');
  assert.equal(first('使用充電盒續航 8 小時，不使用充電盒續航 12 小時。',
    '使用充電盒續航 12 小時，不使用充電盒續航 8 小時。').status,'flag');
  assert.equal(first('Weight: 0.25 kg.','Weight: 250 g.').status,'review');
  const report=review([example()]);
  assert.doesNotMatch(share(report),/condition-swap/);
  assert.match(share(report),/setting/);
});

test('swapped conditions are flagged even though the two numbers both occur in the source',()=>{
  for(const lang of ['en','zh-TW']){
    const e=example(lang);
    const item=review([e],lang).items[0];
    assert.equal(item.status,'flag');
    assert.ok(item.findings.some(f=>f.code==='condition-swap' && f.source && f.excerpt && f.advice));
    assert.equal(first(e.reference,e.revision).status,'clear');
  }
});

test('numbers retain the comparison direction, dimension and the unit',()=>{
  for(const [reference,draft,code] of [
    ['Net weight 20 g.','Net weight 40 lb.','unsupported-number'],
    ['Battery life up to 9 hours.','Battery life 9 h.','qualifier'],
    ['含充電盒最長 24 小時。','含充電盒 24 小時。','qualifier'],
    ['Charge for at least 15 minutes.','Charge for up to 15 min.','qualifier'],
    ['Cable length 1.5 m','Cable length 1.5 mm','unsupported-number'],
    ['Output 3 W.','Output 30 W.','unsupported-number'],
    ['Storage 256 GB.','Storage 256 MB.','unsupported-number']
  ]) {
    const item=first(reference,draft);
    assert.ok(item.findings.some(f=>f.code===code), JSON.stringify(item));
    assert.notEqual(item.status,'clear');
  }
  for(const [reference,draft] of [
    ['Up to 8 hours.','8 hrs max.'],['Weight 20 grams','Weight 20 g'],
    ['使用時間最長 6 小時。','最長６小時。'],['1,200 mAh','1200mAh']
  ])assert.equal(first(reference,draft).status,'clear',draft);
});

test('negation reversals, missing conditions, newly introduced and removed specs are distinct',()=>{
  for(const [reference,draft] of [
    ['Batteries not included.','Batteries included.'],
    ['Includes a battery.','Battery sold separately.'],
    ['不含電池。','內含電池。']
  ])assert.equal(first(reference,draft).status,'flag',draft);
  assert.equal(first('With ANC on, up to 6 hours.','Up to 6 hours.').status,'review');
  assert.equal(first('Weight 20 g. Width 5 cm.','Weight 20g.').status,'review');
  assert.equal(first('Weight 20 g.','Weight 20 g or 35 g.').status,'flag');
  assert.equal(first('Soft and warm','Warm and soft').status,'review');
});

test('do not accept a qualifier on a neighboring number, extrapolate translations or silently handle conflicts',()=>{
  const item=first('Up to 8 hours. Up to 12 hours.', 'Up to 8 hours and 12 hours.');
  assert.notEqual(item.status,'clear');
  assert.notEqual(first('With ANC on up to 8h. With ANC off up to 12h.','最長 8 小時。最長 12 小時。').status,'clear');
  assert.notEqual(first('With ANC on 8h. With ANC off 8h.','Battery 8h.').status,'clear');
});

test('CSV batch uses each SKU independently and reports the right source row',()=>{
  const rows=parseCSV('\uFEFFSKU,reference,draft\r\n"A,1","Weight 20 g,\nblack","Weight 40 g"\r\nB,Weight 40 g,Weight 40g\r\n');
  const result=review(rows);
  assert.deepEqual(result.summary,{total:2,flag:1,review:0,clear:1});
  assert.equal(result.items[0].sku,'A,1');
  assert.match(result.items[0].findings[0].source,/20 g/);
  assert.ok(result.items[0].findings[0].excerpt);
});

test('ambiguous rows are rejected; share excludes SKUs, drafts and leaked values',()=>{
  for (const s of ['sku,reference,draft\nx,,a','sku,reference,draft\nx,a,b\nx,c,d',
    'sku,reference,draft\nx,"ab,c','sku,reference,reference\nx,a,b','sku,draft\nx,b',
    'sku,reference,draft\nx,b,c,d','sku,reference,draft\nx,a,'+'z'.repeat(12001)])assert.throws(()=>parseCSV(s));
  assert.throws(()=>review([]));
  assert.throws(()=>review([null]));
  const result=review([{sku:'SECRET',reference:'Client A 247 kg',draft:'Client B 291 kg'}]);
  for(const lang of ['en','zh-TW']){
    assert.doesNotMatch(share(result,lang),/SECRET|Client|247|291/);
    assert.match(share(result,lang),/LS-Labs/);
  }
});
