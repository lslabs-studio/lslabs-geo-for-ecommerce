import {test} from 'node:test';
import assert from 'node:assert/strict';
import '../tools/catalog/engine/check.js';
const {review}=globalThis.PageKit;
const check=(reference,draft)=>review([{sku:'question',reference,draft}]).items[0];

test('numbers that moved between two properties should not clear a product row',()=>{
  for(const [reference,draft] of [
    ['Width 30 cm, height 20 cm.','Width 20 cm, height 30 cm.'],
    ['Input 50 W. Output 20 W.','Input 20 W. Output 50 W.'],
    ['淨重 80 公克，毛重 95 公克。','淨重 95 公克，毛重 80 公克。'],
    ['長度 2 公尺，寬度 1 公尺。','寬度 2 公尺，長度 1 公尺。'],
    ['8 h with ANC enabled and 12 h with ANC disabled.','12 h with ANC on and 8 h with ANC off.'],
    ['AAC 8 h. LDAC 5 h.','LDAC 8 h. AAC 5 h.'],
    ['開啟 ANC 6 小時。未開啟 ANC 9 小時。','未開啟 ANC 6 小時。開啟 ANC 9 小時。']
  ]){
    const item=check(reference,draft);
    assert.equal(item.status,'flag',reference+' '+JSON.stringify(item.findings));
  }
});

test('everyday settings and support statements stay attached to their measurements',()=>{
  const pairs=[
    ['With active noise cancellation: 8 hours. Without active noise cancellation: 12 hours.',
     'With active noise cancellation: 12 hours. Without active noise cancellation: 8 hours.'],
    ['ANC: 8 h (on), 12 h (off).','ANC: 12 h (on), 8 h (off).'],
    ['開降噪 8 小時，關降噪 12 小時。','開降噪 12 小時，關降噪 8 小時。'],
    ['Talk time 4 hours. Playback time 9 hours.','Talk time 9 hours. Playback time 4 hours.'],
    ['連續通話時間 4 小時。音樂播放時間 9 小時。','連續通話時間 9 小時。音樂播放時間 4 小時。'],
    ['RAM 8 GB. Storage 128 GB.','RAM 128 GB. Storage 8 GB.'],
    ['USB-C 65 W. USB-A 15 W.','USB-C 15 W. USB-A 65 W.'],
    ['L 18 cm x W 14 cm x H 20 cm','L 20 cm x W 14 cm x H 18 cm'],
    ['Supports 65 W output.', 'Does not support 65 W output.'],
    ['支援輸出 20 W。','不支援輸出 20 W。']
  ];
  for(const [ref,bad] of pairs){
    assert.equal(check(ref,bad).status,'flag',ref);
    assert.equal(check(bad,ref).status,'flag',bad);
    assert.equal(check(ref,ref).status,'clear',ref);
  }
});

test('reordering known properties stays clear and unlabelled reassignments go to a reviewer',()=>{
  for (const [ref,good] of [
    ['With active noise cancelling: 8 hr. Without active noise cancelling: 12 hr.', 'ANC: 12 h (off), 8 h (on).'],
    ['開降噪 8 小時，關降噪 12 小時。','未開啟降噪 12 小時，開啟降噪 8 小時。'],
    ['USB-C 65 W. USB-A 15 W.', 'USB-A 15 W, USB-C 65 W.'],
    ['Talk time 4 hours. Playback time 9 hours.', 'Playback time 9 hours. Talk time 4 hours.'],
    ['RAM 8 GB. Storage 128 GB.', 'Storage 128 GB. RAM 8 GB.']
  ]) assert.equal(check(ref,good).status,'clear',good);
  const ambiguous=check('Drive 5 h. Park 9 h.','Drive 9 h. Park 5 h.');
  assert.equal(ambiguous.status,'review');
  assert.ok(ambiguous.findings.some(f=>f.code==='unbound'));
});

test('a negated setting requires attention even if both sentences name the same state',()=>{
  for (const [a,b] of [
    ['關閉降噪可聽 6 小時。','未關閉降噪可聽 6 小時。'],
    ['開啟環境音可聽 6 小時。','未開啟環境音可聽 6 小時。'],
    ['搭配充電盒可用 20 小時。','沒有搭配充電盒可用 20 小時。'],
    ['Up to 6 h with ANC on.','Up to 6 h with ANC not on.'],
    ['Up to 6 h with ANC off.','Up to 6 h with ANC not off.'],
    ['Charging case included. With case 24 hr.', 'Charging case included. Not with case 24 hr.'],
    ['降噪已關閉 6 小時', '降噪尚未關閉 6 小時'],
    ['不支援 45 W 輸出', '並非不支援 45 W 輸出']
  ]) {
    assert.notEqual(check(a,b).status,'clear',b);
    assert.notEqual(check(b,a).status,'clear',a);
  }
  assert.equal(check('不含充電盒可用 6 小時。','不使用充電盒可用 6 小時。').status,'clear');
});

