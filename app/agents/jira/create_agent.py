"""
Jira Create Agent - Handles creation of Jira issues
"""
from typing import Dict, Any
import structlog
import os

from app.agents.base_agent import BaseAgent
from app.adapters.jira_adapter import JiraAdapter

logger = structlog.get_logger()


class CreateAgent(BaseAgent):
    """Agent responsible for creating Jira issues"""
    
    def __init__(self, adapter: JiraAdapter, config: Dict[str, Any]):
        super().__init__(adapter, config)
        self.create_config = config.get('sub_agents', {}).get('create', {})
        
    async def execute(
        self,
        parameters: Dict[str, Any],
        user_id: str,
        correlation_id: str
    ) -> Dict[str, Any]:
        """
        Create a new Jira issue
        
        Args:
            parameters: Issue creation parameters
            user_id: User identifier
            correlation_id: Request correlation ID
            
        Returns:
            Creation result
        """
        try:
            self._log_execution("create_issue", parameters, correlation_id)
            
            # Normalize project parameter: accept either 'project' or 'project_key'
            if 'project_key' in parameters and 'project' not in parameters:
                parameters['project'] = parameters.get('project_key')

            # Extract project early so validation can see it
            project_raw = parameters.get('project', os.getenv('JIRA_DEFAULT_PROJECT', 'TA'))
            project = project_raw.strip().upper() if isinstance(project_raw, str) else 'TA'
            # Put normalized project back into parameters so validation and later code see it
            parameters['project'] = project

            # Validate required parameters (after normalization)
            required_fields = self.create_config.get('required_fields', ['summary', 'project'])
            is_valid, missing = self._validate_required_params(parameters, required_fields)
            if not is_valid:
                # Map missing project to clearer message if project present but empty
                if 'project' in missing:
                    return self._create_error_response(
                        "Invalid parameters: Project key is required",
                        error="VALIDATION_ERROR"
                    )
                return self._create_error_response(
                    f"Missing required fields: {', '.join(missing)}",
                    error="VALIDATION_ERROR"
                )

            logger.info(
                "Creating issue with project",
                project=project,
                parameters=parameters
            )
            
            summary = parameters.get('summary')
            issue_type = parameters.get('issue_type', self.create_config.get('default_issue_type', 'Task'))
            description = parameters.get('description')
            assignee = parameters.get('assignee')
            priority = parameters.get('priority', self.create_config.get('default_priority', 'Medium'))
            labels = parameters.get('labels', [])
            components = parameters.get('components', [])
            
            # Sanitize parameters
            create_params = self._sanitize_parameters({
                'project': project,
                'summary': summary,
                'issue_type': issue_type,
                'description': description,
                'assignee': assignee,
                'priority': priority,
                'labels': labels if labels else None,
                'components': components if components else None
            })
            
            # Create issue via adapter
            result = await self.adapter.create_issue(**create_params)
            
            logger.info(
                "Issue created successfully",
                issue_key=result.get('issue_key'),
                correlation_id=correlation_id
            )
            
            return self._create_success_response(
                message=f"Successfully created issue {result.get('issue_key')}",
                data=result,
                metadata={
                    'correlation_id': correlation_id,
                    'action': 'create_issue'
                }
            )
            
        except Exception as e:
            logger.error(
                "Failed to create issue",
                error=str(e),
                correlation_id=correlation_id,
                exc_info=True
            )
            return self._create_error_response(
                message="Failed to create issue",
                error=str(e),
                metadata={'correlation_id': correlation_id}
            )
    
    async def get_issue(
        self,
        issue_key: str,
        user_id: str,
        correlation_id: str
    ) -> Dict[str, Any]:
        """
        Get issue details
        
        Args:
            issue_key: Jira issue key
            user_id: User identifier
            correlation_id: Request correlation ID
            
        Returns:
            Issue details
        """
        try:
            result = await self.adapter.get_issue(issue_key)
            
            return self._create_success_response(
                message=f"Retrieved issue {issue_key}",
                data=result,
                metadata={
                    'correlation_id': correlation_id,
                    'action': 'get_issue'
                }
            )
            
        except Exception as e:
            logger.error(f"Failed to get issue {issue_key}: {e}")
            return self._create_error_response(
                message=f"Failed to retrieve issue {issue_key}",
                error=str(e)
            )
    
    async def search_issues(
        self,
        jql: str,
        max_results: int,
        user_id: str,
        correlation_id: str
    ) -> Dict[str, Any]:
        """
        Search issues using JQL
        
        Args:
            jql: JQL query string
            max_results: Maximum number of results
            user_id: User identifier
            correlation_id: Request correlation ID
            
        Returns:
            Search results
        """
        try:
            results = await self.adapter.search_issues(jql, max_results)
            
            return self._create_success_response(
                message=f"Found {len(results)} issues",
                data={'issues': results, 'count': len(results)},
                metadata={
                    'correlation_id': correlation_id,
                    'action': 'search_issues',
                    'jql': jql
                }
            )
            
        except Exception as e:
            logger.error(f"Search failed: {e}")
            return self._create_error_response(
                message="Search failed",
                error=str(e)
            )