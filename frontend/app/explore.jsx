import {useState} from "react";
import {Search,ArrowUp,ChevronLeft,ChevronRight,Quote,ZoomIn,ZoomOut} from "lucide-react";
import {api,useData,Empty,Notice,Badge,Citation,Scope} from "./shared";

export function Explore({mode,docs,view}){
  const qa=mode==="qa";
  const [text,write]=useState(""), [scope,pick]=useState(""), [method,choose]=useState("semantic");
  const [state,set]=useState({});
  const {busy,error,data,asked}=state;
  async function submit(e){
    e.preventDefault();
    if(!text.trim()) return;
    set({busy:true});
    try{
      const params=new URLSearchParams({mode:method,q:text});
      if(scope) params.set("document_id",scope);
      const result=qa?await api("/qa",{question:text,document_id:scope||null}):await api("/search?"+params);
      set({data:result,asked:text});
    }catch(e){set({error:e.message})}
  }
  if(!docs.length) return <Empty>Index a document in <a href="#documents">Documents</a> to begin.</Empty>;
  return <>
    <form className="panel pad explore" onSubmit={submit}>
      <h2 className="mb-3">{qa?"Ask your documents":"Search indexed text"}</h2>
      <div className="flex gap-3 flex-wrap justify-between">
        <Scope docs={docs} value={scope} onChange={v=>{pick(v);set({})}}/>
        {!qa&&<div className="switch">{["semantic","keyword"].map(m=>
          <button key={m} type="button" aria-pressed={method===m} onClick={()=>{choose(m);set({})}}>{m}</button>)}</div>}
      </div>
      <div className="queryEntry flex gap-2 mt-4">
        <label className="input flex-1"><input required aria-label={qa?"Question":"Search text"} value={text} onChange={e=>write(e.target.value)} placeholder={qa?"Ask about a clause, fee or deadline…":"Search for a phrase or concept…"}/></label>
        <button className="btn solid" disabled={busy||!text.trim()}>{qa?"Ask":"Search"}{qa?<ArrowUp/>:<Search/>}</button>
      </div>
    </form>
    {busy&&<Notice>Searching indexed documents…</Notice>}{error&&<Notice error={error}/>}
    {!state.data&&!busy&&!error&&<div className="chips"><strong>Try</strong>{(qa?["What is the late fee?","What is the payment term in clause 5.2?","What is the late delivery penalty?"]:["Payment deadline","Liability cap","Confidentiality"]).map(t=>
      <button className="btn" key={t} onClick={()=>write(t)}>{t}</button>)}</div>}
    {qa&&data&&<article className="panel pad">
      <Badge tone={data.status==="ANSWERED"?"green":"amber"}>{data.status.replaceAll("_"," ")}</Badge>
      <h2 className="mt-4">{asked}</h2>
      <p className="answer">{data.answer_text}</p>
      {data.evidence.map((e,i)=><div className="source" key={i}>
        <Citation source={e} view={view}>[{i+1}] {docs.find(d=>d.id===e.document_id)?.filename} · p. {e.page}</Citation>
        <p>{e.quote}</p></div>)}
      <details className="mt-4"><summary>Searched passages ({data.verifier_result.searched.length})</summary>
        {data.verifier_result.searched.map(h=><p key={h.chunk_id}>{h.version_label} · p. {h.page} · {h.section_path}</p>)}</details>
    </article>}
    {!qa&&data&&<>
      <h2 className="mt-6">{data.length} results for “{asked}”</h2>
      {!data.length&&<Empty>Try a shorter phrase or search all documents.</Empty>}
      {data.map((e,i)=><article key={i} className="panel pad">
        <div className="flex items-center justify-between gap-3"><h2>{e.section||"Passage"}</h2>
        {e.score!=null&&<Badge>{Math.round(e.score*100)}% similarity</Badge>}</div>
        <p className="answer">{e.quote}</p>
        <Citation source={e} view={view}>{docs.find(d=>d.id===e.document_id)?.filename} · p. {e.page}</Citation>
      </article>)}
    </>}
  </>;
}

export function Viewer({docs,source}){
  const [zoom,zoomTo]=useState(false);
  const [id,pick]=useState(source?.document_id||docs[0]?.id);
  const [number,go]=useState(source?.page||1), [size,measure]=useState(null);
  const doc=docs.find(d=>d.id===id)||docs[0];
  const {data,error}=useData(doc?"/documents/"+doc.id+"/parsed":null);
  if(!doc) return <Empty>No parsed documents. <a href="#documents">Open library</a></Empty>;
  const page=data?.pages[number-1];
  const current=source?.document_id===doc.id&&source.page===number?source:null;
  const box=current?.bbox, scale=page?.bbox_unit==="pt"?2:1;
  const url="/api/documents/"+doc.id+"/pages/"+number+"/image";
  const quote=current?.quote;
  const match=quote?page?.text.indexOf(quote):-1;
  return <div className="panel pad">
    <div className="flex justify-between gap-3 flex-wrap">
      <Scope docs={docs} value={doc.id} all={false} onChange={v=>{pick(v);go(1)}}/>
      <div className="pageTools flex items-center gap-3">
      {page?.image_path&&<button className="btn" aria-label={zoom?"Fit page":"Zoom in"} title={zoom?"Fit page":"Zoom in"} onClick={()=>zoomTo(!zoom)}>
        {zoom?<ZoomOut/>:<ZoomIn/>}
      </button>}
      <button aria-label="Previous page" className="btn" disabled={number<=1} onClick={()=>go(number-1)}><ChevronLeft/></button>
      Page {number} of {doc.page_count}<button aria-label="Next page" className="btn" disabled={number>=doc.page_count} onClick={()=>go(number+1)}><ChevronRight/></button></div>
    </div>
    {quote&&<blockquote className="source mt-4"><Quote size={16}/>{quote}</blockquote>}
    {!page?<Notice error={error}/>:page.image_path?<div className="paper" role="region" tabIndex={0} aria-label="Document preview">
      <div key={url} className={zoom?"relative zoomed":"relative"}>
        <img key={url} src={url} alt={"Original page "+number} onLoad={e=>measure({url,w:e.target.naturalWidth,h:e.target.naturalHeight})}/>
        {box?.length===4&&size?.url===url&&<div data-testid="highlight" className="highlight" style={{
          left:100*box[0]*scale/size.w+"%",top:100*box[1]*scale/size.h+"%",
          width:100*(box[2]-box[0])*scale/size.w+"%",height:100*(box[3]-box[1])*scale/size.h+"%"
        }}/>}
      </div>
    </div>:<div className="source mt-4"><small>Logical page · Original layout unavailable</small>
      <pre>{match>=0?<>{page.text.slice(0,match)}<mark>{quote}</mark>{page.text.slice(match+quote.length)}</>:page.text}</pre></div>}
  </div>
}
