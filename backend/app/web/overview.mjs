const $=id=>document.getElementById(id);
const status=(id,label,kind)=>{const node=$(id);node.textContent=label;node.dataset.status=kind;};
let generation=0, controller=null;
async function read(path,signal){
  const response=await fetch(path,{cache:"no-store",signal});
  if(!response.ok)return {code:response.status,data:null};
  return {code:response.status,data:await response.json()};
}
async function refresh(){
  controller?.abort();controller=new AbortController();
  const current=controller,token=++generation,signal=current.signal;
  const timeout=setTimeout(()=>current.abort(),5000);
  const ids=["api-status","db-status","weekend-status","live-status"];
  ids.forEach(id=>status(id,"Checking…","checking"));
  $("refresh-status").disabled=true;
  $("status-message").textContent="Checking local services only. No provider connection will be started.";
  const queries=["/health","/health/ready","/api/v1/weekend-history/sessions?limit=1","/api/v1/live/sessions/42/health"];
  try{
    const results=await Promise.allSettled(queries.map(path=>read(path,signal)));
    if(token!==generation)return;
    const [api,db,weekend,live]=results.map(result=>result.status==="fulfilled"?result.value:{code:0,data:null});
    const apiOk=api.code===200&&api.data?.status==="ok";
    const dbOk=db.code===200&&db.data?.status==="ready"&&db.data?.database==="healthy";
    status("api-status",apiOk?"Responding":"Unavailable",apiOk?"ready":"unavailable");
    status("db-status",dbOk?"Ready":"Unavailable",dbOk?"ready":"unavailable");
    const list=weekend.data?.sessions;
    if(weekend.code===200&&Array.isArray(list))status("weekend-status",list.length?"Imports available":"Enabled · no imports",list.length?"ready":"limited");
    else if(weekend.code===404)status("weekend-status","Not enabled","limited");
    else status("weekend-status","Unavailable","unavailable");
    if(live.code===200&&live.data?.mode==="fixture")status("live-status","Synthetic replay available","limited");
    else if(live.code===404)status("live-status","Not enabled","limited");
    else status("live-status","Unavailable","unavailable");
    $("status-message").textContent="Local status checked. Real-time provider access has not been verified.";
  }finally{clearTimeout(timeout);if(token===generation)$("refresh-status").disabled=false;}
}
$("refresh-status").addEventListener("click",refresh);
refresh();
