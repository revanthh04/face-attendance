const $ = id => document.getElementById(id)
const live = $('live'), preview = $('preview'), day = $('day'), modal = $('modal')
let generation = 0, today, busy = false
async function api(url, method='GET', body) {
  const res = await fetch(url,{method,body,headers:{'X-Attendance':'1'}})
  if(res.status===401) {location.reload(); throw Error("Session expired.")}
  if(res.status===413) throw Error('Choose a photo smaller than 4 MB.')
  if(!res.headers.get('content-type')?.includes('json')) throw Error('Request failed. Check the local server.')
  const data = await res.json()
  if(!res.ok) throw Error(data.error)
  return data
}
function duration(a,b) {
  if(!b) return '—'
  const seconds = t => t.split(':').reduce((n,v)=>n*60+Number(v),0)
  return new Date((seconds(b)-seconds(a))*1000).toISOString().slice(11,19)
}
async function refresh() {
  if(!day) return
  const current = await api('/roster')
  if(!day.value || day.value===today) day.value=current.today
  today=day.max=current.today
  $('today').textContent=new Date(today+'T12:00:00').toLocaleDateString('en-GB',{weekday:'long',day:'numeric',month:'long',year:'numeric'})
  const list=current.students
  renderDirectory(list)
  $('stats').replaceChildren()
  const registered=new Set(list.map(s=>s.id))
  const present=new Set(list.filter(s=>s.time && !s.logout).map(s=>s.id))
  const departed=new Set(list.filter(s=>s.logout && !present.has(s.id)).map(s=>s.id))
  for(const [title,n] of [['Registered',registered.size],['Currently checked in',present.size],['Checked out today',departed.size]]) {
    const line=document.createElement('div'), count=document.createElement('b')
    count.textContent=n
    line.append(title,count)
    $('stats').append(line)
  }
  const view=day.value===today ? current : await api('/roster?date='+day.value)
  if(view.day!==day.value) return
  $('empty').hidden=!!list.length
  $('rows').replaceChildren()
  for(const s of view.students) {
    const row=$('rows').insertRow()
    for(const value of [s.name,s.id,s.time,s.logout,duration(s.time,s.logout)]) row.insertCell().textContent=value || '—'
  }
}
let candidate = null, pending = null
function selectAction(action) {
  pending=action
  for(const id of ['check-in','check-out']) {
    $(id).setAttribute('aria-pressed',String(id===action))
  }
}
function stop() {
  candidate=null
  generation++
  for(const video of [live,preview].filter(Boolean)) {
    video.srcObject?.getTracks().forEach(t=>t.stop())
    video.srcObject=null
    video.hidden=true
  }
  if(!live) return
  selectAction(null)
  $('check-in').disabled=$('check-out').disabled=false
  $('boxes').replaceChildren()
  $('idle').hidden=false
  $('power').textContent='Camera off'
  $('toggle').setAttribute('aria-pressed','false')
  $('status').textContent='Camera off. Scanning paused.'
}
async function start(video, action=null) {
  stop()
  if(video===live) selectAction(action)
  const token=generation
  const message=video===live ? $('status') : $('error')
  message.textContent='Waiting for camera…'
  try {
    const stream=await navigator.mediaDevices.getUserMedia({video:{width:{ideal:960}},audio:false})
    if(token!==generation) return stream.getTracks().forEach(t=>t.stop())
    video.srcObject=stream
    stream.getVideoTracks()[0].onended=()=>{if(generation===token) stop()}
    await video.play()
    if(token!==generation) return
    video.hidden=false
    message.textContent=''
    if(video===live) {
      $('idle').hidden=true
      $('power').textContent='Camera on'
      $('toggle').setAttribute('aria-pressed','true')
      scan(token)
    }
  } catch(e) {
    if(generation===token) {
      stop()
      message.textContent='Camera unavailable. Allow camera access in your browser and Mac settings, then retry.'
    }
  }
}
async function frame(video) {
  const c=document.createElement('canvas')
  c.width=Math.min(960,video.videoWidth)
  c.height=Math.round(c.width*video.videoHeight/video.videoWidth)
  if(!c.width || !c.height) throw Error('Wait for the camera preview.')
  c.getContext('2d').drawImage(video,0,0,c.width,c.height)
  return new Promise(resolve=>c.toBlob(resolve,'image/jpeg',0.9))
}
async function scan(token) {
  if(token!==generation) return
  try {
    const body=new FormData()
    body.append('photo',await frame(live))
    if(token!==generation) return
    const result=await api('/scan','POST',body)
    if(!day) $('today').textContent=result.day
    else if(result.day!==today) await refresh()
    if(token!==generation) return
    $('boxes').replaceChildren()
    for(const f of result.faces) {
      const [x,y,w,h]=f.box, box=document.createElement('div'), label=document.createElement('span')
      Object.assign(box.style,{left:x*100+'%',top:y*100+'%',width:w*100+'%',height:h*100+'%'})
      label.textContent=f.name || 'Unknown'
      if(!f.name) box.className='unknown'
      box.append(label)
      $('boxes').append(box)
    }
    const single = result.faces.length===1 && result.faces[0]
    candidate=single?.id ? {...single,day:result.day} : null
    if(candidate && pending) {
      const action=pending
      selectAction(null)
      mark(action)
      if(token!==generation) return
    }
    const status = !result.faces.length ? 'Scanning for faces…'
      : !single ? 'Please stand in view one person at a time.'
      : !candidate ? 'Face does not match your code. No attendance recorded.'
      : candidate.name+' ('+candidate.id+') · '+({
          'check-in':'Ready to check in',
          'check-out':'Checked in. Check out when leaving.'
        }[candidate.next])
    if($('status').textContent!==status) $('status').textContent=status
  } catch(e) {
    if(token===generation) candidate=null
    if(token===generation) $('status').textContent=e.message
  }
  if(token===generation) setTimeout(()=>scan(token),650)
}
async function mark(action) {
  const person=candidate
  if(!live.srcObject) return start(live,action)
  if(!person) {
    selectAction(action)
    $('status').textContent='Look at the camera to '+$(action).textContent.toLowerCase()+'.'
    return
  }
  if(person.next!==action) {
    stop()
    $('status').textContent=person.name+(action==='check-in'
      ? ' is already checked in. Check out before starting another session.'
      : ' has no open session today. Check in first.')
    return
  }
  const label=$(action).textContent
  if(!confirm(label+' for '+person.name+' ('+person.id+')?')) return
  const token=++generation
  candidate=null
  $('check-in').disabled=$('check-out').disabled=true
  $('status').textContent='Verifying face…'
  try {
    const body=new FormData()
    body.append('id',person.id)
    body.append('day',person.day)
    body.append('photo',await frame(live))
    if(token!==generation) return
    const result=await api('/'+action,'POST',body)
    if(token===generation) {
      stop()
      $('status').textContent=person.name+' · '+label+' recorded at '+result.time
    }
    if(day) day.value=result.day
    await refresh()
  } catch(e) {
    if(token===generation) {
      stop()
      $('status').textContent=e.message
    }
  }
}
if(live) {
  $('check-in').onclick=()=>mark('check-in')
  $('check-out').onclick=()=>mark('check-out')
  $('toggle').onclick=()=>live.srcObject ? stop() : start(live)
}
window.addEventListener('pagehide',stop)
if(modal) {
  $('add').onclick=()=>{
    stop()
    $('form').reset()
    $('error').textContent=''
    modal.showModal()
  }
  $('close').onclick=()=>modal.close()
  modal.onclose=stop
  $('useCam').onclick=()=>{ $('file').value=''; start(preview) }
  $('file').onchange=stop
  $('form').onsubmit=async e=>{
    e.preventDefault()
    if(busy) return
    busy=$('save').disabled=true
    try {
      const body=new FormData(e.target)
      const photo=$('file').files[0] || (preview.srcObject && await frame(preview))
      if(!photo) throw Error('Use the camera or select a photo first.')
      body.append('photo',photo)
      await api('/enroll','POST',body)
      $('search').value=body.get('id').trim()
      modal.close()
      await refresh()
    } catch(err) { $('error').textContent=err.message }
    finally {busy=$('save').disabled=false}
  }
  day.onchange=refresh
  refresh().catch(e=>$('directory-message').textContent=e.message)
  setInterval(()=>{if(new Date().toLocaleDateString('sv-SE')!==today) refresh()},15000)
}

