import { useEffect, useRef, useState } from 'react';
import type { ImgHTMLAttributes } from 'react';
import { apiClient } from '../api/client';
import { useAuth } from '../auth/AuthProvider';
import { fetchFigureAssetBlob, figureAssetKey, figureImageLoader } from '../cache/figureCache';
import { observeImage } from '../cache/imageLoader';

type Props = ImgHTMLAttributes<HTMLImageElement> & {
  onFetchError?: () => void;
  documentId?: string;
  elementId?: string;
  revisionId?: string;
  expanded?: boolean;
};

export function PrivateImage({ src, onFetchError, documentId, elementId, revisionId = 'active',
  expanded = false, loading, className, onLoad, onError, ...props }: Props) {
  const { account } = useAuth();
  const userId = account?.user_id;
  const identity = JSON.stringify([userId, documentId, revisionId, elementId, src]);
  const isFigure = Boolean(documentId && elementId);
  const container = useRef<HTMLSpanElement>(null);
  const [visibleIdentity, setVisibleIdentity] = useState<string>();
  const [result, setResult] = useState<{ identity: string; url?: string; failed?: boolean; decoded?: boolean }>();
  const [attempt, setAttempt] = useState(0);
  const errorCallback = useRef(onFetchError);
  errorCallback.current = onFetchError;
  const visible = loading === 'eager' || !isFigure || visibleIdentity === identity;
  const current = result?.identity === identity ? result : undefined;

  useEffect(() => {
    if (visible || !container.current) return;
    return observeImage(container.current, () => setVisibleIdentity(identity));
  }, [identity, visible]);

  useEffect(() => {
    if (!visible || !src || !userId) return;
    const controller = new AbortController();
    let objectUrl: string | undefined;
    setResult({ identity });
    const url = isFigure && revisionId !== 'active' && revisionId !== 'v1'
      ? `${src}${src.includes('?') ? '&' : '?'}revision_id=${encodeURIComponent(revisionId)}` : src;
    const promise = isFigure
      ? fetchFigureAssetBlob(userId, documentId!, elementId!, url, controller.signal, revisionId)
      : apiClient.get<Blob>(src, { responseType: 'blob', signal: controller.signal }).then(r => r.data);
    void promise.then(blob => {
      if (controller.signal.aborted) return;
      objectUrl = URL.createObjectURL(blob);
      setResult({ identity, url: objectUrl });
    }).catch(() => {
      if (controller.signal.aborted) return;
      setResult({ identity, failed: true }); errorCallback.current?.();
    });
    return () => { controller.abort(); if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [identity, src, userId, documentId, elementId, revisionId, isFigure, visible, attempt]);

  // Hide old bytes immediately, before effects run on document/user changes.
  if (!isFigure) return current?.url ? <img {...props} className={className} src={current.url} onLoad={onLoad} onError={onError} />
    : <span className={className} role="img" aria-label={props.alt || 'Loading image'} />;

  return (
    <span ref={container} className={`relative flex items-center justify-center w-full min-h-[220px] max-h-[70vh] ${expanded ? 'h-[70vh]' : 'h-[320px]'}`} aria-busy={visible && !current?.decoded && !current?.failed}>
      {current?.url && !current.failed && <img {...props} loading="eager" className={className} src={current.url}
        style={{ ...props.style, maxHeight: '100%', maxWidth: '100%' }}
        onLoad={event => { setResult(value => value?.identity === identity ? { ...value, decoded: true } : value); onLoad?.(event); }}
        onError={event => { setResult({ identity, failed: true }); errorCallback.current?.(); onError?.(event); }} />}
      {!current?.decoded && !current?.failed && <span className="absolute inset-0 flex flex-col items-center justify-center gap-2 rounded bg-[#F5F4EE] text-[#73766F]" role="status">
        {visible && <span className="w-5 h-5 border-2 border-[#626B45] border-t-transparent rounded-full animate-spin" />}
        <span className="text-xs">{visible ? 'Loading image...' : 'Figure preview'}</span>
      </span>}
      {current?.failed && <span className="flex flex-col items-center gap-2 p-4 text-center text-[#73766F]" role="status">
        <span className="text-xs">Image could not be loaded.</span>
        <button type="button" className="rounded border border-[#EAE8E0] px-3 py-1.5 text-xs font-medium text-[#626B45] hover:bg-[#F5F4EE] cursor-pointer"
          onClick={event => {
            event.stopPropagation();
            if (userId && documentId && elementId) figureImageLoader.forget(figureAssetKey(userId, documentId, elementId, revisionId));
            setResult({ identity }); setAttempt(value => value + 1);
          }}>Retry image</button>
      </span>}
    </span>
  );
}
