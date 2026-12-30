/* GEO for Ecommerce • observable changes in product claims • MIT */
(() => {
  'use strict';

  const groups = {
    h:['h','hr','hrs','hour','hours','小時','小时','鐘頭'],
    min:['min','mins','minute','minutes','分鐘','分钟'],
    s:['s','sec','seconds','second','秒'],
    day:['days','day','天'], year:['years','year','年'],
    kg:['kg','kilogram','kilograms','公斤','千克'], g:['g','gram','grams','公克','克'],
    mg:['mg','毫克'],lb:['lb','lbs','pound','pounds','磅'],oz:['oz','ounces','ounce','盎司'],
    mm:['mm','millimeters','millimetres','公釐','毫米'],cm:['cm','centimeters','centimetres','公分','厘米'],
    m:['m','meters','metres','公尺','米'],km:['km','kilometers','公里'],in:['in','inch','inches','英吋','吋'],
    ml:['ml','毫升'],l:['l','litres','liters','公升'],mah:['mah','毫安時'],ah:['ah'],
    w:['w','watts','watt','瓦特','瓦'],wh:['wh','瓦時'],kw:['kw'],v:['v','volts','伏特'],a:['a','amps','安培'],
    gb:['gb'],tb:['tb'],mb:['mb'],hz:['hz'],khz:['khz'],mhz:['mhz'],ghz:['ghz'],db:['db','分貝'],
    percent:['%'],celsius:['°c'],fahrenheit:['°f'],mp:['mp'],px:['px'],fps:['fps'],nits:['nits']
  };
  const units = new Map(Object.entries(groups).flatMap(([unit,forms])=>forms.map(form=>[form,unit])));
  const alternatives = [...units.keys()].sort((a,b)=>b.length-a.length).join('|');
  const quantity = new RegExp(
    '(?<![0-9a-z.,+−-])((?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\\.[0-9]+)?)\\s*('+
    alternatives+')(?![a-z0-9])','giu'
  );
  const modes = [
    ['anc-off',/\b(?:anc|noise cancel(?:l?ing|lation))\s*(?:is |turned |switched )?(?:off|disabled)\b|\bwithout (?:anc|noise cancel(?:l?ing|lation))\b|(?:關閉|關掉|不開啟|未開啟|关闭)(?:主動|主动)?降噪|降噪(?:關閉|關掉|关闭)/iu],
    ['anc-on',/\b(?:anc|noise cancel(?:l?ing|lation))\s*(?:is |turned |switched )?(?:on|enabled)\b|\bwith (?:anc|noise cancel(?:l?ing|lation))\b|(?:開啟|啟用|开启)(?:主動|主动)?降噪|降噪(?:開啟|開|开启)/iu],
    ['case-off',/\bwithout (?:the )?(?:charging )?case\b|\bearbuds? (?:alone|only)\b|(?:不含|不搭配|未搭配|不使用|未使用|不加|無|不配)充電盒|耳機單次/iu],
    ['case-on',/\b(?:with|including) (?:the )?(?:charging )?case\b|(?:搭配|含|加上|使用)充電盒/iu],
    ['ambient-off',/\bambient (?:sound|mode)(?: mode)? (?:off|disabled)\b|關閉環境音|環境音(?:都|均|皆)?關閉/iu],
    ['ambient-on',/\bambient (?:sound|mode)(?: mode)? (?:on|enabled)\b|開啟環境音|環境音開啟/iu],
    ['aac',/\baac\b/iu],['sbc',/\bsbc\b/iu],['ldac',/\bldac\b/iu],['lc3',/\blc3\b/iu],
    ['width',/\b(?:width|wide)\b|[寬宽](?:度)?/iu],
    ['height',/\b(?:height|tall)\b|高度|(?<!最)高(?=\s*[:#])/iu],
    ['length',/\b(?:length|long)\b|[長长]度|(?<![最時增成])[長长](?=\s*[:#])/iu],
    ['depth',/\b(?:depth|deep)\b|深度/iu],
    ['diameter',/\bdiameter\b|直[徑径]/iu],
    ['net',/\bnet (?:mass|weight|wt)\b|[淨净]重/iu],
    ['gross',/\bgross (?:mass|weight|wt)\b|毛重/iu],
    ['talk',/\b(?:talk(?: time)?|voice calls?|call time)\b|通話(?:時間|時長)?|通话/iu],
    ['playback',/\b(?:music playback|playback(?: time)?|listening time)\b|播放/iu],
    ['standby',/\bstand[ -]?by\b|待[機机]/iu],
    ['use',/\b(?:(?:normal|typical|active|daily) (?:use|usage)|of use)\b|(?:正常|一般|日常|持續|持续)使用/iu],
    ['ram',/\b(?:ram|ddr[0-9]?|system memory)\b|記憶體|運行內存|运行内存/iu],
    ['storage',/\b(?:storage|ssd|rom)\b|儲存(?:容量|空間)?|存储/iu],
    ['usb-a',/\busb\s*[-‐‑– ]?\s*(?:type\s*[- ]?\s*)?a\b/iu],
    ['usb-c',/\busb\s*[-‐‑– ]?\s*(?:type\s*[- ]?\s*)?c\b/iu],
    ['unsupported',/\b(?:doesn['’]t support|(?:does |is )?not support(?:ed)?|unsupported|no support(?: for)?)\b|(?:並非|并非|沒有|没有|沒|没|不|未|無法|无法)(?:支援|支持)/iu],
    ['supported',/\bsupport(?:s|ed)?\b|支援|支持/iu],
    ['input',/\binput\b|[輸输]入/iu],['output',/\boutput\b|[輸输]出/iu]
  ];
  const dimensions=[
    ['anc-on','anc-off'],['ambient-on','ambient-off'],['case-on','case-off'],
    ['talk','playback','standby'],['standby','use'],['ram','storage'],['usb-a','usb-c'],['supported','unsupported'],
    ['aac','ldac','sbc','lc3'],['net','gross'],['input','output'],['width','height','length','depth','diameter']
  ];
  const limits = [
    ['upper',/\b(?:up to|at most|max(?:imum)?|no more than)\b|最多|最長|最长|最高|上限|可達|可达|不超過|≤/iu],
    ['lower',/\b(?:at least|min(?:imum)?|no less than)\b|至少|最低|最少|下限|不少於|≥/iu],
    ['approx',/\b(?:approx(?:imately)?|about|around|roughly)\b|大約|約|约|[~≈]/iu]
  ];
  const copy = {
    'dense':[
      'Too many measurements in one row.','同一列包含過多規格。',
      'Split the text by variant or section and check again.','請依型號或章節拆開後再次檢查。'],
    'unbound':[
      'Values changed order without distinct labels.','多個數值換了順序，無法確認各自的條件。',
      'Check which setting belongs to each value.','請逐一核對每個數值所屬的規格或使用情境。'],
    'outside':[
      'A number outside the matched specifications changed.','其餘未配對的數字有差異。',
      'Check ranges, signs, model names, counts and unsupported units manually.','請人工核對區間、正負號、型號、件數與未支援的單位。'],
    'unsupported-number':[
      'A value or unit is absent from the source.','原稿找不到這組數值和單位。',
      'Verify the unit and value. Supply evidence for any conversion.','核對數值與單位。若有換算，請補計算依據。'],
    'conversion':[
      'A unit conversion appears to match.','換算後的數值可能相符。',
      'Confirm the conversion and product variant before sign-off.','請核對換算方式與商品型號。'],
    'condition-swap':[
      'This value belongs to another setting.','數值對應到不同的使用條件。',
      'Put each number beside its original mode.','將數字放回原稿對應的模式旁。'],
    'condition':[
      'The setting is missing, changed or ambiguous.','使用條件遺漏、變更或不明。',
      'Keep the mode and number in one clause. Check which variant applies.','將模式和數字放在同一句，確認適用型號。'],
    'qualifier':[
      'A limit or approximation changed.','上限、下限或約略值的說法改變了。',
      'Keep the original restriction next to this number.','把原本的限定詞放回數字旁。'],
    'omitted':[
      'A source measurement is absent from the draft.','改稿少了一項原有規格。',
      'Check whether the omission was intentional.','確認是否刻意省略。'],
    'inclusion':[
      'Battery inclusion was reversed.','是否附電池的說法相反。',
      'Check the box contents for this SKU.','核對這個型號的包裝清單。'],
    'battery-check':[
      'The battery statement needs confirmation.','電池是否隨附仍需確認。',
      'Check the original inclusion or exclusion.','請核對原廠的配件說明。'],
    'unsupported':[
      'No supported measurement or battery statement to compare.','沒有可比對的規格數字或電池說明。',
      'Review the two texts manually. This check covers selected patterns only.','請人工比對兩段文字。程式只辨識部分寫法。'],
    'ambiguous':[
      'A measurement needs a closer look.','數值要再核對。',
      'Review ranges, signs and multiple settings manually.','請人工核對區間、正負號和多重條件。']
  };
  const normal = text => text.normalize('NFKC').toLowerCase();
  function sentences(text) {
    return text.split(/(?:\r?\n|[。！？;；!?]|\.(?!\d))+/u).map(value=>value.trim()).filter(Boolean);
  }

  const ancLabel=/\b(?:active\s+)?noise\s+cancell?(?:ing|ation)\b/giu;

  function settings(text,raw) {
    const names=text.replace(ancLabel,'anc')
      .replace(/(?:不|未|沒有|没有)\s*(?:開啟|啟用|开启|打開|打开|開|开)\s*(?:anc\b|(?:主動|主动)?降噪)/giu,' anc off ')
      .replace(/(?:沒有|没有|未|不|沒|没)(?:搭配|使用|加上|含)充電盒/gu,' without charging case ')
      .replace(/(?:關|关)\s*(?:主動|主动)?降噪/gu,' anc off ')
      .replace(/(?:開|开)\s*(?:主動|主动)?降噪/gu,' anc on ');
    if (!/\banc\b|降噪/iu.test(raw.replace(ancLabel,'anc')) || /\b(?:ambient|transparency)\b|環境音/iu.test(raw)) return names;
    return names.replace(/\(\s*(on|off)\s*\)/giu,' anc $1 ');
  }

  function negatedSetting(context) {
    // Do not turn a negated label into a claim that the opposite state was observed.
    const mode = /(?:並非|并非|並不|并不|不曾|尚未|未曾|不是|沒有|没有|沒|没|未|不)\s*(?:關閉|关闭|關掉|关掉|停用|開啟|开启|啟用|启用|開|开|搭配|不支援|不支持|不含)/u;
    const english = /\b(?:not|never|isn['’]t|aren['’]t|wasn['’]t)\s+(?:with(?:out)?|turned\s+)?(?:\s*(?:on|off|enabled|disabled|anc|ambient|charging case|case|unsupported))\b/iu;
    return mode.test(context) || english.test(context);
  }

  function flags(text,raw) {
    const named=settings(text,raw);
    const expanded=named
      .replace(/(?:開啟|啟用|开启|打開|打开)\s*anc\b/giu,' anc on ')
      .replace(/(?:關閉|关掉|關掉|关闭|停用)\s*anc\b/giu,' anc off ')
      .replace(/\banc\s*(?:已)?(?:開啟|開|开启)/giu,' anc on ')
      .replace(/\banc\s*(?:已)?(?:關閉|關|关闭)/giu,' anc off ');
    const found = modes.filter(([,pattern])=>pattern.test(expanded)).map(([mode])=>mode);
    if (negatedSetting(named)) found.push('negated-setting');
    const precise = found.filter(item=>(item!=='case-on' || !found.includes('case-off')) &&
      (item!=='supported' || !found.includes('unsupported')));
    if (precise.includes('anc-off') && /\bwith (?:anc|noise cancel(?:l?ing|lation)) (?:off|disabled)\b/iu.test(expanded)) return precise.filter(key=>key!=='anc-on');
    return precise;
  }

  function side(text, right) {
    const parts = text.split(/[,，、]|\b(?:and|while|versus|vs|but|or)\b|以及|或是|及|而/iu);
    if (parts.length > 1) return right ? parts.at(-1) : parts[0];
    return right ? text : '';
  }

  function readClaim(sentence, raw, hits, i) {
    const m=hits[i];
    const start=i ? hits[i-1].index+hits[i-1][0].length : 0;
    const left=raw.slice(start,m.index);
    const right=raw.slice(m.index+m[0].length,hits[i+1]?.index);
    const context=(i ? side(left,true) : left)+' # '+(i+1<hits.length ? side(right,false) : right);
    const qualifiers=limits.filter(([,re])=>re.test(context)).map(([limit])=>limit);
    const tags=flags(context,raw);
    const axis=context.match(/(?:^|[×x\s])([lwh])\s*[:=]?\s*#/iu);
    if (axis && ['mm','cm','m','in'].includes(units.get(m[2].toLowerCase()))) {
      const key={l:'length',w:'width',h:'height'}[axis[1].toLowerCase()];
      if (!tags.includes(key)) tags.push(key);
    }
    const unit=units.get(m[2].toLowerCase());
    const value=Number(m[1].replaceAll(',',''));
    const complex = !Number.isFinite(value) || Math.abs(value)>1e12 || qualifiers.length>1 ||
      dimensions.some(group=>group.filter(key=>tags.includes(key)).length>1);
    return {key:value+' '+unit,unit,value,tags,bound:qualifiers.join('|'),sentence,complex};
  }

  const maximumClaims=160;

  function extract(text) {
    const claims=[];
    for (const sentence of sentences(text)) {
      const raw=normal(sentence);
      const hits=[...raw.matchAll(quantity)];
      if (claims.length+hits.length>maximumClaims) return null;
      hits.forEach((_,i)=>claims.push(readClaim(sentence,raw,hits,i)));
    }
    return claims;
  }

  function battery(text) {
    const evidence=[];
    for (const sentence of sentences(text)) {
      const line=normal(sentence);
      const negative=/\b(?:batter(?:ies|y) (?:are |is |required, )?(?:not (?:included|supplied|provided)|sold separately)|(?:does not include|no|without|excludes?) (?:a )?(?:lithium )?batter(?:ies|y))\b|(?:不|未|沒有|没|没有|沒)(?:含|附|包含|隨附|附贈)(?:鋰)?電池|電池(?:需|須)?另購/iu;
      const positive=/\b(?:includes? (?:a )?(?:lithium )?batter(?:ies|y)|(?:lithium )?batter(?:ies|y) (?:are |is )?included)\b|(?:內含|隨附|附贈|含|附)(?:鋰)?電池/iu;
      if (negative.test(line)) evidence.push({sentence,sign:-1});
      else if (positive.test(line)) evidence.push({sentence,sign:1});
    }
    return evidence;
  }

  function checkBattery(row,add) {
    const a=battery(row.reference);
    const b=battery(row.draft);
    if (!a.length && !b.length) return false;
    if (!a.length || !b.length || a.length>1 || b.length>1) {
      add('battery-check',a[0]?.sentence,b[0]?.sentence);
    } else if (a[0].sign !== b[0].sign) add('inclusion',a[0].sentence,b[0].sentence,'flag');
    return true;
  }

  const sameTags=(a,b)=>a.tags.join('|')===b.tags.join('|');
  function swapped(a,b) {
    return dimensions.some(group=>{
      const left=group.filter(tag=>a.tags.includes(tag));
      const right=group.filter(tag=>b.tags.includes(tag));
      return left.length===1 && right.length===1 && left[0]!==right[0];
    });
  }

  const scales = [
    {mg:1,g:1000,kg:1000000},{s:1,min:60,h:3600,day:86400},{mm:1,cm:10,m:1000,km:1000000},
    {wh:1},{w:1,kw:1000},{ml:1,l:1000},{mah:1,ah:1000},{hz:1,khz:1e3,mhz:1e6,ghz:1e9}
  ];

  function equivalent(a,b) {
    if (a.unit===b.unit) return false;
    const scale=scales.find(s=>s[a.unit] && s[b.unit]);
    return Boolean(scale && Math.abs(a.value*scale[a.unit]-b.value*scale[b.unit])<1e-8);
  }

  function matchClaim(draft,all,add) {
    const candidates=all.filter(source=>source.key===draft.key);
    if (!candidates.length) {
      const converted=all.find(item=>equivalent(item,draft));
      if (converted) {
        add('conversion',converted.sentence,draft.sentence);
        if (swapped(converted,draft)) add('condition-swap',converted.sentence,draft.sentence,'flag');
        return;
      }
      const nearby=all.find(item=>item.unit===draft.unit || item.value===draft.value) || all[0];
      add('unsupported-number',nearby?.sentence,draft.sentence,'flag');
      return;
    }
    const matching=candidates.find(source=>sameTags(source,draft) && source.bound===draft.bound);
    const anchor=matching || candidates.find(source=>sameTags(source,draft)) || candidates[0];
    if (draft.complex || anchor.complex) add('ambiguous',anchor.sentence,draft.sentence);
    if (!sameTags(anchor,draft)) {
      if (candidates.every(source=>swapped(source,draft))) add('condition-swap',anchor.sentence,draft.sentence,'flag');
      else add('condition',anchor.sentence,draft.sentence);
    }
    if (draft.bound!==anchor.bound) add('qualifier',anchor.sentence,draft.sentence);
  }

  function unmatchedNumbers(text) {
    return (normal(text).replace(quantity,'#').match(/[+−-]?[0-9]+(?:[.,][0-9]+)*/gu)||[]).join('|');
  }

  function missingVariant(source,a,b) {
    const pairs=a.filter(c=>c.key===source.key);
    if(pairs.length<2) return false;
    return !b.some(c=>c.key===source.key && sameTags(source,c) && source.bound===c.bound);
  }

  function reordered(a,b) {
    const key=claim=>JSON.stringify([claim.unit,claim.tags,claim.bound]);
    const group=(map,claim)=>{
      const label=key(claim);
      if (!map.has(label)) map.set(label,[]);
      map.get(label).push(claim.value);
      return map;
    };
    const left=a.reduce(group,new Map()),right=b.reduce(group,new Map());
    return [...left].some(([label,values])=>{
      const next=right.get(label);
      if (!next || values.length<2 || next.length!==values.length) return false;
      return values.some((value,i)=>next[i]!==value);
    });
  }

  function findingsFor(row,lang) {
    const offset=lang==='zh-TW' ? 1 : 0;
    const findings=[];
    const seen=new Set();
    function add(code,source='',excerpt='',level='review') {
      if(findings.length>=60) return;
      if(findings.length===59) code='dense';
      const key=JSON.stringify([code,source,excerpt]);
      if (seen.has(key)) return;
      seen.add(key);
      const words=copy[code];
      findings.push({code,level,message:words[offset],source,excerpt,advice:words[offset+2]});
    }
    const a=extract(row.reference);
    const b=extract(row.draft);
    if(!a||!b) {
      add('dense');
      return findings;
    }
    const hasBattery=checkBattery(row,add);
    for (const claim of b) matchClaim(claim,a,add);
    for (const old of a) {
      if (!b.some(next=>next.key===old.key || equivalent(old,next)) || missingVariant(old,a,b)) add('omitted',old.sentence);
    }
    if (!findings.length && reordered(a,b)) add('unbound',row.reference,row.draft);
    if (unmatchedNumbers(row.reference)!==unmatchedNumbers(row.draft)) add('outside',row.reference,row.draft);
    if (!a.length && !b.length && !hasBattery) add('unsupported',row.reference,row.draft);
    return findings;
  }

  function validate(input) {
    if (!Array.isArray(input) || !input.length || input.length>500) throw new Error('Use 1 to 500 SKUs.');
    const seen=new Set();
    return input.map((row,index)=>{
      const value={};
      for(const key of ['sku','reference','draft']){
        const text=row?.[key];
        const limit=key==='sku'?120:12000;
        if (typeof text!=='string' || !text.trim() || text.length>limit) {
          throw new Error('Row '+(index+2)+' · '+key+' needs 1–'+limit+' characters.');
        }
        value[key]=text.trim();
      }
      if (seen.has(value.sku)) throw new Error('Repeated SKU in row '+(index+2)+'. Check variants separately.');
      seen.add(value.sku);
      return value;
    });
  }

  function review(rows,lang='en') {
    const items=validate(rows).map(row=>{
      const findings=findingsFor(row,lang);
      const flag=findings.some(issue=>issue.level==='flag');
      const status=flag ? 'flag' : findings.length ? 'review' : 'clear';
      return {...row,status,findings};
    });
    const summary={total:items.length,flag:0,review:0,clear:0};
    for(const item of items) summary[item.status]++;
    return {items,summary};
  }

  function parseCSV(csv) {
    return validate(globalThis.LocalTable.parse(csv,['sku','reference','draft'],{'型號':'sku','原稿':'reference','改稿':'draft'}));
  }

  function example(lang='en') {
    const sku='WF-1000XM5';
    if(lang==='zh-TW') return {
      sku,
      reference:'AAC 音樂播放，開啟降噪最長 8 小時。AAC 音樂播放，關閉降噪且關閉環境音最長 12 小時。',
      draft:'AAC 音樂播放，開啟降噪最長 12 小時。AAC 音樂播放，關閉降噪且關閉環境音最長 8 小時。',
      revision:'開啟降噪時，AAC 播放最長 8 小時。關閉降噪且關閉環境音時，AAC 播放最長 12 小時。'
    };
    return {
      sku,
      reference:'AAC music, ANC on: up to 8 hours. AAC music, ANC off and ambient sound off: up to 12 hours.',
      draft:'Play AAC music for up to 12 hours with ANC on. Enjoy up to 8 hours of AAC with ANC off and ambient sound off.',
      revision:'Play AAC music for up to 8 hours with ANC on. Enjoy up to 12 hours of AAC with ANC off and ambient sound off.'
    };
  }

  function share(result,lang='en') {
    const {total,flag,review:manual,clear}=result.summary;
    const phrases=lang==='zh-TW' ?
      ['商品項目','規格差異','需複核','本次規則未發現差異','請對照原廠資料檢查數值、使用條件及限定詞。結果不代表核准。','https://lslabs.tw/'] :
      ['Products','Flagged','Review','No supported differences detected','Check the numbers, settings and limits against the source before sign-off.','https://lslabs.tw/en/'];
    const counts=[total,flag,manual,clear].map((n,i)=>phrases[i]+' · '+n);
    const issues=result.items.flatMap(item=>item.findings.map(f=>f.code));
    const reasons=[...new Set(issues)].sort().map(code=>copy[code][lang==='zh-TW'?1:0]+' × '+issues.filter(issue=>issue===code).length);
    return ['### GEO for Ecommerce · LS-Labs',counts.join('  \n'),reasons.join('  \n'),phrases[4],phrases[5]].filter(Boolean).join('\n\n');
  }
  globalThis.PageKit=Object.freeze({example,review,share,parseCSV});
})();
