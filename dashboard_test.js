// Test the actual inline dashboard functions offline using minimal DOM doubles.
// Execute only on a trusted checkout.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const read = name => fs.readFileSync(path.join(__dirname, name), 'utf8');
const html = read('index.html');
const replay = JSON.parse(read('replay.json'));
function el() {
  return {dataset:{},style:{},classList:{toggle(){}},children:[],
    setAttribute(key,value){this[key]=value;},
    append(...xs){this.children.push(...xs);},
    replaceChildren(...xs){this.children=xs;},
    focus(){}};
}
const controls = Object.fromEntries([...html.matchAll(/\bid="([^"]+)"/g)].map(m=>[m[1],el()]));
const regions = [...html.matchAll(/data-scope="([^"]+)"/g)].map(m=>({...el(),dataset:{scope:m[1]}}));
const document = {getElementById:id=>controls[id], createElement:el,querySelectorAll:()=>regions};
const context = vm.createContext({document,fetch:()=>new Promise(()=>{}),replay});
const run = code => vm.runInContext(code,context);
run(html.split('<script>')[1].split('</script>')[0]);
run('load(replay,false)');
assert.equal(controls.ontime.textContent,'93.057%');
assert.equal(controls.status.textContent,'Page on-call');
assert.equal(controls.cost.textContent,'$23.5040');
assert.match(controls.contrast.textContent,/hides this regional issue/);
assert.equal(regions.length,4);
let count = 0;
for (const button of regions) {
  button.onclick();
  const region = button.dataset.scope;
  for (const [policy,series] of Object.entries(replay.regions[region])) {
    controls.policy.value=policy;
    controls.policy.onchange();
    for (const [i,v] of series.entries()) {
      controls.bars.children[i].onclick();
      assert.equal(controls.ontime.textContent,((v.requests-v.missed)*100/v.requests).toFixed(3)+'%');
      assert.equal(controls.quality.textContent,(100*v.valid/(v.requests-v.missed)).toFixed(3)+'%');
      assert.equal(controls.cost.textContent,'$'+(v.micro_usd/1e6).toFixed(4));
      assert.equal(controls.budget.textContent,v.remaining.toLocaleString('en-US'));
      assert.equal(controls.rows.children.length,3);
      assert.equal(controls.status.textContent,v.alert?'Page on-call':
        v.remaining>=0&&v.quality_ok?'Within targets':'Review required');
      assert.ok(run('handoff()').includes('Misses: '+v.missed+' / '+v.requests));
      count++;
    }
  }
}
assert.equal(count,120);
for(const broken of [{schema:2},{regions:{}},{start:'unknown'}]){
  context.bad={...replay,...broken};assert.throws(()=>run('validate(bad)'));
}
for(const bad of [{missed:12.5},{micro_usd:0},{valid:1e6},{requests:0},{remaining:34}]){
  const d=JSON.parse(read('replay.json'));
  Object.assign(d.regions.APAC.primary[5],bad);
  context.bad=d;assert.throws(()=>run('validate(bad)'));
}
console.log('PASS | 120 dashboard states and handoffs, 8 invalid inputs');
