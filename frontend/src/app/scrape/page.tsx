"use client";

import { useState, useCallback, useEffect, useRef } from 'react';
import { useRouter } from 'next/navigation';
import { toast } from 'sonner';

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
import type { TreeNode } from '@/lib/types';
import { TreeNodeComponent } from '@/components/tree-node';
import { createDataset, subscribeToProgress, getDatasets, getLinkResults, deleteDataset, deletePage, deleteFolder, urlsToTree, addWebsiteToDataset, normalizePhase, type ProgressUpdate, type Dataset, type WebsiteConfig, type WorkflowPhase } from '@/lib/api';
import { useSession } from '@/lib/auth-client';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";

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
  // Get user session
  const { data: session } = useSession();
  const userId = session?.user?.id || null;
  const router = useRouter();

  // Column 1: Configure Dataset
  const [datasetName, setDatasetName] = useState('');
  const [websites, setWebsites] = useState<WebsiteConfig[]>([{ url: '', depth: 1 }]);
  const [pendingDatasets, setPendingDatasets] = useState<Dataset[]>([]);
  
  // Track which datasets have already shown completion notifications
  const completedNotificationsShown = useRef<Set<string>>(new Set());
  // Track which datasets have already triggered a refresh on completion to prevent duplicate requests
  const completedRefreshTriggered = useRef<Set<string>>(new Set());

  // Column 2: Available Datasets
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [selectedDataset, setSelectedDataset] = useState<Dataset | null>(null);
  
  // Loading state
  const [isInitialLoad, setIsInitialLoad] = useState(true);
  const [isLoadingTreeData, setIsLoadingTreeData] = useState(false);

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
  
  // Dataset name validation state
  const [datasetNameError, setDatasetNameError] = useState('');

  // Start crawling loading state
  const [isStartingCrawling, setIsStartingCrawling] = useState(false);

  // Delete dataset dialog state
  const [datasetToDelete, setDatasetToDelete] = useState<Dataset | null>(null);
  const [deletingDatasetId, setDeletingDatasetId] = useState<string | null>(null);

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

  // Load datasets function - wrapped in useCallback to prevent stale closures
  const loadDatasets = useCallback(async (isInitial = false) => {
    try {
      // Only show loading spinner on initial load
      if (isInitial) {
        setIsInitialLoad(true);
      }
      const allDatasets = await getDatasets();
      
      // Deduplicate datasets by ID to prevent duplicates
      const uniqueDatasets = Array.from(
        new Map(allDatasets.map(d => [d.id, d])).values()
      );
      
      const pending = uniqueDatasets.filter(d => d.status === 'pending' || d.status === 'processing');
      const completed = uniqueDatasets.filter(d => d.status === 'completed' || d.status === 'failed');
      
      setPendingDatasets(pending);
      setDatasets(completed);
    } catch (error) {
      logWithTime('error', 'Failed to load datasets:', error);
      // Only show error toast on initial load, not on polling updates
      if (isInitial) {
        toast.error('Failed to load datasets. Make sure the backend API is running.');
      }
    } finally {
      if (isInitial) {
        setIsInitialLoad(false);
      }
    }
  }, [userId]);

  // Load datasets on mount - only poll if there are pending datasets
  useEffect(() => {
    loadDatasets(true); // Initial load
  }, [loadDatasets]);

  // Only poll for dataset updates if there are pending/processing datasets
  useEffect(() => {
    const hasPending = pendingDatasets.some(d => d.status === 'pending' || d.status === 'processing');
    
    if (!hasPending) {
      // No pending datasets, no need to poll
      return;
    }
    
    // Poll every 30 seconds as a fallback (SSE now handles reconnection automatically)
    // This is mainly for catching any datasets that might have completed while offline
    const interval = setInterval(() => {
      loadDatasets(false); // Update, not initial load
    }, 30000);
    
    return () => clearInterval(interval);
  }, [pendingDatasets.length, loadDatasets]); // Only re-run when pending datasets count changes

  // Subscribe to progress updates for processing datasets
  useEffect(() => {
    const cleanupFunctions: (() => void)[] = [];

    // Only proceed if user is authenticated
    if (!userId) {
      return;
    }

    pendingDatasets.forEach(dataset => {
      if (dataset.status === 'processing') {
        // Subscribe to progress updates (async)
        subscribeToProgress(
          dataset.id,
          (update: ProgressUpdate) => {
            logWithTime('log', `[Progress Update] Dataset: ${dataset.id} (${dataset.name})`, {
              phase: update.phase,
              status: update.status,
              progress: update.progress,
              message: update.message,
              details: update.details
            });

            setPendingDatasets(prevDatasets =>
              prevDatasets.map(d => {
                if (d.id === dataset.id) {
                  const previousStatus = d.status;
                  const previousPhase = d.phase;
                  
                  // Always update dataset-level properties
                  const updatedDataset = {
                    ...d,
                    progress: update.progress,
                    status: update.status as 'pending' | 'processing' | 'completed' | 'failed',
                    phase: update.phase || d.phase, // Keep existing phase if update doesn't have one
                    message: update.message || d.message,
                  };

                  logWithTime('log', `[Status Change] Dataset: ${dataset.id}`, {
                    previousStatus,
                    newStatus: updatedDataset.status,
                    previousPhase,
                    newPhase: updatedDataset.phase,
                    progress: updatedDataset.progress,
                    message: updatedDataset.message
                  });

                  // Update website progress if details are provided
                  if (update.details && update.details.website_index !== undefined) {
                    const websiteIdx = update.details.website_index;
                    logWithTime('log', `[Website Update] Dataset: ${dataset.id}, Website Index: ${websiteIdx}`, {
                      website_url: update.details.website_url,
                      website_status: update.details.website_status,
                      progress_pct: update.details.progress_pct,
                      phase: update.phase
                    });
                    
                    updatedDataset.websites = updatedDataset.websites.map((w, idx) => {
                      if (idx === websiteIdx) {
                        return {
                          ...w,
                          status: (update.website_status || update.details?.website_status || w.status) as 'pending' | 'processing' | 'completed' | 'failed',
                          progress: update.website_progress ?? update.details?.progress_pct ?? w.progress ?? 0,
                          phase: (update.phase === 'scraping' || update.phase === 'embedding') ? update.phase : w.phase,
                          message: update.message || w.message,
                        };
                      }
                      return w;
                    });
                  } else {
                    // Even if no website_index, update dataset-level phase if provided
                    if (update.phase) {
                      updatedDataset.phase = update.phase;
                    }
                  }

                  // Only mark as fully completed when phase is 'complete' (not just when scraping phase completes)
                  // This ensures we don't show "completed" when scraping is done but embedding is still pending
                  if (updatedDataset.status === 'completed' && update.phase === 'complete') {
                    const alreadyShown = completedNotificationsShown.current.has(dataset.id);
                    const alreadyRefreshed = completedRefreshTriggered.current.has(dataset.id);
                    
                    logWithTime('log', `[Completion] Dataset: ${dataset.id}`, {
                      status: 'completed',
                      phase: update.phase,
                      notificationAlreadyShown: alreadyShown,
                      refreshAlreadyTriggered: alreadyRefreshed,
                      willShowNotification: !alreadyShown,
                      willRefresh: !alreadyRefreshed
                    });

                    // Only show notification once per dataset
                    if (!alreadyShown) {
                      completedNotificationsShown.current.add(dataset.id);
                      logWithTime('log', `[Notification] Showing completion toast for dataset: ${dataset.id}`);
                    }

                    // Only refresh once per dataset to prevent duplicate GET requests
                    if (!alreadyRefreshed) {
                      completedRefreshTriggered.current.add(dataset.id);
                      setTimeout(() => {
                        setPendingDatasets(prev => prev.filter(d => d.id !== dataset.id));
                        // Refresh datasets from API instead of manually adding to prevent duplicates
                        loadDatasets(false); // Update, not initial load
                        if (!alreadyShown) {
                          toast.success(`Dataset "${updatedDataset.name}" completed!`);
                        }
                      }, 1000);
                    } else {
                      logWithTime('log', `[Completion] Skipping duplicate refresh for dataset: ${dataset.id}`);
                      // Still remove from pending, but don't refresh again
                      setTimeout(() => {
                        setPendingDatasets(prev => prev.filter(d => d.id !== dataset.id));
                      }, 1000);
                    }
                  }

                  // If failed, show error
                  if (updatedDataset.status === 'failed') {
                    logWithTime('error', `[Failure] Dataset: ${dataset.id}`, {
                      status: 'failed',
                      message: update.message,
                      error: update.details?.error
                    });
                    toast.error(`Dataset "${updatedDataset.name}" failed: ${update.message}`);
                  }

                  return updatedDataset;
                }
                return d;
              })
            );
          },
          (error) => {
            logWithTime('error', `[Progress Stream Error] Dataset: ${dataset.id}`, {
              error,
              errorMessage: error instanceof Error ? error.message : String(error)
            });
            toast.error('Lost connection to progress updates');
          },
          () => {
            logWithTime('log', `[Progress Stream Complete] Dataset: ${dataset.id} - Stream closed`);
            // Note: Don't call loadDatasets here - the progress update handler already handles
            // completion and calls loadDatasets when status becomes 'completed' to avoid duplicate requests
          },
          userId
        ).then(cleanup => {
          cleanupFunctions.push(cleanup);
        }).catch(error => {
          logWithTime('error', `[Subscribe Error] Dataset: ${dataset.id}`, {
            error,
            errorMessage: error instanceof Error ? error.message : String(error)
          });
          toast.error('Failed to subscribe to progress updates');
        });
      }
    });

    return () => {
      cleanupFunctions.forEach(cleanup => cleanup());
    };
  }, [pendingDatasets, userId, loadDatasets]);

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

  const handleStartCrawling = async () => {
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

    if (!datasetName || !websites.some(w => w.url)) {
      toast.error('Please provide a dataset name and at least one website URL');
      return;
    }

    // Check for duplicate dataset name
    const allDatasets = [...datasets, ...pendingDatasets];
    const duplicateExists = allDatasets.some(d => d.name === datasetName.trim());
    if (duplicateExists) {
      setDatasetNameError('A dataset with this name already exists. Please choose a different name.');
      toast.error('A dataset with this name already exists');
      return;
    }

    // Clear any previous errors
    setDatasetNameError('');

    // Set loading state and clear form immediately
    setIsStartingCrawling(true);
    const formDatasetName = datasetName;
    const formWebsites = [...websites];
    
    // Clear form immediately
    setDatasetName('');
    setWebsites([{ url: '', depth: 1 }]);
    setUrlErrors({});

    try {
      // Create dataset via API
      const validWebsites = formWebsites.filter(w => w.url).map(w => ({
        url: w.url,
        depth: w.depth,
      }));

      const newDataset = await createDataset(formDatasetName, validWebsites);
      
      // Add to pending datasets
      setPendingDatasets([...pendingDatasets, newDataset]);
      
      toast.success(`Dataset "${newDataset.name}" created and crawling started!`);
      
      // Subscribe to progress updates (async)
      if (userId) {
        logWithTime('log', `[Subscribe] Starting progress subscription for new dataset: ${newDataset.id} (${newDataset.name})`);
        subscribeToProgress(
          newDataset.id,
          (update: ProgressUpdate) => {
            logWithTime('log', `[Progress Update] Dataset: ${newDataset.id} (${newDataset.name})`, {
              phase: update.phase,
              status: update.status,
              progress: update.progress,
              message: update.message,
              details: update.details
            });

            setPendingDatasets(prevDatasets =>
              prevDatasets.map(d => {
                if (d.id === newDataset.id) {
                  const previousStatus = d.status;
                  const previousPhase = d.phase;
                  
                  // Always update dataset-level properties
                  const updatedDataset = {
                    ...d,
                    progress: update.progress,
                    status: update.status as 'pending' | 'processing' | 'completed' | 'failed',
                    phase: update.phase || d.phase, // Keep existing phase if update doesn't have one
                    message: update.message || d.message,
                  };

                  logWithTime('log', `[Status Change] Dataset: ${newDataset.id}`, {
                    previousStatus,
                    newStatus: updatedDataset.status,
                    previousPhase,
                    newPhase: updatedDataset.phase,
                    progress: updatedDataset.progress,
                    message: updatedDataset.message
                  });

                  // Update website progress if details are provided
                  if (update.details && update.details.website_index !== undefined) {
                    const websiteIdx = update.details.website_index;
                    logWithTime('log', `[Website Update] Dataset: ${newDataset.id}, Website Index: ${websiteIdx}`, {
                      website_url: update.details.website_url,
                      website_status: update.details.website_status,
                      progress_pct: update.details.progress_pct,
                      phase: update.phase
                    });
                    
                    updatedDataset.websites = updatedDataset.websites.map((w, idx) => {
                      if (idx === websiteIdx) {
                        return {
                          ...w,
                          status: (update.website_status || update.details?.website_status || w.status) as 'pending' | 'processing' | 'completed' | 'failed',
                          progress: update.website_progress ?? update.details?.progress_pct ?? w.progress ?? 0,
                          phase: (update.phase === 'scraping' || update.phase === 'embedding') ? update.phase : w.phase,
                          message: update.message || w.message,
                        };
                      }
                      return w;
                    });
                  } else {
                    // Even if no website_index, update dataset-level phase if provided
                    if (update.phase) {
                      updatedDataset.phase = update.phase;
                    }
                  }

                  // Only mark as fully completed when phase is 'complete' (not just when scraping phase completes)
                  // This ensures we don't show "completed" when scraping is done but embedding is still pending
                  if (updatedDataset.status === 'completed' && update.phase === 'complete') {
                    const alreadyShown = completedNotificationsShown.current.has(newDataset.id);
                    logWithTime('log', `[Completion] Dataset: ${newDataset.id}`, {
                      status: 'completed',
                      phase: update.phase,
                      notificationAlreadyShown: alreadyShown,
                      willShowNotification: !alreadyShown
                    });

                    // Only show notification once per dataset
                    if (!alreadyShown) {
                      completedNotificationsShown.current.add(newDataset.id);
                      logWithTime('log', `[Notification] Showing completion toast for dataset: ${newDataset.id}`);
                      setTimeout(() => {
                        setPendingDatasets(prev => prev.filter(d => d.id !== newDataset.id));
                        // Refresh datasets from API instead of manually adding to prevent duplicates
                        loadDatasets(false); // Update, not initial load
                        toast.success(`Dataset "${updatedDataset.name}" completed!`);
                      }, 1000);
                    } else {
                      logWithTime('log', `[Notification] Skipping duplicate completion notification for dataset: ${newDataset.id}`);
                      // Still remove from pending and refresh, but don't show duplicate notification
                      setTimeout(() => {
                        setPendingDatasets(prev => prev.filter(d => d.id !== newDataset.id));
                        loadDatasets(false); // Update, not initial load
                      }, 1000);
                    }
                  }

                  // If failed, show error
                  if (updatedDataset.status === 'failed') {
                    logWithTime('error', `[Failure] Dataset: ${newDataset.id}`, {
                      status: 'failed',
                      message: update.message,
                      error: update.details?.error
                    });
                    toast.error(`Dataset "${updatedDataset.name}" failed: ${update.message}`);
                  }

                  return updatedDataset;
                }
                return d;
              })
            );
          },
          (error) => {
            logWithTime('error', `[Progress Stream Error] Dataset: ${newDataset.id}`, {
              error,
              errorMessage: error instanceof Error ? error.message : String(error)
            });
            toast.error('Lost connection to progress updates');
          },
          () => {
            logWithTime('log', `[Progress Stream Complete] Dataset: ${newDataset.id} - Stream closed`);
            // On complete, refresh datasets
            loadDatasets(false); // Update, not initial load
          },
          userId
        ).catch(error => {
          logWithTime('error', `[Subscribe Error] Dataset: ${newDataset.id}`, {
            error,
            errorMessage: error instanceof Error ? error.message : String(error)
          });
          toast.error('Failed to subscribe to progress updates');
        });
      }

      // Store cleanup function (will be cleaned up by the useEffect)
      
    } catch (error) {
      logWithTime('error', 'Failed to create dataset:', error);
      
      // Handle duplicate name error (409 Conflict)
      if (error instanceof Error) {
        const errorMessage = error.message.toLowerCase();
        if (errorMessage.includes('already exists') || errorMessage.includes('409')) {
          setDatasetNameError('A dataset with this name already exists. Please choose a different name.');
          // Restore form values so user can fix the name
          setDatasetName(formDatasetName);
          setWebsites(formWebsites);
        }
        toast.error(error.message);
      } else {
        toast.error('Failed to create dataset');
      }
    } finally {
      setIsStartingCrawling(false);
    }
  };

  const handleEditDataset = async (dataset: Dataset) => {
    setSelectedDataset(dataset);
    setShowEditPanel(true);
    setIsLoadingTreeData(true);
    
    try {
      // Collect URLs from all websites in the dataset
      const allUrls = new Set<string>();
      
      // Add URLs from dataset websites (including pending/processing ones)
      dataset.websites.forEach((website) => {
        allUrls.add(website.url);
      });
      
      // Try to fetch link_results.txt for each website and merge URLs
      for (let i = 0; i < dataset.websites.length; i++) {
        try {
          const urls = await getLinkResults(dataset.id, i);
          urls.forEach(url => allUrls.add(url));
        } catch (error) {
          // If link_results.txt doesn't exist for this website yet, that's okay
          // It might still be processing
          logWithTime('log', `No link results yet for website ${i} (${dataset.websites[i]?.url})`);
        }
      }
      
      if (allUrls.size > 0) {
        // Convert URLs to tree structure
        const urlsArray = Array.from(allUrls);
        const tree = urlsToTree(urlsArray);
        setTreeData(tree);
      } else {
        // Fallback to sample data if no URLs found
        setTreeData(sampleTreeData);
        toast.info('No link results found. Using sample tree structure.');
      }
    } catch (error) {
      logWithTime('error', 'Failed to load link results:', error);
      // Fallback to sample data on error
      setTreeData(sampleTreeData);
      toast.warning('Could not load website tree from link results. Using sample tree structure.');
    } finally {
      setIsLoadingTreeData(false);
    }
  };

  const handleUseDataset = (dataset: Dataset) => {
    // Navigate to chat page with dataset ID in query parameter
    router.push(`/chat?datasetId=${dataset.id}`);
  };

  const handleDeleteDataset = (dataset: Dataset) => {
    setDatasetToDelete(dataset);
  };

  const handleDeleteDatasetConfirm = async () => {
    if (!datasetToDelete) return;

    setDeletingDatasetId(datasetToDelete.id);

    try {
      await deleteDataset(datasetToDelete.id);
      
      // Remove from local state
      setDatasets(prev => prev.filter(d => d.id !== datasetToDelete.id));
      setPendingDatasets(prev => prev.filter(d => d.id !== datasetToDelete.id));
      
      // If the deleted dataset was selected, clear selection
      if (selectedDataset?.id === datasetToDelete.id) {
        setSelectedDataset(null);
        setShowEditPanel(false);
      }
      
      toast.success(`Dataset "${datasetToDelete.name}" deleted successfully`);
      setDatasetToDelete(null);
    } catch (error) {
      logWithTime('error', 'Failed to delete dataset:', error);
      toast.error(error instanceof Error ? error.message : 'Failed to delete dataset');
    } finally {
      setDeletingDatasetId(null);
    }
  };

  const handleAddWebsiteToDataset = async () => {
    if (!selectedDataset) {
      toast.error('Please select a dataset first');
      return;
    }

    // Validate URL before adding
    const error = validateUrl(newWebsiteUrl);
    if (error) {
      setNewWebsiteUrlError(error);
      return;
    }

    if (newWebsiteUrl.trim()) {
      setIsAddingWebsite(true);
      
      try {
        // Normalize URL
        const normalizedUrl = newWebsiteUrl.startsWith('http') ? newWebsiteUrl : `https://${newWebsiteUrl}`;
        
        // Call API to add website to dataset
        const updatedDataset = await addWebsiteToDataset(
          selectedDataset.id,
          normalizedUrl,
          newWebsiteDepth
        );
        
        // Update selected dataset with the new website
        setSelectedDataset(updatedDataset);
        
        // Update datasets list
        setDatasets(prev => prev.map(d => d.id === updatedDataset.id ? updatedDataset : d));
        setPendingDatasets(prev => {
          const exists = prev.find(d => d.id === updatedDataset.id);
          if (exists) {
            return prev.map(d => d.id === updatedDataset.id ? updatedDataset : d);
          }
          return prev;
        });
        
        // Rebuild tree from all URLs in the updated dataset
        const allUrls = new Set<string>();
        updatedDataset.websites.forEach((website) => {
          allUrls.add(website.url);
        });
        
        // Try to fetch link_results.txt for each website and merge URLs
        for (let i = 0; i < updatedDataset.websites.length; i++) {
          try {
            const urls = await getLinkResults(updatedDataset.id, i);
            urls.forEach(url => allUrls.add(url));
          } catch (error) {
            // If link_results.txt doesn't exist for this website yet, that's okay
            logWithTime('log', `No link results yet for website ${i}`);
          }
        }
        
        if (allUrls.size > 0) {
          const urlsArray = Array.from(allUrls);
          const tree = urlsToTree(urlsArray);
          setTreeData(tree);
        }
        
        setNewWebsiteUrl('');
        setNewWebsiteDepth(1);
        setNewWebsiteUrlError('');
        toast.success('Website added successfully! Processing will begin shortly.');
      } catch (error) {
        let errorMessage = 'Failed to add website';
        if (error instanceof Error) {
          errorMessage = error.message;
        } else if (typeof error === 'string') {
          errorMessage = error;
        } else if (error && typeof error === 'object' && 'message' in error) {
          errorMessage = String(error.message);
        }
        logWithTime('error', 'Failed to add website:', { error, errorMessage });
        setNewWebsiteUrlError(errorMessage);
        toast.error(errorMessage);
      } finally {
        setIsAddingWebsite(false);
      }
    }
  };

  const handleAddIndividualUrlToDataset = async () => {
    if (!selectedDataset) {
      toast.error('Please select a dataset first');
      return;
    }

    // Validate URL before adding
    const error = validateUrl(newIndividualUrl);
    if (error) {
      setNewIndividualUrlError(error);
      return;
    }

    if (newIndividualUrl.trim()) {
      setIsAddingUrl(true);
      
      try {
        // Normalize URL
        const normalizedUrl = newIndividualUrl.startsWith('http') ? newIndividualUrl : `https://${newIndividualUrl}`;
        
        // Call API to add single link (depth=0 means single link)
        const updatedDataset = await addWebsiteToDataset(
          selectedDataset.id,
          normalizedUrl,
          0  // depth=0 for single link
        );
        
        // Update selected dataset with the new website
        setSelectedDataset(updatedDataset);
        
        // Update datasets list
        setDatasets(prev => prev.map(d => d.id === updatedDataset.id ? updatedDataset : d));
        setPendingDatasets(prev => {
          const exists = prev.find(d => d.id === updatedDataset.id);
          if (exists) {
            return prev.map(d => d.id === updatedDataset.id ? updatedDataset : d);
          }
          return prev;
        });
        
        // Rebuild tree from all URLs in the updated dataset
        const allUrls = new Set<string>();
        updatedDataset.websites.forEach((website) => {
          allUrls.add(website.url);
        });
        
        // Try to fetch link_results.txt for each website and merge URLs
        for (let i = 0; i < updatedDataset.websites.length; i++) {
          try {
            const urls = await getLinkResults(updatedDataset.id, i);
            urls.forEach(url => allUrls.add(url));
          } catch (error) {
            // If link_results.txt doesn't exist for this website yet, that's okay
            logWithTime('log', `No link results yet for website ${i}`);
          }
        }
        
        if (allUrls.size > 0) {
          const urlsArray = Array.from(allUrls);
          const tree = urlsToTree(urlsArray);
          setTreeData(tree);
        }
        
        setNewIndividualUrl('');
        setNewIndividualUrlError('');
        toast.success('Individual URL added successfully! Processing will begin shortly.');
      } catch (error) {
        let errorMessage = 'Failed to add URL';
        if (error instanceof Error) {
          errorMessage = error.message;
        } else if (typeof error === 'string') {
          errorMessage = error;
        } else if (error && typeof error === 'object' && 'message' in error) {
          errorMessage = String(error.message);
        }
        logWithTime('error', 'Failed to add URL:', { error, errorMessage });
        setNewIndividualUrlError(errorMessage);
        toast.error(errorMessage);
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
      // This is a page with a URL
      urls.push(node.summary);
    }
    if (node.children && node.children.length > 0) {
      // This is a folder, collect URLs from all children
      for (const child of node.children) {
        urls.push(...collectUrlsFromNode(child));
      }
    }
    return urls;
  }, []);

  // Helper function to construct URL prefix from node ID
  const constructUrlPrefix = useCallback((nodeId: string, allUrls: string[]): string | null => {
    // Try to find a URL that matches this node path
    // Node ID is like "hostname/path/segment"
    const pathParts = nodeId.split('/');
    if (pathParts.length < 1) return null;

    // Find a URL that contains this path
    for (const url of allUrls) {
      try {
        const urlObj = new URL(url);
        const urlPath = `${urlObj.hostname}${urlObj.pathname}`;
        if (urlPath.startsWith(nodeId) || urlPath.includes(nodeId)) {
          // Extract the prefix from this URL
          const pathIndex = url.indexOf(nodeId);
          if (pathIndex !== -1) {
            // Get the scheme and domain
            const prefix = url.substring(0, pathIndex + nodeId.length);
            // Ensure it ends with / for prefix matching
            return prefix.endsWith('/') ? prefix : prefix + '/';
          }
        }
      } catch (e) {
        // Skip invalid URLs
        continue;
      }
    }
    return null;
  }, []);

  const handleRemoveNode = useCallback(async (nodeId: string) => {
    if (!selectedDataset) {
      toast.error('No dataset selected');
      return;
    }

    // Find the node in the current tree
    const node = findNodeById(treeData, nodeId);
    if (!node) {
      toast.error('Node not found');
      return;
    }

    try {
      // Determine if it's a page (has summary/URL) or folder (has children)
      const isPage = !!node.summary && (!node.children || node.children.length === 0);
      const isFolder = node.children && node.children.length > 0;

      if (isPage && node.summary) {
        // Delete a single page
        const result = await deletePage(selectedDataset.id, 0, node.summary);
        toast.success(`Deleted page from vector database (${result.deleted_count} document(s))`);
      } else if (isFolder) {
        // For folders, we need to delete all pages under this folder
        // Get all URLs from the dataset to construct the URL prefix
        const allUrls = await getLinkResults(selectedDataset.id, 0);
        const urlPrefix = constructUrlPrefix(nodeId, allUrls);
        
        if (urlPrefix) {
          const result = await deleteFolder(selectedDataset.id, 0, urlPrefix);
          toast.success(`Deleted folder from vector database (${result.deleted_count} document(s))`);
        } else {
          // Fallback: delete individual URLs from children
          const urlsToDelete = collectUrlsFromNode(node);
          if (urlsToDelete.length > 0) {
            let deletedCount = 0;
            for (const url of urlsToDelete) {
              try {
                const result = await deletePage(selectedDataset.id, 0, url);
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

      // Remove from tree only after successful deletion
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
  }, [selectedDataset, treeData, findNodeById, collectUrlsFromNode, constructUrlPrefix]);

  return (
    <div className="bg-gradient-to-br from-slate-50 to-slate-100 dark:from-slate-900 dark:to-slate-800 p-1 lg:p-3 h-[calc(100vh-4rem)]">
      <div className="max-w-[2400px] mx-auto h-full w-full">
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-1 lg:gap-3 h-full">
          {/* Column 1: Configure Dataset */}
          <div className="h-full min-h-0 overflow-hidden">
            <ScrollArea className="h-full">
              <div className="flex flex-col gap-1 lg:gap-3">
            <Card className="shadow-sm">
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
                    onChange={(e) => {
                      setDatasetName(e.target.value);
                      // Clear error when user starts typing
                      if (datasetNameError) {
                        setDatasetNameError('');
                      }
                    }}
                    className={cn(
                      datasetNameError && "border-red-500 focus-visible:ring-red-500"
                    )}
                  />
                  {datasetNameError && (
                    <p className="text-xs text-red-500">{datasetNameError}</p>
                  )}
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
                    isStartingCrawling ||
                    !datasetName || 
                    !websites.some(w => w.url) ||
                    Object.values(urlErrors).some(error => error !== '') ||
                    !!datasetNameError
                  }
                >
                  {isStartingCrawling ? (
                    <>
                      <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                      Starting...
                    </>
                  ) : (
                    <>
                      <Play className="h-4 w-4 mr-2" />
                      Start Crawling
                    </>
                  )}
                </Button>
              </CardContent>
            </Card>

            {/* Pending Datasets */}
            <Card className="shadow-sm">
              <CardHeader className="border-b">
                <CardTitle className="text-lg flex items-center gap-2">
                  <CircleDashed className="h-5 w-5 text-primary" />
                  Pending Datasets
                </CardTitle>
                <CardDescription>Current crawling progress</CardDescription>
              </CardHeader>
              <CardContent>
                  {isInitialLoad ? (
                    <div className="flex items-center justify-center py-8">
                      <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
                      <span className="ml-2 text-sm text-muted-foreground">Loading datasets...</span>
                    </div>
                  ) : pendingDatasets.length === 0 ? (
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
                                  <div className="flex items-center gap-2">
                                    {dataset.phase && dataset.status === 'processing' && (
                                      <Badge 
                                        variant={dataset.phase === 'embedding' ? 'default' : 'secondary'} 
                                        className="text-xs"
                                      >
                                        {dataset.phase === 'embedding' ? (
                                          <>
                                            <Brain className="h-3 w-3 mr-1" />
                                            Embedding
                                          </>
                                        ) : dataset.phase === 'scraping' ? (
                                          <>
                                            <Globe className="h-3 w-3 mr-1" />
                                            Scraping
                                          </>
                                        ) : (
                                          dataset.phase
                                        )}
                                      </Badge>
                                    )}
                                    <Badge variant={dataset.status === 'processing' ? 'default' : 'secondary'} className="capitalize">
                                      {dataset.status === 'processing' && <Loader2 className="h-3 w-3 mr-1 animate-spin" />}
                                      {dataset.status}
                                    </Badge>
                                  </div>
                                </div>
                                <Progress value={dataset.progress} className="h-2" />
                                <div className="flex items-center justify-between gap-2 w-full overflow-hidden">
                                  <p className="text-xs text-muted-foreground truncate flex-1 min-w-0" title={dataset.message}>
                                    {dataset.message && dataset.status === 'processing' 
                                      ? dataset.message 
                                      : `${Math.round(dataset.progress)}% complete`
                                    }
                                  </p>
                                  <span className="text-xs text-muted-foreground shrink-0 whitespace-nowrap">
                                    {dataset.websites.filter(w => w.status === 'completed').length}/{dataset.websites.length} sites
                                  </span>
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
                                        <div className="flex-1 min-w-0 overflow-hidden">
                                          <div className="flex items-center gap-1.5 mb-1 overflow-hidden">
                                            <Globe className="h-3 w-3 shrink-0 text-muted-foreground" />
                                            <p className="text-xs font-medium truncate max-w-full" title={website.url}>{website.url}</p>
                                          </div>
                                          <p className="text-xs text-muted-foreground">Depth: {website.depth}</p>
                                        </div>
                                        <div className="flex items-center gap-1.5 shrink-0">
                                          {website.phase && website.status === 'processing' && (
                                            <Badge 
                                              variant={website.phase === 'embedding' ? 'default' : 'secondary'} 
                                              className="text-xs"
                                            >
                                              {website.phase === 'embedding' ? (
                                                <>
                                                  <Brain className="h-3 w-3 mr-1" />
                                                  Embedding
                                                </>
                                              ) : (
                                                <>
                                                  <Globe className="h-3 w-3 mr-1" />
                                                  Scraping
                                                </>
                                              )}
                                            </Badge>
                                          )}
                                          <Badge 
                                            variant={
                                              website.status === 'completed' ? 'default' : 
                                              website.status === 'processing' ? 'secondary' : 
                                              'outline'
                                            }
                                            className="text-xs"
                                          >
                                            {website.status === 'completed' && <Check className="h-3 w-3 mr-1" />}
                                            {website.status === 'processing' && <Loader2 className="h-3 w-3 mr-1 animate-spin" />}
                                            {website.status === 'pending' && <Clock className="h-3 w-3 mr-1" />}
                                            {website.status}
                                          </Badge>
                                        </div>
                                      </div>
                                      
                                      {website.status !== 'pending' && (
                                        <>
                                          <Progress value={website.progress || 0} className="h-1.5" />
                                          <div className="flex items-center justify-between gap-2 text-xs w-full overflow-hidden">
                                            <span className="text-muted-foreground truncate flex-1 min-w-0" title={website.message}>
                                              {website.message || `${Math.round(website.progress || 0)}%`}
                                            </span>
                                            {website.pagesScraped !== undefined && website.totalPages !== undefined && (
                                              <span className="text-muted-foreground shrink-0 whitespace-nowrap">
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
          <div className="h-full min-h-0 ">
            <Card className="h-full flex flex-col shadow-sm">
              <CardHeader className="shrink-0 border-b">
                <CardTitle className="flex items-center gap-2 text-lg">
                  <Brain className="h-5 w-5 text-primary" />
                  Available Datasets
                </CardTitle>
              </CardHeader>
              <CardContent className="flex-1 min-h-0 overflow-hidden p-0">
                <ScrollArea className="h-full">
                  <div className="px-6 space-y-3">
                    {isInitialLoad ? (
                      <div className="flex items-center justify-center py-8">
                        <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
                        <span className="ml-2 text-sm text-muted-foreground">Loading datasets...</span>
                      </div>
                    ) : datasets.length === 0 ? (
                      <Empty>
                        <EmptyHeader>
                          <EmptyMedia variant="icon">
                            <Brain />
                          </EmptyMedia>
                          <EmptyTitle>No datasets available</EmptyTitle>
                          <EmptyDescription>
                            Create a dataset to get started
                          </EmptyDescription>
                        </EmptyHeader>
                      </Empty>
                    ) : (
                      datasets.map((dataset) => {
                        const isDeleting = deletingDatasetId === dataset.id;
                        const isDialogOpen = datasetToDelete?.id === dataset.id;
                        return (
                      <Card key={dataset.id} className={cn("overflow-hidden relative", isDeleting && "opacity-50 pointer-events-none")}>
                        {isDeleting && (
                          <div className="absolute inset-0 flex items-center justify-center bg-background/80 z-10 rounded-lg">
                            <div className="flex items-center gap-2 text-sm text-muted-foreground">
                              <Loader2 className="h-4 w-4 animate-spin" />
                              <span>Deleting...</span>
                            </div>
                          </div>
                        )}
                        <CardContent className="p-4">
                          <div className="space-y-3">
                            <div>
                              <h3 className="font-semibold text-base">{dataset.name}</h3>
                              <p className="text-xs text-muted-foreground mt-1">
                                Created: {new Date(dataset.createdAt).toLocaleString('en-US', {
                                  year: 'numeric',
                                  month: 'short',
                                  day: 'numeric',
                                })}
                              </p>
                            </div>
                            
                            <div className="space-y-1">
                              {dataset.websites.map((website, idx) => (
                                <div key={idx} className="text-xs text-muted-foreground flex items-center gap-1">
                                  <Globe className="h-3 w-3" />
                                  <span className="text-xs text-muted-foreground break-words [overflow-wrap:anywhere] leading-snug">
                                      {(website.url.length > 60 ? website.url.slice(0, 60) + "…" : website.url)} (depth: {website.depth})
                                    </span>
                                </div>
                              ))}
                            </div>

                            <div className="flex gap-2">
                              <Button 
                                size="sm" 
                                className="flex-1"
                                variant="default"
                                disabled={isDeleting || isDialogOpen}
                                onClick={() => handleUseDataset(dataset)}
                              >
                                Use Dataset
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => handleEditDataset(dataset)}
                                disabled={isDeleting || isDialogOpen}
                              >
                                <Pencil className="h-3 w-3 mr-1" />
                                Edit
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => handleDeleteDataset(dataset)}
                                disabled={isDeleting || isDialogOpen}
                                className="text-destructive hover:text-destructive hover:bg-destructive/10 disabled:opacity-50"
                              >
                                {isDeleting ? (
                                  <Loader2 className="h-3 w-3 animate-spin" />
                                ) : (
                                  <Trash2 className="h-3 w-3" />
                                )}
                              </Button>
                            </div>
                          </div>
                        </CardContent>
                      </Card>
                      );
                      })
                    )}
                  </div>
                </ScrollArea>
              </CardContent>
            </Card>
          </div>

          {/* Column 3: Edit Dataset (Interactive Tree) */}
          <div className={cn("h-full min-h-0", !showEditPanel && 'opacity-50')}>
            <Card className="h-full flex flex-col shadow-sm">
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
                      {/* Loading indicator */}
                      {isLoadingTreeData && (
                        <div className="flex items-center justify-center py-8">
                          <Loader2 className="h-6 w-6 animate-spin text-primary" />
                          <span className="ml-2 text-sm text-muted-foreground">Loading website tree...</span>
                        </div>
                      )}
                      {/* Current Dataset Tree - Moved to Top */}
                      {!isLoadingTreeData && (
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
                      )}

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

      {/* Delete Dataset Confirmation Dialog */}
      <AlertDialog open={datasetToDelete !== null} onOpenChange={(open) => !open && !deletingDatasetId && setDatasetToDelete(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Are you sure?</AlertDialogTitle>
            <AlertDialogDescription>
              This will permanently delete the dataset <span className="font-semibold text-destructive">{datasetToDelete?.name}</span> and all its children. This action cannot be undone.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={deletingDatasetId !== null}>Cancel</AlertDialogCancel>
            <AlertDialogAction 
              onClick={handleDeleteDatasetConfirm} 
              disabled={deletingDatasetId !== null}
              className="bg-destructive hover:bg-destructive/90 disabled:opacity-50"
            >
              {deletingDatasetId ? (
                <>
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                  Deleting...
                </>
              ) : (
                'Delete'
              )}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

