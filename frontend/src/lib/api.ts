/**
 * API Client for SiteScribe Backend
 */

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export interface WebsiteConfig {
  url: string;
  depth: number;
}

export interface Dataset {
  id: string;
  name: string;
  status: 'pending' | 'processing' | 'completed' | 'failed';
  progress: number;
  phase?: 'scraping' | 'ingestion' | 'complete' | 'error';
  message?: string;
  websites: Array<{
    url: string;
    depth: number;
    status?: 'pending' | 'processing' | 'completed' | 'failed';
    progress?: number;
    phase?: 'scraping' | 'ingestion';
    message?: string;
    pagesScraped?: number;
    totalPages?: number;
    error?: string;
  }>;
  createdAt: string;
  error?: string | null;
  user_id?: string | null;
}

// Cache for session to avoid multiple simultaneous requests
let sessionCache: { session: any; timestamp: number } | null = null;
let pendingSessionRequest: Promise<any> | null = null;
const SESSION_CACHE_TTL = 5000; // 5 seconds

/**
 * Get the current user ID from session
 */
async function getUserId(): Promise<string | null> {
  try {
    // Check cache first
    const now = Date.now();
    if (sessionCache && (now - sessionCache.timestamp) < SESSION_CACHE_TTL) {
      return sessionCache.session?.user?.id || null;
    }
    
    // If there's already a pending request, wait for it instead of making a new one
    if (pendingSessionRequest) {
      const session = await pendingSessionRequest;
      return session?.user?.id || null;
    }
    
    // Get user ID from Better Auth session
    const { authClient } = await import('./auth-client');
    
    // Create a promise for the session request
    pendingSessionRequest = authClient.getSession().then(({ data: session }) => {
      // Update cache
      sessionCache = { session, timestamp: Date.now() };
      pendingSessionRequest = null; // Clear pending request
      return session;
    }).catch((error) => {
      pendingSessionRequest = null; // Clear pending request on error
      throw error;
    });
    
    const session = await pendingSessionRequest;
    return session?.user?.id || null;
  } catch (error) {
    console.error('Error getting user ID:', error);
    return null;
  }
}

/**
 * Get headers with user ID (required for all API calls)
 */
async function getHeaders(): Promise<HeadersInit> {
  const headers: HeadersInit = {
    'Content-Type': 'application/json',
  };
  
  const userId = await getUserId();
  if (!userId) {
    throw new Error('Authentication required. Please log in to continue.');
  }
  
  headers['X-User-Id'] = userId;
  
  return headers;
}

export interface ProgressUpdate {
  dataset_id: string;
  phase: 'scraping' | 'ingestion' | 'complete' | 'error';
  status: string;
  progress: number;
  message: string;
  details?: Record<string, any>;
}

// Helper function to get formatted timestamp
const getTimestamp = () => {
  const now = new Date();
  return {
    timestamp: now.toISOString(),
    time: now.toLocaleTimeString('en-US', { hour12: false, fractionalSecondDigits: 3 })
  };
};

// Helper to log with timestamp
const logWithTime = (level: 'log' | 'warn' | 'error', ...args: any[]) => {
  const { timestamp, time } = getTimestamp();
  const [message, ...rest] = args;
  if (typeof message === 'string') {
    console[level](`[${time}] ${message}`, { timestamp, ...rest });
  } else {
    console[level](`[${time}]`, { timestamp }, message, ...rest);
  }
};

/**
 * Create a new dataset and start scraping/ingestion
 */
