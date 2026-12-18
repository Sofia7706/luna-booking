document.addEventListener('submit',e=>{
 const message=e.target.dataset.confirm
 if(message&&!confirm(message))e.preventDefault()
})
document.querySelector('#copy')?.addEventListener('click',async e=>{
 const input=document.querySelector('#url')
 input.select()
 try{await navigator.clipboard.writeText(input.value);e.target.textContent='Скопировано'}
 catch{e.target.textContent='Нажмите Ctrl+C'}
})
document.addEventListener('click',e=>{
 const a=e.target.closest('[data-pick]')
 if(!a||e.ctrlKey||e.metaKey||e.shiftKey)return
 sessionStorage.setItem('pos',JSON.stringify([a.href,scrollY,document.querySelector('.days').scrollLeft]))
})
const pos=JSON.parse(sessionStorage.getItem('pos')||'null')
sessionStorage.removeItem('pos')
if(pos&&pos[0]===location.href&&document.querySelector('.days')){
 document.querySelector('.days').scrollLeft=pos[2]
 window.scrollTo(0,pos[1])
 if(innerWidth<801&&document.querySelector('.times .on'))document.querySelector('aside').scrollIntoView()
}
if(!document.documentElement.dataset.theme){
 const theme=document.createElement('script')
 theme.src='/static/theme.js'
 document.head.append(theme)
}
if(document.querySelector('#refresh'))setTimeout(()=>location.reload(),30000)
const code=document.querySelector('#coupon')
code?.addEventListener('input',async()=>{
 const value=code.value
 const out=document.querySelector('#quote')
 if(!value){out.textContent='';return}
 const q=new URLSearchParams({code:value,s:code.form.elements.s.value})
 const r=await (await fetch('/quote?'+q)).json()
 if(value===code.value)out.textContent=r.valid?'К оплате · '+r.total:'Проверьте код'
})
