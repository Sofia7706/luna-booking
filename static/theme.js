(()=>{
 const root=document.documentElement
 const system=matchMedia('(prefers-color-scheme: dark)')
 const key='luna-theme'
 let mode
 const apply=()=>{
   try{mode=localStorage.getItem(key)}catch{}
   root.dataset.theme=mode || (system.matches?'dark':'light')
   document.querySelectorAll('.themes button').forEach(b=>b.setAttribute('aria-pressed',String(b.value===root.dataset.theme)))
 }
 apply()
 system.addEventListener('change',apply)
 window.addEventListener('storage',apply)
 window.addEventListener('pageshow',apply)
 const mount=()=>{
   const group=document.createElement('div')
   group.className='themes'
   group.setAttribute('role','group')
   group.setAttribute('aria-label','Оформление')
   for(const [value,title,icon] of [
    ['light','Светлая тема','<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>'],
    ['dark','Тёмная тема','<path d="M20.5 14A9 9 0 0 1 10 3.5 9 9 0 1 0 20.5 14Z"/>']
   ]){
    const b=document.createElement('button')
    b.value=value
    b.title=title
    b.setAttribute('aria-label',title)
    b.innerHTML='<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">'+icon+'</svg>'
    b.onclick=()=>{
      mode=value
      try{localStorage.setItem(key,value)}catch{}
      apply()
    }
    group.append(b)
   }
   document.querySelector('nav').append(group)
   apply()
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount)
 else mount()
})()
