/**
 * Vanguard Sentinel — API Client
 * Fetch wrappers for all backend endpoints.
 */

const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

/**
 * Generic fetch wrapper with error handling and request timeout.
 * @param {string} endpoint - API route path
 * @param {RequestInit & { timeout?: number }} [options] - Fetch options and optional timeout in ms
 * @returns {Promise<any>}
 */
async function apiFetch(endpoint, options = {}) {
  const { timeout = 30000, headers: customHeaders, ...fetchOptions } = options;
  const controller = new AbortController();
  const id = setTimeout(() => controller.abort(), timeout);

  try {
    const url = `${API_BASE}${endpoint}`;
    const response = await fetch(url, {
      signal: controller.signal,
      ...fetchOptions,
      headers: {
        'Content-Type': 'application/json',
        ...customHeaders,
      },
    });

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: response.statusText }));
      throw new Error(error.detail || `API error: ${response.status}`);
    }

    return response.json();
  } finally {
    clearTimeout(id);
  }
}

/**
 * Check backend health.
 */
export async function checkHealth(timeout = 5000) {
  return apiFetch('/api/health', { timeout });
}

/**
 * Trigger data ingestion.
 */
export async function ingestData(options = {}) {
  return apiFetch('/api/ingest', { method: 'POST', ...options });
}

/**
 * Send a natural language query through the GraphRAG pipeline.
 * @param {string} query
 * @param {RequestInit & { timeout?: number }} [options]
 * @returns {Promise<any>}
 */
export async function queryGraph(query, options = {}) {
  return apiFetch('/api/query', {
    method: 'POST',
    body: JSON.stringify({ query }),
    ...options,
  });
}

/**
 * Fetch the full graph data for visualization.
 */
export async function fetchFullGraph(options = {}) {
  return apiFetch('/api/graph', options);
}

/**
 * Perform semantic search over log entries.
 */
export async function semanticSearch(query, topK = 5, options = {}) {
  return apiFetch('/api/search', {
    method: 'POST',
    body: JSON.stringify({ query, top_k: topK }),
    ...options,
  });
}

/**
 * Fetch a specific node and its 1-hop neighbors.
 * @param {string} nodeId
 * @param {RequestInit & { timeout?: number }} [options]
 * @returns {Promise<any>}
 */
export async function expandNode(nodeId, options = {}) {
  // node_id often contains # or / from neo4j elementIds, so we must encode it
  return apiFetch(`/api/graph/expand/${encodeURIComponent(nodeId)}`, options);
}

/**
 * Start the live event simulator.
 */
export async function startStream(interval = 5, options = {}) {
  return apiFetch(`/api/stream/start?interval=${interval}`, { method: 'POST', ...options });
}

/**
 * Stop the live event simulator.
 */
export async function stopStream(options = {}) {
  return apiFetch('/api/stream/stop', { method: 'POST', ...options });
}

/**
 * Get live stream status.
 */
export async function getStreamStatus(options = {}) {
  return apiFetch('/api/stream/status', options);
}

/**
 * Trigger an attack simulation burst.
 */
export async function simulateAttack(options = {}) {
  return apiFetch('/api/stream/simulate-attack', { method: 'POST', ...options });
}

/**
 * Generate an incident report from the current graph state.
 */
export async function generateReport(options = {}) {
  return apiFetch('/api/report/generate', options);
}

/**
 * Download the incident report as a markdown file.
 * @param {string} [filenamePrefix='sentinel-report']
 * @param {RequestInit & { timeout?: number }} [options]
 * @returns {Promise<any>}
 */
export async function downloadReport(filenamePrefix = 'sentinel-report', options = {}) {
  const data = await generateReport(options);
  const blob = new Blob([data.report], { type: 'text/markdown' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${filenamePrefix}-${new Date().toISOString().slice(0, 10)}.md`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
  return data;
}


