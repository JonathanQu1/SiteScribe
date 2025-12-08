"""
Progress Manager for SiteScribe API

Centralizes all progress tracking and streaming logic for scraping workflows.
This module handles:
- Progress scaling from workflow-level to dataset-level
- Queue management for SSE streaming
- Database updates for progress persistence
"""

import asyncio
import logging
from typing import Callable, Dict, Optional, Any
from datetime import datetime

from .models import ProgressUpdate, WorkflowPhase, WorkflowStatus
from .database import DatasetDB

logger = logging.getLogger(__name__)


class ProgressManager:
    """
    Unified progress tracking and streaming for scraping workflows.
    
    This class manages progress updates from one or more UnifiedWorkflow instances,
    scales progress appropriately for multi-website datasets, and streams updates
    to connected SSE clients.
    
    Usage:
        manager = ProgressManager(dataset_id, db)
        callback = manager.create_workflow_callback(website_index=0, ...)
        workflow = UnifiedWorkflow(..., progress_callback=callback)
        await workflow.run()
        await manager.signal_completion()
    """
    
    # Progress allocation for workflow phases (must sum to 100)
    SCRAPING_PROGRESS_RANGE = (0.0, 70.0)  # 0-70%
    EMBEDDING_PROGRESS_RANGE = (70.0, 100.0)  # 70-100%
    
    def __init__(self, dataset_id: str, db: DatasetDB):
        """
        Initialize the progress manager.
        
        Args:
            dataset_id: ID of the dataset being processed
            db: Database instance for persisting progress
        """
        self.dataset_id = dataset_id
        self.db = db
        self.queue: asyncio.Queue[Optional[ProgressUpdate]] = asyncio.Queue()
        self._is_complete = False
        self._last_update_time: Optional[float] = None
        
    def create_workflow_callback(
        self,
        website_index: int,
        website_url: str,
        progress_start: float = 0.0,
        progress_end: float = 100.0,
        use_cache: bool = False
    ) -> Callable[[Dict[str, Any]], None]:
        """
        Create a progress callback for a UnifiedWorkflow with pre-configured scaling.
        
        This callback handles:
        - Scaling workflow progress (0-100) to the website's allocated range
        - Converting dict updates to ProgressUpdate models
        - Queuing updates for SSE streaming
        - Updating database with progress
        
        Args:
            website_index: Index of this website in the dataset
            website_url: URL of the website being processed
            progress_start: Start of progress range for this website (0-100)
            progress_end: End of progress range for this website (0-100)
            use_cache: Whether this website is using cached scrape data
            
        Returns:
            Callback function to pass to UnifiedWorkflow
        """
        
        def callback(update: Dict[str, Any]) -> None:
            """Process and forward progress updates from workflow."""
            try:
                phase_str = update.get("phase", "scraping")
                status_str = update.get("status", "processing")
                workflow_progress = update.get("progress", 0.0)
                message = update.get("message", "")
                details = update.get("details", {})
                
                # Map legacy phase names to new enum
                phase = self._map_phase(phase_str)
                status = self._map_status(status_str)
                
                # Skip scraping updates if using cache (scraping was skipped)
                if use_cache and phase == WorkflowPhase.SCRAPING:
                    logger.debug(f"Skipping scraping update for cached website {website_index}")
                    return
                
                # Scale progress to website's allocated range
                scaled_progress = self._scale_progress(
                    workflow_progress=workflow_progress,
                    phase=phase,
                    range_start=progress_start,
                    range_end=progress_end,
                    use_cache=use_cache
                )
                
                # Calculate website-specific progress (0-100 for this website only)
                website_progress = ((scaled_progress - progress_start) / 
                                   (progress_end - progress_start)) * 100.0 if progress_end > progress_start else 0.0
                
                # Determine website status
                # When scraping completes but embedding hasn't started, keep as processing
                if phase == WorkflowPhase.SCRAPING and status == WorkflowStatus.COMPLETED:
                    website_status = WorkflowStatus.PROCESSING
                elif phase == WorkflowPhase.COMPLETE:
                    website_status = WorkflowStatus.COMPLETED
                else:
                    website_status = status
                
                # Create progress update
                progress_update = ProgressUpdate(
                    dataset_id=self.dataset_id,
                    phase=phase,
                    status=status,
                    progress=scaled_progress,
                    message=message,
                    website_index=website_index,
                    website_url=website_url,
                    website_progress=website_progress,
                    website_status=website_status,
                    details={
                        **details,
                        "from_cache": use_cache,
                    }
                )
                
                # Log the update
                logger.info(
                    f"Progress update: dataset={self.dataset_id}, "
                    f"website={website_index}, phase={phase.value}, "
                    f"status={status.value}, progress={scaled_progress:.1f}%, "
                    f"message={message[:50]}..."
                )
                
                # Queue update for SSE streaming (non-blocking)
                try:
                    self.queue.put_nowait(progress_update)
                except asyncio.QueueFull:
                    logger.warning(f"Progress queue full for dataset {self.dataset_id}, dropping update")
                
                # Update database
                self._update_database(
                    website_index=website_index,
                    status=website_status,
                    progress=website_progress,
                    overall_progress=scaled_progress
                )
                
            except Exception as e:
                logger.error(f"Error in progress callback: {e}", exc_info=True)
        
        return callback
    
    def _map_phase(self, phase_str: str) -> WorkflowPhase:
        """Map legacy phase string to WorkflowPhase enum."""
        mapping = {
            "scraping": WorkflowPhase.SCRAPING,
            "ingestion": WorkflowPhase.EMBEDDING,  # Legacy name
            "embedding": WorkflowPhase.EMBEDDING,
            "complete": WorkflowPhase.COMPLETE,
            "error": WorkflowPhase.ERROR,
        }
        return mapping.get(phase_str.lower(), WorkflowPhase.SCRAPING)
    
    def _map_status(self, status_str: str) -> WorkflowStatus:
        """Map legacy status string to WorkflowStatus enum."""
        mapping = {
            "pending": WorkflowStatus.PENDING,
            "processing": WorkflowStatus.PROCESSING,
            "completed": WorkflowStatus.COMPLETED,
            "failed": WorkflowStatus.FAILED,
        }
        return mapping.get(status_str.lower(), WorkflowStatus.PROCESSING)
    
    def _scale_progress(
        self,
        workflow_progress: float,
        phase: WorkflowPhase,
        range_start: float,
        range_end: float,
        use_cache: bool
    ) -> float:
        """
        Scale workflow progress (0-100) to the allocated range.
        
        Workflow phases have fixed progress allocations:
        - Scraping: 0-70% of workflow
        - Embedding: 70-100% of workflow
        
        These are then scaled to the website's allocated range within the dataset.
        
        Args:
            workflow_progress: Progress within the workflow (0-100)
            phase: Current workflow phase
            range_start: Start of allocated range for this website
            range_end: End of allocated range for this website
            use_cache: Whether cache was used (affects scaling)
            
        Returns:
            Scaled progress value (0-100)
        """
        range_size = range_end - range_start
        
        if phase == WorkflowPhase.SCRAPING:
            # Scraping phase: 0-70% of workflow maps to first 70% of range
            scraping_fraction = workflow_progress / 100.0
            return range_start + (scraping_fraction * 0.7 * range_size)
        
        elif phase == WorkflowPhase.EMBEDDING:
            # Embedding phase: 70-100% of workflow
            if use_cache:
                # When using cache, scraping was skipped (35% done)
                # So embedding goes from 35% to 100% of range
                base = 0.35 * range_size
                embedding_fraction = (workflow_progress - 70.0) / 30.0
                return range_start + base + (embedding_fraction * (1.0 - 0.35) * range_size)
            else:
                # Normal case: embedding goes from 70% to 100% of range
                embedding_fraction = (workflow_progress - 70.0) / 30.0
                return range_start + (0.7 * range_size) + (embedding_fraction * 0.3 * range_size)
        
        elif phase == WorkflowPhase.COMPLETE:
            return range_end
        
        else:
            # Default: return progress as-is scaled to range
            return range_start + (workflow_progress / 100.0) * range_size
    
    def _update_database(
        self,
        website_index: int,
        status: WorkflowStatus,
        progress: float,
        overall_progress: float
    ) -> None:
        """Update database with current progress."""
        try:
            # Update website-specific status
            self.db.update_website_status(
                self.dataset_id,
                website_index,
                status=status.value,
                progress=min(100.0, progress)
            )
            
            # Update overall dataset progress
            self.db.update_dataset(
                self.dataset_id,
                progress=overall_progress
            )
        except Exception as e:
            logger.error(f"Error updating database: {e}")
    
    async def send_update(self, update: ProgressUpdate) -> None:
        """
        Manually send a progress update.
        
        Use this for sending updates not originating from a workflow callback,
        such as initialization or completion messages.
        """
        try:
            await self.queue.put(update)
        except Exception as e:
            logger.error(f"Error sending progress update: {e}")
    
    def send_update_sync(self, update: ProgressUpdate) -> None:
        """
        Synchronously send a progress update (non-blocking).
        
        Use this when you need to send an update but can't await.
        """
        try:
            self.queue.put_nowait(update)
        except asyncio.QueueFull:
            logger.warning(f"Progress queue full, dropping update")
        except Exception as e:
            logger.error(f"Error sending progress update: {e}")
    
    async def signal_website_start(
        self,
        website_index: int,
        website_url: str,
        total_websites: int
    ) -> None:
        """Send update indicating a website is starting to be processed."""
        progress = (website_index / total_websites) * 100.0
        
        update = ProgressUpdate(
            dataset_id=self.dataset_id,
            phase=WorkflowPhase.INITIALIZING,
            status=WorkflowStatus.PROCESSING,
            progress=progress,
            message=f"Starting website {website_index + 1}/{total_websites}: {website_url}",
            website_index=website_index,
            website_url=website_url,
            website_progress=0.0,
            website_status=WorkflowStatus.PROCESSING,
            details={"total_websites": total_websites}
        )
        
        await self.send_update(update)
    
    async def signal_website_complete(
        self,
        website_index: int,
        website_url: str,
        total_websites: int
    ) -> None:
        """Send update indicating a website has finished processing."""
        progress = ((website_index + 1) / total_websites) * 100.0
        
        update = ProgressUpdate(
            dataset_id=self.dataset_id,
            phase=WorkflowPhase.EMBEDDING,
            status=WorkflowStatus.COMPLETED,
            progress=progress,
            message=f"Completed website {website_index + 1}/{total_websites}: {website_url}",
            website_index=website_index,
            website_url=website_url,
            website_progress=100.0,
            website_status=WorkflowStatus.COMPLETED,
            details={"total_websites": total_websites}
        )
        
        await self.send_update(update)
        
        # Update database
        self.db.update_website_status(
            self.dataset_id,
            website_index,
            status=WorkflowStatus.COMPLETED.value,
            progress=100.0
        )
    
    async def signal_website_error(
        self,
        website_index: int,
        website_url: str,
        error: str
    ) -> None:
        """Send update indicating a website failed to process."""
        update = ProgressUpdate(
            dataset_id=self.dataset_id,
            phase=WorkflowPhase.ERROR,
            status=WorkflowStatus.FAILED,
            progress=0.0,
            message=f"Error processing {website_url}: {error}",
            website_index=website_index,
            website_url=website_url,
            website_progress=0.0,
            website_status=WorkflowStatus.FAILED,
            details={"error": error}
        )
        
        await self.send_update(update)
        
        # Update database
        self.db.update_website_status(
            self.dataset_id,
            website_index,
            status=WorkflowStatus.FAILED.value,
            error=error
        )
    
    async def signal_completion(
        self,
        total_websites: int,
        completed_count: int
    ) -> None:
        """
        Signal that all processing is complete.
        
        This sends a final completion update and then puts None in the queue
        to signal to SSE clients that the stream is finished.
        """
        if self._is_complete:
            logger.warning(f"signal_completion called multiple times for {self.dataset_id}")
            return
        
        self._is_complete = True
        
        # Send completion update
        update = ProgressUpdate(
            dataset_id=self.dataset_id,
            phase=WorkflowPhase.COMPLETE,
            status=WorkflowStatus.COMPLETED,
            progress=100.0,
            message=f"All {total_websites} website(s) processed successfully!",
            details={
                "total_websites": total_websites,
                "completed": completed_count
            }
        )
        
        await self.send_update(update)
        
        # Update database
        self.db.update_dataset(
            self.dataset_id,
            status=WorkflowStatus.COMPLETED.value,
            progress=100.0
        )
        
        # Signal end of stream
        await self.queue.put(None)
        
        logger.info(f"Signaled completion for dataset {self.dataset_id}")
    
    async def signal_error(self, error: str) -> None:
        """
        Signal that the workflow failed with an error.
        
        This sends an error update and then puts None in the queue
        to signal to SSE clients that the stream is finished.
        """
        if self._is_complete:
            return
        
        self._is_complete = True
        
        # Send error update
        update = ProgressUpdate(
            dataset_id=self.dataset_id,
            phase=WorkflowPhase.ERROR,
            status=WorkflowStatus.FAILED,
            progress=0.0,
            message=f"Workflow failed: {error}",
            details={"error": error}
        )
        
        await self.send_update(update)
        
        # Update database
        self.db.update_dataset(
            self.dataset_id,
            status=WorkflowStatus.FAILED.value,
            error=error
        )
        
        # Signal end of stream
        await self.queue.put(None)
        
        logger.error(f"Signaled error for dataset {self.dataset_id}: {error}")

