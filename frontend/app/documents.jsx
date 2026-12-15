import {useState} from "react";
import {Search,ArrowUpRight,ChevronDown,FileText,FileSpreadsheet,FileImage,Trash2,ChevronLeft,ChevronRight,ArrowUpDown} from "lucide-react";
import {Badge,Empty} from "./shared";

function Stack(){
  return <svg className="stack" aria-hidden="true" viewBox="0 0 234 148" fill="none">
    <g stroke="#95cfc2" strokeWidth="1.5">
      <rect x="44" y="33" width="82" height="100" rx="8" fill="#bbebde" transform="rotate(-18 85 83)"/>
      <rect x="110" y="32" width="82" height="100" rx="8" fill="#d4e8ff" stroke="#9fbfe3" transform="rotate(16 151 82)"/>
    </g>
    <g transform="rotate(-4 117 75)">
      <path d="M81 132a7 7 0 0 1-7-7V24a7 7 0 0 1 7-7h52l28 27v81a7 7 0 0 1-7 7Z" fill="white" stroke="#69af9f" strokeWidth="1.6"/>
      <path d="M133 17v22a5 5 0 0 0 5 5h23" stroke="#69af9f" fill="#dbf6ec"/>
      <path d="M90 43h27" stroke="#16937f" strokeWidth="6" strokeLinecap="round"/>
      <path d="M90 60h54m-54 11h54m-54 11h35m-35 24h53m-53 10h25" stroke="#c4d9d8" strokeWidth="4" strokeLinecap="round"/>
    </g>
    <circle cx="157" cy="101" r="25" fill="#087e70" stroke="white" strokeWidth="4"/>
    <path d="M157 111V91m-9 9 9-9 9 9M35 24v12m-6-6h12m155 27v12m-6-6h12" stroke="white" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round"/>
    <path d="M45 26v12m-6-6h12m141-12v16m-8-8h16M30 108v8m-4-4h8" stroke="#48ab98" strokeWidth="2.5" strokeLinecap="round"/>
  </svg>;
}

