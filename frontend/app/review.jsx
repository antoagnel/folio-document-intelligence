import {useState} from "react";
import {ArrowRight, TriangleAlert, Files, FileCheck2, BookOpen, ScanText} from "lucide-react";
import {useData,Empty,Notice,Badge,Citation} from "./shared";

function Passage({items,docs,view}){
  if(!items.length) return <div className="source">No matching clause</div>;
  const e=items.at(-1);
  return <div className="source"><Citation source={e} view={view}>
    {e.version_label || docs.find(d=>d.id===e.document_id)?.filename} · p. {e.page}
  </Citation>
  {items.map((s,i)=><button className="line" key={i} onClick={()=>view(s)}>{s.quote}</button>)}</div>;
}

function Finding({item,docs,view}){
  const pair=item.clause_pair;
  const subject=item.kind||item.topic||item.change_type||item.type;
  const groups=pair?[pair.from_id,pair.to_id]:[...new Set(item.evidence.map(e=>e.clause_id))];
  return <article className="panel pad">
    <div className="flex gap-3 items-center flex-wrap">
      <Badge tone={item.severity}>{item.severity}</Badge>
      {pair&&<strong>Clause {pair.from_number||pair.to_number} · {pair.v_from} → {pair.v_to}</strong>}
      <strong className="capitalize">{subject.replaceAll("_"," ")}</strong>
      {item.searched&&<Badge>{item.searched.version_label||docs.find(d=>d.id===item.searched.document_id)?.filename}</Badge>}
    </div>
    <p className="mt-3">{item.explanation}</p>
    {!!groups.length&&<div className="grid md:grid-cols-2 gap-3 mt-4">
      {groups.map((g,i)=><Passage key={i} items={item.evidence.filter(e=>e.clause_id===g)} {...{docs,view}}/>)}
    </div>}
    {item.searched&&<small>Searched pages {item.searched.pages.join(", ")} · {item.searched.clause_numbers.length} clauses</small>}
    {item.warnings?.map(w=><div key={w} className="warning"><TriangleAlert size={16}/>{w}</div>)}
  </article>;
}

function Terms({rows,documents,view}){
  return <div className="panel tableWrap" tabIndex={0} role="region" aria-label="Terms by revision">
    <table aria-label="Terms by revision"><thead><tr><th>Term</th>{documents.map(d=><th key={d.document_id}>{d.version_label||d.filename}</th>)}</tr></thead>
      <tbody>{rows.map((r,i)=><tr key={i}><td>{r.heading}<small>{r.name.replaceAll("_"," ")}</small></td>
        {r.values.map((v,j)=><td key={j}>{v?<Citation source={v.evidence[0]} view={view}>{v.value}</Citation>:"—"}</td>)}
      </tr>)}</tbody>
    </table>
  </div>;
}

const statIcons=[Files,FileCheck2,BookOpen,ScanText];

function Chart({changes}){
  return <div className="panel pad"><h2>Changes by severity</h2><p>{changes.length} changes across the selected revisions</p>
    {["High","Medium","Low"].map(s=>{
      const n=changes.filter(c=>c.severity===s).length;
      return <div className="bar" key={s}><span>{s}</span><div><div className={s} style={{width:100*n/(changes.length||1)+"%"}}/></div><strong>{n}</strong></div>
    })}
  </div>;
}

export default function Review({mode,docs,indexed,selected,select,view}){
  const findings=mode==="findings", analytics=mode==="analytics";
  const [filter,setFilter]=useState("All"),[terms,show]=useState(false);
  const valid=selected.length>=(findings?1:2);
  const {data,error}=useData(valid?(findings?"/analysis/report":"/compare"):null,{document_ids:selected});
  const changes=data?.changes?.filter(c=>c.change_type!=="unchanged"||c.renumbered)||[];
  const results=findings?(data?.findings||[]):changes;
  const options=findings?["All","Contradictions","Missing info","OCR warnings"]:["All","High","Medium","Low"];
  const shown=results.filter(f=>filter==="All"||f.severity===filter||
    filter==="Contradictions"&&f.type==="contradiction"||
    filter==="Missing info"&&(f.type==="missing_information"||f.missing_in)||
    filter==="OCR warnings"&&f.warnings?.length);
  return <>
    {analytics&&<div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-5">
      {Object.entries({"Documents":docs.length,"Indexed":indexed.length,"Parsed pages":docs.reduce((n,d)=>n+d.page_count,0),"With OCR":docs.filter(d=>d.ocr_confidence!=null).length}).map(([k,v],i)=>{
        const Icon=statIcons[i];
        return <div className="panel pad stat" key={k}><Icon size={18} aria-hidden="true"/>{k}<strong>{v}</strong></div>
      })}
    </div>}
    {!!indexed.length&&<div className="panel pad">
      <h2>Revision order</h2><small>Choose up to three documents, earliest first.</small>
      <div className="controls revisions mt-3">
        {[0,1,2].map((_,i)=><div key={i} className="flex gap-2 items-center min-w-0 flex-1">
          {i>0&&<ArrowRight size={18}/>}
          <select aria-label={"Revision "+(i+1)} value={selected[i]||""} disabled={i>selected.length}
            onChange={e=>{
              const next=[...selected], j=next.indexOf(e.target.value);
              if(j>=0) next[j]=next[i];
              next[i]=e.target.value;
              select(next.filter(Boolean));setFilter("All");
            }}>
            <option value="">Select revision {i+1}</option>
            {indexed.map(d=><option value={d.id} key={d.id}>{d.version_label} · {d.filename}</option>)}
          </select>
        </div>)}
      </div>
    </div>}
    {!valid?<Empty>Select {findings?"one":"two"} or more indexed documents. <a href="#documents">Open library</a></Empty>:
      !data?<Notice error={error}/>:analytics?<Chart changes={changes}/>:<>
        <div className="toolbar review">
          <div className="switch">{options.map(s=><button key={s} aria-pressed={filter===s&&!terms} onClick={()=>{setFilter(s);show(false)}}>{s}</button>)}</div>
          {!findings&&<button className={"btn "+(terms?"solid":"")} onClick={()=>show(!terms)}>{terms?"Changes":"Term table"}</button>}
        </div>
        {!findings&&terms?<Terms {...{rows:data.term_table,documents:data.documents,view}}/>:
          shown.length?shown.map((item,i)=><Finding key={i} {...{item,docs,view}}/>):<Empty>No matching findings.</Empty>}
      </>}
  </>;
}
