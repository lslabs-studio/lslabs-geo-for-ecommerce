#!/usr/bin/env node
import { readFileSync } from 'node:fs';
import { parseArgs } from 'node:util';
import './tools/catalog/engine/csv.js';
import './tools/catalog/engine/check.js';

const option={type:'string'};
const flag={type:'boolean'};
function args() {
  const {values,positionals}=parseArgs({
    options:{format:option,lang:option,help:{...flag,short:'h'}},allowPositionals:true
  });
  if(values.help) return {help:true};
  const {lang='en',format='text'}=values;
  if(positionals.length>1) throw new Error('Use one CSV file or - for standard input.');
  if(!['en','zh-TW'].includes(lang)) throw new Error('Choose en or zh-TW for --lang.');
  if(!['text','json','markdown','template'].includes(format)) throw new Error('Choose text, json, markdown or template.');
  if(positionals.length && format==='template') throw new Error('Omit the file to get the example CSV.');
  return {...values,lang,format,file:positionals[0]};
}

function readCSV(file) {
  const input=readFileSync(file==='-'?0:file);
  if(input.length>2_000_000) throw new Error('Use a CSV file up to 2 MB.');
  return new TextDecoder('utf-8',{fatal:true}).decode(input);
}

const {example,review,parseCSV,share}=globalThis.PageKit;

function template(lang){
  const {sku,reference,draft}=example(lang);
  const quote=v=>'"'+v.replaceAll('"','""')+'"';
  return 'sku,reference,draft\n'+[sku,reference,draft].map(quote).join(',');
}

function text(report) {
  const {total,flag,review,clear}=report.summary;
  const lines=['GEO for Ecommerce · '+total+' · flag '+flag+' · review '+review+' · clear '+clear];
  for(const item of report.items.filter(row=>row.status!=='clear')){
    lines.push(item.status+' · '+item.sku.replace(/[\p{Cc}\p{Cf}]/gu,' '));
    for (const issue of item.findings) lines.push('  '+issue.code+' · '+issue.message+' '+issue.advice);
  }
  return lines.join('\n');
}

function main({help,file,format,lang}) {
  if(help) return console.log('node review.mjs [file.csv | -] [--lang en|zh-TW] [--format text|json|markdown|template]\n'+
    'Demo if omitted. With a file, exit 1 for flags, 2 for invalid input, 3 for review, 0 for no supported change.');
  if(format==='template') return console.log(template(lang));
  const rows=file===undefined?[example(lang)]:parseCSV(readCSV(file));
  const report=review(rows,lang);
  if(format==='markdown') console.log(share(report,lang));
  else if(format==='json') console.log(JSON.stringify(report,null,2));
  else console.log(text(report));
  if(file!==undefined) process.exitCode=report.summary.flag?1:report.summary.review?3:0;
}

try {
  main(args());
} catch(error) {
  console.error(error.message.replace(/[\p{Cc}\p{Cf}]/gu,' '));
  process.exitCode=2;
}
