import {useEffect, useState} from 'react';
import {request} from '../api';

// A GET that follows its address: the answer, an error in a sentence, and whether it is loading.
// The last answer stays while the next one loads, so drawings change in place instead of blinking.
export function useJson<T>(url: string | null): {
  data: T | null;
  error: string;
  loading: boolean;
  url: string | null;
} {
  const [answer, setAnswer] = useState<{url: string | null; data: T | null; error: string}>({
    url: null,
    data: null,
    error: '',
  });
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    if (!url) {
      setAnswer({url: null, data: null, error: ''});
      return;
    }
    let cancelled = false;
    setLoading(true);
    void request<T>('GET', url).then((r) => {
      if (cancelled) return;
      setLoading(false);
      setAnswer(r.ok ? {url, data: r.data, error: ''} : {url, data: null, error: r.error});
    });
    return () => {
      cancelled = true;
    };
  }, [url]);
  return {...answer, loading};
}
