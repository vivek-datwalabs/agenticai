# app/agents/jira/delete_agent.py
"""Jira Delete Agent - Handles deletion of Jira issues"""
from typing import Dict, Any
import structlog
from app.agents.base_agent import BaseAgent
from app.adapters.jira_adapter import JiraAdapter

logger = structlog.get_logger()

class DeleteAgent(BaseAgent):
    """Agent responsible for deleting Jira issues"""
    
    def __init__(self, adapter: JiraAdapter, config: Dict[str, Any]):
        super().__init__(adapter, config)
        self.delete_config = config.get('sub_agents', {}).get('delete', {})
        
    async def execute(
        self,
        parameters: Dict[str, Any],
        user_id: str,
        correlation_id: str
    ) -> Dict[str, Any]:
        """Delete a Jira issue"""
        try:
            self._log_execution("delete_issue", parameters, correlation_id)
            
            is_valid, missing = self._validate_required_params(parameters, ['issue_key'])
            if not is_valid:
                return self._create_error_response("Missing required field: issue_key", error="VALIDATION_ERROR")
            
            issue_key = parameters.get('issue_key')
            
            # Delete issue via adapter
            success = await self.adapter.delete_issue(issue_key)
            
            if success:
                logger.info(f"Issue deleted successfully: {issue_key}", correlation_id=correlation_id)
                return self._create_success_response(
                    message=f"Successfully deleted issue {issue_key}",
                    data={'issue_key': issue_key, 'deleted': True},
                    metadata={'correlation_id': correlation_id, 'action': 'delete_issue'}
                )
            else:
                return self._create_error_response(f"Failed to delete issue {issue_key}", error="DELETE_FAILED")
                
        except Exception as e:
            logger.error(f"Failed to delete issue: {e}", correlation_id=correlation_id, exc_info=True)
            return self._create_error_response("Failed to delete issue", error=str(e), metadata={'correlation_id': correlation_id})

