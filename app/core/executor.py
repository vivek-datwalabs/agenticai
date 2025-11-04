"""
Executor - Handles sequential and parallel task execution
"""
import asyncio
from typing import List, Dict, Any, Callable
import structlog
from datetime import datetime

logger = structlog.get_logger()


class Executor:
    """Executes agent tasks sequentially or in parallel"""
    
    def __init__(self, max_concurrent: int = 5):
        self.max_concurrent = max_concurrent
        self.semaphore = asyncio.Semaphore(max_concurrent)
    
    async def execute_sequential(
        self,
        tasks: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Execute tasks sequentially
        
        Args:
            tasks: List of task definitions
            
        Returns:
            List of task results
        """
        results = []
        
        for i, task in enumerate(tasks):
            logger.info(f"Executing task {i+1}/{len(tasks)}: {task.get('name', 'unknown')}")
            
            try:
                result = await self._execute_single_task(task)
                results.append(result)
                
                # Check if task failed and should stop execution
                if not result.get('success', False) and task.get('stop_on_failure', False):
                    logger.warning(f"Task {i+1} failed, stopping execution")
                    break
                    
            except Exception as e:
                logger.error(f"Task {i+1} raised exception: {e}")
                results.append({
                    'success': False,
                    'error': str(e),
                    'task': task
                })
                
                if task.get('stop_on_failure', False):
                    break
        
        return results
    
    async def execute_parallel(
        self,
        tasks: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Execute tasks in parallel with concurrency limit
        
        Args:
            tasks: List of task definitions
            
        Returns:
            List of task results
        """
        logger.info(f"Executing {len(tasks)} tasks in parallel")
        
        # Create coroutines for all tasks
        coroutines = [
            self._execute_with_semaphore(task)
            for task in tasks
        ]
        
        # Execute all tasks concurrently
        results = await asyncio.gather(*coroutines, return_exceptions=True)
        
        # Process results
        processed_results = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.error(f"Task {i+1} failed with exception: {result}")
                processed_results.append({
                    'success': False,
                    'error': str(result),
                    'task': tasks[i]
                })
            else:
                processed_results.append(result)
        
        return processed_results
    
    async def _execute_with_semaphore(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a single task with semaphore for concurrency control"""
        async with self.semaphore:
            return await self._execute_single_task(task)
    
    async def _execute_single_task(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute a single task
        
        Args:
            task: Task definition with 'function' and 'params'
            
        Returns:
            Task result
        """
        start_time = datetime.utcnow()
        
        try:
            task_function = task.get('function')
            task_params = task.get('params', {})
            
            if not task_function:
                return {
                    'success': False,
                    'error': 'No function provided for task'
                }
            
            # Execute the task function
            if asyncio.iscoroutinefunction(task_function):
                result = await task_function(**task_params)
            else:
                result = task_function(**task_params)
            
            execution_time = (datetime.utcnow() - start_time).total_seconds() * 1000
            
            logger.debug(
                f"Task executed successfully",
                task_name=task.get('name'),
                execution_time_ms=execution_time
            )
            
            return {
                'success': True,
                'result': result,
                'execution_time_ms': execution_time,
                'task_name': task.get('name')
            }
            
        except Exception as e:
            execution_time = (datetime.utcnow() - start_time).total_seconds() * 1000
            
            logger.error(
                f"Task execution failed",
                task_name=task.get('name'),
                error=str(e),
                execution_time_ms=execution_time
            )
            
            return {
                'success': False,
                'error': str(e),
                'execution_time_ms': execution_time,
                'task_name': task.get('name')
            }