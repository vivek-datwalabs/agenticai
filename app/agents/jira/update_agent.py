"""
Jira Update Agent - Handles updating Jira issues
"""
from typing import Dict, Any
import structlog

from app.agents.base_agent import BaseAgent
from app.adapters.jira_adapter import JiraAdapter

logger = structlog.get_logger()


class UpdateAgent(BaseAgent):
    """Agent responsible for updating Jira issues"""
    
    def __init__(self, adapter: JiraAdapter, config: Dict[str, Any]):
        super().__init__(adapter, config)
        self.update_config = config.get('sub_agents', {}).get('update', {})
        
    async def execute(
        self,
        parameters: Dict[str, Any],
        user_id: str,
        correlation_id: str
    ) -> Dict[str, Any]:
        """
        Update an existing Jira issue
        
        Args:
            parameters: Update parameters
            user_id: User identifier
            correlation_id: Request correlation ID
            
        Returns:
            Update result
        """
        try:
            self._log_execution("update_issue", parameters, correlation_id)
            
            # Validate required parameters
            is_valid, missing = self._validate_required_params(
                parameters,
                ['issue_key']
            )
            
            if not is_valid:
                return self._create_error_response(
                    f"Missing required field: issue_key",
                    error="VALIDATION_ERROR"
                )
            
            issue_key = parameters.get('issue_key')
            
            # Build update fields dictionary
            update_fields = {}
            updatable_fields = self.update_config.get('updatable_fields', [])
            
            # Map parameters to Jira API fields
            field_mapping = {
                'summary': 'summary',
                'description': 'description',
                'priority': lambda v: {'name': v},
                'assignee': lambda v: {'accountId': v},
                'labels': 'labels',
                'components': lambda v: [{'name': c} for c in v] if isinstance(v, list) else v
            }
            
            for param_key, param_value in parameters.items():
                if param_key == 'issue_key':
                    continue
                    
                if param_key in updatable_fields or param_key in field_mapping:
                    # Apply transformation if defined
                    if param_key in field_mapping:
                        transformer = field_mapping[param_key]
                        if callable(transformer):
                            update_fields[param_key] = transformer(param_value)
                        else:
                            update_fields[param_key] = param_value
                    else:
                        update_fields[param_key] = param_value
            
            if not update_fields:
                return self._create_error_response(
                    "No valid fields provided for update",
                    error="NO_UPDATE_FIELDS"
                )
            
            # Update issue via adapter
            result = await self.adapter.update_issue(issue_key, update_fields)
            
            logger.info(
                "Issue updated successfully",
                issue_key=issue_key,
                updated_fields=list(update_fields.keys()),
                correlation_id=correlation_id
            )
            
            return self._create_success_response(
                message=f"Successfully updated issue {issue_key}",
                data=result,
                metadata={
                    'correlation_id': correlation_id,
                    'action': 'update_issue',
                    'updated_fields': list(update_fields.keys())
                }
            )
            
        except Exception as e:
            logger.error(
                "Failed to update issue",
                error=str(e),
                correlation_id=correlation_id,
                exc_info=True
            )
            return self._create_error_response(
                message="Failed to update issue",
                error=str(e),
                metadata={'correlation_id': correlation_id}
            )
    
    async def transition_issue(
        self,
        issue_key: str,
        transition_name: str,
        user_id: str,
        correlation_id: str
    ) -> Dict[str, Any]:
        """
        Transition an issue to a different status
        
        Args:
            issue_key: Jira issue key
            transition_name: Name of the transition (e.g., "Done", "In Progress")
            user_id: User identifier
            correlation_id: Request correlation ID
            
        Returns:
            Transition result
        """
        try:
            success = await self.adapter.transition_issue(issue_key, transition_name)
            
            if success:
                return self._create_success_response(
                    message=f"Successfully transitioned {issue_key} to {transition_name}",
                    data={'issue_key': issue_key, 'new_status': transition_name},
                    metadata={'correlation_id': correlation_id}
                )
            else:
                return self._create_error_response(
                    message=f"Transition '{transition_name}' not available for {issue_key}",
                    error="TRANSITION_NOT_FOUND"
                )
                
        except Exception as e:
            logger.error(f"Failed to transition issue: {e}")
            return self._create_error_response(
                message="Failed to transition issue",
                error=str(e)
            )
    
    async def add_comment(
        self,
        issue_key: str,
        comment: str,
        user_id: str,
        correlation_id: str
    ) -> Dict[str, Any]:
        """
        Add a comment to an issue
        
        Args:
            issue_key: Jira issue key
            comment: Comment text
            user_id: User identifier
            correlation_id: Request correlation ID
            
        Returns:
            Comment result
        """
        try:
            success = await self.adapter.add_comment(issue_key, comment)
            
            if success:
                return self._create_success_response(
                    message=f"Comment added to {issue_key}",
                    data={'issue_key': issue_key},
                    metadata={'correlation_id': correlation_id}
                )
            else:
                return self._create_error_response(
                    message="Failed to add comment"
                )
                
        except Exception as e:
            logger.error(f"Failed to add comment: {e}")
            return self._create_error_response(
                message="Failed to add comment",
                error=str(e)
            )