function renderDirectory(rows) {
  const people=$('people')
  people.replaceChildren()
  const unique=new Map(rows.map(row=>[row.id,row]))
  for (const person of [...unique.values()].sort((a,b)=>a.name.localeCompare(b.name))) {
    const row=$('person-template').content.firstElementChild.cloneNode(true)
    row.querySelector('b').textContent=person.name
    row.querySelector('small').textContent=person.id
    row.querySelector('.remove').onclick=async()=>{
      if(!confirm('Permanently delete '+person.name+' and all their attendance records?')) return
      try {
        await api('/students/'+encodeURIComponent(person.id),'DELETE')
        $('search').value=''
        await refresh()
      } catch(error) { $('directory-message').textContent=error.message }
    }
    setupCode(row,person.id)
    people.append(row)
  }
  $('search').oninput=()=>{
    const query=$('search').value.trim().toLowerCase()
    let visible=0
    for(const row of people.children) {
      row.hidden=!row.querySelector('.identity').textContent.toLowerCase().includes(query)
      if(row.hidden) row.hideCode()
      else visible++
    }
    $('directory-message').textContent=visible ? '' : unique.size ? 'No matching employees.' : 'Add a person to generate their code.'
  }
  $('search').oninput()
}

function setupCode(row,id) {
  const show=row.querySelector('.show-code'), copy=row.querySelector('.copy-code')
  const display=row.querySelector('code'), feedback=row.querySelector('.code-feedback')
  const mask = display.textContent
  let timeout, generationId = 0

  function hideCode() {
    generationId++
    clearTimeout(timeout)
    display.textContent = mask
    show.textContent = 'Show code'
    show.setAttribute('aria-expanded','false')
    feedback.textContent = ''
  }

  function reveal(code) {
    clearTimeout(timeout)
    display.textContent = code
    show.textContent = 'Hide code'
    show.setAttribute('aria-expanded','true')
    timeout = setTimeout(hideCode, 30000)
  }

  async function getCode() {
    const current = generationId
    const {code} = await api('/admin/employee-code/'+encodeURIComponent(id))
    if (current !== generationId || document.hidden || !row.isConnected) throw Error('Request canceled.')
    return code
  }

  show.onclick = async () => {
    if (show.getAttribute('aria-expanded') === 'true') return hideCode()
    show.disabled = true
    feedback.textContent = ''
    try { reveal(await getCode()) }
    catch (error) { feedback.textContent = error.message }
    finally { show.disabled = false }
  }

  copy.onclick = async () => {
    copy.disabled = true
    feedback.textContent = 'Copying…'
    const pendingCode = getCode()
    try {
      if (window.ClipboardItem && navigator.clipboard?.write) {
        const text = pendingCode.then(code => new Blob([code], {type:'text/plain'}))
        await navigator.clipboard.write([new ClipboardItem({'text/plain':text})])
      } else {
        const code = await pendingCode
        await navigator.clipboard.writeText(code)
      }
      feedback.textContent = 'Code copied.'
    } catch {
      try {
        reveal(await pendingCode)
        feedback.textContent = 'Clipboard unavailable. Select the code and copy it manually.'
      } catch (error) { feedback.textContent = error.message }
    } finally { copy.disabled = false }
  }
  row.hideCode=hideCode
}
if (modal) {
  function hideCodes() {
    for (const row of $('people').children) row.hideCode()
  }
  document.addEventListener('visibilitychange', () => { if (document.hidden) hideCodes() })
  window.addEventListener('pagehide', hideCodes)
  $('logout').addEventListener('click', hideCodes)
}
