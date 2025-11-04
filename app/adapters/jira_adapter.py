"""
Jira API Adapter with authentication and error handling
"""
import os
from typing import Dict, Any, Optional, List
from jira import JIRA
from jira.exceptions import JIRAError
import structlog
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

logger = structlog.get_logger()

from dotenv import load_dotenv

load_dotenv()

class JiraAdapter:
    """Handles Jira API connections with authentication and retry logic"""
    
    def __init__(self):
        self.base_url = os.getenv("JIRA_BASE_URL")
        self.email = os.getenv("JIRA_EMAIL")
        self.api_token = os.getenv("JIRA_API_TOKEN")
        self.default_project = os.getenv("JIRA_DEFAULT_PROJECT", "")
        self._client: Optional[JIRA] = None
        
    def _get_client(self) -> JIRA:
        """Get or create Jira client"""
        if self._client is None:
            try:
                self._client = JIRA(
                    server=self.base_url,
                    basic_auth=(self.email, self.api_token),
                    max_retries=3,
                    timeout=30
                )
                logger.info("Jira client initialized successfully")
            except Exception as e:
                logger.error(f"Failed to initialize Jira client: {e}")
                raise
        return self._client
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((ConnectionError, TimeoutError))
    )
    async def create_issue(
        self,
        project: str,
        summary: str,
        issue_type: str = "Task",
        description: Optional[str] = None,
        assignee: Optional[str] = None,
        priority: Optional[str] = None,
        labels: Optional[List[str]] = None,
        components: Optional[List[str]] = None,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Create a new Jira issue
        
        Args:
            project: Project key
            summary: Issue summary/title
            issue_type: Type of issue (Task, Bug, Story, etc.)
            description: Issue description
            assignee: Assignee username or account ID
            priority: Priority level
            labels: List of labels
            components: List of component names
            **kwargs: Additional custom fields
            
        Returns:
            Created issue data
        """
        try:
            client = self._get_client()
            
            # Build issue fields
            # Ensure project is a string key, not a dict
            if isinstance(project, dict) and 'key' in project:
                project = project['key']
            project = str(project).strip().upper()
        
            issue_dict = {
                'project': {'key': project},  # Format project key here
                'summary': summary,
                'issuetype': {'name': issue_type}
            }
            
            if description:
                issue_dict['description'] = description
                
            if assignee:
                issue_dict['assignee'] = {'accountId': assignee}
                
            if priority:
                # Validate priority against available Jira priorities to avoid API rejection
                try:
                    available_priorities = [p.name for p in client.priorities()]
                    # Match case-insensitive
                    matched = next((p for p in available_priorities if p.lower() == str(priority).lower()), None)
                    if matched:
                        issue_dict['priority'] = {'name': matched}
                    else:
                        logger.warning(
                            "Priority not recognized by Jira; skipping priority field",
                            given_priority=priority,
                            available_priorities=available_priorities
                        )
                except Exception as e:
                    # If we can't fetch priorities for some reason, skip setting priority to avoid failure
                    logger.warning(f"Unable to validate priority against Jira: {e}; skipping priority field")
                
            if labels:
                issue_dict['labels'] = labels
                
            if components:
                issue_dict['components'] = [{'name': c} for c in components]
            
            # Add any additional fields
            issue_dict.update(kwargs)
            
            # Create issue
            new_issue = client.create_issue(fields=issue_dict)
            
            logger.info(f"Created Jira issue: {new_issue.key}")
            
            return {
                'issue_key': new_issue.key,
                'issue_id': new_issue.id,
                'summary': new_issue.fields.summary,
                'status': new_issue.fields.status.name,
                'issue_type': new_issue.fields.issuetype.name,
                'url': f"{self.base_url}/browse/{new_issue.key}",
                'created': str(new_issue.fields.created)
            }
            
        except JIRAError as e:
            logger.error(f"Jira API error: {e.status_code} - {e.text}")
            raise Exception(f"Failed to create issue: {e.text}")
        except Exception as e:
            logger.error(f"Unexpected error creating issue: {e}")
            raise
    
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    async def update_issue(
        self,
        issue_key: str,
        fields: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Update an existing Jira issue
        
        Args:
            issue_key: Issue key (e.g., PROJ-123)
            fields: Dictionary of fields to update
            
        Returns:
            Updated issue data
        """
        try:
            client = self._get_client()
            issue = client.issue(issue_key)
            
            # If caller requested a status change, perform a transition instead of setting the status field
            status_to_set = None
            if 'status' in fields:
                status_to_set = fields.pop('status')

            # Perform transition if requested
            if status_to_set:
                try:
                    transitions = client.transitions(issue)
                    # Find a matching transition by name (case-insensitive)
                    transition_id = None
                    for t in transitions:
                        name = t.get('name') or t.get('to', {}).get('name')
                        if name and name.lower() == str(status_to_set).lower():
                            transition_id = t.get('id')
                            break

                    if transition_id:
                        client.transition_issue(issue, transition_id)
                        logger.info(f"Transitioned {issue_key} to {status_to_set}")
                    else:
                        logger.warning(f"Requested status transition '{status_to_set}' not found for {issue_key}; skipping transition and trying to update other fields")
                except Exception as e:
                    logger.warning(f"Failed to transition issue {issue_key} to {status_to_set}: {e}; continuing with field updates")

            # Update remaining fields (if any)
            if fields:
                issue.update(fields=fields)

            # Refresh to get updated data
            issue = client.issue(issue_key)
            
            logger.info(f"Updated Jira issue: {issue_key}")
            
            return {
                'issue_key': issue.key,
                'summary': issue.fields.summary,
                'status': issue.fields.status.name,
                'updated': str(issue.fields.updated)
            }
            
        except JIRAError as e:
            logger.error(f"Jira API error updating {issue_key}: {e.text}")
            raise Exception(f"Failed to update issue: {e.text}")
    
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    async def get_issue(self, issue_key: str) -> Dict[str, Any]:
        """
        Get issue details
        
        Args:
            issue_key: Issue key (e.g., PROJ-123)
            
        Returns:
            Issue data
        """
        try:
            client = self._get_client()
            issue = client.issue(issue_key)
            
            return {
                'issue_key': issue.key,
                'summary': issue.fields.summary,
                'description': getattr(issue.fields, 'description', ''),
                'status': issue.fields.status.name,
                'issue_type': issue.fields.issuetype.name,
                'priority': issue.fields.priority.name if issue.fields.priority else None,
                'assignee': issue.fields.assignee.displayName if issue.fields.assignee else None,
                'reporter': issue.fields.reporter.displayName if issue.fields.reporter else None,
                'created': str(issue.fields.created),
                'updated': str(issue.fields.updated),
                'url': f"{self.base_url}/browse/{issue.key}"
            }
            
        except JIRAError as e:
            logger.error(f"Jira API error getting {issue_key}: {e.text}")
            raise Exception(f"Issue not found: {issue_key}")
    
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    async def delete_issue(self, issue_key: str) -> bool:
        """
        Delete an issue
        
        Args:
            issue_key: Issue key to delete
            
        Returns:
            True if successful
        """
        try:
            client = self._get_client()
            issue = client.issue(issue_key)
            issue.delete()
            
            logger.info(f"Deleted Jira issue: {issue_key}")
            return True
            
        except JIRAError as e:
            logger.error(f"Failed to delete {issue_key}: {e.text}")
            raise Exception(f"Failed to delete issue: {e.text}")
    
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    async def search_issues(
        self,
        jql: str,
        max_results: int = 50,
        fields: Optional[List[str]] = None
    ) -> List[Dict[str, Any]]:
        """
        Search issues using JQL
        
        Args:
            jql: JQL query string
            max_results: Maximum number of results
            fields: Fields to return
            
        Returns:
            List of matching issues
        """
        try:
            client = self._get_client()
            issues = client.search_issues(
                jql,
                maxResults=max_results,
                fields=fields or '*all'
            )
            
            results = []
            for issue in issues:
                results.append({
                    'issue_key': issue.key,
                    'summary': issue.fields.summary,
                    'status': issue.fields.status.name,
                    'issue_type': issue.fields.issuetype.name,
                    'url': f"{self.base_url}/browse/{issue.key}"
                })
            
            logger.info(f"Found {len(results)} issues for JQL: {jql}")
            return results
            
        except JIRAError as e:
            logger.error(f"Search failed: {e.text}")
            raise Exception(f"Search failed: {e.text}")
    
    async def get_current_sprint(self, board_id: int) -> Optional[Dict[str, Any]]:
        """Get current active sprint for a board"""
        try:
            client = self._get_client()
            sprints = client.sprints(board_id, state='active')
            
            if sprints:
                sprint = sprints[0]
                return {
                    'sprint_id': sprint.id,
                    'sprint_name': sprint.name,
                    'state': sprint.state,
                    'start_date': str(sprint.startDate) if sprint.startDate else None,
                    'end_date': str(sprint.endDate) if sprint.endDate else None
                }
            return None
            
        except Exception as e:
            logger.error(f"Failed to get current sprint: {e}")
            return None
    
    async def add_comment(self, issue_key: str, comment: str) -> bool:
        """Add a comment to an issue"""
        try:
            client = self._get_client()
            client.add_comment(issue_key, comment)
            logger.info(f"Added comment to {issue_key}")
            return True
        except Exception as e:
            logger.error(f"Failed to add comment: {e}")
            return False
    
    async def transition_issue(self, issue_key: str, transition_name: str) -> bool:
        """Transition issue to a new status"""
        try:
            client = self._get_client()
            issue = client.issue(issue_key)
            transitions = client.transitions(issue)
            
            # Find matching transition
            transition_id = None
            for t in transitions:
                if t['name'].lower() == transition_name.lower():
                    transition_id = t['id']
                    break
            
            if transition_id:
                client.transition_issue(issue, transition_id)
                logger.info(f"Transitioned {issue_key} to {transition_name}")
                return True
            else:
                logger.warning(f"Transition '{transition_name}' not found for {issue_key}")
                return False
                
        except Exception as e:
            logger.error(f"Failed to transition issue: {e}")
            return False