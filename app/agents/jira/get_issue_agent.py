"""
Agent for retrieving Jira issue details
"""
from typing import Dict, Any, Optional
from ...adapters.jira_adapter import JiraAdapter
from ..base_agent import BaseAgent

class GetIssueAgent(BaseAgent):
    """Agent for retrieving Jira issue details"""
    
    def __init__(self, adapter: JiraAdapter, config: Dict[str, Any]):
        super().__init__(adapter, config)
        
    async def validate_parameters(self, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """Validate input parameters"""
        if not parameters.get('issue_key'):
            self.validation_errors.append("Issue key is required")
            return parameters
            
        return parameters
    
    async def execute(self, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute the get issue operation
        
        Args:
            parameters: Dictionary containing:
                - issue_key: The Jira issue key (e.g., "PROJ-123")
                
        Returns:
            Issue details including worklog and last update information
        """
        try:
            # Get issue details
            issue_details = await self.jira_adapter.get_issue(parameters['issue_key'])
            
            return {
                'success': True,
                'message': f"Successfully retrieved issue {parameters['issue_key']}",
                'data': issue_details
            }
            
        except Exception as e:
            self.execution_errors.append(str(e))
            return {
                'success': False,
                'message': f"Failed to retrieve issue: {str(e)}",
                'data': {}
            }