import { nextTick,onMounted,onUnmounted,ref } from "vue";

/** XWayland Onboard overlays the viewport; native resized viewports need no second inset. */
export function inputViewport(width:number,height:number,visualHeight:number){
 const visible=Math.min(height,visualHeight);
 const reserve=width<=600&&height-visible<160?Math.min(320,Math.max(0,visible-240)):0;
 return {reserve,height:Math.max(240,visible-reserve)};
}
function editable(value:Element|null):value is HTMLInputElement|HTMLTextAreaElement{
 return value instanceof HTMLTextAreaElement&&!value.disabled&&!value.readOnly||value instanceof HTMLInputElement&&!value.disabled&&!value.readOnly&&!['button','submit','checkbox','radio','range','color','file','hidden'].includes(value.type);
}
export function useKeyboardSpace(){
 const editing=ref(false);let timer:ReturnType<typeof setTimeout>|undefined,frame=0,pressed=false,lastEditable:Element|null=null;
 async function update(){
  const active=document.activeElement,was=editing.value,enabled=window.innerWidth<=600&&editable(active);
  const container=document.querySelector<HTMLElement>('.app-shell');
  const oldScroll=container?.scrollTop??0;
  editing.value=enabled;
  document.documentElement.classList.toggle('pi-keyboard-editing',enabled);
  if(enabled){
   lastEditable=active;
   const viewport=inputViewport(innerWidth,innerHeight,window.visualViewport?.height??innerHeight);
   document.documentElement.style.setProperty('--pi-editor-height',`${viewport.height}px`);
   window.scrollTo(0,0);await nextTick();cancelAnimationFrame(frame);
   frame=requestAnimationFrame(()=>{if(editable(document.activeElement))document.activeElement.scrollIntoView({block:'center',behavior:'instant'});});
  }else if(was){const keep=!!lastEditable?.isConnected;await nextTick();window.scrollTo(0,keep?oldScroll:0);lastEditable=null;}
 }
 // Keep a button stationary until its pointer click has been dispatched.
 const focus=()=>{clearTimeout(timer);if(!pressed||editable(document.activeElement))void update();};
 const blur=()=>{clearTimeout(timer);if(!pressed)timer=setTimeout(()=>{void update();},0);};
 const press=()=>{pressed=true;};
 const release=()=>{pressed=false;blur();};
 function finish(){if(editable(document.activeElement))document.activeElement.blur();document.querySelector<HTMLElement>("main")?.focus({preventScroll:true});void update();}
 onMounted(()=>{document.addEventListener('focusin',focus);document.addEventListener('focusout',blur);document.addEventListener('pointerdown',press,true);document.addEventListener('pointerup',release,true);document.addEventListener('pointercancel',release,true);window.addEventListener('resize',focus);window.visualViewport?.addEventListener('resize',focus);});
 onUnmounted(()=>{clearTimeout(timer);cancelAnimationFrame(frame);document.removeEventListener('focusin',focus);document.removeEventListener('focusout',blur);document.removeEventListener('pointerdown',press,true);document.removeEventListener('pointerup',release,true);document.removeEventListener('pointercancel',release,true);window.removeEventListener('resize',focus);window.visualViewport?.removeEventListener('resize',focus);document.documentElement.classList.remove('pi-keyboard-editing');});
 return {editing,finish};
}
