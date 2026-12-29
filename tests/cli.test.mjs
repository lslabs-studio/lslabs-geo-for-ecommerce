import {test} from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {existsSync,mkdtempSync,readFileSync,rmdirSync,unlinkSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';

const file=fileURLToPath(new URL('../review.mjs',import.meta.url));
test('the optional catalog viewer builds without copying the Python Skill',t=>{
  const folder=mkdtempSync(join(tmpdir(),'catalog-'));
  const viewer=join(folder,'viewer.html');
  t.after(()=>{
    if(existsSync(viewer)) unlinkSync(viewer);
    rmdirSync(folder);
  });
  const builder=fileURLToPath(new URL('../scripts/standalone.mjs',import.meta.url));
  const source=readFileSync(new URL('../tools/catalog/index.html',import.meta.url),'utf8');
  const done=spawnSync(process.execPath,[builder,viewer],{cwd:folder,encoding:'utf8'});
  assert.equal(done.status,0,done.stderr);
  const html=readFileSync(viewer,'utf8');
  assert.match(source,/src="engine\/check.js"/);
  assert.match(html,/script-src 'sha256-/);
  assert.doesNotMatch(html,/<script [^>]*src=|href="ui\/|\.py"/);
});
function run(args=[],input=''){
  return spawnSync(process.execPath,[file,...args],{input,encoding:'utf8'});
}

test('bad CSV, invalid arguments and an extra filename return an error',()=>{
  for (const args of [['-'],['-','-'],['--format','xml'],['--lang','pt'],['somewhere','--format','template']]){
    const result=run(args,'campaign,not_a_file\nA,1');
    assert.equal(result.status,2,JSON.stringify(args));
    assert.doesNotMatch(result.stderr,/file:\/\/|\n\s+at /);
  }
  assert.equal(run(['--help']).status,0);
});

test('copy sample, edit in a spreadsheet, fail on a swap, pass the repaired SKU',()=>{
  assert.equal(run().status,0);
  const {stdout:sample}=run(['--format','template']);
  assert.match(sample,/^sku,reference,draft/);
  const result=run(['-','--format','json'],sample);
  assert.equal(result.status,1,result.stderr);
  assert.equal(JSON.parse(result.stdout).summary.flag,1);
  const resolved=run(['-'],'sku,reference,draft\nA,50 g,50 grams');
  assert.equal(resolved.status,0,resolved.stderr);
  const unknown=run(['-'],'sku,reference,draft\nB,smooth,fine');
  assert.equal(unknown.status,3,unknown.stderr);
});

test('share counts without product data and render localized explanations',()=>{
  const input='型號,原稿,改稿\nPRIVATE,電池另購,內含電池';
  const md=run(['-','--format','markdown','--lang','zh-TW'],input);
  assert.equal(md.status,1);
  assert.match(md.stdout,/規格差異/);
  assert.doesNotMatch(md.stdout,/PRIVATE|另購|內含/);
  assert.match(run(['-','--lang','zh-TW'],input).stdout,/PRIVATE/);
});
