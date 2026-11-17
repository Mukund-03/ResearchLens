/** Test-only entry: real product pages, isolated sessions and synthetic API responses.
 * Never imported by src/main.tsx or included in the production build. */
import React, { useState } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { AuthContext, ProtectedRoute } from '../../src/auth/AuthProvider';
import { supabase } from '../../src/auth/supabase';
import * as api from '../../src/api/client';
import { LandingPage } from '../../src/pages/LandingPage';
import { LibraryPage } from '../../src/pages/LibraryPage';
import { ProfilePage } from '../../src/pages/ProfilePage';
import { WorkspacePage } from '../../src/pages/WorkspacePage';
import { AdminUsagePage } from '../../src/pages/AdminUsagePage';
import { AuthPage, AuthCallback } from '../../src/pages/AuthPage';
import '../../src/index.css';

const params = new URLSearchParams(location.search);
const entry = params.get('route') || '/';
const guest = params.get('role') === 'guest';
const role = params.get('role') === 'admin' ? 'ADMIN' : 'USER';
const uid = 'local-fixture-user';
const filename = 'A deliberately long research paper filename describing complex tables and reliable evidence.pdf';
const timestamp = new Date().toISOString();
const paragraph = 'The study compared reading times in a controlled experiment. The observed median reading time was 12 minutes in the studied student population. The paper reports association and does not establish causation.';
const table = {element_id:'table_1',page_no:3,caption:'Reading times by condition',markdown:'| Condition | Time (min) |\n|---|---|\n| Structured | 12 |',columns:['Study population','Reading condition','Median time (minutes)','Sample size','Additional measurement description'],rows:[['Students','Structured reading',12,24,'Observed values with a long explanatory label'],['Students','Standard PDF',18,24,'No causal conclusion']]};
const figure = {element_id:'figure_1',page_no:4,caption:'Observed reading times across study conditions',has_image:true};
const doc: api.DocumentDetail = {document_id:'paper',active_revision_id:'rev1',metadata:{filename,file_size_bytes:2048,file_size_display:'2 KB',num_pages:5,title:'Understanding research papers with structured evidence',parse_duration_seconds:1,ocr_enabled:false,status:'success',errors:[]},element_count:5,page_count:5,table_count:1,figure_count:1,elements:[
 {id:'heading_1',element_type:'section_header',raw_label:'section_header',text:'1. Methods',page_no:2,level:1},
 {id:'paragraph_1',element_type:'paragraph',raw_label:'text',text:paragraph,page_no:2},
 {id:'table_1',element_type:'table',raw_label:'table',text:table.markdown,page_no:3,caption:table.caption,table_data:{columns:table.columns,rows:table.rows}},
 {id:'figure_1',element_type:'figure',raw_label:'picture',text:figure.caption,page_no:4,caption:figure.caption,has_image:true},
 {id:'formula_1',element_type:'formula',raw_label:'formula',text:'t = sum(x_i) / n',page_no:3},
]};
const passage: api.RetrievedPassage = {document_id:'paper',revision_id:'rev1',chunk_id:'c1',text:paragraph,page_no:2,page_numbers:[2],section_heading:'Methods',similarity_score:0.6,raw_similarity:0.6,bm25_score:4,rrf_score:0.03};
let stage = 3, retried = false;
const status = (id:string) => ({document_id:id,task_id:'local-task',stage,total_stages:5,stage_name:'Internal stage omitted',status:id === 'processing' || id === 'failed' && retried ? 'processing' : id === 'failed' ? 'error' : 'ready',progress:0,error:'Private diagnostic must not display',details:null});
const image = new Blob([Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAyAAAAFoCAIAAAAghggXAAAMmElEQVR4nO3caYyV1QHH4Xc2kGRM0A+i0S5ha8uiqLXWFZBFEa1WqyIWa611KSoVhIyCCAjiWlFRg9a9qQapMV0S4oYQl1j3LmjTStK6FJOqyKBU7jA048TbmxkZEP8swef5NHk558ybe8+Z+c3LZKpWNy4vAADIqQ6uBQCAwAIAyPMECwAgTGABAIQJLACAMIEFABAmsAAAwgQWAECYwAIACBNYAABhAgsAIExgAQCECSwAgDCBBQAQJrAAAMIEFgBAmMACAAgTWAAAYQILACBMYAEAhAksAIAwgQUAECawAADCBBYAQJjAAgAIE1gAAGECCwAgTGABAIQJLACAMIEFABAmsAAAwgQWAECYwAIACBNYAABhAgsAIExgAQCECSwAgDCBBQAQJrAAAMIEFgBAmMACAAgTWAAAYQILACBMYAEAhAksAIAwgQUAECawAADCBBYAQJjAAgAIE1gAAGECCwAgTGABAIQJLACAMIEFABAmsAAAwgQWAECYwAIACBNYAABhAgsAIKw2vSDAtmjKZbO39i2wec285CIvMdsOT7AAAMIEFgBAmMACAAgTWAAAYQILACBMYAEAhAksAIAwgQUAECawAADCBBYAQJjAAgAIE1gAAGECCwAgTGABAIQJLACAMIEFABAmsAAAwgQWAECYwAIACBNYAABhAgsAIExgAQCECSwAgDCBBQAQJrAAAMIEFgBAmMACAAgTWAAAYQILACBMYAEAhAksAIAwgQUAECawAADCBBYAQJjAAgAIE1gAAGECCwAgTGABAIQJLACAMIEFABAmsAAAwgQWAECYwAIACBNYAABhAgsAIExgAQCECSwAgDCBBQAQJrAAAMIEFgBAmMACAAgTWAAAYQILACBMYAEAhAksAIAwgQUAECawAADCBBYAQJjAAgAIq00vyLZlbMOYrX0LbF43XXGvlxhgW+MJFgBAmMACAAgTWAAAYQILACBMYAEAhAksAIAwgQUAECawAADCBBYAQJjAAgAIE1gAAGECCwAgTGABAIQJLACAMIEFABAmsAAAwgQWAECYwAIACBNYAABhAgsAIExgAQCECSwAgDCBBQAQJrAAAMIEFgBAmMACAAgTWAAAYQILACBMYAEAhAksAIAwgQUAECawAADCBBYAQJjAAgAIE1gAAGECCwAgTGABAIQJLACAMIEFABAmsAAAwgQWAECYwAIACBNYAABhAgsAIExgAQCECSwAgDCBBQAQJrAAAMIEFgBAmMACAAgTWAAAYQILACBMYAEAhAksAIAwgQUAECawAADCBBYAQJjAAgAIE1gAAGECCwAgTGABAIQJLACAMIEFABAmsAAAwgQWAECYwAIACBNYAABhAgsAIExgAQCECSwAAIEFALBt8wQLACBMYAEAhAksAIAwgQUAECawAADCBBYAQJjAAgAIE1gAAGECCwAgTGABAIQJLACAMIEFABAmsAAAwgQWAECYwAIACBNYAABhAgsAIExgAQCECSwAgDCBBQAQJrAAAMIEFgBAmMACAAgTWAAAYQILACBMYAEAhAksAIAwgQUAECawAADCBBYAQJjAAgAIE1gAAGECCwAgTGABAIQJLACAMIEFABAmsAAAwgQWAECYwAIACBNYAAACCwBg2+YJFgBAmMACAAgTWAAAYQILACBMYAEAhAksAIAwgQUAECawAADCBBYAQJjAAgAIE1gAAGECCwAgTGABAIQJLACAMIEFABAmsAAAwgQWAECYwAIACBNYAABhAgsAIExgAQCECSwAgDCBBQAQJrAAAMIEFgBAmMACAAgTWAAAYQILACBMYAEAhAksAIAwgQUAECawAADCBBYAQJjAAgAIE1gAAGECCwAgTGABAIQJLACAMIEFABAmsAAAwgQWAECYwAIACBNYAABhAgsAIExgAQCECSwAgDCBBQAQJrAAAMIEFgBAmMACAAgTWAAAYQILACBMYAEAhAksAIAwgQUAECawAADCBBYAQJjAAgAIE1gAAGECCwAgTGABAIQJLACAMIEFABAmsAAAwgQWAECYwAIACBNYAABhAgsAIKxqdePy9JoAAF9qnmABAIQJLACAMIEFABAmsAAAwgQWAECYwAIACBNYAABhAgsAIExgAQCECSwAgDCBBQAQJrAAAMIEFgBAmMACAAgTWAAAYbXpBdnmvPra3+bMvbmpqammpmbG1Mm7dut2+133/OS0UzdhqU2eWOnAwcOeXvRIZJHXly174cWXT/zBcV9wNdhax+pzHYc2g/c7eFD/vn2qqqqampomjv95vz7fKl8plUrHf/+YY44aWR7WOmXQoYecesrJn/cmgU0gsLZ/U2fMmjvnmm677PLo44uunXPj1bNn3n73vZsYWJs6cTPp0b17j+7dt/Zd8GUUPFabrK6u7o55NxdF8fd/vD51xqz77rmjfGX16tXnTZjUZYcuw4ceVr4IbEkCa/v33vvvf/zxmtYfXnfeaaeb59320UcfnXXuuHlzrz9w8LAhgwZ+8xu9Txl1YuUPx60fr1ixYvqsKz5YubKurm72jGn3P7CgcmKbwa0ftK529JEjZl997X/efbfU1HThuPP69e3z7nvvTZs5e2Vj41f22L3N7XUw6/Vly2ZcfuXKxlXHHXP0mNGjPnORys8+6oTjX3r5lcZVq84584whgwaWx+++225PPv3MkkcXbsFXnS/psZo0flzlpu14Z5Z3cputXnkujhg+dH1np6xXzx5vvf125ZUuXbqMP2/slddeN3zoYZv/xQA+g8Da/p0/9uzTfnr2IQcdMHLEEd/59r777D3gV/fPnzf3+qIoSmvWjBg+7MAD9v/MiVfPuWH40CEjDh/20O9+f/Ott01pmFSe+JnKq02befnok07o36/vv5e/c/74iQ/8+p5r59x4xPChI484/PEnlix8+JGNnHXf/AXjxp7To0f34046ZczoUR0s0rJOqbRT16533nrLm2+9dfpZY4cMGlg5/uHHHgu9nNDRsZp5xVWVm3aDO7N1J7fZ6pXn4uKp0zvY9q2efe75b/Tu1eZi7149//XGm94t2FoE1vbvmKNGDj700McXL77qF3OGDBp4zplnlP+puqbmu/vv137Kuubmlq/af3x+2uSLiqL43sgjhw4etL71WwdXrvbUM8+Wv7Kv/u/q5ubm5154cdqUi4uiGHjIQdXVNZXTO5h1wfnnLnz4kcVPPrXqww+LouhgkZbbWNd87NFHFUWxx+67r1q1aoPjYXMcqzabdiN3ZvtZ5XPRwTYulUqnn/WzdevW1dfXT7+kZUyltWvX1tbWloe1Xpx6ccPXv/ZVbz1sAQJrO/f++yv++cYbA/bsf+zRRw08+ODjRp1SGVg1NTXV1dVtOqmxcVWpqVQURXNz87p1LVeqq6vr6+srl20/uHK1tWvX3nLjnM6dOjU3N7/0yp+qq6vLYz5Z85NF291D+1kTGi4edtjg0SedMH/Bgy3fJ9a/SMvvo9TW7bjjpzdZVbXB8bA5jlWbTbuRO7P9rPK56GAbd/zLVX/+69JePXtscBiwmfgzDdu5qqriwobJy995pyiKFR98sNuu3VrzqPnTQiqrr69/fdmyoij+sHBhVdHybaBf3z6LliwpiuLBh357/U23VE5sP7jSgL32fHzR4qIonnz6mV/eeXfLlT37ty712BOLi/W0TvtZS5e+dvjQIR9/vGZNqbTBRao+LcX/L7gRnxSyx6rNpt3Indl+1hfcxitXNl53400/PvWH3l/YWjzB2s517dr10skNExom79C5c3V19YypU4qi2GfvAedPmDT3umsqRzZMHH9hw5Sdd96pX98+dZ06FUUx8YJxl1426/75C+rr6y+ffmnlxPaDK00aP276rCvm/+bBmtraaZMbWpeaPO2y++YvGLBn//bj1zfrpBOOH3P6mb1799xxx/o1a0obs0il8vi9+vfr0qXLF3shYaOOVZtN26lTXQc7s7yTO5j1ubZ96/8Gtv7hhtN/NGa/fffxtsHWUrW6cflW++SwOU2Zftmpo0/u3avnX5a+es2cG+66teUhHABsAQKL7dbSV1+76rrrd+jcuVQqXTRxQs8e/mIWAFuIwAIACPNL7gAAYQILACBMYAEAhAksAIAwgQUAECawAADCBBYAQJjAAgAIE1gAAGECCwAgTGABAIQJLACAMIEFABAmsAAAwgQWAECYwAIACBNYAABhAgsAIExgAQCECSwAgDCBBQAQJrAAAMIEFgBAmMACAAgTWAAAYQILACBMYAEAhAksAIAwgQUAECawAADCBBYAQJjAAgAosv4HG6TBNSl6s0MAAAAASUVORK5CYII='), character=>character.charCodeAt(0))], {type:'image/png'});
const overview = {total_requests:3,successful_requests:2,failed_requests:1,total_prompt_tokens:200,total_completion_tokens:40,total_tokens:240,total_cached_tokens:20,total_uncached_tokens:180,cache_hit_rate:10,request_cache_hit_rate:50,requests_with_cache_hits:1,pricing_available:false,estimated_cost_usd:null,average_latency_ms:350,daily_usage:[],timeline:[]};
api.apiClient.defaults.adapter = async config => {
 const url = new URL(config.url || '', 'http://fixture.test').pathname; let data: unknown;
 if(url==='/api/documents')data={documents:[{id:'paper',original_filename:filename,ingestion_status:'ready',created_at:timestamp},{id:'processing',original_filename:'Currently processing.pdf',ingestion_status:'processing',progress_stage:stage,progress_stage_name:'Internal stage',created_at:timestamp},{id:'failed',original_filename:'Needs another attempt.pdf',ingestion_status:'failed',last_error:'Private diagnostics',created_at:timestamp}]};
 else if(url.endsWith('/status'))data=status(url.split('/')[3]);
 else if(url.endsWith('/outline'))data={document_id:'paper',outline:[{element_id:'heading_1',text:'1. Methods',level:1,page_no:2}]};
 else if(url.endsWith('/tables'))data={document_id:'paper',count:1,tables:[table]};
 else if(url.endsWith('/figures'))data={document_id:'paper',count:1,figures:[figure]};
 else if(url.endsWith('/image'))data=image;
 else if(url.endsWith('/export'))data='# Methods\n'+paragraph;
 else if(url.endsWith('/retry')){stage=1;retried=true;data={};}
 else if(url.endsWith('/synthesis')){const question=JSON.parse(config.data).question;const outcome=params.get('outcome');if(outcome==='failed')throw {isAxiosError:true,response:{status:503,data:{detail:'Private database.job_vectors exception'}}};data={question,answer_text:outcome==='insufficient' ? 'The available passages do not answer this question.' : 'The observed median reading time was 12 minutes [1].',citations:outcome==='insufficient' ? [] : [{citation_id:1,chunk_id:'c1',page_numbers:[2],section_heading:'Methods',passage,relevance_score:0.6}],retrieved_passages:[passage],invalid_citations:[],model:'fixture-model',finish_reason:'stop',is_insufficient_evidence:outcome==='insufficient',outcome:outcome==='partial' ? 'partial' : outcome==='insufficient' ? 'insufficient_evidence':'answered'};}
 else if(url.endsWith('/search')){const query=JSON.parse(config.data).query;data={document_id:'paper',query,query_intent:'general',total_results:1,results:[passage]};}
 else if(url.includes('/admin/operations'))data={checked_at:timestamp,models:{jina:'fixture-embedding',groq:'fixture-generation'},services:['api','database','storage','worker','queue','jina','groq'].map(name=>({name,status:'unknown',detail:'Synthetic fixture observation; no live health check was run.'})),queue:{counts:{ready:1,processing:1,failed:1},recent_jobs:[{id:'processing',ingestion_status:'processing',progress_stage:3,attempt_count:2,updated_at:timestamp,error_category:null}]},events:[{timestamp,event:'fixture_failure',code:'database_statement_cancelled',db_error_type:'QueryCanceled',db_sqlstate:'57014',db_phase:'rpc_execution',db_duration:'1.0'}],diagnostics_scope:'Synthetic local test events only.'};
 else if(url.endsWith('/usage/overview'))data=overview;
 else if(url.endsWith('/usage/cache'))data={...overview,total_uncached_tokens:180,request_cache_hit_rate:50,timeline:[]};
 else if(url.endsWith('/usage/models'))data={models:[{model:'fixture-model',requests:3,successful_requests:2,failed_requests:1,prompt_tokens:200,completion_tokens:40,total_tokens:240,cached_tokens:20,cache_hit_rate:10,estimated_cost_usd:null,average_latency_ms:350}]};
 else if(url.endsWith('/usage/history'))data={page:1,page_size:20,total_records:1,total_pages:1,records:[{id:'local',timestamp,model:'fixture-model',prompt_tokens:100,completion_tokens:20,total_tokens:120,cached_tokens:10,latency_ms:350,success:true,error_type:null,cost_estimate_usd:null}]};
 else if(url==='/api/documents/paper')data=doc;
 else if(url==='/api/me')data={};
 else throw new Error('No local fixture for this endpoint');
 return {data,status:200,statusText:'OK',headers:{},config};
};
// All SDK methods reached by this test entry stay local.
if(supabase){
 supabase.auth.getSession = async () => ({data:{session:null},error:null});
 supabase.auth.signInWithPassword = async () => ({data:{user:null,session:null},error:null});
 supabase.auth.signUp = async () => ({data:{user:null,session:null},error:null});
 supabase.auth.signInWithOAuth = async () => ({data:{provider:'google',url:null},error:null});
}
function RouteMarker(){const current=useLocation();return <span hidden id="fixture-route">{current.pathname+current.search}</span>;}
function Preview(){
 const [signedOut,setSignedOut]=useState(guest);
 if(supabase)supabase.auth.signOut=async()=>{setSignedOut(true);return {error:null};};
 const account = {user_id:uid,email:'researcher@example.test',email_verified:true,avatar_url:null,profile:{role,display_name:'Local Researcher',avatar_path:null,is_active:true}} as const;
 const auth = {account:signedOut?null:account,session:signedOut?null:{access_token:'local',user:{id:uid,email:'researcher@example.test',app_metadata:{providers:['email']},identities:[{provider:'email'}]}},loading:false,error:null,isRecovery:false,refresh:async()=>signedOut?null:account,exitRecovery(){}} as React.ContextType<typeof AuthContext>;
 return <MemoryRouter initialEntries={[entry]}><AuthContext.Provider value={auth}><RouteMarker/><Routes>
 <Route path="/" element={<LandingPage/>}/><Route path="/library" element={<ProtectedRoute><LibraryPage/></ProtectedRoute>}/>
 {['/login','/register','/forgot-password','/reset-password'].map(path=><Route key={path} path={path} element={<AuthPage/>}/>)}
 <Route path="/auth/callback" element={<AuthCallback/>}/><Route path="/profile" element={<ProtectedRoute><ProfilePage/></ProtectedRoute>}/>
 <Route path="/workspace/:documentId" element={<ProtectedRoute><WorkspacePage/></ProtectedRoute>}/>
 <Route path="/evaluation" element={<Navigate to="/library" replace/>}/><Route path="/workspace/:documentId/evaluation" element={<Navigate to="/workspace/paper" replace/>}/>
 <Route path="/admin" element={<ProtectedRoute admin><AdminUsagePage/></ProtectedRoute>}/><Route path="/admin/usage" element={<ProtectedRoute admin><AdminUsagePage/></ProtectedRoute>}/>
 </Routes></AuthContext.Provider></MemoryRouter>;
}
createRoot(document.getElementById('root')!).render(<Preview/>);
