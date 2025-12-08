"use client";

import React, { useState, useCallback, useEffect, useRef } from 'react';
import { useSearchParams } from 'next/navigation';
import { toast } from 'sonner';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Separator } from '@/components/ui/separator';
import { Slider } from '@/components/ui/slider';
import { Badge } from '@/components/ui/badge';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible';
import { Checkbox } from '@/components/ui/checkbox';
import { Empty, EmptyHeader, EmptyTitle, EmptyDescription, EmptyMedia, EmptyContent } from '@/components/ui/empty';
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from '@/components/ui/tooltip';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { 
  MessageSquare, 
  Send, 
  Plus, 
  Database, 
  Trash2, 
  Globe, 
  ChevronDown, 
  ChevronsUpDown, 
  ChevronsDownUp,
  Loader2,
  Settings2,
  Edit3,
  Check,
  X,
  MoreHorizontal
} from 'lucide-react';
import { cn } from '@/lib/utils';
import type { ChatSession, ChatMessage, Dataset, TreeNode, WebsiteConfig } from '@/lib/types';
import { TreeNodeComponent } from '@/components/tree-node';
import { 
  getDatasets, 
  getLinkResults, 
  deletePage, 
  deleteFolder, 
  chatWithDatasets,
  getChatSessions,
  getChatSession,
  createChatSession,
  updateChatSession,
  deleteChatSession,
  getFaviconUrl
} from '@/lib/api';
import type { ChatSession as ApiChatSession } from '@/lib/api';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

const initialChatSessions: ChatSession[] = [];

const sampleTreeData: TreeNode[] = [];

// Component to render favicon with authentication
function FaviconImage({ iconUrl }: { iconUrl: string }) {
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let currentBlobUrl: string | null = null;
    let isMounted = true;
    
    if (iconUrl) {
      getFaviconUrl(iconUrl)
        .then(url => {
          if (!isMounted) {
            // Component unmounted, cleanup
            if (url) {
              URL.revokeObjectURL(url);
            }
            return;
          }
          if (url) {
            currentBlobUrl = url;
            setBlobUrl(url);
          } else {
            setError(true);
          }
        })
        .catch(() => {
          if (!isMounted) return;
          setError(true);
        });
    }

    // Cleanup blob URL on unmount or when iconUrl changes
    return () => {
      isMounted = false;
      if (currentBlobUrl) {
        URL.revokeObjectURL(currentBlobUrl);
      }
      // Cleanup previous blobUrl if it exists
      setBlobUrl(prev => {
        if (prev) {
          URL.revokeObjectURL(prev);
        }
        return null;
      });
    };
  }, [iconUrl]); // Only depend on iconUrl, not blobUrl

  if (error || !blobUrl) {
    return (
      <div className="w-6 h-6 rounded-sm bg-muted flex items-center justify-center">
        <MessageSquare className="h-4 w-4 text-muted-foreground" />
      </div>
    );
  }

  return (
    <img
      src={blobUrl}
      alt="Dataset icon"
      className="w-6 h-6 rounded-sm object-contain border border-border/20"
      onError={() => setError(true)}
    />
  );
}

// Interface for source data
interface SourceData {
  number: number;
  title: string;
  url: string;
  favicon_url?: string;
}

