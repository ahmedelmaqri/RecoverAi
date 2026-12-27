import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { ApiError, get, type User } from "./api";

export const UserContext = createContext<User | null>(null);
export const useUser = () => useContext(UserContext)!;

/** Lit une ressource et la relit régulièrement. path = null : rien à lire pour l'instant. */
export function useApi<T>(path: string | null, everyMs = 0, revision = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const current = useRef(path);
  current.current = path;

  const reload = useCallback(async () => {
    if (!path) return;
    try {
      const value = await get<T>(path);
      if (current.current !== path) return; // une réponse en retard ne remplace pas la page courante
      setData(value);
      setError(null);
    } catch (e) {
      if (current.current === path) setError(e as ApiError);
    }
  }, [path]);

  useEffect(() => {
    setData(null);
    setError(null);
  }, [path]);

  useEffect(() => {
    void reload();
    if (!everyMs) return;
    const id = setInterval(() => !document.hidden && void reload(), everyMs);
    return () => clearInterval(id);
  }, [reload, everyMs, revision]);

  return { data, error, reload };
}

/** Exécute une action de l'utilisateur : empêche le double clic et garde l'erreur affichable. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run };
}

export function useNow(everyMs = 1000) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), everyMs);
    return () => clearInterval(id);
  }, [everyMs]);
  return now;
}
