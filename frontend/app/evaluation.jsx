import {useState} from "react";
import {useData, Empty, Notice} from "./shared";

const percent = value => value == null ? "N/A" : (100*value).toFixed(1)+"%";

export default function Evaluation(){
  const [run,select]=useState("");
  const {data,error}=useData("/evaluations"+(run?"?run_id="+encodeURIComponent(run):""));
  if(error || !data) return <Notice error={error}/>;
  const r=data.report;
  if(!r) return <Empty>Run <code>python -m eval.run</code> from the project root, then refresh this page.</Empty>;
  const {changes:c,scores}=r;
  return <div className="space-y-5">
    <div className="flex flex-wrap gap-3 items-center justify-between">
      <h2>{r.count} gold questions</h2>
      <select className="input max-w-full" aria-label="Evaluation run" value={r.run_id} onChange={e=>select(e.target.value)}>
        {data.runs.map(id=><option key={id}>{id}</option>)}
      </select>
    </div>
    <div className="panel tableWrap" tabIndex={0} role="region" aria-label="Evaluation metrics">
      <table aria-label="Pipeline and baseline scores"><thead><tr><th>Metric</th><th>Pipeline</th><th>Plain RAG</th></tr></thead>
        <tbody>{Object.keys(scores.pipeline).map(label=><tr key={label}>
          <td>{label}</td>{["pipeline","baseline"].map(name=>{
            const m=scores[name][label];
            return <td key={name}><strong className={name==="pipeline"?"text-teal-700":""}>{percent(m.value)}</strong>
              <span className="text-slate-500 ml-2 whitespace-nowrap">{m.numerator}/{m.denominator}</span></td>
          })}
        </tr>)}</tbody>
      </table>
      <div className="p-4 text-sm bg-teal-50 text-teal-900">
        <strong>Change detection F1 · {percent(c.f1)}</strong> · {c.tp} matched · {c.fp} extra · {c.fn} missed
        {["extra","missed"].map(key=>c[key].map((item,i)=><p key={key+i}>{key} · {item.join(" · ")}</p>))}
      </div>
    </div>
    <p className="text-sm text-slate-600 break-words">Generator {r.generator} · Embeddings {r.model} · Threshold {r.threshold} · Text judge {r.judge}. Plain RAG uses the same retrieval without reranking, threshold or verification. Lower hallucination rates are better.</p>
    <h2>Errors and misses ({r.failures.length})</h2>
    <div className="divide-y divide-slate-200 bg-white rounded-xl text-sm">
      {r.failures.map(f=><details key={f.strategy+f.id} className="p-4">
        <summary className="cursor-pointer"><strong>{f.id} · {f.strategy}</strong> · {f.question}</summary>
        <p className="my-2 text-amber-800">{f.issues}</p>
        <p><strong>Expected</strong> {f.expected}</p><p><strong>Returned</strong> {f.actual}</p>
      </details>)}
    </div>
  </div>
}
