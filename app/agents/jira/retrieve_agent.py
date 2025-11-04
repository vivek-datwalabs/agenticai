"""
Retrieve Agent - Agent for retrieving Jira issue details
"""
from typing import Dict, Any
import structlog
import re

from app.agents.base_agent import BaseAgent
from app.adapters.jira_adapter import JiraAdapter

logger = structlog.get_logger()

class RetrieveAgent(BaseAgent):
    """
    Agent for retrieving Jira issue details
    """
    
    def __init__(self, jira_adapter: JiraAdapter, config: Dict[str, Any]):
        super().__init__(adapter=jira_adapter, config=config)
        self.jira_adapter = jira_adapter
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        user_id: str,
        correlation_id: str
    ) -> Dict[str, Any]:
        """
        Execute the retrieve operation
        
        Args:
            parameters: Execution parameters including query info
            user_id: User identifier
            correlation_id: Request correlation ID
        """
        try:
            # Debug log the incoming parameters
            logger.info(
                "RetrieveAgent execute called",
                parameters=parameters,
                user_id=user_id,
                correlation_id=correlation_id
            )

            # Extract issue key from various possible locations in parameters
            issue_key = parameters.get('issue_key')
            
            # Check different parameter fields that might contain our query
            possible_queries = [
                parameters.get('query', ''),
                parameters.get('user_query', ''),
                parameters.get('input', {}).get('query', '') if isinstance(parameters.get('input'), dict) else '',
                str(parameters)  # Fallback to check entire parameters as string
            ]
            
            # If no direct issue_key, try to find it in queries
            if not issue_key:
                for query in possible_queries:
                    query = str(query).lower()
                    logger.info("Checking query for issue key", query=query)
                    
                    # Look for ta-XX pattern
                    matches = re.findall(r'ta-\d+', query)
                    if matches:
                        issue_key = matches[0]
                        logger.info("Found issue key", issue_key=issue_key)
                        break
                        
                    # Split and check each word (fallback)
                    if not issue_key:
                        for word in query.split():
                            if word.startswith('ta-'):
                                issue_key = word.strip()
                                logger.info("Found issue key (word match)", issue_key=issue_key)
                                break
            
            if not issue_key:
                raise ValueError("Issue key could not be found in the query")
            
            # Get issue details from Jira
            issue_details = await self.jira_adapter.get_issue(issue_key)
            
            return {
                "success": True,
                "data": issue_details,
                "message": f"Successfully retrieved details for issue {issue_key}"
            }
            
        except Exception as e:
            logger.error("Error retrieving Jira issue", error=str(e))
            return {
                "success": False,
                "data": {},
                "message": f"Failed to retrieve issue: {str(e)}"
            }