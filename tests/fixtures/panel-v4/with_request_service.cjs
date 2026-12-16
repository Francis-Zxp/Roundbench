const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {once} = require('node:events');

module.exports = async function withRequestService(run){
  const control = fs.mkdtempSync(path.join(require('node:os').tmpdir(),'council-http-contract-'));
  const script = path.join(__dirname,'request_service.py');
  const child = spawn('python',['-B','-X','utf8',script,control], {windowsHide:true,stdio:'inherit',timeout:30000});
  const exited = once(child,'close');
  try {
    const ready = path.join(control,'ready.json'), deadline = Date.now() + 15000;
    while (!fs.existsSync(ready)){
      assert.equal(child.exitCode,null,'HTTP fixture stopped before ready');
      assert.ok(Date.now() < deadline,'HTTP fixture did not publish its port');
      await new Promise(resolve => setTimeout(resolve,50));
    }
    const {port,topics,receipts} = JSON.parse(fs.readFileSync(ready,'utf8'));
    await run({origin:'http://127.0.0.1:' + port,topics,receipts,
      allowRepair:() => fs.writeFileSync(path.join(control,'repair'),'')});
  } finally {
    fs.writeFileSync(path.join(control,'stop'),'');
    const [code] = await exited;
    for (const file of fs.readdirSync(control)) fs.unlinkSync(path.join(control,file));
    fs.rmdirSync(control);
    assert.equal(code,0,'HTTP fixture cleanup failed');
  }
};
