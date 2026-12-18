const API = 'http://localhost:8000/api';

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
  return _handleResponse(await _fetchWithTimeout(`${API}/screen-document`, { method: 'POST', body: data }, 90000));
}

export async function getCases() {
  return _handleResponse(await fetch(`${API}/cases`));
}

export async function getCaseDetail(caseId) {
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
