"use client";

import { useState, useCallback, useEffect } from 'react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Progress } from '@/components/ui/progress';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Separator } from '@/components/ui/separator';
import { Slider } from '@/components/ui/slider';
import { Badge } from '@/components/ui/badge';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible';
import { Empty, EmptyHeader, EmptyTitle, EmptyDescription, EmptyMedia } from '@/components/ui/empty';
import { Globe, Brain, Pencil, Trash2, Plus, Play, Check, Clock, Loader2, ChevronDown, ChevronsDownUp, ChevronsUpDown, CircleDashed } from 'lucide-react';
import { cn } from '@/lib/utils';
import type { TreeNode, Dataset, WebsiteConfig } from '@/lib/types';
import { TreeNodeComponent } from '@/components/tree-node';

// Fake data for demonstration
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
  },
  {
    id: '4',
    name: 'Documentation Site',
    status: 'completed',
    progress: 100,
    websites: [
      { url: 'https://docs.example.com', depth: 4 }
    ],
    createdAt: '2025-10-20'
  },
  {
    id: '5',
    name: 'Documentation Site',
    status: 'completed',
    progress: 100,
    websites: [
      { url: 'https://docs.example.com', depth: 4 }
    ],
    createdAt: '2025-10-20'
  },
  {
    id: '6',
    name: 'Documentation Site',
    status: 'completed',
    progress: 100,
    websites: [
      { url: 'https://docs.example.com', depth: 4 }
    ],
    createdAt: '2025-10-20'
  }
];

const initialPendingDatasets: Dataset[] = [
  {
    id: 'p1',
    name: 'News Articles',
    status: 'processing',
    progress: 45,
    websites: [
      { url: 'https://news.example.com', depth: 2, status: 'completed', progress: 100, pagesScraped: 156, totalPages: 156 },
      { url: 'https://news.example.com/sports', depth: 3, status: 'processing', progress: 65, pagesScraped: 89, totalPages: 137 },
      { url: 'https://news.example.com/tech', depth: 2, status: 'pending', progress: 0, pagesScraped: 0, totalPages: 0 }
    ],
    createdAt: '2025-10-21'
  },
  {
    id: 'p2',
    name: 'API Documentation',
    status: 'processing',
    progress: 15,
    websites: [
      { url: 'https://api.example.com/docs', depth: 3, status: 'processing', progress: 35, pagesScraped: 12, totalPages: 34 },
      { url: 'https://api.example.com/guides', depth: 2, status: 'pending', progress: 0, pagesScraped: 0, totalPages: 0 }
    ],
    createdAt: '2025-10-21'
  }
];

// Sample tree data for editing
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
          },
          {
            id: 'example.com/products/clothing',
            name: 'clothing',
            summary: 'All your fashion needs.',
            children: [
              {
                id: 'example.com/products/clothing/mens',
                name: 'mens',
                summary: 'A wide range of men\'s fashion.',
                children: []
              }
            ]
          }
        ]
      },
      {
        id: 'example.com/about-us',
        name: 'about-us',
        children: [
          {
            id: 'example.com/about-us/company-history',
            name: 'company-history',
            summary: 'Learn about our journey and milestones.',
            children: []
          }
        ]
      },
      {
        id: 'example.com/contact',
        name: 'contact',
        summary: 'Get in touch with our support team.',
        children: []
      }
    ]
  }
];

