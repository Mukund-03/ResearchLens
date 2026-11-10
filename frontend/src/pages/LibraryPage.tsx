import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Navbar } from '../components/Navbar';
import { apiClient } from '../api/client';
interface Document {id:string; original_filename:string; ingestion_status:string; created_at:string;}
export function LibraryPage(){
  const [documents,setDocuments]=useState<Document[]>([]);
  const [error,setError]=useState('');
  const load=useCallback(async()=>{
    try{setDocuments((await apiClient.get<{documents:Document[]}>('/api/documents')).data.documents); setError('');}
    catch(e){setError(e instanceof Error ? e.message : 'Library unavailable');}
  },[]);
  useEffect(()=>{void load(); const timer=setInterval(()=>void load(),5000);return()=>clearInterval(timer);},[load]);
  return <><Navbar/><main className="max-w-4xl mx-auto p-8 space-y-4"><h1 className="text-2xl font-semibold">Your research library</h1><Link className="text-[#626B45]" to="/">Upload a paper</Link><p role="status">{error}</p>
  {documents.length===0 && <p>Your library is empty. Upload your first paper to begin.</p>}
  {documents.map(d=><div key={d.id} className="border rounded p-4 flex flex-wrap gap-4 items-center">
    <span className="grow">{d.original_filename}</span><span>{d.ingestion_status}</span>
    {d.ingestion_status==='ready' && <Link to={'/workspace/'+d.id}>Open paper</Link>}
    {d.ingestion_status==='failed' && <button onClick={()=>void apiClient.post('/api/documents/'+d.id+'/retry').then(load).catch(()=>setError('Retry failed'))}>Retry analysis</button>}
    <button className="text-red-700" onClick={()=>{if(window.confirm('Delete this paper and its extracted content?')) void apiClient.delete('/api/documents/'+d.id).then(load).catch(()=>setError('Deletion failed'));}}>Delete</button>
  </div>)}</main></>;
}