export default function Documents({docs,busy,ingest,browse,view,remove}){
  const [query,setQuery]=useState(""), [filter,setFilter]=useState(""), [status,setStatus]=useState("");
  const [expanded,setExpanded]=useState(""), [drag,setDrag]=useState(false);
  const [sort,order]=useState("Newest first"), [offset,jump]=useState(0);
  const matches=docs.filter(d=>(!filter||d.classification===filter)&&
    (!status||(status==="Indexed")===d.indexed)&&
    [d.filename,d.version_label,d.classification,...d.metadata.parties].join(" ").toLowerCase().includes(query.toLowerCase()));
  if(sort==="Name A-Z") matches.sort((a,b)=>a.filename.localeCompare(b.filename,undefined,{numeric:true}));
  if(sort==="Oldest first") matches.reverse();
  const start=Math.min(offset,Math.max(0,Math.floor((matches.length-1)/10)*10));
  const visible=matches.slice(start,start+10);
  return <>
    <button className={"drop "+(drag?"drag":"")} disabled={!!busy} onClick={browse}
      onDragOver={e=>{e.preventDefault();setDrag(true)}} onDragLeave={()=>setDrag(false)}
      onDrop={e=>{e.preventDefault();setDrag(false);ingest([...e.dataTransfer.files])}}>
      <Stack/><div><h2>Drop documents here or <span>browse files</span></h2>
      <p>PDF, DOCX, XLSX, PNG, JPG or TIFF</p>
      <small>Files are parsed and indexed automatically.</small></div>
    </button>
    <div className="panel">
      <div className="toolbar libraryTools" onChange={()=>jump(0)}>
        <h2>Document library <Badge>{matches.length===docs.length?docs.length:matches.length+" of "+docs.length}</Badge></h2>
        <div className="controls">
          <label className="input"><Search size={16}/><input type="search" aria-label="Filter documents" placeholder="Find a document…" value={query} onChange={e=>setQuery(e.target.value)}/></label>
          <select aria-label="Classification" value={filter} onChange={e=>setFilter(e.target.value)}>
            <option value="">All types</option>{["contract","invoice","report","other"].map(t=><option key={t} value={t}>{t[0].toUpperCase()+t.slice(1)}</option>)}
          </select>
          <select aria-label="Processing status" value={status} onChange={e=>setStatus(e.target.value)}><option value="">All statuses</option><option>Indexed</option><option>Pending</option></select>
          <label className="sort"><ArrowUpDown size={14}/><select aria-label="Sort documents" value={sort} onChange={e=>order(e.target.value)}>
            <option>Newest first</option><option>Oldest first</option><option>Name A-Z</option>
          </select></label>
        </div>
      </div>
      <div className="row labels"><span>Document name</span><span>Classification</span><span>Pages</span><span>Status</span><span>Uploaded</span><span>Actions</span></div>
      {!visible.length&&<Empty>{docs.length?"No documents match your filters.":"Upload a file or load the three demo agreements to get started."}</Empty>}
      {visible.map(d=>{
        const Icon=d.doc_type==="xlsx"?FileSpreadsheet:["pdf","docx"].includes(d.doc_type)?FileText:FileImage;
        const active=d.id===expanded;
        return <article key={d.id}>
          <div className="row file" data-active={active}>
            <button className="flex items-center gap-3 min-w-0 text-left" aria-expanded={active} onClick={()=>setExpanded(active?"":d.id)}><span className={"fileIcon "+d.doc_type}><Icon size={21}/></span>
              <div className="min-w-0"><strong className="block filename" title={d.filename}>{d.filename}</strong>
              <small>{[d.doc_type.toUpperCase(),d.version_label].filter(Boolean).join("  ·  ")}</small></div></button>
            <span className="capitalize">{d.classification||"—"}</span><span>{d.page_count??"—"}</span>
            <Badge tone={d.indexed?"green":"amber"}>{d.indexed?"Indexed":"Pending"}</Badge>
            <span>{new Date(d.uploaded_at).toLocaleDateString("en-US",{month:"short",day:"numeric",year:"numeric"})}</span>
            <div className="fileActions">
              <button className="btn" aria-expanded={active} onClick={()=>setExpanded(active?"":d.id)}>Manage<ChevronDown className={active?"rotate-180":""}/></button>
              <button className="btn deleteFile" disabled={!!busy} onClick={()=>remove(d)}><Trash2/>Delete</button>
            </div>
          </div>
          {active&&<div className="detail">
            <div className="compactInfo capitalize"><small>Classification</small>{d.classification||"—"} · {d.page_count||0} pages</div>
            <div className="compactDate"><small>Uploaded</small>{new Date(d.uploaded_at).toLocaleDateString()}</div>
            {["parties","dates","amounts"].map(k=><div key={k}><small className="capitalize">{k}</small>{d.metadata[k].join(", ")||"—"}</div>)}
            <div><small>OCR confidence</small>{d.ocr_confidence===null?"—":(100*d.ocr_confidence).toFixed(1)+"%"}</div>
            {d.page_count&&<button className="btn" onClick={()=>view({document_id:d.id,page:1})}>View pages<ArrowUpRight/></button>}
            {!d.indexed&&<button disabled={!!busy} className="btn solid" onClick={()=>ingest([d])}>Process file</button>}
          </div>}
        </article>;
      })}
      {matches.length>10&&<div className="pagination">
        <span aria-live="polite">{start+1}&ndash;{start+visible.length} of {matches.length}</span>
        <button className="btn" aria-label="Previous documents" disabled={!start} onClick={()=>jump(start-10)}><ChevronLeft/></button>
        <button className="btn" aria-label="Next documents" disabled={start+10>=matches.length} onClick={()=>jump(start+10)}><ChevronRight/></button>
      </div>}
    </div>
  </>;
}