export default function ScrapePage() {
  // Column 1: Configure Dataset
  const [datasetName, setDatasetName] = useState('');
  const [websites, setWebsites] = useState<WebsiteConfig[]>([{ url: '', depth: 1 }]);
  const [pendingDatasets, setPendingDatasets] = useState<Dataset[]>(initialPendingDatasets);

  // Column 2: Available Datasets
  const [datasets, setDatasets] = useState<Dataset[]>(initialDatasets);
  const [selectedDataset, setSelectedDataset] = useState<Dataset | null>(null);

  // Column 3: Edit Dataset (Tree)
  const [treeData, setTreeData] = useState<TreeNode[]>(sampleTreeData);
  const [showEditPanel, setShowEditPanel] = useState(false);

  // Expanded pending datasets (array to allow multiple expanded)
  const [expandedPendingIds, setExpandedPendingIds] = useState<string[]>([]);
  
  // Tree expand/collapse state
  const [expandAllTree, setExpandAllTree] = useState<boolean | undefined>(undefined);

  // Add to dataset states
  const [newWebsiteUrl, setNewWebsiteUrl] = useState('');
  const [newWebsiteDepth, setNewWebsiteDepth] = useState(1);
  const [newIndividualUrl, setNewIndividualUrl] = useState('');
  const [isAddingWebsite, setIsAddingWebsite] = useState(false);
  const [isAddingUrl, setIsAddingUrl] = useState(false);
  const [showAddSection, setShowAddSection] = useState(false);

  // URL validation states
  const [urlErrors, setUrlErrors] = useState<Record<number, string>>({});
  const [newWebsiteUrlError, setNewWebsiteUrlError] = useState('');
  const [newIndividualUrlError, setNewIndividualUrlError] = useState('');

  // URL validation function
  const validateUrl = (url: string): string => {
    if (!url.trim()) {
      return ''; // Empty is valid (not required until submit)
    }

    try {
      // Add protocol if missing for validation
      const urlToTest = url.startsWith('http://') || url.startsWith('https://') 
        ? url 
        : `https://${url}`;
      
      const urlObj = new URL(urlToTest);
      
      // Check if it's http or https
      if (!['http:', 'https:'].includes(urlObj.protocol)) {
        return 'URL must use HTTP or HTTPS protocol';
      }
      
      // Check if hostname is valid (has at least one dot or is localhost)
      if (!urlObj.hostname.includes('.') && urlObj.hostname !== 'localhost') {
        return 'Invalid domain name';
      }
      
      return ''; // Valid
    } catch {
      return 'Please enter a valid URL (e.g., https://example.com)';
    }
  };

  // Dynamic progress updates
  useEffect(() => {
    const interval = setInterval(() => {
      setPendingDatasets(prevDatasets => 
        prevDatasets.map(dataset => {
          if (dataset.status === 'processing' && dataset.progress < 100) {
            const increment = Math.random() * 3;
            const newProgress = Math.min(100, dataset.progress + increment);
            
            // Update website progress too
            const updatedWebsites = dataset.websites.map(website => {
              if (website.status === 'processing' && website.progress && website.progress < 100) {
                const webIncrement = Math.random() * 5;
                const newWebProgress = Math.min(100, website.progress + webIncrement);
                const newPagesScraped = website.totalPages 
                  ? Math.floor((newWebProgress / 100) * website.totalPages)
                  : website.pagesScraped;
                
                return {
                  ...website,
                  progress: newWebProgress,
                  pagesScraped: newPagesScraped,
                  status: (newWebProgress >= 100 ? 'completed' : 'processing') as 'pending' | 'processing' | 'completed'
                };
              }
              return website;
            });

            return {
              ...dataset,
              progress: newProgress,
              websites: updatedWebsites,
              status: (newProgress >= 100 ? 'completed' : 'processing') as 'pending' | 'processing' | 'completed'
            };
          }
          return dataset;
        })
      );
    }, 2000); // Update every 2 seconds

    return () => clearInterval(interval);
  }, []);

  const handleAddWebsite = () => {
    setWebsites([...websites, { url: '', depth: 1 }]);
  };

  const handleRemoveWebsite = (index: number) => {
    setWebsites(websites.filter((_, i) => i !== index));
  };

  const handleWebsiteChange = (index: number, field: 'url' | 'depth', value: string | number) => {
    const updated = [...websites];
    updated[index] = { ...updated[index], [field]: value };
    setWebsites(updated);

    // Validate URL field
    if (field === 'url') {
      const error = validateUrl(value as string);
      setUrlErrors(prev => ({
        ...prev,
        [index]: error
      }));
    }
  };

  const handleStartCrawling = () => {
    // Validate all URLs before submission
    const errors: Record<number, string> = {};
    websites.forEach((website, index) => {
      if (website.url) {
        const error = validateUrl(website.url);
        if (error) {
          errors[index] = error;
        }
      }
    });

    if (Object.keys(errors).length > 0) {
      setUrlErrors(errors);
      toast.error('Please fix the URL errors before starting');
      return;
    }

    if (datasetName && websites.some(w => w.url)) {
      const newDataset: Dataset = {
        id: `p${Date.now()}`,
        name: datasetName,
        status: 'pending',
        progress: 0,
        websites: websites.filter(w => w.url),
        createdAt: new Date().toISOString().split('T')[0]
      };
      setPendingDatasets([...pendingDatasets, newDataset]);
      setDatasetName('');
      setWebsites([{ url: '', depth: 1 }]);
      setUrlErrors({});
      toast.success(`Dataset "${newDataset.name}" created and crawling started!`);
    }
  };

  const handleEditDataset = (dataset: Dataset) => {
    setSelectedDataset(dataset);
    setShowEditPanel(true);
  };

  const handleAddWebsiteToDataset = async () => {
    // Validate URL before adding
    const error = validateUrl(newWebsiteUrl);
    if (error) {
      setNewWebsiteUrlError(error);
      return;
    }

    if (newWebsiteUrl.trim()) {
      setIsAddingWebsite(true);
      // Simulate async transaction
      await new Promise(resolve => setTimeout(resolve, 1500));
      
      try {
        const url = new URL(newWebsiteUrl.startsWith('http') ? newWebsiteUrl : `https://${newWebsiteUrl}`);
        const basePath = `${url.hostname}${url.pathname}`;
        
        // Add to tree data as a new root node or merge with existing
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
        toast.success('Website added successfully!');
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
    // Validate URL before adding
    const error = validateUrl(newIndividualUrl);
    if (error) {
      setNewIndividualUrlError(error);
      return;
    }

    if (newIndividualUrl.trim()) {
      setIsAddingUrl(true);
      // Simulate async transaction
      await new Promise(resolve => setTimeout(resolve, 1500));
      
      try {
        const url = new URL(newIndividualUrl.startsWith('http') ? newIndividualUrl : `https://${newIndividualUrl}`);
        const fullPath = `${url.hostname}${url.pathname}`;
        
        // Add to tree data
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
        toast.success('Individual URL added successfully!');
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

  return (
    <div className="bg-white dark:bg-gradient-to-br dark:from-slate-900 dark:to-slate-800 p-1 lg:p-3 h-[calc(100vh-4rem)]">
      <div className="max-w-[2400px] mx-auto h-full w-full">
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-1 lg:gap-3 h-full">
          {/* Column 1: Configure Dataset */}
          <div className="h-full min-h-0 overflow-hidden">
            <ScrollArea className="h-full">
              <div className="flex flex-col gap-1 lg:gap-3">
            <Card className="shadow-none bg-white dark:bg-background">
              <CardHeader className="border-b">
                <CardTitle className="flex items-center gap-2 text-lg">
                  <Globe className="h-5 w-5 text-primary" />
                  Configure Dataset
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="space-y-2">
                  <Label htmlFor="dataset-name">Dataset Name</Label>
                  <Input
                    id="dataset-name"
                    placeholder="e.g., Product Catalog"
                    value={datasetName}
                    onChange={(e) => setDatasetName(e.target.value)}
                  />
                </div>

                <Separator />

                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <Label>Websites</Label>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={handleAddWebsite}
                      className="h-7"
                    >
                      <Plus className="h-3 w-3 mr-1" />
                      Add
                    </Button>
                  </div>

                  {websites.map((website, index) => (
                    <div key={index} className="space-y-2 p-3 border rounded-lg bg-slate-50 dark:bg-slate-800/50">
                      <div className="flex items-center justify-between">
                        <Label className="text-xs">Website {index + 1}</Label>
                        {websites.length > 1 && (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => handleRemoveWebsite(index)}
                            className="h-6 w-6 p-0"
                          >
                            <Trash2 className="h-3 w-3" />
                          </Button>
                        )}
                      </div>
                      <div className="space-y-1">
                        <Input
                          placeholder="https://example.com"
                          value={website.url}
                          onChange={(e) => handleWebsiteChange(index, 'url', e.target.value)}
                          className={cn(
                            urlErrors[index] && "border-red-500 focus-visible:ring-red-500"
                          )}
                        />
                        {urlErrors[index] && (
                          <p className="text-xs text-red-500">{urlErrors[index]}</p>
                        )}
                      </div>
                      <div className="space-y-2">
                        <Label htmlFor={`depth-${index}`} className="text-xs">
                          Depth: {website.depth}
                        </Label>
                        <Slider
                          id={`depth-${index}`}
                          min={1}
                          max={10}
                          step={1}
                          value={[website.depth]}
                          onValueChange={(value) => handleWebsiteChange(index, 'depth', value[0])}
                          className="w-full"
                        />
                      </div>
                    </div>
                  ))}
                </div>

                <Button
                  className="w-full"
                  onClick={handleStartCrawling}
                  disabled={
                    !datasetName || 
                    !websites.some(w => w.url) ||
                    Object.values(urlErrors).some(error => error !== '')
                  }
                >
                  <Play className="h-4 w-4 mr-2" />
                  Start Crawling
                </Button>
              </CardContent>
            </Card>

            {/* Pending Datasets */}
            <Card className="shadow-none bg-white dark:bg-background">
              <CardHeader className="border-b">
                <CardTitle className="text-lg flex items-center gap-2">
                  <CircleDashed className="h-5 w-5 text-primary" />
                  Pending Datasets
                </CardTitle>
                <CardDescription>Current crawling progress</CardDescription>
              </CardHeader>
              <CardContent>
                  {pendingDatasets.length === 0 ? (
                    <Empty>
                      <EmptyHeader>
                        <EmptyMedia variant="icon">
                          <Clock />
                        </EmptyMedia>
                        <EmptyTitle>No pending datasets</EmptyTitle>
                        <EmptyDescription>
                          Start crawling to see progress here
                        </EmptyDescription>
                      </EmptyHeader>
                    </Empty>
                  ) : (
                    <div className="space-y-3">
                      {pendingDatasets.map((dataset) => (
                        <Collapsible
                          key={dataset.id}
                          open={expandedPendingIds.includes(dataset.id)}
                          onOpenChange={(open) => {
                            setExpandedPendingIds(prev => 
                              open 
                                ? [...prev, dataset.id]
                                : prev.filter(id => id !== dataset.id)
                            );
                          }}
                        >
                          <div className="border rounded-lg overflow-hidden">
                            <CollapsibleTrigger asChild>
                              <div className="p-3 space-y-2 cursor-pointer hover:bg-accent/20 transition-colors w-full">
                                <div className="flex items-center justify-between">
                                  <div className="flex items-center gap-2">
                                    <ChevronDown 
                                      className={cn(
                                        "h-4 w-4 transition-transform",
                                        expandedPendingIds.includes(dataset.id) && "rotate-180"
                                      )}
                                    />
                                    <p className="font-medium text-sm">{dataset.name}</p>
                                  </div>
                                  <Badge variant={dataset.status === 'processing' ? 'default' : 'secondary'} className="capitalize">
                                    {dataset.status === 'processing' && <Loader2 className="h-3 w-3 mr-1 animate-spin" />}
                                    {dataset.status}
                                  </Badge>
                                </div>
                                <Progress value={dataset.progress} className="h-2" />
                                <div className="flex items-center justify-between">
                                  <p className="text-xs text-muted-foreground">
                                    {Math.round(dataset.progress)}% complete
                                  </p>
                                  <p className="text-xs text-muted-foreground">
                                    {dataset.websites.filter(w => w.status === 'completed').length}/{dataset.websites.length} sites
                                  </p>
                                </div>
                              </div>
                            </CollapsibleTrigger>
                            
                            <CollapsibleContent>
                              <div className="border-t bg-muted/30">
                                <ScrollArea className="max-h-[500px]">
                                  <div className="p-3 space-y-2">
                                    {dataset.websites.map((website, idx) => (
                                    <div key={idx} className="p-2 bg-background rounded border space-y-2">
                                      <div className="flex items-start justify-between gap-2">
                                        <div className="flex-1 min-w-0">
                                          <div className="flex items-center gap-1.5 mb-1">
                                            <Globe className="h-3 w-3 shrink-0 text-muted-foreground" />
                                            <p className="text-xs font-medium truncate">{website.url}</p>
                                          </div>
                                          <p className="text-xs text-muted-foreground">Depth: {website.depth}</p>
                                        </div>
                                        <Badge 
                                          variant={
                                            website.status === 'completed' ? 'default' : 
                                            website.status === 'processing' ? 'secondary' : 
                                            'outline'
                                          }
                                          className="shrink-0 text-xs"
                                        >
                                          {website.status === 'completed' && <Check className="h-3 w-3 mr-1" />}
                                          {website.status === 'processing' && <Loader2 className="h-3 w-3 mr-1 animate-spin" />}
                                          {website.status === 'pending' && <Clock className="h-3 w-3 mr-1" />}
                                          {website.status}
                                        </Badge>
                                      </div>
                                      
                                      {website.status !== 'pending' && (
                                        <>
                                          <Progress value={website.progress || 0} className="h-1.5" />
                                          <div className="flex items-center justify-between text-xs">
                                            <span className="text-muted-foreground">
                                              {Math.round(website.progress || 0)}%
                                            </span>
                                            {website.pagesScraped !== undefined && website.totalPages !== undefined && (
                                              <span className="text-muted-foreground">
                                                {website.pagesScraped}/{website.totalPages || '?'} pages
                                              </span>
                                            )}
                                          </div>
                                        </>
                                      )}
                                      
                                      {website.status === 'pending' && (
                                        <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                                          <Clock className="h-3 w-3" />
                                          <span>Waiting to start...</span>
                                        </div>
                                      )}
                                    </div>
                                  ))}
                                  </div>
                                </ScrollArea>
                              </div>
                            </CollapsibleContent>
                          </div>
                        </Collapsible>
                      ))}
                    </div>
                  )}
              </CardContent>
            </Card>
              </div>
            </ScrollArea>
          </div>

          {/* Column 2: Available Datasets */}
          <div className="h-full min-h-0">
            <Card className="h-full flex flex-col shadow-none bg-white dark:bg-background">
              <CardHeader className="shrink-0 border-b">
                <CardTitle className="flex items-center gap-2 text-lg">
                  <Brain className="h-5 w-5 text-primary" />
                  Available Datasets
                </CardTitle>
              </CardHeader>
              <CardContent className="flex-1 min-h-0 overflow-hidden p-0">
                <ScrollArea className="h-full">
                  <div className="px-6 space-y-3">
                    {datasets.map((dataset) => (
                      <Card key={dataset.id} className="overflow-hidden">
                        <CardContent className="p-4">
                          <div className="space-y-3">
                            <div>
                              <h3 className="font-semibold text-base">{dataset.name}</h3>
                              <p className="text-xs text-muted-foreground mt-1">
                                Created: {dataset.createdAt}
                              </p>
                            </div>
                            
                            <div className="space-y-1">
                              {dataset.websites.map((website, idx) => (
                                <div key={idx} className="text-xs text-muted-foreground flex items-center gap-1">
                                  <Globe className="h-3 w-3" />
                                  {website.url} (depth: {website.depth})
                                </div>
                              ))}
                            </div>

                            <div className="flex gap-2">
                              <Button 
                                size="sm" 
                                className="flex-1"
                                variant="default"
                              >
                                Use Dataset
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => handleEditDataset(dataset)}
                              >
                                <Pencil className="h-3 w-3 mr-1" />
                                Edit
                              </Button>
                            </div>
                          </div>
                        </CardContent>
                      </Card>
                    ))}
                  </div>
                </ScrollArea>
              </CardContent>
            </Card>
          </div>

          {/* Column 3: Edit Dataset (Interactive Tree) */}
          <div className={cn("h-full min-h-0", !showEditPanel && 'opacity-50')}>
            <Card className="h-full flex flex-col shadow-none bg-white dark:bg-background">
              <CardHeader className="shrink-0 border-b">
                <CardTitle className="flex items-center gap-2 text-lg">
                  <Pencil className="h-5 w-5 text-primary" />
                  {selectedDataset ? `Editing: ${selectedDataset.name}` : 'Edit Dataset'}
                </CardTitle>
              </CardHeader>
              <CardContent className="flex-1 min-h-0 overflow-hidden p-0">
                {showEditPanel && selectedDataset ? (
                  <ScrollArea className="h-full">
                    <div className="px-6 space-y-4">
                      {/* Current Dataset Tree - Moved to Top */}
                      <div className="space-y-2">
                        {treeData.length > 0 && (
                          <div className="flex gap-2 justify-end">
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => setExpandAllTree(true)}
                              className="h-7 text-xs"
                            >
                              <ChevronsUpDown className="h-3 w-3 mr-1" />
                              Expand All
                            </Button>
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => setExpandAllTree(false)}
                              className="h-7 text-xs"
                            >
                              <ChevronsDownUp className="h-3 w-3 mr-1" />
                              Collapse All
                            </Button>
                          </div>
                        )}
                        <div className="p-3 rounded-md bg-background border">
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
                            <Empty className="p-4">
                              <EmptyHeader>
                                <EmptyMedia variant="icon">
                                  <Globe />
                                </EmptyMedia>
                                <EmptyTitle className="text-sm">No URLs in dataset</EmptyTitle>
                                <EmptyDescription className="text-xs">
                                  Add websites or individual URLs below
                                </EmptyDescription>
                              </EmptyHeader>
                            </Empty>
                          )}
                        </div>
                      </div>

                      <Separator />

                      {/* Add Websites Section - Single Collapsible */}
                      <Collapsible open={showAddSection} onOpenChange={setShowAddSection}>
                        <Card>
                          <CollapsibleTrigger asChild>
                            <button className="w-full cursor-pointer">
                              <CardHeader className="flex items-center justify-center">
                                <div className="flex items-center justify-between w-full">
                                  <div className="flex items-center gap-2">
                                    <Plus className="h-4 w-4" />
                                    <CardTitle className="text-sm">Add Websites to Dataset</CardTitle>
                                  </div>
                                  <ChevronDown 
                                    className={cn(
                                      "h-4 w-4 transition-transform",
                                      showAddSection && "rotate-180"
                                    )}
                                  />
                                </div>
                              </CardHeader>
                            </button>
                          </CollapsibleTrigger>
                          <CollapsibleContent>
                            <CardContent className="space-y-6 pt-0">
                              {/* Add Website to Crawl */}
                              <div className="space-y-3 p-4 rounded-lg border bg-muted/30">
                                <div className="flex items-center gap-2">
                                  <Globe className="h-4 w-4 text-primary" />
                                  <Label className="text-sm font-semibold">Website with Depth</Label>
                                </div>
                                <p className="text-xs text-muted-foreground">
                                  Add a website and crawl multiple pages up to a specified depth
                                </p>
                                <div className="space-y-2">
                                  <Label htmlFor="new-website-url" className="text-xs">Website URL</Label>
                                  <Input
                                    id="new-website-url"
                                    placeholder="https://example.com/products"
                                    value={newWebsiteUrl}
                                    onChange={(e) => {
                                      setNewWebsiteUrl(e.target.value);
                                      // Clear error on change
                                      if (newWebsiteUrlError) {
                                        setNewWebsiteUrlError('');
                                      }
                                    }}
                                    onBlur={(e) => {
                                      // Validate on blur
                                      const error = validateUrl(e.target.value);
                                      setNewWebsiteUrlError(error);
                                    }}
                                    disabled={isAddingWebsite}
                                    className={cn(
                                      newWebsiteUrlError && "border-red-500 focus-visible:ring-red-500"
                                    )}
                                  />
                                  {newWebsiteUrlError && (
                                    <p className="text-xs text-red-500">{newWebsiteUrlError}</p>
                                  )}
                                </div>
                                <div className="space-y-2">
                                  <Label htmlFor="new-website-depth" className="text-xs">
                                    Crawl Depth: {newWebsiteDepth}
                                  </Label>
                                  <Slider
                                    id="new-website-depth"
                                    min={1}
                                    max={10}
                                    step={1}
                                    value={[newWebsiteDepth]}
                                    onValueChange={(value) => setNewWebsiteDepth(value[0])}
                                    disabled={isAddingWebsite}
                                    className="w-full"
                                  />
                                </div>
                                <Button
                                  className="w-full"
                                  onClick={handleAddWebsiteToDataset}
                                  disabled={!newWebsiteUrl.trim() || isAddingWebsite || !!newWebsiteUrlError}
                                  size="sm"
                                >
                                  {isAddingWebsite ? (
                                    <>
                                      <Loader2 className="h-3 w-3 mr-2 animate-spin" />
                                      Adding Website...
                                    </>
                                  ) : (
                                    <>
                                      <Plus className="h-3 w-3 mr-2" />
                                      Add Website
                                    </>
                                  )}
                                </Button>
                              </div>

                              <Separator />

                              {/* Add Individual URL */}
                              <div className="space-y-3 p-4 rounded-lg border bg-muted/30">
                                <div className="flex items-center gap-2">
                                  <Globe className="h-4 w-4 text-primary" />
                                  <Label className="text-sm font-semibold">Individual URL</Label>
                                </div>
                                <p className="text-xs text-muted-foreground">
                                  Add a specific page URL without crawling deeper
                                </p>
                                <div className="space-y-2">
                                  <Label htmlFor="new-individual-url" className="text-xs">Page URL</Label>
                                  <Input
                                    id="new-individual-url"
                                    placeholder="https://example.com/products/item"
                                    value={newIndividualUrl}
                                    onChange={(e) => {
                                      setNewIndividualUrl(e.target.value);
                                      // Clear error on change
                                      if (newIndividualUrlError) {
                                        setNewIndividualUrlError('');
                                      }
                                    }}
                                    onBlur={(e) => {
                                      // Validate on blur
                                      const error = validateUrl(e.target.value);
                                      setNewIndividualUrlError(error);
                                    }}
                                    disabled={isAddingUrl}
                                    className={cn(
                                      newIndividualUrlError && "border-red-500 focus-visible:ring-red-500"
                                    )}
                                  />
                                  {newIndividualUrlError && (
                                    <p className="text-xs text-red-500">{newIndividualUrlError}</p>
                                  )}
                                </div>
                                <Button
                                  className="w-full"
                                  onClick={handleAddIndividualUrlToDataset}
                                  disabled={!newIndividualUrl.trim() || isAddingUrl || !!newIndividualUrlError}
                                  size="sm"
                                >
                                  {isAddingUrl ? (
                                    <>
                                      <Loader2 className="h-3 w-3 mr-2 animate-spin" />
                                      Adding URL...
                                    </>
                                  ) : (
                                    <>
                                      <Plus className="h-3 w-3 mr-2" />
                                      Add URL
                                    </>
                                  )}
                                </Button>
                              </div>
                            </CardContent>
                          </CollapsibleContent>
                        </Card>
                      </Collapsible>
                      
                      <div className="flex gap-2 pt-4">
                        <Button
                          variant="outline"
                          className="flex-1"
                          onClick={() => setShowEditPanel(false)}
                        >
                          Cancel
                        </Button>
                        <Button className="flex-1">
                          Save Changes
                        </Button>
                      </div>
                    </div>
                  </ScrollArea>
                ) : (
                  <div className="flex items-center justify-center h-full p-6">
                    <Empty className="border-0">
                      <EmptyHeader>
                        <EmptyMedia variant="icon">
                          <Pencil />
                        </EmptyMedia>
                        <EmptyTitle>No dataset selected</EmptyTitle>
                        <EmptyDescription>
                          Select a dataset from the middle column to edit
                        </EmptyDescription>
                      </EmptyHeader>
                    </Empty>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      </div>
    </div>
  );
}

