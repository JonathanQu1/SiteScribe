export interface TreeNode {
  id: string;
  name: string;
  children: TreeNode[];
  summary?: string;
}

export interface Dataset {
  id: string;
  name: string;
  status: 'pending' | 'processing' | 'completed' | 'failed';
  progress: number;
  phase?: 'scraping' | 'ingestion' | 'complete' | 'error';
  message?: string;
  websites: WebsiteConfig[];
  createdAt: string;
  error?: string | null;
}

export interface WebsiteConfig {
  url: string;
  depth: number;
  status?: 'pending' | 'processing' | 'completed' | 'failed';
  progress?: number;
  phase?: 'scraping' | 'ingestion';
  message?: string;
  pagesScraped?: number;
  totalPages?: number;
  error?: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
  icon_url?: string | null;
  sources_type?: "external" | "internal" | null;
}

export interface ChatSession {
  id: string;
  name: string;
  messages: ChatMessage[];
  datasetIds: string[];
  createdAt: string;
  updatedAt: string;
}