export async function createDataset(name: string, websites: WebsiteConfig[]): Promise<Dataset> {
  const headers = await getHeaders();
  const body = {
    name,
    websites,
  };
  
  const response = await fetch(`${API_BASE_URL}/api/datasets`, {
    method: 'POST',
    headers,
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    const error = await response.json();
    // Preserve the original error message for duplicate name detection
    const errorMessage = error.detail || 'Failed to create dataset';
    const errorWithStatus = new Error(errorMessage);
    // Add status code to error for better handling
    (errorWithStatus as any).status = response.status;
    throw errorWithStatus;
  }

  return response.json();
}

/**
 * Get all datasets
 */
export async function getDatasets(): Promise<Dataset[]> {
  const headers = await getHeaders();
  const response = await fetch(`${API_BASE_URL}/api/datasets`, {
    headers,
  });

  if (!response.ok) {
    throw new Error('Failed to fetch datasets');
  }

  return response.json();
}

/**
 * Get a specific dataset by ID
 */
export async function getDataset(datasetId: string): Promise<Dataset> {
  const headers = await getHeaders();
  const response = await fetch(`${API_BASE_URL}/api/datasets/${datasetId}`, {
    headers,
  });

  if (!response.ok) {
    throw new Error('Failed to fetch dataset');
  }

  return response.json();
}

/**
 * Get dataset status
 */
export async function getDatasetStatus(datasetId: string): Promise<Dataset> {
  const headers = await getHeaders();
  const response = await fetch(`${API_BASE_URL}/api/datasets/${datasetId}/status`, {
    headers,
  });

  if (!response.ok) {
    throw new Error('Failed to fetch dataset status');
  }

  return response.json();
}

/**
 * Get link results (URLs) from link_results.txt for a dataset
 */
export async function getLinkResults(datasetId: string, websiteIndex: number = 0): Promise<string[]> {
  const headers = await getHeaders();
  const url = new URL(`${API_BASE_URL}/api/datasets/${datasetId}/link-results-json`);
  url.searchParams.set('website_index', websiteIndex.toString());
  
  const response = await fetch(url.toString(), {
    headers,
  });

  if (!response.ok) {
    throw new Error('Failed to fetch link results');
  }

  const data = await response.json();
  return data.urls || [];
}

/**
 * Delete a dataset
 */
export async function deleteDataset(datasetId: string): Promise<void> {
  const headers = await getHeaders();
  const response = await fetch(`${API_BASE_URL}/api/datasets/${datasetId}`, {
    method: 'DELETE',
    headers,
  });

  if (!response.ok) {
    const error = await response.json();
    throw new Error(error.detail || 'Failed to delete dataset');
  }
}

/**
 * Delete a page from the vector database
 */
export async function deletePage(datasetId: string, websiteIndex: number, url: string): Promise<{ deleted_count: number }> {
  const headers = await getHeaders();
  const urlParams = new URLSearchParams({
    website_index: websiteIndex.toString(),
    url: url,
  });
  const response = await fetch(`${API_BASE_URL}/api/datasets/${datasetId}/pages?${urlParams}`, {
    method: 'DELETE',
    headers,
  });

  if (!response.ok) {
    const error = await response.json();
    throw new Error(error.detail || 'Failed to delete page');
  }

  return response.json();
}

/**
 * Delete a folder (all pages with URL prefix) from the vector database
 */
export async function deleteFolder(datasetId: string, websiteIndex: number, urlPrefix: string): Promise<{ deleted_count: number }> {
  const headers = await getHeaders();
  const urlParams = new URLSearchParams({
    website_index: websiteIndex.toString(),
    url_prefix: urlPrefix,
  });
  const response = await fetch(`${API_BASE_URL}/api/datasets/${datasetId}/folders?${urlParams}`, {
    method: 'DELETE',
    headers,
  });

  if (!response.ok) {
    const error = await response.json();
    throw new Error(error.detail || 'Failed to delete folder');
  }

  return response.json();
}

/**
 * Add a website or single link to an existing dataset
 * @param datasetId - The ID of the dataset to add to
 * @param url - The URL to add
 * @param depth - Crawl depth (0 for single link, >=1 for recursive crawl)
 */
export async function addWebsiteToDataset(datasetId: string, url: string, depth: number = 1): Promise<Dataset> {
  const headers = await getHeaders();
  const body = {
    url,
    depth,
  };
  
  const response = await fetch(`${API_BASE_URL}/api/datasets/${datasetId}/websites`, {
    method: 'POST',
    headers,
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    let errorMessage = 'Failed to add website to dataset';
    try {
      // Try to parse as JSON first
      const contentType = response.headers.get('content-type');
      if (contentType && contentType.includes('application/json')) {
        const error = await response.json();
        errorMessage = error.detail || error.message || JSON.stringify(error) || errorMessage;
      } else {
        // If not JSON, get as text
        const text = await response.text();
        errorMessage = text || response.statusText || errorMessage;
      }
    } catch (e) {
      // If parsing fails, use status text
      console.error('Error parsing error response:', e);
      errorMessage = response.statusText || `HTTP ${response.status}: ${response.statusText}` || errorMessage;
    }
    console.error('addWebsiteToDataset error:', { status: response.status, statusText: response.statusText, errorMessage });
    throw new Error(errorMessage);
  }

  return response.json();
}

/**
 * Chat with RAG using one or more datasets
 */
export interface ChatRequest {
  message: string;
  dataset_ids: string[];
  session_id?: string;  // Optional session ID to save messages
  n_results?: number;
  dataset_only?: boolean;  // If true, only use dataset (no internet fallback), with more lenient retrieval
}

export interface ChatResponse {
  answer: string;
  sources: Array<{
    title: string;
    url: string;
    date?: string;
    favicon_url?: string;
  }>;
  retrieved_docs: number;
  icon_url?: string | null;
  sources_type?: "external" | "internal" | null;
}

export async function chatWithDatasets(request: ChatRequest): Promise<ChatResponse> {
  const headers = await getHeaders();
  const body = {
    message: request.message,
    dataset_ids: request.dataset_ids,
    session_id: request.session_id,
    n_results: request.n_results || 5,
    dataset_only: request.dataset_only ?? false,
  };
  
  const response = await fetch(`${API_BASE_URL}/api/chat`, {
    method: 'POST',
    headers,
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    const error = await response.json();
    throw new Error(error.detail || 'Failed to send chat message');
  }

  return response.json();
}

/**
 * Chat session API functions
 */
export interface ChatSession {
  id: string;
  name: string;
  datasetIds: string[];
  messages: Array<{
    id: string;
    role: 'user' | 'assistant';
    content: string;
    timestamp: string;
    icon_url?: string | null;
  }>;
  createdAt: string;
  updatedAt: string;
}

export interface CreateChatSessionRequest {
  name: string;
  datasetIds: string[];
}

export interface UpdateChatSessionRequest {
  name?: string;
  datasetIds?: string[];
}

export async function getChatSessions(): Promise<ChatSession[]> {
  const headers = await getHeaders();
  const response = await fetch(`${API_BASE_URL}/api/chat/sessions`, {
    headers,
  });

  if (!response.ok) {
    throw new Error('Failed to fetch chat sessions');
  }

  return response.json();
}

export async function getChatSession(sessionId: string): Promise<ChatSession> {
  const headers = await getHeaders();
  const response = await fetch(`${API_BASE_URL}/api/chat/sessions/${sessionId}`, {
    headers,
  });

  if (!response.ok) {
    throw new Error('Failed to fetch chat session');
  }

  return response.json();
}

export async function createChatSession(request: CreateChatSessionRequest): Promise<ChatSession> {
  const headers = await getHeaders();
  const response = await fetch(`${API_BASE_URL}/api/chat/sessions`, {
    method: 'POST',
    headers,
    body: JSON.stringify(request),
  });

  if (!response.ok) {
    const error = await response.json();
    throw new Error(error.detail || 'Failed to create chat session');
  }

  return response.json();
}

export async function updateChatSession(
  sessionId: string,
  request: UpdateChatSessionRequest
): Promise<ChatSession> {
  const headers = await getHeaders();
  const response = await fetch(`${API_BASE_URL}/api/chat/sessions/${sessionId}`, {
    method: 'PUT',
    headers,
    body: JSON.stringify(request),
  });

  if (!response.ok) {
    const error = await response.json();
    throw new Error(error.detail || 'Failed to update chat session');
  }

  return response.json();
}

export async function deleteChatSession(sessionId: string): Promise<void> {
  const headers = await getHeaders();
  const response = await fetch(`${API_BASE_URL}/api/chat/sessions/${sessionId}`, {
    method: 'DELETE',
    headers,
  });

  if (!response.ok) {
    const error = await response.json();
    throw new Error(error.detail || 'Failed to delete chat session');
  }
}

/**
 * Fetch favicon with authentication and return as blob URL
 */
export async function getFaviconUrl(iconUrl: string): Promise<string | null> {
  if (!iconUrl) return null;
  
  try {
    const headers = await getHeaders();
    // Remove Content-Type for image requests
    const imageHeaders: HeadersInit = {
      'X-User-Id': headers['X-User-Id'] as string,
    };
    
    const fullUrl = iconUrl.startsWith('http') ? iconUrl : `${API_BASE_URL}${iconUrl}`;
    const response = await fetch(fullUrl, {
      headers: imageHeaders,
    });

    if (!response.ok) {
      console.error('Failed to fetch favicon:', response.status, response.statusText);
      return null;
    }

    const blob = await response.blob();
    return URL.createObjectURL(blob);
  } catch (error) {
    console.error('Error fetching favicon:', error);
    return null;
  }
}

/**
 * Convert URLs to a tree structure
 */
export function urlsToTree(urls: string[]): Array<{ id: string; name: string; children: any[]; summary?: string }> {
  const root: Record<string, any> = {};
  
  urls.forEach((url) => {
    try {
      const urlObj = new URL(url);
      const hostname = urlObj.hostname;
      const pathname = urlObj.pathname;
      
      // Initialize hostname node if it doesn't exist
      if (!root[hostname]) {
        root[hostname] = {
          id: hostname,
          name: hostname,
          children: [],
        };
      }
      
      // Parse path segments
      const segments = pathname.split('/').filter(Boolean);
      let currentLevel = root[hostname].children;
      let currentPath = hostname;
      
      segments.forEach((segment, index) => {
        currentPath = `${currentPath}/${segment}`;
        
        // Find or create node
        let existingNode = currentLevel.find((n: any) => n.name === segment);
        
        if (!existingNode) {
          existingNode = {
            id: currentPath,
            name: segment,
            children: [],
            summary: index === segments.length - 1 ? url : undefined,
          };
          currentLevel.push(existingNode);
        }
        
        currentLevel = existingNode.children;
      });
    } catch (error) {
      // Skip invalid URLs
      console.warn('Invalid URL:', url, error);
    }
  });
  
  return Object.values(root);
}

/**
 * Subscribe to progress updates via Server-Sent Events
 */
export async function subscribeToProgress(
  datasetId: string,
  onUpdate: (update: ProgressUpdate) => void,
  onError?: (error: Error) => void,
  onComplete?: () => void,
  userId?: string | null
): Promise<() => void> {
  // Get user ID if not provided (required for authentication)
  let authenticatedUserId = userId;
  if (!authenticatedUserId) {
    authenticatedUserId = await getUserId();
    if (!authenticatedUserId) {
      throw new Error('Authentication required. Please log in to continue.');
    }
  }
  
  // Note: EventSource doesn't support custom headers, so we pass userId as query param
  const url = `${API_BASE_URL}/api/datasets/${datasetId}/progress?user_id=${encodeURIComponent(authenticatedUserId)}`;
  
  logWithTime('log', `[SSE] Opening EventSource connection for dataset: ${datasetId}`, { url });
  
  const eventSource = new EventSource(url);

  eventSource.onopen = () => {
    logWithTime('log', `[SSE] Connection opened for dataset: ${datasetId}`, {
      readyState: eventSource.readyState
    });
  };

  eventSource.onmessage = (event) => {
    try {
      logWithTime('log', `[SSE] Raw message received for dataset: ${datasetId}`, {
        rawData: event.data,
        dataLength: event.data?.length
      });

      // Skip empty messages
      if (!event.data) {
        logWithTime('log', `[SSE] Skipping empty message for dataset: ${datasetId}`);
        return;
      }

      const dataStr = event.data.trim();
      
      // Skip empty strings or SSE comments (lines starting with :)
      if (dataStr === '' || dataStr.startsWith(':')) {
        if (dataStr.startsWith(':')) {
          logWithTime('log', `[SSE] Skipping heartbeat/comment for dataset: ${datasetId}`, { data: dataStr });
        }
        return;
      }

      // Handle completion signal (null JSON)
      if (dataStr === 'null') {
        logWithTime('log', `[SSE] Received completion signal (null) for dataset: ${datasetId}`);
        eventSource.close();
        onComplete?.();
        return;
      }

      // Try to parse JSON
      let data;
      try {
        data = JSON.parse(dataStr);
        logWithTime('log', `[SSE] Parsed JSON for dataset: ${datasetId}`, { data });
      } catch (parseError) {
        logWithTime('warn', `[SSE] JSON parse error for dataset: ${datasetId}`, {
          error: parseError,
          rawData: dataStr,
          dataLength: dataStr.length
        });
        
        // If parsing fails, check if it's a malformed SSE message
        // Sometimes SSE sends "data: " prefix in the data itself
        if (dataStr.startsWith('data: ')) {
          const actualData = dataStr.substring(6).trim();
          logWithTime('log', `[SSE] Attempting to parse with 'data: ' prefix removed for dataset: ${datasetId}`, {
            actualData
          });
          if (actualData === 'null') {
            eventSource.close();
            onComplete?.();
            return;
          }
          data = JSON.parse(actualData);
        } else {
          // Not a parseable message, skip it
          logWithTime('warn', `[SSE] Skipping unparseable SSE message for dataset: ${datasetId}`, { dataStr });
          return;
        }
      }

      // Handle parsed data
      if (data === null) {
        // Completion signal
        logWithTime('log', `[SSE] Received completion signal (parsed null) for dataset: ${datasetId}`);
        eventSource.close();
        onComplete?.();
      } else if (typeof data === 'object' && 'dataset_id' in data) {
        // Valid progress update
        logWithTime('log', `[SSE] Valid progress update received for dataset: ${datasetId}`, {
          phase: data.phase,
          status: data.status,
          progress: data.progress,
          message: data.message
        });
        onUpdate(data as ProgressUpdate);
      } else {
        // Unexpected data format
        logWithTime('warn', `[SSE] Received unexpected data format for dataset: ${datasetId}`, { data });
      }
    } catch (error) {
      // Only log unexpected errors
      logWithTime('error', `[SSE] Unexpected error in SSE handler for dataset: ${datasetId}`, {
        error,
        errorMessage: error instanceof Error ? error.message : String(error),
        stack: error instanceof Error ? error.stack : undefined
      });
      // Don't call onError for parsing issues, just log them
    }
  };

  // Handle error events from SSE
  eventSource.addEventListener('error', (event: any) => {
    logWithTime('error', `[SSE] Error event received for dataset: ${datasetId}`, {
      event,
      eventData: event.data,
      readyState: eventSource.readyState
    });
    
    if (event.data) {
      try {
        const errorData = JSON.parse(event.data);
        logWithTime('error', `[SSE] Parsed error event for dataset: ${datasetId}`, { errorData });
        onError?.(new Error(errorData.error || 'Progress stream error'));
      } catch {
        logWithTime('error', `[SSE] Error event (unparseable) for dataset: ${datasetId}`, { eventData: event.data });
      }
    }
  });

  eventSource.onerror = (error) => {
    logWithTime('error', `[SSE] onerror handler called for dataset: ${datasetId}`, {
      error,
      readyState: eventSource.readyState
    });
    
    // Only close on actual connection errors, not parsing errors
    if (eventSource.readyState === EventSource.CLOSED) {
      logWithTime('error', `[SSE] EventSource connection closed for dataset: ${datasetId}`);
      onError?.(new Error('Connection to progress stream closed'));
    }
    // Don't close on other errors - let the onmessage handler deal with them
  };

  // Return cleanup function
  return () => {
    logWithTime('log', `[SSE] Closing EventSource connection for dataset: ${datasetId}`);
    eventSource.close();
  };
}

