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
import { t } from '../i18n/index.ts';
import { useLang } from '../i18n/useLang.ts';
import { codeOf, describeError } from './errors';
import { readStudio, type Studio } from './studio-api';

export interface Toast {
  id: number;
  tone: 'info' | 'error';
  text: string;
  /** Rohcode für den Tooltip. */
  code?: string | null;
}

export interface StudioContextValue {
  studio: Studio | undefined;
  connected: boolean;
  helloError: string | null;
  toasts: Toast[];
  dismissToast(id: number): void;
  notify(text: string, tone?: Toast['tone'], code?: string | null): void;
  /** Meldet einen Fehler mit lesbarem Text; der Rohcode steht im Tooltip. */
  notifyError(err: unknown, prefix?: string): void;
}

/** Als Schlüssel oder Rohfehler gemerkt, damit der Text der Sprache folgt. */
type HelloProblem = { key: string } | { err: unknown };

const StudioCtx = createContext<StudioContextValue | null>(null);

let nextToastId = 1;

interface ToastState {
  items: Toast[];
}

type ToastAction = { type: 'push'; toast: Toast } | { type: 'dismiss'; id: number };

function toastReducer(state: ToastState, action: ToastAction): ToastState {
  switch (action.type) {
    case 'push':
      // Beim schnellen Prüfen entstehen viele Meldungen, und sie liegen über der
      // Liste: vom Üblichen nur die neueste zeigen, Fehler bleiben stehen.
      return { items: [...state.items.filter((item) => item.tone === 'error'), action.toast].slice(-4) };
    case 'dismiss':
      return { items: state.items.filter((item) => item.id !== action.id) };
    default:
      return state;
  }
}

export function StudioProvider({ children }: { children: ReactNode }): JSX.Element {
  const studio = useMemo(() => readStudio(), []);
  const [connected, setConnected] = useState(false);
  useLang();
  const [helloProblem, setHelloProblem] = useState<HelloProblem | null>(null);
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
      setHelloProblem({ key: 'common.hello.noBridge' });
      return undefined;
    }
    let cancelled = false;
    studio
      .call('hello', { protocol_version: 1 })
      .then((res) => {
        if (cancelled) return;
        const payload = res as { protocol_version?: number; features?: string[] } | undefined;
        if (payload?.protocol_version !== 1) {
          setHelloProblem({ key: 'common.hello.badProtocol' });
          return;
        }
        setConnected(true);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setHelloProblem({ err });
      });
    return () => {
      cancelled = true;
    };
  }, [studio]);

  const notify = useCallback((text: string, tone: Toast['tone'] = 'info', code: string | null = null) => {
    const toast: Toast = { id: nextToastId++, tone, text, code };
    dispatch({ type: 'push', toast });
    window.setTimeout(() => {
      if (mountedRef.current) dispatch({ type: 'dismiss', id: toast.id });
    }, tone === 'error' ? 9000 : 5500);
  }, []);

  const notifyError = useCallback(
    (err: unknown, prefix?: string) => {
      notify(`${prefix ? `${prefix} ` : ''}${describeError(err)}`, 'error', codeOf(err));
    },
    [notify],
  );

  const dismissToast = useCallback((id: number) => {
    dispatch({ type: 'dismiss', id });
  }, []);

  const helloError =
    helloProblem === null ? null : 'key' in helloProblem ? t(helloProblem.key) : describeError(helloProblem.err);
  const value = useMemo<StudioContextValue>(
    () => ({ studio, connected, helloError, toasts: toastState.items, dismissToast, notify, notifyError }),
    [studio, connected, helloError, toastState.items, dismissToast, notify, notifyError],
  );

  return <StudioCtx.Provider value={value}>{children}</StudioCtx.Provider>;
}

export function useStudio(): StudioContextValue {
  const ctx = useContext(StudioCtx);
  if (!ctx) throw new Error('useStudio must be used within StudioProvider');
  return ctx;
}
