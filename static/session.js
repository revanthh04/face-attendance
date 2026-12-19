const sessionChannel = 'BroadcastChannel' in window ? new BroadcastChannel('presence-session') : null
if(sessionChannel) sessionChannel.onmessage=()=>location.reload()
const expiry=Number(document.querySelector('main').dataset.expires)*1000
if(expiry) setTimeout(()=>location.reload(),Math.max(1000,expiry-Date.now()+500))
window.addEventListener('pageshow', event => {
  if(event.persisted) location.reload()
})
const loginForm=document.getElementById('login')
async function sessionRequest(url, body) {
  const response=await fetch(url,{method:'POST',headers:{'X-Attendance':'1'},body})
  const data=await response.json()
  if(!response.ok) throw Error(data.error || 'Please try again.')
  sessionChannel?.postMessage('changed')
  location.replace(data.url || '/')
}
if(loginForm) loginForm.onsubmit=async event=>{
  event.preventDefault()
  const submit=document.getElementById('save')
  submit.disabled=true
  try { await sessionRequest('/login',new FormData(loginForm)) }
  catch(error) {
    document.getElementById('error').textContent=error.message
    submit.disabled=false
  }
}
const logout=document.getElementById('logout')
if(logout) logout.onclick=()=>sessionRequest('/logout').catch(()=>alert('Sign out failed. Please retry.'))
