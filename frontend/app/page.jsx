"use client";
import {useEffect,useRef,useState} from "react";
import {Files,Search,MessagesSquare,Columns2,ScanSearch,ChartNoAxesColumn,Menu,
  X,ShieldCheck,PanelLeft,FileWarning,ChevronRight,Upload,Database,Layers3} from "lucide-react";
import {api,Notice} from "./shared";
import Documents from "./documents";
import {Explore,Viewer} from "./explore";
import Review from "./review";
import Evaluation from "./evaluation";

const tabs = [
  ["documents","Documents",Files,"Upload and manage your source files."],
  ["search","Search",Search,"Find passages across indexed documents."],
  ["qa","Q&A",MessagesSquare,"Ask a question and inspect the supporting text."],
  ["comparison","Comparison",Columns2,"Review clauses and terms across revisions."],
  ["findings","Findings",FileWarning,"Check conflicts, missing provisions and OCR confidence."],
  ["evidence","Evidence viewer",ScanSearch,"Inspect the original page behind a citation."],
  ["analytics","Analytics",ChartNoAxesColumn,"Track your library and the severity of changes."],
  ["evaluation","Evaluation",ShieldCheck,"Compare verified answers with plain RAG on the gold questions."]
];

export default function Dashboard() {
  const [tab,setTab]=useState("documents"), [open,toggle]=useState(false);
  const [docs,setDocs]=useState([]), [online,setOnline]=useState(null);
  const [busy,setBusy]=useState(""), [error,setError]=useState("");
  const [source,setSource]=useState(null), [selected,select]=useState([]);
  const input=useRef(null), menu=useRef(null), close=useRef(null);
  const restoreMenu=useRef(false);
  function dismiss(){
    restoreMenu.current=true;
    toggle(false);
  }
  const [compact,collapse]=useState(false);
  const [focusSearch,requestSearch]=useState(false);
  useEffect(()=>{
    if(focusSearch && tab==="search" && !open){
      document.querySelector('[aria-label="Search text"]')?.focus();
      requestSearch(false);
    }
  },[focusSearch,tab,open]);
  useEffect(()=>{
    const desktop=matchMedia("(min-width: 891px)");
    const reset=()=>toggle(false);
    const keyboard=e=>{
      if(e.key==="Escape" && open) dismiss();
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"){
        e.preventDefault();
        toggle(false);
        location.hash="search";
        requestSearch(true);
      }
    };
    if(open) close.current?.focus();
    else if(restoreMenu.current){
      restoreMenu.current=false;
      menu.current?.focus();
    }
    desktop.addEventListener("change",reset);
    window.addEventListener("keydown",keyboard);
    return ()=>{
      desktop.removeEventListener("change",reset);
      window.removeEventListener("keydown",keyboard);
    };
  },[open]);
  async function refresh(){
    try {
      const [items,ids]=await Promise.all([api("/documents"),api("/indexed")]);
      const list=items.map(d=>({...d,indexed:ids.includes(d.id)}));
      setDocs(list); setOnline(true);
      select(old=>old.length?old:list.filter(d=>d.indexed).sort((a,b)=>
        (a.version_label||"").localeCompare(b.version_label||"",undefined,{numeric:true})
      ).slice(0,3).map(d=>d.id));
    } catch(e){ setOnline(false); setError(e.message) }
  }
  useEffect(()=>{
    const navigate=()=>{setTab(location.hash.slice(1)||"documents");toggle(false);window.scrollTo(0,0)};
    navigate(); refresh();
    window.addEventListener("hashchange",navigate);
    return ()=>window.removeEventListener("hashchange",navigate);
  },[]);
  const [key,title,,subtitle]=tabs.find(t=>t[0]===tab)||tabs[0];
  function view(e){setSource(e);location.hash="evidence"}
  async function remove(doc){
    if(busy || !window.confirm("Permanently delete "+doc.filename+" and its parsed pages and search index? This cannot be undone.")) return;
    setError("");
    setBusy("Deleting "+doc.filename);
    try {
      const response=await fetch("/api/documents/"+encodeURIComponent(doc.id),{method:"DELETE"});
      if(!response.ok) throw Error((await response.json()).detail || "Could not delete document.");
      setDocs(old=>old.filter(d=>d.id!==doc.id));
      select(old=>old.filter(id=>id!==doc.id));
      setSource(old=>old?.document_id===doc.id?null:old);
      await refresh();
    } catch(e){setError(e.message)}
    finally{setBusy("")}
  }
  async function ingest(files, demo=false){
    if(busy) return;
    setError("");
    const ids=[];
    try {
      for (const entry of files){
        let item=entry;
        if(demo){
          const name="service_agreement_"+entry+".pdf";
          item=docs.find(d=>d.filename===name && d.version_label===entry);
          if(!item){
            setBusy("Loading "+name);
            const result=await fetch("/api/demo/"+entry);
            if(!result.ok) throw Error("Demo file unavailable");
            item=new File([await result.blob()],name,{type:"application/pdf"});
          }
        }
        if(item instanceof File){
          setBusy("Uploading "+item.name);
          const data=new FormData(); data.append("file",item);
          if(demo) data.append("version_label",entry);
          item=await api("/documents",data);
        }
        ids.push(item.id);
        if(!item.indexed){
          setBusy("Parsing "+item.filename);
          await api("/documents/"+item.id+"/parse",{});
          setBusy("Indexing "+item.filename+" · Initial model loading can take a few minutes.");
          await api("/documents/"+item.id+"/index",{});
        }
        await refresh();
      }
      if(demo) select(ids);
    } catch(e){setError(e.message);await refresh()}
    finally{setBusy("")}
  }
  const indexed=docs.filter(d=>d.indexed);
  const actions=<>
    <button className="btn" disabled={!!busy} onClick={()=>ingest(["V1","V2","V3"],true)}><Database/>Load demo data</button>
    <button className="btn solid" disabled={!!busy} onClick={()=>input.current.click()}><Upload/>Upload files</button>
  </>;
  return <div className={compact?"workspace compact":"workspace"}>
    {open && <div className="veil" aria-hidden="true" onClick={dismiss}/>}
    <aside id="sidebar" className={open?"open":""}>
      <div className="brandRow">
        <a href="#documents" className="brand" aria-label="Folio" onClick={()=>toggle(false)}><span><Layers3 size={23}/></span><b>Folio</b></a>
        <button ref={close} className="mobile iconButton" aria-label="Close menu" onClick={dismiss}><X size={19}/></button>
      </div>
      <nav aria-label="Main">{tabs.map(([id,label,Icon],i)=><div key={id}>
        {(i===0||i===3||i===6)&&<p className="nav-label">{i===0?"Workspace":i===3?"Review":"Insights"}</p>}
        <a title={label} aria-label={label} href={"#"+id} onClick={()=>toggle(false)} aria-current={key===id?"page":undefined}>
          <Icon/><span>{label}</span>{id==="documents"&&<small>{docs.length}</small>}
        </a></div>)}</nav>
      <footer title="Local workspace"><ShieldCheck/><div>Local workspace<small>{indexed.length} of {docs.length} indexed</small></div></footer>
    </aside>
    <main inert={open}>
      <header>
        <button ref={menu} className="mobile iconButton" aria-controls="sidebar" aria-expanded={open} aria-label="Open menu" onClick={()=>toggle(true)}><Menu/></button>
        <button className="desktop iconButton" aria-label={compact?"Expand sidebar":"Collapse sidebar"} aria-controls="sidebar" aria-expanded={!compact} onClick={()=>collapse(!compact)}><PanelLeft size={18}/></button><span className="desktop">Workspace</span><ChevronRight className="desktop" size={14}/><strong>{title}</strong>
        <a className="quick" href="#search" onClick={()=>requestSearch(true)} aria-label="Find passages"><Search size={16}/><span>Search</span><kbd>Ctrl K</kbd></a>
        <span className="connection" role="status"><i className={online?"on":""}/>{online===null?"Connecting":online?"API connected":"API offline"}</span>
      </header>
      <section className="content">
        <div className="heading"><div><h1>{title}</h1><p>{subtitle}</p></div>
          {key==="documents"&&<div className="flex gap-2 flex-wrap">{actions}</div>}
        </div>
        <input ref={input} type="file" hidden multiple aria-label="Select files" accept=".pdf,.docx,.xlsx,.jpg,.jpeg,.png,.tiff,.tif" onChange={e=>{ingest([...e.target.files]);e.target.value=""}}/>
        {error&&<Notice error={error}/>}
        {busy&&<Notice>{busy}</Notice>}
        {online===false&&<button className="btn" onClick={()=>{setError("");refresh()}}>Retry</button>}
        {key==="documents"&&online===null?<Notice>Loading library?</Notice>:key==="documents"&&<Documents {...{docs,busy,ingest,view,remove}} browse={()=>input.current.click()}/>}
        {key==="evaluation"&&<Evaluation/>}
        {["search","qa"].map(id=><div key={id} hidden={key!==id}><Explore key={indexed.map(d=>d.id).join(",")} mode={id} docs={indexed} view={view}/></div>)}
        {["comparison","findings","analytics"].includes(key)&&<Review key={key} {...{docs,indexed,selected,select,view}} mode={key}/>}
        {key==="evidence"&&<Viewer key={source?.document_id+":"+source?.page} docs={docs.filter(d=>d.page_count)} source={source}/>}
      </section>
    </main>
  </div>;
}
