import {
  API_BASE_URL,
  IS_API_CONNECTED,
  apiRequest,
  getStoredAccessToken,
} from './apiClient.js';

export const IS_DOCUMENT_API_CONNECTED = IS_API_CONNECTED;

export const SUPPORTED_DOCUMENT_EXTENSIONS = [
  '.xlsx',
  '.xls',
  '.csv',
  '.pdf',
  '.docx',
  '.doc',
  '.txt',
  '.json',
  '.xml',
  '.png',
  '.jpg',
  '.jpeg',
];

export const MAX_DOCUMENT_SIZE_BYTES = 15 * 1024 * 1024;

function assertConnected() {
  if (!IS_API_CONNECTED) {
    throw new Error(
      'FastAPI backend URL is not configured (VITE_API_BASE_URL).',
    );
  }
}

export function validateClientDocument(file) {
  if (!file) throw new Error('Please choose a document file to upload.');
  const lower = file.name.toLowerCase();
  const hasSupportedExt = SUPPORTED_DOCUMENT_EXTENSIONS.some((ext) =>
    lower.endsWith(ext),
  );
  if (!hasSupportedExt) {
    throw new Error(
      `Unsupported file format. Supported: ${SUPPORTED_DOCUMENT_EXTENSIONS.join(', ')}`,
    );
  }
  if (file.size <= 0) {
    throw new Error(`File "${file.name}" is empty (0 bytes).`);
  }
  if (file.size > MAX_DOCUMENT_SIZE_BYTES) {
    throw new Error(`File "${file.name}" exceeds the 15 MB upload limit.`);
  }
}

/**
 * Uploads any supported supplier/product document using FormData + XHR progress events.
 */
export function uploadProductDocument(file, onProgress) {
  assertConnected();
  validateClientDocument(file);

  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${API_BASE_URL}/api/documents/upload`);
    xhr.withCredentials = true;

    const token = getStoredAccessToken();
    if (token) {
      xhr.setRequestHeader('Authorization', `Bearer ${token}`);
    }

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && typeof onProgress === 'function') {
        const pct = Math.min(99, Math.round((event.loaded / event.total) * 100));
        onProgress(pct);
      }
    };

    xhr.onload = () => {
      let data = null;
      try {
        data = xhr.responseText ? JSON.parse(xhr.responseText) : null;
      } catch {
        data = { message: xhr.responseText };
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        if (typeof onProgress === 'function') onProgress(100);
        resolve(data);
        return;
      }
      const msg =
        data?.error?.message ||
        data?.detail ||
        data?.message ||
        `Upload failed with status ${xhr.status}.`;
      reject(new Error(msg));
    };

    xhr.onerror = () => {
      reject(
        new Error(
          `Unable to reach SmartShelf backend at ${API_BASE_URL}. Make sure FastAPI is running.`,
        ),
      );
    };

    const formData = new FormData();
    formData.append('file', file);
    xhr.send(formData);
  });
}

export async function fetchSupportedFormats() {
  assertConnected();
  return apiRequest('/api/documents/supported-formats');
}

export async function fetchDocumentJobs(limit = 25) {
  assertConnected();
  return apiRequest(`/api/documents/jobs?limit=${encodeURIComponent(limit)}`);
}

export async function fetchDocumentJob(jobId) {
  assertConnected();
  return apiRequest(`/api/documents/jobs/${encodeURIComponent(jobId)}`);
}

export async function submitDocumentFeedback(jobId, payload) {
  assertConnected();
  return apiRequest(`/api/documents/jobs/${encodeURIComponent(jobId)}/feedback`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function updateExtractedRows(jobId, rowsPayload) {
  assertConnected();
  return apiRequest(`/api/documents/jobs/${encodeURIComponent(jobId)}/rows`, {
    method: 'PUT',
    body: JSON.stringify({ rows: rowsPayload }),
  });
}

export async function confirmDocumentImport(jobId, payload = {}) {
  assertConnected();
  return apiRequest(
    `/api/documents/jobs/${encodeURIComponent(jobId)}/confirm-import`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  );
}

export async function fetchMLLearningHistory() {
  assertConnected();
  return apiRequest('/api/documents/learning/history');
}

export async function triggerManualRetrain() {
  assertConnected();
  return apiRequest('/api/documents/learning/retrain', {
    method: 'POST',
  });
}

export async function updateMLThresholds(highThreshold, mediumThreshold) {
  assertConnected();
  return apiRequest('/api/documents/learning/thresholds', {
    method: 'PUT',
    body: JSON.stringify({
      high_threshold: Number(highThreshold),
      medium_threshold: Number(mediumThreshold),
    }),
  });
}
