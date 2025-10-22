export interface TreeNode {
  id: string;
  name: string;
  children: TreeNode[];
  summary?: string;
}

export interface Dataset {
  id: string;
  name: string;
  status: 'pending' | 'processing' | 'completed';
  progress: number;
  websites: WebsiteConfig[];
  createdAt: string;
}

export interface WebsiteConfig {
  url: string;
  depth: number;
  status?: 'pending' | 'processing' | 'completed';
  progress?: number;
  pagesScraped?: number;
  totalPages?: number;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
}

export interface ChatSession {
  id: string;
  name: string;
  messages: ChatMessage[];
  datasetIds: string[];
  createdAt: string;
  updatedAt: string;
}

