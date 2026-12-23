import {useCallback, useEffect, useRef, useState} from 'react';
import type {JobAccepted, ReportDetail} from '../api.gen';
import type {Job} from '../types';
import {request} from '../api';
import {reportResult} from './lab';

// One experiment a page starts as a background job: send it, follow the job in the shared job list
// (which the app polls while a job waits or runs) and read its report once the job is done. The
// last one is kept for this browser tab, so a page shows it again after a visit elsewhere.
export function useExperiment(key: string, jobs: Job[], loaded: boolean, refreshJobs: () => void) {
  const storage = `digitalfly.lab.${key}`;
  const [started, setStarted] = useState<{job: string; report: string | null} | null>(() => {
    try {
      const saved = JSON.parse(sessionStorage.getItem(storage) ?? 'null');
      return saved && typeof saved.job === 'string' ? saved : null;
    } catch {
      return null;
    }
  });
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const [detail, setDetail] = useState<ReportDetail | null>(null);
  const [readError, setReadError] = useState('');
  const job = started ? (jobs.find((j) => j.id === started.job) ?? null) : null;
  // The job just sent is not in the list until the next poll; it is not an orphan meanwhile.
  const justSent = useRef<string | null>(null);
  if (job && justSent.current === job.id) justSent.current = null;
  const done = job?.status === 'done' ? reportResult(job.result) : null;
  // A job from an earlier session of the server is gone from the list; its report may remain.
  const orphan =
    started && loaded && !job && justSent.current !== started.job ? started.report : null;
  const reportId = done?.report ?? orphan ?? null;
  const asked = useRef<string | null>(null);

  useEffect(() => {
    if (!reportId || asked.current === reportId) return;
    if (!done && job) return;
    asked.current = reportId;
    let cancelled = false;
    void request<ReportDetail>('GET', `/api/reports/${encodeURIComponent(reportId)}`).then((r) => {
      if (cancelled) return;
      if (r.ok) setDetail(r.data);
      else if (job) setReadError(r.error);
      else setStarted(null); // an old report that is gone: start empty
    });
    return () => {
      cancelled = true;
    };
  }, [reportId, done, job]);

  const submit = useCallback(
    async (path: string, body: unknown) => {
      setSending(true);
      setError('');
      setReadError('');
      const r = await request<JobAccepted>('POST', path, body);
      setSending(false);
      if (!r.ok) {
        setError(r.error);
        return false;
      }
      const next = {job: r.data.job.id, report: r.data.report};
      setDetail(null);
      asked.current = null;
      justSent.current = next.job;
      setStarted(next);
      try {
        sessionStorage.setItem(storage, JSON.stringify(next));
      } catch {
        // private windows may refuse; the result still shows until the page is left
      }
      refreshJobs();
      return true;
    },
    [refreshJobs, storage],
  );

  const clear = useCallback(() => {
    setStarted(null);
    setDetail(null);
    setError('');
    asked.current = null;
    try {
      sessionStorage.removeItem(storage);
    } catch {
      // nothing kept
    }
  }, [storage]);

  // An error belongs to the request that caused it: choosing another brain clears it.
  const clearError = useCallback(() => {
    setError('');
    setReadError('');
  }, []);

  return {submit, sending, error, readError, job, detail, clear, clearError, started};
}
