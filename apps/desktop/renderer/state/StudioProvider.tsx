import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { readStudio, type Studio } from './studio-api';

export interface Toast {
  id: number;
  tone: 'info' | 'error';
  text: string;
}

export interface StudioContextValue {
  studio: Studio | undefined;
  connected: boolean;
  helloError: string | null;
  toasts: Toast[];
  dismissToast(id: number): void;
  notify(text: string, tone?: Toast['tone']): void;
}

const StudioCtx = createContext<StudioContextValue | null>(null);

let nextToastId = 1;

interface ToastState {
  items: Toast[];
}

type ToastAction = { type: 'push'; toast: Toast } | { type: 'dismiss'; id: number };

function toastReducer(state: ToastState, action: ToastAction): ToastState {
  switch (action.type) {
    case 'push':
      return { items: [...state.items, action.toast] };
    case 'dismiss':
      return { items: state.items.filter((t) => t.id !== action.id) };
    default:
      return state;
  }
}

export function StudioProvider({ children }: { children: ReactNode }): JSX.Element {
  const studio = useMemo(() => readStudio(), []);
  const [connected, setConnected] = useState(false);
  const [helloError, setHelloError] = useState<string | null>(null);
  const [toastState, dispatch] = useReducer(toastReducer, { items: [] });
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!studio) {
      setHelloError('Desktop-Brücke nicht verfügbar');
      return undefined;
    }
    let cancelled = false;
    studio
      .call('hello', { protocol_version: 1 })
      .then((res) => {
        if (cancelled) return;
        const payload = res as { protocol_version?: number; features?: string[] } | undefined;
        if (payload?.protocol_version !== 1) {
          setHelloError('Unbekannte Protokollversion');
          return;
        }
        setConnected(true);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setHelloError(err instanceof Error ? err.message : 'Controller nicht erreichbar');
      });
    return () => {
      cancelled = true;
    };
  }, [studio]);

  const notify = useCallback((text: string, tone: Toast['tone'] = 'info') => {
    const toast: Toast = { id: nextToastId++, tone, text };
    dispatch({ type: 'push', toast });
    window.setTimeout(() => {
      if (mountedRef.current) dispatch({ type: 'dismiss', id: toast.id });
    }, tone === 'error' ? 9000 : 5500);
  }, []);

  const dismissToast = useCallback((id: number) => {
    dispatch({ type: 'dismiss', id });
  }, []);

  const value = useMemo<StudioContextValue>(
    () => ({ studio, connected, helloError, toasts: toastState.items, dismissToast, notify }),
    [studio, connected, helloError, toastState.items, dismissToast, notify],
  );

  return <StudioCtx.Provider value={value}>{children}</StudioCtx.Provider>;
}

export function useStudio(): StudioContextValue {
  const ctx = useContext(StudioCtx);
  if (!ctx) throw new Error('useStudio muss innerhalb von StudioProvider verwendet werden');
  return ctx;
}
