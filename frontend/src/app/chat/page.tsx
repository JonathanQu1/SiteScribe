"use client";

import { useState, useCallback, useEffect, useRef } from 'react';
import { toast } from 'sonner';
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

// Sample data for demonstration
const initialDatasets: Dataset[] = [
  {
    id: '1',
    name: 'E-commerce Product Pages',
    status: 'completed',
    progress: 100,
    websites: [
      { url: 'https://example.com/products', depth: 3 }
    ],
    createdAt: '2025-10-15'
  },
  {
    id: '2',
    name: 'Blog Articles',
    status: 'completed',
    progress: 100,
    websites: [
      { url: 'https://example.com/blog', depth: 2 }
    ],
    createdAt: '2025-10-18'
  },
  {
    id: '3',
    name: 'Documentation Site',
    status: 'completed',
    progress: 100,
    websites: [
      { url: 'https://docs.example.com', depth: 4 }
    ],
    createdAt: '2025-10-20'
  }
];

const initialChatSessions: ChatSession[] = [
  {
    id: 'session-1',
    name: 'Product Information Query',
    datasetIds: ['1'],
    messages: [
      {
        id: 'msg-1',
        role: 'user',
        content: 'What products are available in the electronics category?',
        timestamp: '2025-10-21T10:30:00Z'
      },
      {
        id: 'msg-2',
        role: 'assistant',
        content: 'Based on the E-commerce Product Pages dataset, we have laptops and smartphones available in the electronics category. The laptops are high-performance models suitable for work and play, while the smartphones include the latest models from top brands.',
        timestamp: '2025-10-21T10:30:05Z'
      }
    ],
    createdAt: '2025-10-21T10:30:00Z',
    updatedAt: '2025-10-21T10:30:05Z'
  },
  {
    id: 'session-2',
    name: 'Blog Content Analysis',
    datasetIds: ['2'],
    messages: [
      {
        id: 'msg-3',
        role: 'user',
        content: 'Summarize the main topics covered in the blog',
        timestamp: '2025-10-21T11:00:00Z'
      },
      {
        id: 'msg-4',
        role: 'assistant',
        content: 'The blog covers various topics including technology trends, product reviews, and industry insights. Each article provides in-depth analysis and practical information for readers.',
        timestamp: '2025-10-21T11:00:10Z'
      }
    ],
    createdAt: '2025-10-21T11:00:00Z',
    updatedAt: '2025-10-21T11:00:10Z'
  }
];

const sampleTreeData: TreeNode[] = [
  {
    id: 'example.com',
    name: 'example.com',
    children: [
      {
        id: 'example.com/products',
        name: 'products',
        summary: 'Our wide selection of products.',
        children: [
          {
            id: 'example.com/products/electronics',
            name: 'electronics',
            summary: 'The latest in consumer electronics.',
            children: [
              {
                id: 'example.com/products/electronics/laptops',
                name: 'laptops',
                summary: 'High-performance laptops for work and play.',
                children: []
              },
              {
                id: 'example.com/products/electronics/smartphones',
                name: 'smartphones',
                summary: 'The latest smartphones from top brands.',
                children: []
              }
            ]
          }
        ]
      }
    ]
  }
];

