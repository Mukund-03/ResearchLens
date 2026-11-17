import { useEffect, useRef } from 'react';
export function useDialog(onClose: () => void) {
  const root = useRef<HTMLElement>(null);
  const callback = useRef(onClose); callback.current = onClose;
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const element = root.current;
    const items = () => Array.from(element?.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], input:not(:disabled), select, textarea, [tabindex="0"]') || []).filter(item => item.offsetParent !== null);
    items()[0]?.focus();
    const keydown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.preventDefault(); callback.current(); }
      if (event.key !== 'Tab') return;
      const list = items(); const first = list[0]; const last = list.at(-1);
      if (!list.length) { event.preventDefault(); return; }
      if (event.shiftKey && (document.activeElement === first || !element?.contains(document.activeElement))) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    };
    element?.addEventListener('keydown', keydown);
    return () => { element?.removeEventListener('keydown', keydown); previous?.focus(); };
  }, []);
  return root;
}
