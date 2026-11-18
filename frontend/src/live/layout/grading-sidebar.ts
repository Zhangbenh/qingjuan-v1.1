import { ref, watch, type Ref } from "vue";
/** The grading page borrows compact navigation; it never changes the prior page preference. */
export function useGradingSidebar(active:Readonly<Ref<boolean>>,principal:Readonly<Ref<string|null>>){
  const collapsed=ref(false);let entered=false,previous=false,lastPrincipal:string|null=null;
  watch([active,principal],([grading,owner])=>{
    if(owner!==lastPrincipal){collapsed.value=false;previous=false;entered=false;lastPrincipal=owner;}
    if(grading&&!entered){previous=collapsed.value;collapsed.value=true;entered=true;}
    else if(!grading&&entered){collapsed.value=previous;entered=false;}
  },{immediate:true});
  return{collapsed,toggle:()=>{collapsed.value=!collapsed.value;}};
}