export default function ChatPage() {
  // Chat state
  const [chatSessions, setChatSessions] = useState<ChatSession[]>(initialChatSessions);
  const [currentSession, setCurrentSession] = useState<ChatSession | null>(initialChatSessions[0]);
  const [messageInput, setMessageInput] = useState('');
  const [isLoading, setIsLoading] = useState(false);

  // Dataset state
  const [datasets, setDatasets] = useState<Dataset[]>(initialDatasets);
  const [selectedDatasetIds, setSelectedDatasetIds] = useState<string[]>(
    currentSession?.datasetIds || []
  );

  // Dataset editing state
  const [showDatasetPanel, setShowDatasetPanel] = useState(false);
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

  // Update selected datasets when session changes
  useEffect(() => {
    if (currentSession) {
      console.log('📋 Session changed:', currentSession.name);
      console.log('📊 Selected datasets:', currentSession.datasetIds);
      setSelectedDatasetIds(currentSession.datasetIds);
    }
  }, [currentSession]);

  const handleSendMessage = async () => {
    if (!messageInput.trim() || !currentSession) return;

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
      ...currentSession,
      messages: [...currentSession.messages, newUserMessage],
      updatedAt: new Date().toISOString()
    };

    setCurrentSession(updatedSession);
    setChatSessions(prev => 
      prev.map(s => s.id === currentSession.id ? updatedSession : s)
    );
    setMessageInput('');
    setIsLoading(true);

    // Simulate AI response
    setTimeout(() => {
      console.log('🤖 Generating AI response...');
      const assistantMessage: ChatMessage = {
        id: `msg-${Date.now()}`,
        role: 'assistant',
        content: `I've analyzed the selected datasets (${selectedDatasetIds.length} dataset${selectedDatasetIds.length !== 1 ? 's' : ''}) and here's my response: ${messageInput}`,
        timestamp: new Date().toISOString()
      };

      const finalSession = {
        ...updatedSession,
        messages: [...updatedSession.messages, assistantMessage],
        updatedAt: new Date().toISOString()
      };

      setCurrentSession(finalSession);
      setChatSessions(prev => 
        prev.map(s => s.id === currentSession.id ? finalSession : s)
      );
      setIsLoading(false);
    }, 1500);
  };

  const handleNewChat = () => {
    console.log('✨ Creating new chat session');
    console.log('📊 Initial datasets:', selectedDatasetIds);
    const newSession: ChatSession = {
      id: `session-${Date.now()}`,
      name: 'New Chat',
      messages: [],
      datasetIds: selectedDatasetIds,
      createdAt: new Date().toISOString(),
      updatedAt: new Date().toISOString()
    };
    setChatSessions([newSession, ...chatSessions]);
    setCurrentSession(newSession);
    // Automatically show dataset panel for new chats
    setShowDatasetPanel(true);
    toast.success('New chat session created');
  };

  const handleDeleteSession = (sessionId: string) => {
    console.log('🗑️ Deleting session:', sessionId);
    const filteredSessions = chatSessions.filter(s => s.id !== sessionId);
    setChatSessions(filteredSessions);
    if (currentSession?.id === sessionId) {
      setCurrentSession(filteredSessions[0] || null);
    }
    toast.success('Chat session deleted');
  };

  const handleDatasetToggle = (datasetId: string) => {
    setSelectedDatasetIds(prev => {
      const isRemoving = prev.includes(datasetId);
      const newIds = isRemoving 
        ? prev.filter(id => id !== datasetId)
        : [...prev, datasetId];
      
      console.log(isRemoving ? '➖ Removing dataset:' : '➕ Adding dataset:', datasetId);
      console.log('📊 Updated dataset selection:', newIds);
      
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

  const handleRemoveNode = useCallback((nodeId: string) => {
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
  }, []);

  const startEditingSession = (session: ChatSession) => {
    setEditingSessionId(session.id);
    setEditingSessionName(session.name);
  };

  const saveSessionName = () => {
    if (editingSessionId && editingSessionName.trim()) {
      setChatSessions(prev =>
        prev.map(s => 
          s.id === editingSessionId 
            ? { ...s, name: editingSessionName.trim() }
            : s
        )
      );
      if (currentSession?.id === editingSessionId) {
        setCurrentSession(prev => prev ? { ...prev, name: editingSessionName.trim() } : null);
      }
      toast.success('Session name updated');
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
    <div className="bg-white dark:bg-gradient-to-br dark:from-slate-900 dark:to-slate-800 p-1 xl:p-3 h-[calc(100vh-4rem)]">
      <div className="max-w-[2400px] mx-auto h-full w-full">
        <div className="flex gap-1 xl:gap-3 h-full">
          {/* Left Sidebar: Chat History */}
          <div className="h-full min-h-0 w-[280px] shrink-0">
            <Card className="h-full flex flex-col shadow-none p-1 bg-white dark:bg-card">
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
                        aria-selected={currentSession?.id === session.id}
                        className={cn(
                          "overflow-hidden transition-all cursor-pointer w-full max-w-full box-border bg-white dark:bg-card"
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
                              onClick={() => setCurrentSession(session)}
                            >
                              <div className="flex-1 min-w-0">
                                <h3 className={cn(
                                  "font-medium text-sm truncate rounded-md px-2 py-1 transition-colors cursor-pointer hover:bg-accent/40 dark:hover:bg-accent/15",
                                  currentSession?.id === session.id
                                  ? "bg-background"
                                  : "hover:bg-slate-200"
                                )}
                                >
                                  {session.name}
                                </h3>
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
            <Card className="h-full flex flex-col shadow-none bg-white dark:bg-card">
              <CardHeader className="text-md shrink-0 border-b ">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <CardTitle className="text-lg">{currentSession?.name || 'Select a chat'}</CardTitle>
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
                <ScrollArea className="h-full">
                  <div className="px-2 space-y-3">
                {currentSession ? (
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
                          <div
                            className={cn(
                              "max-w-[80%] rounded-lg p-4",
                              message.role === 'user'
                                ? "bg-primary text-primary-foreground"
                                : "bg-muted"
                            )}
                          >
                            <p className="text-sm whitespace-pre-wrap">{message.content}</p>
                            <p className={cn(
                              "text-xs mt-2",
                              message.role === 'user' 
                                ? "text-primary-foreground/70" 
                                : "text-muted-foreground"
                            )}>
                              {new Date(message.timestamp).toLocaleTimeString()}
                            </p>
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
                    disabled={!currentSession || selectedDatasetIds.length === 0 || isLoading}
                    className="flex-1"
                  />
                  <Button
                    onClick={handleSendMessage}
                    disabled={!messageInput.trim() || !currentSession || selectedDatasetIds.length === 0 || isLoading}
                  >
                    <Send className="h-4 w-4" />
                  </Button>
                </div>
              </div>
            </Card>
          </div>

          {/* Right Sidebar: Dataset Selection & Quick Edit */}
          {showDatasetPanel && (
            <div className="w-[350px] shrink-0 h-full p-1 min-h-0">
              <Card className="h-full flex flex-col shadow-none bg-white dark:bg-card">
                <CardHeader className="text-md shrink-0 border-b ">
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-lg flex items-center gap-2">
                      <MessageSquare className="h-5 w-5 text-primary" />
                      Datasets
                    </CardTitle>
                  </div>
                </CardHeader>
                <CardContent className="flex-1 min-h-0 flex flex-col overflow-hidden p-0">
                  <div className={cn("overflow-hidden min-h-0", editingDataset ? "flex-[0.4]" : "flex-1")}>
                    <ScrollArea className="h-full">
                      <div className="px-2 space-y-3">
                      <Label className="text-sm font-semibold">Available Datasets</Label>
                      {datasets.map((dataset) => (
                        <div
                          key={dataset.id}
                          className={cn(
                            "p-3 rounded-lg border transition-all cursor-pointer",
                            selectedDatasetIds.includes(dataset.id)
                              ? "bg-primary/5 border-primary"
                              : "bg-card :bg-accent/50hover"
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
                                  <div key={idx} className="text-xs text-muted-foreground flex items-center gap-1">
                                    <Globe className="h-3 w-3" />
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
                      ))}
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

