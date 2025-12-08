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
  status: WorkflowStatus;
  progress: number;
  phase?: WorkflowPhase;
  message?: string;
  websites: Array<{
    url: string;
    depth: number;
    status?: WorkflowStatus;
    progress?: number;
    phase?: 'scraping' | 'embedding';  // Website-level phases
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

/**
 * Workflow phases - standardized names matching backend WorkflowPhase enum
 */
export type WorkflowPhase = 'initializing' | 'scraping' | 'embedding' | 'complete' | 'error';

/**
 * Workflow status - standardized names matching backend WorkflowStatus enum  
 */
export type WorkflowStatus = 'pending' | 'processing' | 'completed' | 'failed';

/**
 * Progress update from backend SSE stream.
 * Matches the ProgressUpdate model from backend/api/models.py
 */
export interface ProgressUpdate {
  dataset_id: string;
  phase: WorkflowPhase;
  status: WorkflowStatus;
  progress: number;
  message: string;
  
  // Website-specific fields (optional)
  website_index?: number;
  website_url?: string;
  website_progress?: number;
  website_status?: WorkflowStatus;
  
  // Additional details
  details?: Record<string, any>;
}

/**
 * Legacy type alias for backward compatibility
 * Maps old phase names to new ones
 */
export function normalizePhase(phase: string): WorkflowPhase {
  const mapping: Record<string, WorkflowPhase> = {
    'ingestion': 'embedding',  // Legacy name
    'scraping': 'scraping',
    'embedding': 'embedding',
    'complete': 'complete',
    'error': 'error',
    'initializing': 'initializing',
  };
  return mapping[phase.toLowerCase()] || 'scraping';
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
 * Options for subscribeToProgress
 */
export interface SubscribeToProgressOptions {
  /** Maximum reconnection attempts before giving up (default: 3) */
  maxRetries?: number;
  /** Delay between reconnection attempts in ms (default: 2000) */
  retryDelay?: number;
  /** Whether to enable automatic reconnection (default: true) */
  autoReconnect?: boolean;
}

/**
 * Subscribe to progress updates via Server-Sent Events with automatic reconnection.
 * 
 * Features:
 * - Automatic reconnection with exponential backoff
 * - Normalizes phase names (ingestion -> embedding)
 * - Handles heartbeats and completion signals
 * - Proper cleanup on close
 * 
 * @param datasetId - Dataset ID to subscribe to
 * @param onUpdate - Callback for progress updates
 * @param onError - Optional callback for errors
 * @param onComplete - Optional callback when stream completes
 * @param userId - Optional user ID (will be fetched if not provided)
 * @param options - Reconnection options
 * @returns Cleanup function to close the connection
 */
export async function subscribeToProgress(
  datasetId: string,
  onUpdate: (update: ProgressUpdate) => void,
  onError?: (error: Error) => void,
  onComplete?: () => void,
  userId?: string | null,
  options?: SubscribeToProgressOptions
): Promise<() => void> {
  const { maxRetries = 3, retryDelay = 2000, autoReconnect = true } = options || {};
  
  // Get user ID if not provided (required for authentication)
  let authenticatedUserId = userId;
  if (!authenticatedUserId) {
    authenticatedUserId = await getUserId();
    if (!authenticatedUserId) {
      throw new Error('Authentication required. Please log in to continue.');
    }
  }
  
  let retries = 0;
  let eventSource: EventSource | null = null;
  let closed = false;
  let reconnectTimeout: NodeJS.Timeout | null = null;
  
  const url = `${API_BASE_URL}/api/datasets/${datasetId}/progress?user_id=${encodeURIComponent(authenticatedUserId)}`;
  
  /**
   * Connect or reconnect to the SSE stream
   */
  function connect() {
    if (closed) return;
    
    logWithTime('log', `[SSE] Opening EventSource connection for dataset: ${datasetId}`, { 
      url,
      attempt: retries + 1,
      maxRetries: maxRetries + 1
    });
    
    eventSource = new EventSource(url);

    eventSource.onopen = () => {
      logWithTime('log', `[SSE] Connection opened for dataset: ${datasetId}`, {
        readyState: eventSource?.readyState
      });
      // Reset retries on successful connection
      retries = 0;
    };

    eventSource.onmessage = (event) => {
      try {
        // Skip empty messages
        if (!event.data) {
          return;
        }

        const dataStr = event.data.trim();
        
        // Skip empty strings or SSE comments (lines starting with :)
        if (dataStr === '' || dataStr.startsWith(':')) {
          return;
        }

        // Handle completion signal (null JSON)
        if (dataStr === 'null') {
          logWithTime('log', `[SSE] Received completion signal for dataset: ${datasetId}`);
          closed = true;
          eventSource?.close();
          onComplete?.();
          return;
        }

        // Try to parse JSON
        let data;
        try {
          data = JSON.parse(dataStr);
        } catch (parseError) {
          // Handle malformed SSE message with "data: " prefix
          if (dataStr.startsWith('data: ')) {
            const actualData = dataStr.substring(6).trim();
            if (actualData === 'null') {
              closed = true;
              eventSource?.close();
              onComplete?.();
              return;
            }
            data = JSON.parse(actualData);
          } else {
            logWithTime('warn', `[SSE] Skipping unparseable SSE message for dataset: ${datasetId}`);
            return;
          }
        }

        // Handle parsed data
        if (data === null) {
          // Completion signal
          logWithTime('log', `[SSE] Received completion signal (parsed null) for dataset: ${datasetId}`);
          closed = true;
          eventSource?.close();
          onComplete?.();
        } else if (typeof data === 'object' && 'dataset_id' in data) {
          // Valid progress update - normalize phase name
          const normalizedUpdate: ProgressUpdate = {
            ...data,
            phase: normalizePhase(data.phase),
            // Map legacy details fields to new structure
            website_index: data.website_index ?? data.details?.website_index,
            website_url: data.website_url ?? data.details?.website_url,
            website_progress: data.website_progress ?? data.details?.progress_pct,
            website_status: data.website_status ?? data.details?.website_status,
          };
          
          logWithTime('log', `[SSE] Progress update for dataset: ${datasetId}`, {
            phase: normalizedUpdate.phase,
            status: normalizedUpdate.status,
            progress: normalizedUpdate.progress,
            website_index: normalizedUpdate.website_index
          });
          
          onUpdate(normalizedUpdate);
        } else {
          logWithTime('warn', `[SSE] Received unexpected data format for dataset: ${datasetId}`, { data });
        }
      } catch (error) {
        logWithTime('error', `[SSE] Error in SSE handler for dataset: ${datasetId}`, {
          error,
          errorMessage: error instanceof Error ? error.message : String(error)
        });
      }
    };

    // Handle error events from SSE
    eventSource.addEventListener('error', (event: any) => {
      if (event.data) {
        try {
          const errorData = JSON.parse(event.data);
          logWithTime('error', `[SSE] Parsed error event for dataset: ${datasetId}`, { errorData });
          onError?.(new Error(errorData.error || 'Progress stream error'));
        } catch {
          // Unparseable error event
        }
      }
    });

    eventSource.onerror = () => {
      if (closed) return;
      
      logWithTime('error', `[SSE] Connection error for dataset: ${datasetId}`, {
        readyState: eventSource?.readyState,
        retries,
        maxRetries
      });
      
      // Close current connection
      eventSource?.close();
      eventSource = null;
      
      // Attempt reconnection if enabled and within retry limit
      if (autoReconnect && retries < maxRetries) {
        retries++;
        const delay = retryDelay * retries; // Exponential backoff
        
        logWithTime('log', `[SSE] Reconnecting in ${delay}ms (attempt ${retries}/${maxRetries})...`);
        
        reconnectTimeout = setTimeout(() => {
          if (!closed) {
            connect();
          }
        }, delay);
      } else if (!closed) {
        logWithTime('error', `[SSE] Max reconnection attempts reached for dataset: ${datasetId}`);
        onError?.(new Error('Max reconnection attempts reached'));
      }
    };
  }

  // Start initial connection
  connect();

  // Return cleanup function
  return () => {
    logWithTime('log', `[SSE] Closing EventSource connection for dataset: ${datasetId}`);
    closed = true;
    if (reconnectTimeout) {
      clearTimeout(reconnectTimeout);
    }
    eventSource?.close();
  };
}

