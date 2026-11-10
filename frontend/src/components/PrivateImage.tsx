import { useEffect, useRef, useState } from 'react';
import type { ImgHTMLAttributes } from 'react';
import { apiClient } from '../api/client';
import { useAuth } from '../auth/AuthProvider';
import { fetchFigureAssetBlob, getCachedFigureBlob } from '../cache/figureCache';

type Props = ImgHTMLAttributes<HTMLImageElement> & {
  onFetchError?: () => void;
  documentId?: string;
  elementId?: string;
};

/**
 * Safely create a Blob Object URL without throwing overload resolution or type errors.
 */
function createSafeBlobUrl(data: unknown): string | undefined {
  if (!data) return undefined;
  try {
    if (typeof URL === 'undefined' || typeof URL.createObjectURL !== 'function') {
      return undefined;
    }
    const blob = data instanceof Blob ? data : new Blob([data as BlobPart], { type: 'image/png' });
    return URL.createObjectURL(blob);
  } catch (err) {
    console.warn('PrivateImage: Failed to create object URL:', err);
    return undefined;
  }
}

export function PrivateImage({ src, onFetchError, documentId, elementId, ...props }: Props) {
  const { account } = useAuth();
  const userId = account?.user_id;

  // If cached blob already exists in memory, initialize object URL safely
  const [url, setUrl] = useState<string | undefined>(() => {
    if (userId && documentId && elementId) {
      try {
        const cached = getCachedFigureBlob(userId, documentId, elementId);
        if (cached) {
          return createSafeBlobUrl(cached);
        }
      } catch {
        return undefined;
      }
    }
    return undefined;
  });

  const errorCallback = useRef(onFetchError);
  errorCallback.current = onFetchError;

  useEffect(() => {
    const controller = new AbortController();
    let objectUrl: string | undefined;

    // Check if we already have it from cache
    if (userId && documentId && elementId) {
      try {
        const cached = getCachedFigureBlob(userId, documentId, elementId);
        if (cached) {
          objectUrl = createSafeBlobUrl(cached);
          if (objectUrl) {
            setUrl(objectUrl);
            return () => {
              if (objectUrl) URL.revokeObjectURL(objectUrl);
            };
          }
        }
      } catch {
        // Fall back to network fetch
      }
    }

    if (src) {
      const fetchPromise = (userId && documentId && elementId)
        ? fetchFigureAssetBlob(userId, documentId, elementId, src, controller.signal)
        : apiClient.get<Blob>(src, { responseType: 'blob', signal: controller.signal }).then((r) => r.data);

      void fetchPromise
        .then((blobData) => {
          if (!controller.signal.aborted) {
            objectUrl = createSafeBlobUrl(blobData);
            if (objectUrl) {
              setUrl(objectUrl);
            } else {
              errorCallback.current?.();
            }
          }
        })
        .catch(() => {
          if (!controller.signal.aborted) {
            errorCallback.current?.();
          }
        });
    }

    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [src, userId, documentId, elementId]);

  return url ? (
    <img {...props} src={url} />
  ) : (
    <span role="img" aria-label={props.alt || 'Image unavailable'}>
      Image loading or unavailable
    </span>
  );
}
