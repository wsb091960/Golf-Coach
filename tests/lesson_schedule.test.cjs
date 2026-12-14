const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function screen(owner,search="") {
  const script = fs.readFileSync('app/templates/schedule.html','utf8')
    .split('<script>')[1].split('</script>')[0].replace('{{ csrf|tojson }}', JSON.stringify(owner?'csrf':''));
  const elements = {}, calls = [];
  function element() {
    return {value:'',children:[],options:[{}], add(o){this.options.push(o)},
      append(o){this.children.push(o)}, replaceChildren(){this.children=[]}};
  }
  const get = id => elements[id] ||= element();
  const slot = '2027-07-01T16:00:00+00:00';
  const context = {
    document:{getElementById:get, createElement:element,querySelectorAll:()=>[]},
    URLSearchParams, location:{search,pathname:owner?'/coach-calendar/lessons':'/learn/schedule',hash:'#student-secret'},
    Option:class {constructor(label,value){this.value=value}},
    history:{replaceState(){}}, sessionStorage:{setItem(){}},confirm:()=>true,
    fetch:async (path,options)=>{
      const cmd = JSON.parse(options.body);
      calls.push({path,cmd,headers:options.headers});
      const result = owner && !cmd.lesson ? {lessons:{A:'Test'}} :
        cmd.action==='invite'?{link:'https://example.org/#token'}:
        {slots:[slot],start:cmd.action==='book'?slot:null,version:cmd.action==='book'?'new':''};
      return {ok:true,json:async()=>result};
    }
  };
  vm.runInNewContext(script,context);
  return {get,calls,slot};
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));

test('coach selects a lesson, sees Pacific time and generates a scoped link',async()=>{
  const {get,calls}=screen(true);
  await tick();
  get('lesson').value=get('lesson').options[1].value;
  get('lesson').onchange();
  await tick();
  assert.match(get('slots').children[0].children[0].textContent,/9:00 AM/);
  await get('invite').onclick();
  await tick();
  assert.equal(calls.at(-1).cmd.lesson,'A');
  assert.equal(calls.at(-1).cmd.csrf,'csrf');
  assert.equal(get('share').hidden,false);
});

test('student sends link in header, books and cancels with saved version',async()=>{
  const {get,calls,slot}=screen(false);
  await tick();
  get('slots').children[0].children[1].onclick();
  await tick();
  assert.equal(calls.at(-1).cmd.slot,slot);
  assert.equal(calls.at(-1).cmd.lesson,'');
  assert.equal(calls.at(-1).headers['X-Scheduling-Link'],'student-secret');
  assert.match(get('current').textContent,/Confirmed/);
  get('cancel').onclick();
  await tick();
  assert.equal(calls.at(-1).cmd.version,'new');
  assert.equal(get('cancel').hidden,true);
});

test('coach deep link opens only a listed lesson',async()=>{
  const {get,calls}=screen(true,'?lesson=A');
  await tick();
  assert.equal(get('lesson').value,'A');
  assert.equal(calls.at(-1).cmd.lesson,'A');
  assert.equal(get('panel').hidden,false);
  const unknown=screen(true,'?lesson=unknown');
  await tick();
  assert.equal(unknown.calls.length,1);
});
