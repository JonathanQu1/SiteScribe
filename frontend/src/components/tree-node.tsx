"use client";

import * as React from 'react';
import { Folder, FileText, Trash2, ChevronRight, AlertCircle } from 'lucide-react';
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from '@/components/ui/collapsible';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import type { TreeNode } from '@/lib/types';

interface TreeNodeProps {
  node: TreeNode;
  onRemoveNode: (nodeId: string) => void;
  expandAll?: boolean;
}

export function TreeNodeComponent({ node, onRemoveNode, expandAll }: TreeNodeProps) {
  const [isOpen, setIsOpen] = React.useState(true);
  const [isRemoveAlertOpen, setRemoveAlertOpen] = React.useState(false);

  // Update isOpen when expandAll changes
  React.useEffect(() => {
    if (expandAll !== undefined) {
      setIsOpen(expandAll);
    }
  }, [expandAll]);

  const isParent = node.children && node.children.length > 0;

  const handleRemoveConfirm = () => {
    onRemoveNode(node.id);
    setRemoveAlertOpen(false);
  };

  const NodeDisplay = (
    <div className="group flex items-center gap-2 py-0.5 px-1 rounded-md hover:bg-accent/50 transition-colors grow">
      <CollapsibleTrigger asChild>
        <button className="flex items-center gap-2 grow text-left">
          {isParent ? (
            <>
              <ChevronRight className={cn("h-4 w-4 transition-transform", isOpen && "rotate-90")} />
              <Folder className="h-5 w-5 text-primary" />
            </>
          ) : (
            <>
              <span className="w-4"></span>
              <FileText className="h-5 w-5 text-muted-foreground" />
            </>
          )}
          <span className="text-sm font-medium">{node.name}</span>
          {!node.summary && (
            <AlertCircle className="h-3.5 w-3.5 text-muted-foreground/40" />
          )}
        </button>
      </CollapsibleTrigger>
      <div className="opacity-0 group-hover:opacity-100 transition-opacity flex items-center">
        <Button variant="ghost" size="icon" className="h-7 w-7 text-destructive/80 hover:text-destructive" onClick={() => setRemoveAlertOpen(true)}>
          <Trash2 className="h-4 w-4" />
          <span className="sr-only">Remove node</span>
        </Button>
      </div>
    </div>
  );

  return (
    <Collapsible open={isOpen} onOpenChange={setIsOpen} className="space-y-0">
      <TooltipProvider delayDuration={0}>
        {node.summary ? (
          <Tooltip>
            <TooltipTrigger asChild>{NodeDisplay}</TooltipTrigger>
            <TooltipContent side="top" className="max-w-md">
              <p>{node.summary}</p>
            </TooltipContent>
          </Tooltip>
        ) : (
          NodeDisplay
        )}
      </TooltipProvider>

      <CollapsibleContent className="pl-6 border-l-2 border-primary/20 ml-3 space-y-0">
        {node.children.map((child) => (
          <TreeNodeComponent key={child.id} node={child} onRemoveNode={onRemoveNode} expandAll={expandAll} />
        ))}
      </CollapsibleContent>

      <AlertDialog open={isRemoveAlertOpen} onOpenChange={setRemoveAlertOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Are you sure?</AlertDialogTitle>
            <AlertDialogDescription>
              This will permanently delete the node <span className="font-semibold text-destructive">{node.name}</span> and all its children. This action cannot be undone.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={handleRemoveConfirm} className="bg-destructive hover:bg-destructive/90">Delete</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </Collapsible>
  );
}

