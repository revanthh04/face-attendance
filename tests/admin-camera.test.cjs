// Run with node --test tests/admin-camera.test.cjs
const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const path = require('node:path')

test('admin preview opens and releases the camera without employee controls', async () => {
  const elements = Object.fromEntries(
    ['modal','preview','add','close','form','error','useCam','file','save','day','logout']
      .map(id => [id, { addEventListener() {} }])
  )
  let stopped = false
  const track = { stop() { stopped = true } }
  const stream = { getVideoTracks: () => [track], getTracks: () => [track] }
  let playing
  const started = new Promise(resolve => { playing = resolve })
  elements.preview.play = async () => { playing() }
  const source = fs.readFileSync(path.join(__dirname,'../static/app.js'),'utf8')
  vm.runInNewContext(source, {
    document: { getElementById: id => elements[id] || null, addEventListener() {} },
    window: { addEventListener() {} },
    navigator: { mediaDevices: { getUserMedia: async () => stream } },
    fetch: () => new Promise(() => {}), // Leave the unrelated roster fetch pending.
    setInterval() {}
  })
  elements.useCam.onclick()
  await started
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(elements.preview.srcObject, stream)
  assert.equal(elements.preview.hidden, false)
  elements.modal.onclose()
  assert.equal(stopped, true)
  assert.equal(elements.preview.srcObject, null)
})
