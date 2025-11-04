"""
State Manager - Thread-safe state tracking for concurrent operations
"""
import asyncio
from typing import Dict, Any, Optional
from enum import Enum
from datetime import datetime
import structlog

logger = structlog.get_logger()


class TaskStatus(Enum):
    """Task execution status"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StateManager:
    """Manages execution state with thread-safety for concurrent operations"""
    
    def __init__(self):
        self._states: Dict[str, Dict[str, Any]] = {}
        self._lock = asyncio.Lock()
    
    async def create_task_state(
        self,
        task_id: str,
        task_type: str,
        metadata: Optional[Dict[str, Any]] = None
    ):
        """
        Create a new task state
        
        Args:
            task_id: Unique task identifier (correlation_id)
            task_type: Type of task
            metadata: Additional metadata
        """
        async with self._lock:
            self._states[task_id] = {
                'task_id': task_id,
                'task_type': task_type,
                'status': TaskStatus.PENDING,
                'created_at': datetime.utcnow(),
                'updated_at': datetime.utcnow(),
                'progress': 0,
                'result': None,
                'error': None,
                'metadata': metadata or {},
                'sub_tasks': []
            }
            
            logger.debug(f"Created task state: {task_id}")
    
    async def update_task_state(
        self,
        task_id: str,
        status: Optional[TaskStatus] = None,
        progress: Optional[int] = None,
        result: Optional[Any] = None,
        error: Optional[str] = None,
        metadata_update: Optional[Dict[str, Any]] = None
    ):
        """
        Update task state
        
        Args:
            task_id: Task identifier
            status: New status
            progress: Progress percentage (0-100)
            result: Task result
            error: Error message if failed
            metadata_update: Metadata to merge
        """
        async with self._lock:
            if task_id not in self._states:
                logger.warning(f"Task state not found: {task_id}")
                return
            
            state = self._states[task_id]
            
            if status is not None:
                state['status'] = status
            
            if progress is not None:
                state['progress'] = min(100, max(0, progress))
            
            if result is not None:
                state['result'] = result
            
            if error is not None:
                state['error'] = error
            
            if metadata_update:
                state['metadata'].update(metadata_update)
            
            state['updated_at'] = datetime.utcnow()
            
            logger.debug(
                f"Updated task state: {task_id}",
                status=status.value if status else None,
                progress=progress
            )
    
    async def get_task_state(self, task_id: str) -> Optional[Dict[str, Any]]:
        """
        Get task state
        
        Args:
            task_id: Task identifier
            
        Returns:
            Task state dictionary or None
        """
        async with self._lock:
            return self._states.get(task_id)
    
    async def add_sub_task(
        self,
        parent_task_id: str,
        sub_task_id: str,
        sub_task_type: str
    ):
        """
        Add a sub-task to a parent task
        
        Args:
            parent_task_id: Parent task identifier
            sub_task_id: Sub-task identifier
            sub_task_type: Type of sub-task
        """
        async with self._lock:
            if parent_task_id not in self._states:
                return
            
            self._states[parent_task_id]['sub_tasks'].append({
                'sub_task_id': sub_task_id,
                'sub_task_type': sub_task_type,
                'created_at': datetime.utcnow()
            })
            
            # Also create state for the sub-task
            await self.create_task_state(sub_task_id, sub_task_type, {
                'parent_task_id': parent_task_id
            })
    
    async def mark_task_completed(
        self,
        task_id: str,
        result: Any
    ):
        """Mark task as completed with result"""
        await self.update_task_state(
            task_id,
            status=TaskStatus.COMPLETED,
            progress=100,
            result=result
        )
    
    async def mark_task_failed(
        self,
        task_id: str,
        error: str
    ):
        """Mark task as failed with error"""
        await self.update_task_state(
            task_id,
            status=TaskStatus.FAILED,
            error=error
        )
    
    async def mark_task_running(self, task_id: str):
        """Mark task as currently running"""
        await self.update_task_state(
            task_id,
            status=TaskStatus.RUNNING
        )
    
    async def remove_task_state(self, task_id: str):
        """Remove task state (cleanup)"""
        async with self._lock:
            if task_id in self._states:
                del self._states[task_id]
                logger.debug(f"Removed task state: {task_id}")
    
    async def cleanup_old_states(self, max_age_seconds: int = 3600):
        """
        Clean up old task states
        
        Args:
            max_age_seconds: Maximum age in seconds
        """
        async with self._lock:
            now = datetime.utcnow()
            to_remove = []
            
            for task_id, state in self._states.items():
                age = (now - state['updated_at']).total_seconds()
                if age > max_age_seconds:
                    to_remove.append(task_id)
            
            for task_id in to_remove:
                del self._states[task_id]
            
            if to_remove:
                logger.info(f"Cleaned up {len(to_remove)} old task states")
    
    async def get_all_tasks(self) -> Dict[str, Dict[str, Any]]:
        """Get all task states (for monitoring)"""
        async with self._lock:
            return self._states.copy()
    
    async def get_active_tasks(self) -> Dict[str, Dict[str, Any]]:
        """Get only active (pending/running) tasks"""
        async with self._lock:
            return {
                task_id: state
                for task_id, state in self._states.items()
                if state['status'] in [TaskStatus.PENDING, TaskStatus.RUNNING]
            }