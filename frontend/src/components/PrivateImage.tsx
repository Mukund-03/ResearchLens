import { useEffect, useRef, useState } from 'react';
import type { ImgHTMLAttributes } from 'react';
import { apiClient } from '../api/client';
type Props = ImgHTMLAttributes<HTMLImageElement> & { onFetchError?: () => void };
export function PrivateImage({src, onFetchError, ...props}: Props) {
  const [url,setUrl]=useState<string>();
  const errorCallback=useRef(onFetchError);
  errorCallback.current=onFetchError;
  useEffect(()=>{
    const controller=new AbortController(); let objectUrl: string | undefined;
    setUrl(undefined);
    if (src) void apiClient.get<Blob>(src, {responseType:'blob',signal:controller.signal}).then(r=>{
      if (!controller.signal.aborted) {objectUrl=URL.createObjectURL(r.data); setUrl(objectUrl);}
    }).catch(()=>{ if (!controller.signal.aborted) errorCallback.current?.(); });
    return ()=>{controller.abort(); if(objectUrl) URL.revokeObjectURL(objectUrl);};
  },[src]);
  return url ? <img {...props} src={url}/> : <span role="img" aria-label={props.alt || 'Image unavailable'}>Image loading or unavailable</span>;
}
