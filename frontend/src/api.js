export const hosted = import.meta.env.MODE === 'vercel';
const API = hosted ? '/api' : 'http://localhost:8000/api';
const historyKey = 'vera-case-summaries-v1';

function readSummaries() {
  try {
    const rows = JSON.parse(sessionStorage.getItem(historyKey) || '[]');
    return Array.isArray(rows) ? rows : [];
  } catch {
    return [];
  }
}

async function _handleResponse(response) {
  if (!response.ok) {
    const text = await response.text();
    let detail = text;
    try { detail = JSON.parse(text)?.detail ?? text; } catch {}
    throw new Error(detail || `HTTP ${response.status}`);
  }
  return response.json();
}

function _fetchWithTimeout(url, options, timeoutMs = 60000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  return fetch(url, { ...options, signal: controller.signal })
    .then(res => { clearTimeout(timer); return res; })
    .catch(err => {
      clearTimeout(timer);
      if (err.name === 'AbortError') throw new Error('Request timed out. The backend may still be loading OCR models — try again in a few seconds.');
      throw err;
    });
}

export async function screenDocument(file) {
  const data = new FormData();
  data.append('file', file);
  if (hosted && file.size > 4 * 1024 * 1024) throw new Error('Upload a file of 4 MiB or less.');
  const result = await _handleResponse(await _fetchWithTimeout(`${API}/screen-document`, { method: 'POST', body: data }, hosted ? 120000 : 90000));
  if (hosted) {
    const summary = {
      case_id: result.case_id, timestamp: result.timestamp, document_type: result.module_results.ocr.detected_doc_type,
      risk_level: result.risk_level, risk_score: result.overall_risk_score, summary_only: true,
    };
    try {
      sessionStorage.setItem(historyKey, JSON.stringify([summary, ...readSummaries()].slice(0, 100)));
    } catch {
      // Screening still succeeds in browsers that disable session storage.
    }
  }
  return result;
}

export async function getCases() {
  if (hosted) return readSummaries();
  return _handleResponse(await fetch(`${API}/cases`));
}

export async function getCaseDetail(caseId) {
  if (hosted) {
    const row = readSummaries().find(item => item.case_id === caseId);
    if (!row) throw new Error('This case summary is no longer in this tab.');
    return row;
  }
  return _handleResponse(await fetch(`${API}/cases/${encodeURIComponent(caseId)}`));
}

export async function analyzeMetadata(file) {
  const data = new FormData();
  data.append('file', file);
  return _handleResponse(await _fetchWithTimeout(`${API}/analyze-metadata`, { method: 'POST', body: data }, 60000));
}

export async function analyzeTampering(file) {
  const data = new FormData();
  data.append('file', file);
  return _handleResponse(await _fetchWithTimeout(`${API}/analyze-tampering`, { method: 'POST', body: data }, 60000));
}
