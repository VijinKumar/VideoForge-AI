import React,{useEffect,useState} from 'react';
import {Capacitor} from '@capacitor/core';
import {Filesystem,Directory} from '@capacitor/filesystem';
import {Share} from '@capacitor/share';

export async function saveFile(blob:Blob,name:string){
  if(Capacitor.isNativePlatform()){
    const data=await new Promise<string>((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(String(r.result).split(',')[1]);r.onerror=()=>reject(r.error);r.readAsDataURL(blob)});
    const file=await Filesystem.writeFile({path:name,data,directory:Directory.Cache});
    await Share.share({title:name,files:[file.uri]});
  }else{const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000)}
}
type LocalVideo={id:string;name:string;blob:Blob;created:number};
function db():Promise<IDBDatabase>{return new Promise((resolve,reject)=>{const r=indexedDB.open('videoforge-local-videos',1);r.onupgradeneeded=()=>r.result.createObjectStore('videos',{keyPath:'id'});r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error)})}
async function access<T>(mode:IDBTransactionMode,fn:(store:IDBObjectStore)=>IDBRequest<T>):Promise<T>{
  const d=await db();
  return new Promise((resolve,reject)=>{const tx=d.transaction('videos',mode);const r=fn(tx.objectStore('videos'));tx.oncomplete=()=>{d.close();resolve(r.result)};tx.onerror=tx.onabort=()=>{d.close();reject(tx.error||r.error||Error('Storage operation failed'))}})
}
export function LocalVideos({lang}:{lang:string}){
 const tr=(a:string,b:string)=>lang==='ta'?b:a;
 const [videos,setVideos]=useState<LocalVideo[]>([]),[selected,setSelected]=useState<LocalVideo>(),[url,setUrl]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const refresh=async()=>setVideos((await access('readonly',s=>s.getAll()) as LocalVideo[]).sort((a,b)=>b.created-a.created));
 useEffect(()=>{refresh().catch(e=>setError(String(e)))},[]);
 useEffect(()=>{if(!selected){setUrl('');return}const u=URL.createObjectURL(selected.blob);setUrl(u);return()=>URL.revokeObjectURL(u)},[selected]);
 async function add(file?:File){if(!file)return;setError('');setBusy(true);try{
   if(!/\.mp4$/i.test(file.name))throw Error('Choose an MP4 file');
   const header=new Uint8Array(await file.slice(0,16).arrayBuffer());if(String.fromCharCode(...header.slice(4,8))!=='ftyp')throw Error('Invalid MP4 container');
   const item={id:crypto.randomUUID(),name:file.name,blob:file.slice(0,file.size,'video/mp4'),created:Date.now()};
   await access('readwrite',s=>s.put(item));await refresh();setSelected(item);
 }catch(e){setError(String(e))}finally{setBusy(false)}}
 return <section className="panel"><h3>{tr('Imported videos','இறக்குமதி செய்த வீடியோக்கள்')}</h3>
 <label>{tr('Import MP4 from Colab or device','Colab அல்லது சாதனத்திலிருந்து MP4')}<input disabled={busy} type="file" accept="video/mp4,.mp4" onChange={e=>{const f=e.target.files?.[0];e.target.value='';void add(f)}}/></label>
 <small>{tr('Stored on this device. Keep a separate backup; browser storage can be cleared.','இந்த சாதனத்தில் சேமிக்கப்படும். தனி நகலை வைத்திருக்கவும்.')}</small>
 {videos.map(v=><article key={v.id}><strong>{v.name}</strong><div className="tabs"><button onClick={()=>setSelected(v)}>{tr('Preview','முன்னோட்டம்')}</button><button onClick={async()=>{if(!confirm(tr('Remove imported video?','வீடியோவை நீக்கவா?')))return;try{await access('readwrite',s=>s.delete(v.id));if(selected?.id===v.id)setSelected(undefined);await refresh()}catch(e){setError(String(e))}}}>{tr('Remove','நீக்கு')}</button></div></article>)}
 {selected&&url&&<><video controls playsInline src={url}/><button className="primary" onClick={()=>saveFile(selected.blob,selected.name).catch(e=>setError(String(e)))}>{tr('Download / Save video','வீடியோ பதிவிறக்கம்')}</button></>}
 {error&&<p role="alert">{error}</p>}
 </section>
}
