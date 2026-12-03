import { useEffect, useState } from 'react';
import { api, errorMessage } from './api';

export function useResource(path, token, revision = 0) {
  const key = JSON.stringify([path, token, revision]);
  const [result, setResult] = useState(null);

  useEffect(() => {
    if (!path) return undefined;
    const controller = new AbortController();
    api(path, { token, signal: controller.signal })
      .then(data => {
        if (!controller.signal.aborted) setResult({ key, data, error: null });
      })
      .catch(error => {
        if (!controller.signal.aborted) setResult({ key, data: null, error: errorMessage(error) });
      });
    return () => controller.abort();
  }, [path, token, key]);

  if (!path) return { data: null, error: null, loading: false };
  if (result?.key !== key) return { data: null, error: null, loading: true };
  return { ...result, loading: false };
}

export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  async function run(action) {
    setBusy(true);
    setError(null);
    try {
      return await action();
    } catch (failure) {
      setError(errorMessage(failure));
      return undefined;
    } finally {
      setBusy(false);
    }
  }
  return { run, busy, error };
}