// Helper function to extract sources from message content
function extractSources(content: string): Map<number, string> {
  const sourcesMap = new Map<number, string>();
  
  // Find the Sources section
  const sourcesMatch = content.match(/## Sources\n\n([\s\S]*?)(?:\n\n---|$)/);
  if (!sourcesMatch) return sourcesMap;
  
  const sourcesText = sourcesMatch[1];
  // Parse each source line: "1. **Title** - https://url.com (timestamp)"
  const sourceLines = sourcesText.split('\n').filter(line => line.trim());
  
  sourceLines.forEach(line => {
    // Match: "1. **Title** - https://url.com" or "1. **Title** - https://url.com (timestamp)"
    const match = line.match(/^(\d+)\.\s+\*\*(.*?)\*\*\s*-\s*(https?:\/\/[^\s\(]+)/);
    if (match) {
      const sourceNum = parseInt(match[1], 10);
      const url = match[3];
      sourcesMap.set(sourceNum, url);
    }
  });
  
  return sourcesMap;
}

// Helper function to extract which source numbers are actually cited in the answer text
function extractCitedSourceNumbers(content: string): Set<number> {
  const citedNumbers = new Set<number>();
  
  // Remove the sources section to only look at the answer text
  const contentWithoutSources = content.replace(/## Sources\n\n[\s\S]*?(?:\n\n---|$)/, '');
  
  // Match citations like [1], [2], [1, 2], [1, 2, 3]
  const citationRegex = /\[(\d+(?:\s*,\s*\d+)*)\]/g;
  let match: RegExpExecArray | null;
  
  while ((match = citationRegex.exec(contentWithoutSources)) !== null) {
    const nums = match[1].split(',').map(n => parseInt(n.trim(), 10));
    nums.forEach(num => citedNumbers.add(num));
  }
  
  return citedNumbers;
}

// Helper function to extract full source data (with title)
// Only returns sources that are actually cited in the answer text
function extractSourcesData(content: string, responseSources?: Array<{ title: string; url: string; favicon_url?: string }>): SourceData[] {
  const sources: SourceData[] = [];
  
  // First, get which source numbers are actually cited in the answer
  const citedNumbers = extractCitedSourceNumbers(content);
  
  // Find the Sources section
  const sourcesMatch = content.match(/## Sources\n\n([\s\S]*?)(?:\n\n---|$)/);
  if (!sourcesMatch) return sources;
  
  const sourcesText = sourcesMatch[1];
  // Parse each source line: "1. **Title** - https://url.com (timestamp)"
  const sourceLines = sourcesText.split('\n').filter(line => line.trim());
  
  sourceLines.forEach(line => {
    // Match: "1. **Title** - https://url.com" or "1. **Title** - https://url.com (timestamp)"
    const match = line.match(/^(\d+)\.\s+\*\*(.*?)\*\*\s*-\s*(https?:\/\/[^\s\(]+)/);
    if (match) {
      const sourceNum = parseInt(match[1], 10);
      const title = match[2].trim();
      const url = match[3];
      
      // Only include sources that are actually cited in the answer
      if (citedNumbers.has(sourceNum)) {
        // Try to find matching source from response to get favicon_url
        const matchingSource = responseSources?.find(s => s.url === url);
        const favicon_url = matchingSource?.favicon_url;
        
        sources.push({ number: sourceNum, title, url, favicon_url });
      }
    }
  });
  
  return sources;
}

// Helper function to process citations in text nodes
function processCitations(children: React.ReactNode, sourcesMap: Map<number, string>): React.ReactNode {
  if (typeof children === 'string') {
    const parts: React.ReactNode[] = [];
    let lastIndex = 0;
    
    // Match citations like [1], [2], [1, 2], [1, 2, 3]
    const citationRegex = /\[(\d+(?:\s*,\s*\d+)*)\]/g;
    let match: RegExpExecArray | null;
    
    while ((match = citationRegex.exec(children)) !== null) {
      if (!match) break;
      
      // Add text before citation
      if (match.index > lastIndex) {
        parts.push(children.substring(lastIndex, match.index));
      }
      
      // Process citation numbers
      const citationNums = match[1].split(',').map(n => parseInt(n.trim(), 10));
      const matchIndex = match.index;
      
      // For multiple citations, show each as a separate badge
      citationNums.forEach((num, idx) => {
        const url = sourcesMap.get(num);
        if (url) {
          parts.push(
            <CitationBadge 
              key={`citation-${matchIndex}-${idx}`} 
              citationNum={num} 
              url={url}
            />
          );
        } else {
          // If URL not found, show as plain text
          parts.push(`[${num}]`);
        }
      });
      
      lastIndex = match.index + match[0].length;
    }
    
    // Add remaining text
    if (lastIndex < children.length) {
      parts.push(children.substring(lastIndex));
    }
    
    return parts.length > 0 ? parts : children;
  }
  
  if (Array.isArray(children)) {
    return children.map((child, index) => (
      <React.Fragment key={index}>
        {processCitations(child, sourcesMap)}
      </React.Fragment>
    ));
  }
  
  return children;
}

// Component to render citation with favicon
function CitationBadge({ citationNum, url }: { citationNum: number; url: string }) {
  const [faviconUrl, setFaviconUrl] = useState<string | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    // Get favicon from the URL's domain
    try {
      const urlObj = new URL(url);
      // Try to get favicon from Google's favicon service or the domain
      const faviconServiceUrl = `https://www.google.com/s2/favicons?domain=${urlObj.hostname}&sz=16`;
      setFaviconUrl(faviconServiceUrl);
    } catch {
      setError(true);
    }
  }, [url]);

  const handleClick = (e: React.MouseEvent) => {
    e.preventDefault();
    window.open(url, '_blank', 'noopener,noreferrer');
  };

  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>
          <button
            onClick={handleClick}
            className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-primary/10 hover:bg-primary/20 text-primary text-xs font-medium transition-colors cursor-pointer border border-primary/20"
            title={url}
          >
            {faviconUrl && !error ? (
              <img
                src={faviconUrl}
                alt=""
                className="w-3 h-3 rounded-sm object-contain"
                onError={() => setError(true)}
              />
            ) : (
              <Globe className="w-3 h-3" />
            )}
            <span>[{citationNum}]</span>
          </button>
        </TooltipTrigger>
        <TooltipContent>
          <p className="max-w-xs break-all">{url}</p>
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}

// Component to render a single source item
function SourceItem({ source }: { source: SourceData }) {
  const [faviconUrl, setFaviconUrl] = useState<string | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    // Use favicon_url from source if available
    if (source.favicon_url) {
      // If it's a relative URL (starts with /), make it absolute with API base URL
      if (source.favicon_url.startsWith('/')) {
        const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000';
        setFaviconUrl(`${API_BASE_URL}${source.favicon_url}`);
      } else {
        setFaviconUrl(source.favicon_url);
      }
    } else {
      // Fallback to Google favicon service
      try {
        const urlObj = new URL(source.url);
        const faviconServiceUrl = `https://www.google.com/s2/favicons?domain=${urlObj.hostname}&sz=16`;
        setFaviconUrl(faviconServiceUrl);
      } catch {
        setError(true);
      }
    }
  }, [source.url, source.favicon_url]);

  const handleClick = () => {
    window.open(source.url, '_blank', 'noopener,noreferrer');
  };

  return (
    <button
      onClick={handleClick}
      className="flex items-center gap-2 p-2 rounded-md hover:bg-accent/50 transition-colors text-left w-full group"
    >
      <div className="shrink-0">
        {faviconUrl && !error ? (
          <img
            src={faviconUrl}
            alt="Favicon"
            loading="eager"
            className="w-5 h-5 rounded-sm object-contain"
            style={{ width: '20px', height: '20px', marginRight: '8px', opacity: 1, transition: 'opacity 0.2s ease-in-out' }}
            onError={() => setError(true)}
          />
        ) : (
          <Globe className="w-5 h-5 text-muted-foreground" style={{ width: '20px', height: '20px', marginRight: '8px' }} />
        )}
      </div>
      <div className="flex-1 min-w-0">
        <div className="text-xs font-medium text-foreground truncate group-hover:text-primary">
          {source.title}
        </div>
        <div className="text-xs text-muted-foreground truncate">
          {source.url}
        </div>
      </div>
      <div className="shrink-0 text-xs text-muted-foreground font-medium">
        [{source.number}]
      </div>
    </button>
  );
}

// Component to render Sources section
function SourcesList({ sources, sourcesType, showEmptyState = true }: { 
  sources: SourceData[]; 
  sourcesType?: "external" | "internal" | null;
  showEmptyState?: boolean;
}) {
  const label = sourcesType === "external" ? "External Sources" : "Internal Sources";

  // If no sources and we should show empty state
  if (sources.length === 0) {
    if (!showEmptyState) return null;
    
    return (
      <div className="mt-4 pt-3 border-t border-border/50">
        <div className="text-xs font-semibold text-muted-foreground mb-2 uppercase tracking-wide">
          {label}
        </div>
        <div className="text-xs text-muted-foreground italic">
          No sources cited in this response
        </div>
      </div>
    );
  }

  return (
    <div className="mt-4 pt-3 border-t border-border/50">
      <div className="text-xs font-semibold text-muted-foreground mb-2 uppercase tracking-wide">
        {label} ({sources.length})
      </div>
      <div className="space-y-1">
        {sources.map((source) => (
          <SourceItem key={source.number} source={source} />
        ))}
      </div>
    </div>
  );
}

export default function ChatPage() {
  const searchParams = useSearchParams();
  const hasProcessedDatasetId = useRef(false);
  const scrollAreaRef = useRef<HTMLDivElement>(null);
  
  // Chat state
  const [chatSessions, setChatSessions] = useState<ChatSession[]>(initialChatSessions);
  const [currentSession, setCurrentSession] = useState<ChatSession | null>(null);
  const [messageInput, setMessageInput] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [isLoadingSession, setIsLoadingSession] = useState(false);
  
  // Auto-scroll to bottom when messages change - targets only the chat container
  const scrollToBottom = useCallback(() => {
    if (scrollAreaRef.current) {
      // Find the viewport element inside ScrollArea (it has data-radix-scroll-area-viewport attribute)
      const viewport = scrollAreaRef.current.querySelector('[data-radix-scroll-area-viewport]');
      if (viewport) {
        viewport.scrollTo({
          top: viewport.scrollHeight,
          behavior: 'smooth'
        });
      }
    }
  }, []);
  
  // Scroll to bottom when messages change or loading state changes
  useEffect(() => {
    // Small delay to ensure DOM is updated before scrolling
    const timeoutId = setTimeout(() => {
      scrollToBottom();
    }, 100);
    return () => clearTimeout(timeoutId);
  }, [currentSession?.messages, isLoading, scrollToBottom]);

  // Dataset state
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [selectedDatasetIds, setSelectedDatasetIds] = useState<string[]>(
    currentSession?.datasetIds || []
  );
  const [isLoadingDatasets, setIsLoadingDatasets] = useState(true);
  const [datasetOnlyMode, setDatasetOnlyMode] = useState(false);  // When true, only use dataset (no internet fallback)

  // Dataset editing state
  const [showDatasetPanel, setShowDatasetPanel] = useState(true);
  const [editingDataset, setEditingDataset] = useState<Dataset | null>(null);
  const [treeData, setTreeData] = useState<TreeNode[]>(sampleTreeData);
  const [expandAllTree, setExpandAllTree] = useState<boolean | undefined>(undefined);
  const [showAddSection, setShowAddSection] = useState(false);

  // Add website state
  const [newWebsiteUrl, setNewWebsiteUrl] = useState('');
  const [newWebsiteDepth, setNewWebsiteDepth] = useState(1);
  const [newIndividualUrl, setNewIndividualUrl] = useState('');
  const [isAddingWebsite, setIsAddingWebsite] = useState(false);
  const [isAddingUrl, setIsAddingUrl] = useState(false);

  // URL validation states
  const [newWebsiteUrlError, setNewWebsiteUrlError] = useState('');
  const [newIndividualUrlError, setNewIndividualUrlError] = useState('');

  // Session name editing
  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editingSessionName, setEditingSessionName] = useState('');

  // URL validation function
  const validateUrl = (url: string): string => {
    if (!url.trim()) {
      return '';
    }

    try {
      const urlToTest = url.startsWith('http://') || url.startsWith('https://') 
        ? url 
        : `https://${url}`;
      
      const urlObj = new URL(urlToTest);
      
      if (!['http:', 'https:'].includes(urlObj.protocol)) {
        return 'URL must use HTTP or HTTPS protocol';
      }
      
      if (!urlObj.hostname.includes('.') && urlObj.hostname !== 'localhost') {
        return 'Invalid domain name';
      }
      
      return '';
    } catch {
      return 'Please enter a valid URL (e.g., https://example.com)';
    }
  };

  // Load datasets and chat sessions on mount
  useEffect(() => {
    const loadData = async () => {
      try {
        setIsLoadingDatasets(true);
        
        // Load datasets
        const allDatasets = await getDatasets();
        // Only show completed datasets in chat (they're ready to use)
        const completedDatasets = allDatasets.filter(d => d.status === 'completed');
        setDatasets(completedDatasets);
        
        // Check if dataset ID is in URL query params
        const datasetIdFromUrl = searchParams.get('datasetId');
        
        if (datasetIdFromUrl && !hasProcessedDatasetId.current) {
          hasProcessedDatasetId.current = true;
          
          // Verify the dataset exists and is completed
          const dataset = completedDatasets.find(d => d.id === datasetIdFromUrl);
          
          if (dataset) {
            // Create a new chat session with this dataset selected
            try {
              const newSession = await createChatSession({
                name: `Chat with ${dataset.name}`,
                datasetIds: [datasetIdFromUrl]
              });
              
              // Load existing sessions first to get the full list
              const existingSessions = await getChatSessions();
              
              // Filter out any duplicate session (in case the new session is already in the list)
              const uniqueSessions = existingSessions.filter(s => s.id !== newSession.id);
              
              // Add the new session at the beginning, ensuring no duplicates
              setChatSessions([newSession, ...uniqueSessions]);
              setCurrentSession(newSession);
              setSelectedDatasetIds([datasetIdFromUrl]);
              setShowDatasetPanel(true);
              
              // Clean up URL by removing the query parameter
              window.history.replaceState({}, '', '/chat');
              
              toast.success(`Opened new chat with dataset "${dataset.name}"`);
            } catch (error) {
              console.error('Failed to create chat session:', error);
              toast.error('Failed to create chat session. Please try again.');
              hasProcessedDatasetId.current = false; // Reset on error
            }
          } else {
            toast.error('Dataset not found or not completed yet.');
            // Clean up URL
            window.history.replaceState({}, '', '/chat');
          }
        } else {
          // Normal flow: Load existing chat sessions
          const sessions = await getChatSessions();
          setChatSessions(sessions);
          
          // Load first session's full data if available
          if (sessions.length > 0) {
            const firstSession = await getChatSession(sessions[0].id);
            setCurrentSession(firstSession);
            setSelectedDatasetIds(firstSession.datasetIds);
          }
        }
      } catch (error) {
        console.error('Failed to load data:', error);
        toast.error('Failed to load data. Make sure the backend API is running.');
      } finally {
        setIsLoadingDatasets(false);
      }
    };
    
    loadData();
  }, [searchParams]);

  // Update selected datasets when session changes
  useEffect(() => {
    const loadSession = async () => {
      if (currentSession) {
        console.log('📋 Session changed:', currentSession.name);
        console.log('📊 Selected datasets:', currentSession.datasetIds);
        setSelectedDatasetIds(currentSession.datasetIds);
        
        // If session doesn't have messages loaded, fetch full session
        if (currentSession.messages.length === 0 && currentSession.id) {
          setIsLoadingSession(true);
          try {
            const fullSession = await getChatSession(currentSession.id);
            setCurrentSession(fullSession);
          } catch (error) {
            console.error('Failed to load session messages:', error);
          } finally {
            setIsLoadingSession(false);
          }
        }
      }
    };
    
    loadSession();
  }, [currentSession?.id]);

  const handleSendMessage = async () => {
    if (!messageInput.trim() || selectedDatasetIds.length === 0) return;

    // Auto-create a session if one doesn't exist
    let sessionToUse = currentSession;
    if (!sessionToUse) {
      try {
        const newSession = await createChatSession({
          name: 'New Chat',
          datasetIds: selectedDatasetIds
        });
        sessionToUse = newSession;
        // Filter out any duplicate session before adding
        setChatSessions(prev => {
          const uniqueSessions = prev.filter(s => s.id !== newSession.id);
          return [newSession, ...uniqueSessions];
        });
        setCurrentSession(newSession);
      } catch (error) {
        console.error('Failed to create session:', error);
        toast.error('Failed to create chat session. Please try again.');
        return;
      }
    }

    if (!sessionToUse) return;

    console.log('💬 Sending message:', messageInput);
    console.log('📊 Using datasets:', selectedDatasetIds);

    const newUserMessage: ChatMessage = {
      id: `msg-${Date.now()}`,
      role: 'user',
      content: messageInput,
      timestamp: new Date().toISOString()
    };

    // Update current session with new message
    const updatedSession = {
      ...sessionToUse,
      messages: [...sessionToUse.messages, newUserMessage],
      updatedAt: new Date().toISOString()
    };

    setCurrentSession(updatedSession);
    setChatSessions(prev => 
      prev.map(s => s.id === sessionToUse.id ? updatedSession : s)
    );
    
    const messageToSend = messageInput;
    setMessageInput('');
    setIsLoading(true);

    try {
      console.log('🤖 Sending to API...');
      console.log('📦 Dataset-only mode:', datasetOnlyMode);
      const response = await chatWithDatasets({
        message: messageToSend,
        dataset_ids: selectedDatasetIds,
        session_id: sessionToUse.id,  // Save messages to database
        n_results: 5,
        dataset_only: datasetOnlyMode
      });

      console.log('✅ Received response:', response);
      console.log('📎 Icon URL from response:', response.icon_url);
      console.log('📎 Sources type from response:', response.sources_type);

      // Reload session from API to get saved messages with proper IDs (including sources_type)
      const reloadedSession = await getChatSession(sessionToUse.id);
      console.log('📋 Reloaded session messages:', reloadedSession.messages.map(m => ({
        id: m.id,
        role: m.role,
        hasIcon: !!(m as ChatMessage).icon_url,
        icon_url: (m as ChatMessage).icon_url,
        sources_type: (m as ChatMessage).sources_type
      })));
      
      setCurrentSession(reloadedSession);
      setChatSessions(prev => 
        prev.map(s => s.id === sessionToUse.id ? reloadedSession : s)
      );
    } catch (error) {
      console.error('❌ Error sending message:', error);
      toast.error(error instanceof Error ? error.message : 'Failed to send message. Please try again.');
      
      // Add error message to chat
      const errorMessage: ChatMessage = {
        id: `msg-${Date.now()}`,
        role: 'assistant',
        content: `Sorry, I encountered an error: ${error instanceof Error ? error.message : 'Unknown error'}`,
        timestamp: new Date().toISOString()
      };

      const finalSession = {
        ...updatedSession,
        messages: [...updatedSession.messages, errorMessage],
        updatedAt: new Date().toISOString()
      };

      setCurrentSession(finalSession);
      setChatSessions(prev => 
        prev.map(s => s.id === sessionToUse.id ? finalSession : s)
      );
    } finally {
      setIsLoading(false);
    }
  };

  // Helper function to check if a session is empty (no messages)
  const isSessionEmpty = (session: ChatSession | null): boolean => {
    return session !== null && session.messages.length === 0;
  };

  const handleNewChat = async () => {
    console.log('✨ Creating new chat session');
    console.log('📊 Initial datasets:', selectedDatasetIds);
    
    // Check if there's already an empty active chat
    if (currentSession && isSessionEmpty(currentSession)) {
      // Already have an empty chat active, just show it
      setShowDatasetPanel(true);
      return;
    }

    // Check if there's an empty chat in the list that we can reuse
    // We need to check each session by loading its full data to see if it's truly empty
    for (const session of chatSessions) {
      try {
        const fullSession = await getChatSession(session.id);
        if (isSessionEmpty(fullSession)) {
          // Found an empty session, switch to it
          setCurrentSession(fullSession);
          setSelectedDatasetIds(fullSession.datasetIds);
          setShowDatasetPanel(true);
          return;
        }
      } catch (error) {
        console.error('Failed to check session:', error);
        // Continue checking other sessions
      }
    }
    
    // No empty chat exists, create a new one
    await createNewChatSession();
  };

  const createNewChatSession = async () => {
    try {
      // Delete any existing empty sessions before creating a new one
      // But only if there are non-empty sessions (keep one empty chat if it's the only one)
      const hasNonEmptySessions = chatSessions.some(s => !isSessionEmpty(s));
      if (hasNonEmptySessions) {
        const emptySessions = chatSessions.filter(s => isSessionEmpty(s));
        for (const emptySession of emptySessions) {
          try {
            await deleteChatSession(emptySession.id);
            setChatSessions(prev => prev.filter(s => s.id !== emptySession.id));
            console.log('🗑️ Deleted existing empty session:', emptySession.id);
          } catch (error) {
            console.error('Failed to delete empty session:', error);
          }
        }
      }

      const newSession = await createChatSession({
        name: 'New Chat',
        datasetIds: selectedDatasetIds
      });
      
      // Filter out any duplicate session before adding
      setChatSessions(prev => {
        const uniqueSessions = prev.filter(s => s.id !== newSession.id);
        return [newSession, ...uniqueSessions];
      });
      setCurrentSession(newSession);
      // Automatically show dataset panel for new chats
      setShowDatasetPanel(true);
      toast.success('New chat session created');
    } catch (error) {
      console.error('Failed to create chat session:', error);
      toast.error('Failed to create chat session. Please try again.');
    }
  };

  const handleDeleteSession = async (sessionId: string) => {
    console.log('🗑️ Deleting session:', sessionId);
    
    try {
      await deleteChatSession(sessionId);
      const filteredSessions = chatSessions.filter(s => s.id !== sessionId);
      setChatSessions(filteredSessions);
      if (currentSession?.id === sessionId) {
        // Load full session data for the new current session if available
        if (filteredSessions.length > 0) {
          setIsLoadingSession(true);
          try {
            const newCurrent = await getChatSession(filteredSessions[0].id);
            setCurrentSession(newCurrent);
            setSelectedDatasetIds(newCurrent.datasetIds);
          } finally {
            setIsLoadingSession(false);
          }
        } else {
          setCurrentSession(null);
          setSelectedDatasetIds([]);
        }
      }
      toast.success('Chat session deleted');
    } catch (error) {
      console.error('Failed to delete chat session:', error);
      toast.error('Failed to delete chat session. Please try again.');
      setIsLoadingSession(false);
    }
  };

  const handleDatasetToggle = async (datasetId: string) => {
    setSelectedDatasetIds(prev => {
      const isRemoving = prev.includes(datasetId);
      const newIds = isRemoving 
        ? prev.filter(id => id !== datasetId)
        : [...prev, datasetId];
      
      console.log(isRemoving ? '➖ Removing dataset:' : '➕ Adding dataset:', datasetId);
      console.log('📊 Updated dataset selection:', newIds);
      
      // Update current session's dataset IDs in database
      if (currentSession) {
        updateChatSession(currentSession.id, { datasetIds: newIds })
          .then(updatedSession => {
            setCurrentSession(updatedSession);
            setChatSessions(prev => 
              prev.map(s => s.id === currentSession.id ? updatedSession : s)
            );
          })
          .catch(error => {
            console.error('Failed to update session datasets:', error);
          });
      }
      
      return newIds;
    });
  };

  const handleEditDataset = (dataset: Dataset) => {
    setEditingDataset(dataset);
    setShowDatasetPanel(true);
  };

  const handleAddWebsiteToDataset = async () => {
    const error = validateUrl(newWebsiteUrl);
    if (error) {
      setNewWebsiteUrlError(error);
      return;
    }

    if (newWebsiteUrl.trim()) {
      setIsAddingWebsite(true);
      await new Promise(resolve => setTimeout(resolve, 1500));
      
      try {
        const url = new URL(newWebsiteUrl.startsWith('http') ? newWebsiteUrl : `https://${newWebsiteUrl}`);
        const basePath = `${url.hostname}${url.pathname}`;
        
        setTreeData(prevTree => {
          const newTree = JSON.parse(JSON.stringify(prevTree));
          const pathSegments = basePath.split('/').filter(Boolean);
          let currentLevel = newTree;
          let currentPath = '';
          
          pathSegments.forEach((segment, index) => {
            currentPath = currentPath ? `${currentPath}/${segment}` : segment;
            let existingNode = currentLevel.find((n: TreeNode) => n.name === segment);
            
            if (!existingNode) {
              existingNode = {
                id: currentPath,
                name: segment,
                children: [],
                summary: index === pathSegments.length - 1 ? `Crawl depth: ${newWebsiteDepth}` : undefined
              };
              currentLevel.push(existingNode);
            }
            
            currentLevel = existingNode.children;
          });
          
          return newTree;
        });
        
        setNewWebsiteUrl('');
        setNewWebsiteDepth(1);
        setNewWebsiteUrlError('');
        toast.success('Website added to dataset');
      } catch (error) {
        console.error('Invalid URL:', error);
        setNewWebsiteUrlError('Failed to add URL. Please check the format.');
        toast.error('Failed to add website');
      } finally {
        setIsAddingWebsite(false);
      }
    }
  };

  const handleAddIndividualUrlToDataset = async () => {
    const error = validateUrl(newIndividualUrl);
    if (error) {
      setNewIndividualUrlError(error);
      return;
    }

    if (newIndividualUrl.trim()) {
      setIsAddingUrl(true);
      await new Promise(resolve => setTimeout(resolve, 1500));
      
      try {
        const url = new URL(newIndividualUrl.startsWith('http') ? newIndividualUrl : `https://${newIndividualUrl}`);
        const fullPath = `${url.hostname}${url.pathname}`;
        
        setTreeData(prevTree => {
          const newTree = JSON.parse(JSON.stringify(prevTree));
          const pathSegments = fullPath.split('/').filter(Boolean);
          let currentLevel = newTree;
          let currentPath = '';
          
          pathSegments.forEach((segment, index) => {
            currentPath = currentPath ? `${currentPath}/${segment}` : segment;
            let existingNode = currentLevel.find((n: TreeNode) => n.name === segment);
            
            if (!existingNode) {
              existingNode = {
                id: currentPath,
                name: segment,
                children: [],
                summary: index === pathSegments.length - 1 ? 'Individual URL' : undefined
              };
              currentLevel.push(existingNode);
            }
            
            currentLevel = existingNode.children;
          });
          
          return newTree;
        });
        
        setNewIndividualUrl('');
        setNewIndividualUrlError('');
        toast.success('Individual URL added to dataset');
      } catch (error) {
        console.error('Invalid URL:', error);
        setNewIndividualUrlError('Failed to add URL. Please check the format.');
        toast.error('Failed to add URL');
      } finally {
        setIsAddingUrl(false);
      }
    }
  };

  // Helper function to find a node by ID in the tree
  const findNodeById = useCallback((nodes: TreeNode[], nodeId: string): TreeNode | null => {
    for (const node of nodes) {
      if (node.id === nodeId) {
        return node;
      }
      if (node.children && node.children.length > 0) {
        const found = findNodeById(node.children, nodeId);
        if (found) {
          return found;
        }
      }
    }
    return null;
  }, []);

  // Helper function to collect all URLs from a node and its children
  const collectUrlsFromNode = useCallback((node: TreeNode): string[] => {
    const urls: string[] = [];
    if (node.summary) {
      urls.push(node.summary);
    }
    if (node.children && node.children.length > 0) {
      for (const child of node.children) {
        urls.push(...collectUrlsFromNode(child));
      }
    }
    return urls;
  }, []);

  // Helper function to construct URL prefix from node ID
  const constructUrlPrefix = useCallback((nodeId: string, allUrls: string[]): string | null => {
    const pathParts = nodeId.split('/');
    if (pathParts.length < 1) return null;

    for (const url of allUrls) {
      try {
        const urlObj = new URL(url);
        const urlPath = `${urlObj.hostname}${urlObj.pathname}`;
        if (urlPath.startsWith(nodeId) || urlPath.includes(nodeId)) {
          const pathIndex = url.indexOf(nodeId);
          if (pathIndex !== -1) {
            const prefix = url.substring(0, pathIndex + nodeId.length);
            return prefix.endsWith('/') ? prefix : prefix + '/';
          }
        }
      } catch (e) {
        continue;
      }
    }
    return null;
  }, []);

  const handleRemoveNode = useCallback(async (nodeId: string) => {
    if (!editingDataset) {
      toast.error('No dataset selected for editing');
      return;
    }

    const node = findNodeById(treeData, nodeId);
    if (!node) {
      toast.error('Node not found');
      return;
    }

    try {
      const isPage = !!node.summary && (!node.children || node.children.length === 0);
      const isFolder = node.children && node.children.length > 0;

      if (isPage && node.summary) {
        const result = await deletePage(editingDataset.id, 0, node.summary);
        toast.success(`Deleted page from vector database (${result.deleted_count} document(s))`);
      } else if (isFolder) {
        const allUrls = await getLinkResults(editingDataset.id, 0);
        const urlPrefix = constructUrlPrefix(nodeId, allUrls);
        
        if (urlPrefix) {
          const result = await deleteFolder(editingDataset.id, 0, urlPrefix);
          toast.success(`Deleted folder from vector database (${result.deleted_count} document(s))`);
        } else {
          const urlsToDelete = collectUrlsFromNode(node);
          if (urlsToDelete.length > 0) {
            let deletedCount = 0;
            for (const url of urlsToDelete) {
              try {
                const result = await deletePage(editingDataset.id, 0, url);
                deletedCount += result.deleted_count;
              } catch (error) {
                console.error(`Error deleting URL ${url}:`, error);
              }
            }
            toast.success(`Deleted folder from vector database (${deletedCount} document(s))`);
          } else {
            toast.warning('No URLs found to delete for this folder');
            return;
          }
        }
      } else {
        toast.warning('Cannot determine node type');
        return;
      }

      setTreeData(prevTree => {
        const filterNodes = (nodes: TreeNode[]): TreeNode[] => {
          return nodes
            .filter(node => node.id !== nodeId)
            .map(node => ({
              ...node,
              children: node.children ? filterNodes(node.children) : [],
            }));
        };
        return filterNodes(prevTree);
      });
    } catch (error) {
      console.error('Error deleting node:', error);
      toast.error(error instanceof Error ? error.message : 'Failed to delete from vector database');
    }
  }, [editingDataset, treeData, findNodeById, collectUrlsFromNode, constructUrlPrefix]);

  const startEditingSession = (session: ChatSession) => {
    setEditingSessionId(session.id);
    setEditingSessionName(session.name);
  };

  const saveSessionName = async () => {
    if (editingSessionId && editingSessionName.trim()) {
      try {
        const updatedSession = await updateChatSession(editingSessionId, {
          name: editingSessionName.trim()
        });
        
        setChatSessions(prev =>
          prev.map(s => 
            s.id === editingSessionId ? updatedSession : s
          )
        );
        if (currentSession?.id === editingSessionId) {
          setCurrentSession(updatedSession);
        }
        toast.success('Session name updated');
      } catch (error) {
        console.error('Failed to update session name:', error);
        toast.error('Failed to update session name. Please try again.');
      }
    }
    setEditingSessionId(null);
    setEditingSessionName('');
  };

  const cancelEditingSession = () => {
    setEditingSessionId(null);
    setEditingSessionName('');
  };

  // Log grid layout info
  const gridLayout = {
    smallScreen: "grid-cols-10",
    largeScreen: "xl:grid-cols-12",
    chatHistory: "col-span-2 xl:col-span-2",
    chatMessages: showDatasetPanel ? "col-span-5 xl:col-span-7" : "col-span-8 xl:col-span-10",
    datasetPanel: "col-span-3 xl:col-span-3"
  };
  
  console.log('📐 Grid Layout:', gridLayout);
  console.log('📊 Show Dataset Panel:', showDatasetPanel);

  return (
    <div className="bg-gradient-to-br from-slate-50 to-slate-100 dark:from-slate-900 dark:to-slate-800 p-1 xl:p-3 h-[calc(100vh-4rem)]">
      <div className="max-w-[2400px] mx-auto h-full w-full">
        <div className="flex gap-1 xl:gap-3 h-full">
          {/* Left Sidebar: Chat History */}
          <div className="h-full min-h-0 w-[280px] shrink-0">
            <Card className="h-full flex flex-col shadow-sm p-1">
              <CardHeader className="text-md shrink-0 border-b ">
                <div className="flex items-center justify-between gap-2">
                  <CardTitle className="text-lg flex items-center gap-2 truncate">
                    <MessageSquare className="h-5 w-5 text-primary shrink-0" />
                    <span className="truncate">Chat History</span>
                  </CardTitle>
                  <Button size="sm" onClick={handleNewChat}>
                    <Plus className="h-4 w-4" />
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="flex-1 min-h-0 flex flex-col overflow-hidden p-0">
                <ScrollArea className="h-full w-full">
                  <div className="space-y-1 px-0.5">
                    {chatSessions.map((session) => (
                      <Card 
                        key={session.id} 
                        className={cn(
                          "overflow-hidden transition-all cursor-pointer w-full max-w-full box-border",
                          currentSession?.id === session.id
                            ? "border-primary"
                            : ""
                        )}
                      >
                        <CardContent className="px-2">
                          {editingSessionId === session.id ? (
                            <div className="space-y-2">
                              <Input
                                value={editingSessionName}
                                onChange={(e) => setEditingSessionName(e.target.value)}
                                onKeyDown={(e) => {
                                  if (e.key === 'Enter') saveSessionName();
                                  if (e.key === 'Escape') cancelEditingSession();
                                }}
                                className="h-7 text-sm w-full"
                                autoFocus
                              />
                              <div className="flex gap-1">
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={saveSessionName}
                                  className="h-6 w-6 p-0 shrink-0"
                                >
                                  <Check className="h-3 w-3" />
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={cancelEditingSession}
                                  className="h-6 w-6 p-0 shrink-0"
                                >
                                  <X className="h-3 w-3" />
                                </Button>
                              </div>
                            </div>
                          ) : (
                            <div 
                              className="flex items-center justify-between gap-2 min-w-0 group"
                              onClick={async () => {
                                // Load full session data when clicking
                                setIsLoadingSession(true);
                                try {
                                  const fullSession = await getChatSession(session.id);
                                  
                                  // If switching away from an empty session, delete it only if there are other chats
                                  const previousSession = currentSession;
                                  if (previousSession && isSessionEmpty(previousSession) && previousSession.id !== session.id) {
                                    // Check if there are other sessions (any sessions besides the one we're leaving and going to)
                                    // If there are no other sessions, keep the empty one (it's the only chat)
                                    const otherSessions = chatSessions.filter(
                                      s => s.id !== previousSession.id && s.id !== session.id
                                    );
                                    // Only delete if there are other sessions (don't delete if it's the only chat)
                                    if (otherSessions.length > 0) {
                                      try {
                                        await deleteChatSession(previousSession.id);
                                        setChatSessions(prev => prev.filter(s => s.id !== previousSession.id));
                                        console.log('🗑️ Deleted empty session:', previousSession.id);
                                      } catch (error) {
                                        console.error('Failed to delete empty session:', error);
                                        // Continue with switching even if deletion fails
                                      }
                                    }
                                  }

                                  // If switching to an empty session, delete any other empty sessions only if there are non-empty chats
                                  if (isSessionEmpty(fullSession)) {
                                    // Check if there are any non-empty sessions
                                    const hasNonEmptySessions = chatSessions.some(
                                      s => s.id !== fullSession.id && !isSessionEmpty(s)
                                    );
                                    // Only delete other empty sessions if there are non-empty chats
                                    if (hasNonEmptySessions) {
                                      const otherEmptySessions = chatSessions.filter(
                                        s => s.id !== fullSession.id && isSessionEmpty(s)
                                      );
                                      for (const emptySession of otherEmptySessions) {
                                        try {
                                          await deleteChatSession(emptySession.id);
                                          setChatSessions(prev => prev.filter(s => s.id !== emptySession.id));
                                          console.log('🗑️ Deleted other empty session:', emptySession.id);
                                        } catch (error) {
                                          console.error('Failed to delete empty session:', error);
                                        }
                                      }
                                    }
                                  }

                                  setCurrentSession(fullSession);
                                  setSelectedDatasetIds(fullSession.datasetIds);
                                } catch (error) {
                                  console.error('Failed to load session:', error);
                                  toast.error('Failed to load chat session');
                                } finally {
                                  setIsLoadingSession(false);
                                }
                              }}
                            >
                              <div className="flex-1 min-w-0">
                                <TooltipProvider>
                                  <Tooltip>
                                    <TooltipTrigger asChild>
                                      <h3 className="font-medium text-sm truncate max-w-[200px]" title={session.name}>
                                        {session.name}
                                      </h3>
                                    </TooltipTrigger>
                                    {session.name.length > 30 && (
                                      <TooltipContent>
                                        <p className="max-w-xs">{session.name}</p>
                                      </TooltipContent>
                                    )}
                                  </Tooltip>
                                </TooltipProvider>
                              </div>
                              <DropdownMenu>
                                <DropdownMenuTrigger asChild>
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    onClick={(e) => e.stopPropagation()}
                                    className="h-6 w-6 p-0"
                                  >
                                    <MoreHorizontal className="h-3 w-3" />
                                  </Button>
                                </DropdownMenuTrigger>
                                <DropdownMenuContent align="end">
                                  <DropdownMenuItem
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      startEditingSession(session);
                                    }}
                                  >
                                    <Edit3 className="h-3 w-3 mr-2" />
                                    Edit name
                                  </DropdownMenuItem>
                                  <DropdownMenuItem
                                    onClick={(e) => {
                                      e.stopPropagation();
                                      handleDeleteSession(session.id);
                                    }}
                                    className="text-destructive focus:text-destructive"
                                  >
                                    <Trash2 className="h-3 w-3 mr-2" />
                                    Delete
                                  </DropdownMenuItem>
                                </DropdownMenuContent>
                              </DropdownMenu>
                            </div>
                          )}
                        </CardContent>
                      </Card>
                    ))}
                    {chatSessions.length === 0 && (
                      <Empty>
                        <EmptyHeader>
                          <EmptyMedia variant="icon">
                            <MessageSquare />
                          </EmptyMedia>
                          <EmptyTitle>No chat history</EmptyTitle>
                          <EmptyDescription>
                            Click + to start a new conversation
                          </EmptyDescription>
                        </EmptyHeader>
                      </Empty>
                    )}
                  </div>
                </ScrollArea>
              </CardContent>
            </Card>
          </div>

          {/* Center: Chat Messages */}
          <div className="flex-1 h-full min-h-0">
            <Card className="h-full flex flex-col shadow-sm">
              <CardHeader className="text-md shrink-0 border-b ">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <TooltipProvider>
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <CardTitle className="text-lg truncate max-w-[400px]" title={currentSession?.name}>
                            {currentSession?.name || 'Select a chat'}
                          </CardTitle>
                        </TooltipTrigger>
                        {currentSession?.name && currentSession.name.length > 40 && (
                          <TooltipContent>
                            <p className="max-w-xs">{currentSession.name}</p>
                          </TooltipContent>
                        )}
                      </Tooltip>
                    </TooltipProvider>
                    {selectedDatasetIds.length > 0 && (
                      <span className="flex items-center gap-1 text-xs text-muted-foreground">
                        <Database className="h-3 w-3" />
                        {selectedDatasetIds.length} dataset{selectedDatasetIds.length !== 1 ? 's' : ''}
                      </span>
                    )}
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      console.log('🔄 Toggling dataset panel:', !showDatasetPanel);
                      setShowDatasetPanel(!showDatasetPanel);
                    }}
                  >
                    <Settings2 className="h-4 w-4 mr-2" />
                    {showDatasetPanel ? 'Hide' : 'Show'} Datasets
                  </Button>
                </div>
              </CardHeader>

              {/* Messages Area */}
              <CardContent className="flex-1 min-h-0 flex flex-col overflow-hidden p-0">
                <ScrollArea className="h-full" ref={scrollAreaRef}>
                  <div className="px-2 space-y-3">
                {isLoadingSession ? (
                  <div className="flex items-center justify-center h-full py-12">
                    <div className="flex flex-col items-center gap-3">
                      <Loader2 className="h-8 w-8 animate-spin text-primary" />
                      <p className="text-sm text-muted-foreground">Loading chat...</p>
                    </div>
                  </div>
                ) : currentSession ? (
                  <div className="space-y-4">
                    {currentSession.messages.length === 0 ? (
                      <div className="flex items-center justify-center h-full text-center">
                        {selectedDatasetIds.length === 0 ? (
                          <Empty className="border-0">
                            <EmptyHeader>
                              <EmptyMedia variant="icon">
                                <Database />
                              </EmptyMedia>
                              <EmptyTitle>Select a dataset to begin</EmptyTitle>
                              <EmptyDescription>
                                Choose one or more datasets from the panel on the right
                              </EmptyDescription>
                            </EmptyHeader>
                            {!showDatasetPanel && (
                              <EmptyContent>
                                <Button
                                  variant="outline"
                                  onClick={() => setShowDatasetPanel(true)}
                                >
                                  <Settings2 className="h-4 w-4 mr-2" />
                                  Show Datasets
                                </Button>
                              </EmptyContent>
                            )}
                          </Empty>
                        ) : (
                          <Empty className="border-0">
                            <EmptyHeader>
                              <EmptyMedia variant="icon">
                                <MessageSquare />
                              </EmptyMedia>
                              <EmptyTitle>Start a conversation</EmptyTitle>
                              <EmptyDescription>
                                Ask questions about your selected datasets
                              </EmptyDescription>
                            </EmptyHeader>
                          </Empty>
                        )}
                      </div>
                    ) : (
                      currentSession.messages.map((message) => (
                        <div
                          key={message.id}
                          className={cn(
                            "flex gap-3",
                            message.role === 'user' ? "justify-end" : "justify-start"
                          )}
                        >
                          {message.role === 'assistant' && (
                            <div className="shrink-0 mt-1">
                              {message.icon_url ? (
                                <FaviconImage iconUrl={message.icon_url} />
                              ) : (
                                <div className="w-6 h-6 rounded-sm bg-muted flex items-center justify-center">
                                  <MessageSquare className="h-4 w-4 text-muted-foreground" />
                                </div>
                              )}
                            </div>
                          )}
                          <div
                            className={cn(
                              "max-w-[80%] rounded-lg p-4",
                              message.role === 'user'
                                ? "bg-primary text-primary-foreground"
                                : "bg-muted"
                            )}
                          >
                            {message.role === 'assistant' ? (
                              <div className="text-sm max-w-none">
                                {(() => {
                                  // Extract sources and remove Sources section from content
                                  const sources = extractSourcesData(message.content);
                                  const contentWithoutSources = message.content.replace(
                                    /## Sources\n\n[\s\S]*?(?:\n\n---|$)/,
                                    ''
                                  ).trim();
                                  
                                  return (
                                    <>
                                      <ReactMarkdown
                                        remarkPlugins={[remarkGfm]}
                                        components={{
                                          p: ({ children, ...props }) => {
                                            const sourcesMap = extractSources(message.content);
                                            // Process children to replace citations
                                            const processedChildren = processCitations(children, sourcesMap);
                                            return <p className="mb-2 last:mb-0" {...props}>{processedChildren}</p>;
                                          },
                                    h1: ({ children, ...props }) => {
                                      const sourcesMap = extractSources(message.content);
                                      return <h1 className="text-lg font-bold mb-2 mt-3 first:mt-0" {...props}>{processCitations(children, sourcesMap)}</h1>;
                                    },
                                    h2: ({ children, ...props }) => {
                                      const sourcesMap = extractSources(message.content);
                                      return <h2 className="text-base font-bold mb-2 mt-3 first:mt-0" {...props}>{processCitations(children, sourcesMap)}</h2>;
                                    },
                                    h3: ({ children, ...props }) => {
                                      const sourcesMap = extractSources(message.content);
                                      return <h3 className="text-sm font-bold mb-2 mt-3 first:mt-0" {...props}>{processCitations(children, sourcesMap)}</h3>;
                                    },
                                    ul: ({ children }) => <ul className="list-disc list-inside mb-2 space-y-1">{children}</ul>,
                                    ol: ({ children }) => <ol className="list-decimal list-inside mb-2 space-y-1">{children}</ol>,
                                    li: ({ children, ...props }) => {
                                      const sourcesMap = extractSources(message.content);
                                      return <li className="ml-2" {...props}>{processCitations(children, sourcesMap)}</li>;
                                    },
                                    code: ({ children, className, ...props }) => {
                                      const match = /language-(\w+)/.exec(className || '');
                                      const isInline = !match;
                                      return isInline ? (
                                        <code className="bg-muted-foreground/20 px-1 py-0.5 rounded text-xs font-mono" {...props}>
                                          {children}
                                        </code>
                                      ) : (
                                        <code className={className} {...props}>
                                          {children}
                                        </code>
                                      );
                                    },
                                    pre: ({ children }) => {
                                      const child = children as any;
                                      if (child?.props?.className) {
                                        return (
                                          <pre className="bg-muted-foreground/20 p-2 rounded text-xs font-mono overflow-x-auto mb-2">
                                            {children}
                                          </pre>
                                        );
                                      }
                                      return <pre className="mb-2">{children}</pre>;
                                    },
                                    blockquote: ({ children }) => <blockquote className="border-l-4 border-muted-foreground/30 pl-3 italic mb-2">{children}</blockquote>,
                                    a: ({ href, children }) => (
                                      <a href={href} target="_blank" rel="noopener noreferrer" className="text-primary underline hover:text-primary/80">
                                        {children}
                                      </a>
                                    ),
                                    strong: ({ children, ...props }) => {
                                      const sourcesMap = extractSources(message.content);
                                      return <strong className="font-semibold" {...props}>{processCitations(children, sourcesMap)}</strong>;
                                    },
                                    em: ({ children, ...props }) => {
                                      const sourcesMap = extractSources(message.content);
                                      return <em className="italic" {...props}>{processCitations(children, sourcesMap)}</em>;
                                    },
                                    table: ({ children }) => (
                                      <div className="overflow-x-auto mb-2">
                                        <table className="min-w-full border-collapse border border-muted-foreground/30">
                                          {children}
                                        </table>
                                      </div>
                                    ),
                                    th: ({ children }) => (
                                      <th className="border border-muted-foreground/30 px-2 py-1 bg-muted-foreground/10 font-semibold text-left">
                                        {children}
                                      </th>
                                    ),
                                    td: ({ children }) => (
                                      <td className="border border-muted-foreground/30 px-2 py-1">
                                        {children}
                                      </td>
                                    ),
                                    hr: () => null,
                                  }}
                                >
                                  {contentWithoutSources}
                                </ReactMarkdown>
                                <SourcesList sources={sources} sourcesType={message.sources_type} />
                                    </>
                                  );
                                })()}
                              </div>
                            ) : (
                              <p className="text-sm whitespace-pre-wrap">{message.content}</p>
                            )}
                          </div>
                        </div>
                      ))
                    )}
                    {isLoading && (
                      <div className="flex gap-3 justify-start">
                        <div className="bg-muted rounded-lg p-4">
                          <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
                        </div>
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="flex items-center justify-center h-full">
                    <Empty className="border-0">
                      <EmptyHeader>
                        <EmptyMedia variant="icon">
                          <MessageSquare />
                        </EmptyMedia>
                        <EmptyTitle>No session selected</EmptyTitle>
                        <EmptyDescription>
                          Select a chat session from the left or create a new one
                        </EmptyDescription>
                      </EmptyHeader>
                    </Empty>
                  </div>
                )}
                  </div>
                </ScrollArea>
              </CardContent>

              <Separator />

              {/* Input Area */}
              <div className="p-4 shrink-0">
                <div className="flex gap-2">
                  <Input
                    placeholder={
                      selectedDatasetIds.length === 0
                        ? "Select datasets to start chatting..."
                        : "Type your message..."
                    }
                    value={messageInput}
                    onChange={(e) => setMessageInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && !e.shiftKey) {
                        e.preventDefault();
                        handleSendMessage();
                      }
                    }}
                    disabled={selectedDatasetIds.length === 0 || isLoading}
                    className="flex-1"
                  />
                  <Button
                    onClick={handleSendMessage}
                    disabled={!messageInput.trim() || selectedDatasetIds.length === 0 || isLoading}
                  >
                    <Send className="h-4 w-4" />
                  </Button>
                </div>
              </div>
            </Card>
          </div>

          {/* Right Sidebar: Dataset Selection & Quick Edit */}
          {showDatasetPanel && (
            <div className="w-[350px] shrink-0 h-full min-h-0">
              <Card className="h-full flex flex-col shadow-sm">
                <CardHeader className="text-md shrink-0 border-b ">
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-lg flex items-center gap-2">
                      <MessageSquare className="h-5 w-5 text-primary" />
                      Datasets
                    </CardTitle>
                  </div>
                </CardHeader>
                <CardContent className="flex-1 min-h-0 flex flex-col overflow-hidden p-0">
                  {/* Dataset Mode Toggle */}
                  <div className="px-4 py-3 border-b bg-muted/30">
                    <div className="flex items-center justify-between">
                      <div className="flex-1 min-w-0 pr-3">
                        <Label className="text-sm font-medium cursor-pointer" onClick={() => setDatasetOnlyMode(!datasetOnlyMode)}>
                          Dataset Only
                        </Label>
                        <p className="text-xs text-muted-foreground mt-0.5">
                          {datasetOnlyMode 
                            ? "Using only your datasets (more lenient search)" 
                            : "Will search the web if needed"}
                        </p>
                      </div>
                      <TooltipProvider>
                        <Tooltip>
                          <TooltipTrigger asChild>
                            <div 
                              className={cn(
                                "relative inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border-2 border-transparent transition-colors",
                                datasetOnlyMode ? "bg-primary" : "bg-muted"
                              )}
                              onClick={() => setDatasetOnlyMode(!datasetOnlyMode)}
                            >
                              <span 
                                className={cn(
                                  "pointer-events-none block h-4 w-4 rounded-full bg-background shadow-lg ring-0 transition-transform",
                                  datasetOnlyMode ? "translate-x-4" : "translate-x-0"
                                )}
                              />
                            </div>
                          </TooltipTrigger>
                          <TooltipContent side="left">
                            <p className="max-w-[200px] text-xs">
                              {datasetOnlyMode 
                                ? "Answers will only come from your datasets with more lenient matching" 
                                : "If the dataset doesn't have the answer, the web will be searched"}
                            </p>
                          </TooltipContent>
                        </Tooltip>
                      </TooltipProvider>
                    </div>
                  </div>

                  <div className={cn("overflow-hidden min-h-0", editingDataset ? "flex-[0.4]" : "flex-1")}>
                    <ScrollArea className="h-full">
                      <div className="px-2 space-y-3">
                      <Label className="text-sm font-semibold">Available Datasets</Label>
                      {isLoadingDatasets ? (
                        <div className="flex items-center justify-center py-8">
                          <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
                          <span className="ml-2 text-sm text-muted-foreground">Loading datasets...</span>
                        </div>
                      ) : datasets.length === 0 ? (
                        <Empty>
                          <EmptyHeader>
                            <EmptyMedia variant="icon">
                              <Database />
                            </EmptyMedia>
                            <EmptyTitle>No datasets available</EmptyTitle>
                            <EmptyDescription>
                              Create and complete a dataset in the Scrape page to use it here
                            </EmptyDescription>
                          </EmptyHeader>
                        </Empty>
                      ) : (
                        datasets.map((dataset) => (
                        <div
                          key={dataset.id}
                          className={cn(
                            "p-3 rounded-lg border transition-all cursor-pointer w-[330px] shrink-0",
                            selectedDatasetIds.includes(dataset.id)
                              ? "bg-primary/5 border-primary"
                              : "bg-card hover:bg-accent/50"
                          )}
                          onClick={() => handleDatasetToggle(dataset.id)}
                        >
                          <div className="flex items-start gap-3">
                            <Checkbox
                              checked={selectedDatasetIds.includes(dataset.id)}
                              onCheckedChange={() => handleDatasetToggle(dataset.id)}
                              className="mt-1 pointer-events-none"
                            />
                            <div className="flex-1 min-w-0">
                              <div className="flex items-center justify-between gap-2">
                                <h4 className="font-medium text-sm">{dataset.name}</h4>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    handleEditDataset(dataset);
                                  }}
                                  className="h-7 w-7 p-0"
                                >
                                  <Edit3 className="h-3 w-3" />
                                </Button>
                              </div>
                              <div className="space-y-1 mt-2">
                                {dataset.websites.map((website, idx) => (
                                  <div key={idx} className="text-xs text-muted-foreground flex items-center gap-1 overflow-hidden">
                                    <Globe className="h-3 w-3 mt-0.5 shrink-0" />
                                    {website.url}
                                  </div>
                                ))}
                              </div>
                              <Badge variant="secondary" className="mt-2 text-xs">
                                {dataset.status}
                              </Badge>
                            </div>
                          </div>
                        </div>
                        ))
                      )}
                      </div>
                    </ScrollArea>
                  </div>

                  {/* Quick Edit Dataset */}
                  {editingDataset && (
                    <>
                      <Separator />
                      <div className="flex-1 min-h-0 overflow-hidden">
                        <ScrollArea className="h-full">
                          <div className="p-6 space-y-3">
                          <div className="flex items-center justify-between">
                            <Label className="text-sm font-semibold">
                              Quick Edit: {editingDataset.name}
                            </Label>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => setEditingDataset(null)}
                              className="h-7 w-7 p-0"
                            >
                              <X className="h-3 w-3" />
                            </Button>
                          </div>

                          {/* Tree View */}
                          <div className="space-y-2">
                            {treeData.length > 0 && (
                              <div className="flex gap-2">
                                <Button
                                  size="sm"
                                  variant="outline"
                                  onClick={() => setExpandAllTree(true)}
                                  className="h-7 text-xs flex-1"
                                >
                                  <ChevronsUpDown className="h-3 w-3 mr-1" />
                                  Expand
                                </Button>
                                <Button
                                  size="sm"
                                  variant="outline"
                                  onClick={() => setExpandAllTree(false)}
                                  className="h-7 text-xs flex-1"
                                >
                                  <ChevronsDownUp className="h-3 w-3 mr-1" />
                                  Collapse
                                </Button>
                              </div>
                            )}
                            <div className="p-3 rounded-md bg-background border max-h-[300px] overflow-auto">
                              {treeData.length > 0 ? (
                                treeData.map(node => (
                                  <TreeNodeComponent
                                    key={node.id}
                                    node={node}
                                    onRemoveNode={handleRemoveNode}
                                    expandAll={expandAllTree}
                                  />
                                ))
                              ) : (
                                <Empty className="p-3">
                                  <EmptyHeader>
                                    <EmptyMedia variant="icon">
                                      <Globe />
                                    </EmptyMedia>
                                    <EmptyTitle className="text-xs">No URLs in dataset</EmptyTitle>
                                  </EmptyHeader>
                                </Empty>
                              )}
                            </div>
                          </div>

                          {/* Add Section */}
                          <Collapsible open={showAddSection} onOpenChange={setShowAddSection}>
                            <CollapsibleTrigger asChild>
                              <Button variant="outline" size="sm" className="w-full">
                                <Plus className="h-3 w-3 mr-2" />
                                Add URLs
                                <ChevronDown 
                                  className={cn(
                                    "h-3 w-3 ml-auto transition-transform",
                                    showAddSection && "rotate-180"
                                  )}
                                />
                              </Button>
                            </CollapsibleTrigger>
                            <CollapsibleContent className="space-y-3 mt-3">
                              {/* Add Website */}
                              <div className="space-y-2 p-3 rounded-lg border bg-muted/30">
                                <Label className="text-xs font-semibold">Website with Depth</Label>
                                <Input
                                  placeholder="https://example.com"
                                  value={newWebsiteUrl}
                                  onChange={(e) => {
                                    setNewWebsiteUrl(e.target.value);
                                    if (newWebsiteUrlError) setNewWebsiteUrlError('');
                                  }}
                                  onBlur={(e) => {
                                    const error = validateUrl(e.target.value);
                                    setNewWebsiteUrlError(error);
                                  }}
                                  disabled={isAddingWebsite}
                                  className={cn(
                                    "h-8 text-xs",
                                    newWebsiteUrlError && "border-red-500"
                                  )}
                                />
                                {newWebsiteUrlError && (
                                  <p className="text-xs text-red-500">{newWebsiteUrlError}</p>
                                )}
                                <div className="space-y-1">
                                  <Label className="text-xs">Depth: {newWebsiteDepth}</Label>
                                  <Slider
                                    min={1}
                                    max={10}
                                    step={1}
                                    value={[newWebsiteDepth]}
                                    onValueChange={(value) => setNewWebsiteDepth(value[0])}
                                    disabled={isAddingWebsite}
                                  />
                                </div>
                                <Button
                                  size="sm"
                                  onClick={handleAddWebsiteToDataset}
                                  disabled={!newWebsiteUrl.trim() || isAddingWebsite || !!newWebsiteUrlError}
                                  className="w-full h-7 text-xs"
                                >
                                  {isAddingWebsite ? (
                                    <>
                                      <Loader2 className="h-3 w-3 mr-1 animate-spin" />
                                      Adding...
                                    </>
                                  ) : (
                                    <>
                                      <Plus className="h-3 w-3 mr-1" />
                                      Add Website
                                    </>
                                  )}
                                </Button>
                              </div>

                              {/* Add Individual URL */}
                              <div className="space-y-2 p-3 rounded-lg border bg-muted/30">
                                <Label className="text-xs font-semibold">Individual URL</Label>
                                <Input
                                  placeholder="https://example.com/page"
                                  value={newIndividualUrl}
                                  onChange={(e) => {
                                    setNewIndividualUrl(e.target.value);
                                    if (newIndividualUrlError) setNewIndividualUrlError('');
                                  }}
                                  onBlur={(e) => {
                                    const error = validateUrl(e.target.value);
                                    setNewIndividualUrlError(error);
                                  }}
                                  disabled={isAddingUrl}
                                  className={cn(
                                    "h-8 text-xs",
                                    newIndividualUrlError && "border-red-500"
                                  )}
                                />
                                {newIndividualUrlError && (
                                  <p className="text-xs text-red-500">{newIndividualUrlError}</p>
                                )}
                                <Button
                                  size="sm"
                                  onClick={handleAddIndividualUrlToDataset}
                                  disabled={!newIndividualUrl.trim() || isAddingUrl || !!newIndividualUrlError}
                                  className="w-full h-7 text-xs"
                                >
                                  {isAddingUrl ? (
                                    <>
                                      <Loader2 className="h-3 w-3 mr-1 animate-spin" />
                                      Adding...
                                    </>
                                  ) : (
                                    <>
                                      <Plus className="h-3 w-3 mr-1" />
                                      Add URL
                                    </>
                                  )}
                                </Button>
                              </div>
                            </CollapsibleContent>
                          </Collapsible>

                          <Button size="sm" className="w-full">
                            Save Changes
                          </Button>
                          </div>
                        </ScrollArea>
                      </div>
                    </>
                  )}
                </CardContent>
              </Card>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