test('explicit lack of support, excluded items and standby use are distinguishable',()=>{
  for (const [a,b] of [
    ['支援 USB-C 20 W。','並非支援 USB-C 20 W。'],
    ['支援 USB-C 20 W。','沒有支援 USB-C 20 W。'],
    ['含電池，重量 200 g。','未含電池，重量 200 g。'],
    ['隨附鋰電池。','未隨附鋰電池。'],
    ['Battery up to 2 days on standby. Up to 1 day of use.','Battery up to 2 days of use. Up to 1 day on standby.'],
    ['待機可用 7 天。正常使用可用 2 天。','正常使用可用 7 天。待機可用 2 天。'],
    ['ANC 關閉可用 7 小時。','ANC 未關閉可用 7 小時。'],
    ['關閉 ANC 可用 7 小時。','未關閉 ANC 可用 7 小時。']
  ]) {
    assert.notEqual(check(a,b).status,'clear',b);
    assert.notEqual(check(b,a).status,'clear',a);
  }
  assert.equal(check('未含電池，重量 200 g。','不含電池，重 200 公克。').status,'clear');
  assert.equal(check('不支援 USB-C 20 W。','未支援 USB-C 20 W。').status,'clear');
  assert.equal(check('Standby 2 days. Normal use 1 day.','1 day of use. 2 days on standby.').status,'clear');
});

test('moving the same property without changing its value is allowed',()=>{
  for(const [reference,draft] of [
    ['Width 30 cm, height 20 cm.','20 cm tall, 30 cm wide.'],
    ['Input 50 W. Output 20 W.','Output 20W. Input 50W.'],
    ['淨重 80 公克。毛重 95 公克。','毛重 95 g，淨重 80 g。'],
    ['未開啟降噪最長 8 小時。','降噪關閉最長 8 小時。'],
    ['With ANC off, up to 12 hr.','Up to 12 hours without ANC.'],
    ['Length 8 centimeters.','Length 8 cm.'],
    ['Weight: 50 grams.','Weight: 50 g.']
  ]) assert.equal(check(reference,draft).status,'clear',reference);
});

test('unhandled signs, ranges, units and duplicate conditions never disappear behind a good match',()=>{
  for(const [a,b] of [
    ['Store at -5 °C. Weight 1 kg.','Store at -15 °C. Weight 1 kg.'],
    ['Range 5–10 kg.','Range 8–10 kg.'],
    ['Range 5 to 10 cm.','Range 3 to 10 cm.'],
    ['Max 6 h at 50% volume.','Max 6 h at 80% volume.'],
    ['Diameter 8 cm. Rated IP67.','Diameter 8 cm. Rated IP68.'],
    ['Size 10 × 20 × 30 cm.','Size 20 × 10 × 30 cm.'],
    ['Includes 2 lids and weighs 20 g.','Includes 4 lids and weighs 20 g.'],
    ['ANC on 8h. ANC off 8h.','ANC on 8h.'],
    ['Up to 8 h. At least 8 h.','At least 8 h.'],
    ['Weight 1 kg. Pack of two.','Weight 1 kg. Capacity 250 qt.'],
    ['Weight 1 kg.','Weight 1 kg. No. 12.'],
    ['長 120 公分。腳架另購，電池需另購。','長 120 公分。已附電池。']
  ])assert.notEqual(check(a,b).status,'clear',a);
});

test('a battery included in the box is different from battery life and a battery requirement',()=>{
  for(const [a,b] of [
    ['Includes batteries.','Batteries required, not included.'],
    ['Batteries included.','Batteries are sold separately.'],
    ['電池需另購。','附電池。'],
    ['Batteries are not supplied.','Batteries are included.']
  ])assert.equal(check(a,b).status,'flag',b);
  assert.equal(check('Battery life 10 hours','10 hours of battery life').status,'clear');
});

test('very dense changes are surfaced without generating an unusable report',()=>{
  const result=check('Weight 100 g.','10 g. '.repeat(1850));
  assert.notEqual(result.status,'clear');
  assert.ok(result.findings.length<=60);
  const dense=check('8 h. '.repeat(2000),'8 h. '.repeat(2000));
  assert.equal(dense.status,'review');
  assert.ok(dense.findings.some(f=>f.code==='dense'));
  const last=check('2 g. '.repeat(1200),'2 g. '.repeat(1199)+'5 g.');
  assert.notEqual(last.status,'clear');
});
