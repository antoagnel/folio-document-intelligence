import {useState, useEffect} from "react";
import {ArrowUpRight, CircleAlert, LoaderCircle, Files} from "lucide-react";

export async function api(path, body) {
  const options = body === undefined ? {} : body instanceof FormData
    ? {method:"POST",body}
    : {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)};
  const res = await fetch("/api"+path, options);
  const data = await res.json();
  if (!res.ok) throw new Error(Array.isArray(data.detail) ? data.detail[0].msg : data.detail || "Request failed");
  return data;
}

export function useData(path, body) {
  const key = JSON.stringify(body);
  const [result,set] = useState({});
  useEffect(()=>{
    let current = true;
    set({});
    if(path) api(path,key ? JSON.parse(key) : undefined).then(data=>{
      if(current) set({data});
    }).catch(error=>{if(current) set({error:error.message})});
    return ()=>{current=false};
  },[path,key]);
  return result;
}

export function Notice({error,children}) {
  return <div role={error?"alert":"status"} className={"notice "+(error?"error":"")}>
    {error?<CircleAlert/>:<LoaderCircle className="animate-spin"/>}{error || children || "Loading…"}
  </div>;
}

export function Empty({children}) {
  return <div className="empty"><Files size={30}/><div>{children}</div></div>;
}

export function Badge({children,tone=""}) {
  return <span className={"badge "+tone}>{children}</span>;
}

export function Scope({docs,value,onChange,all=true}) {
  return <select aria-label="Document" value={value} onChange={e=>onChange(e.target.value)}>
    {all && <option value="">All documents</option>}
    {docs.map(d=><option key={d.id} value={d.id}>{d.version_label && d.version_label+" · "}{d.filename}</option>)}
  </select>;
}

export function Citation({source,view,children}) {
  return <button className="cite" onClick={()=>view(source)}>
    {children || [source.version_label,"p. "+source.page].filter(Boolean).join(" · ")} <ArrowUpRight size={14}/>
  </button>;
}

