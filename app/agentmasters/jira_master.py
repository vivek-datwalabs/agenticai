"""
Jira Master - Coordinates all Jira-related agents
"""
from typing import Dict, Any
import structlog

from app.agents.jira.create_agent import CreateAgent
from app.agents.jira.update_agent import UpdateAgent
from app.agents.jira.delete_agent import DeleteAgent
from app.agents.jira.sprint_agent import SprintAgent
from app.agents.jira.retrieve_agent import RetrieveAgent
from app.agents.jira.get_issue_agent import GetIssueAgent
from app.adapters.jira_adapter import JiraAdapter

logger = structlog.get_logger()


class JiraMaster:
    """
    Jira Agent Master
    Manages and coordinates all Jira-related sub-agents
    """
    
    def __init__(self, config_loader):
        self.config_loader = config_loader
        self.config = config_loader.get_agent_config('jira_agent')
        self.jira_adapter = JiraAdapter()
        
        # Sub-agents
        self.agents: Dict[str, Any] = {}
    
    async def initialize(self):
        """Initialize all sub-agents"""
        try:
            # Initialize Create Agent
            self.agents['create'] = CreateAgent(self.jira_adapter, self.config)
            logger.info("CreateAgent initialized")
            
            # Initialize Update Agent
            self.agents['update'] = UpdateAgent(self.jira_adapter, self.config)
            logger.info("UpdateAgent initialized")
            
            # Initialize Delete Agent
            self.agents['delete'] = DeleteAgent(self.jira_adapter, self.config)
            logger.info("DeleteAgent initialized")
            
            # Initialize Sprint Agent
            self.agents['sprint'] = SprintAgent(self.jira_adapter, self.config)
            logger.info("SprintAgent initialized")
            
            # Initialize Retrieve Agent
            self.agents['retrieve'] = RetrieveAgent(self.jira_adapter, self.config)
            logger.info("RetrieveAgent initialized")
            
            # Initialize Get Issue Agent
            self.agents['get_issue'] = GetIssueAgent(self.jira_adapter, self.config)
            logger.info("GetIssueAgent initialized")
            
            logger.info("JiraMaster initialization complete")
            
        except Exception as e:
            logger.error(f"Failed to initialize JiraMaster: {e}")
            raise
    
    async def execute(
        self,
        plan: Dict[str, Any],
        user_id: str,
        correlation_id: str
    ) -> Dict[str, Any]:
        """
        Execute a plan using appropriate Jira agent
        
        Args:
            plan: Execution plan from planner
            user_id: User identifier
            correlation_id: Request correlation ID
            
        Returns:
            Execution result
        """
        try:
            intent = plan.get('intent', '')
            sub_agent_name = plan.get('sub_agent', '')
            parameters = plan.get('parameters', {})
            
            logger.info(
                "JiraMaster executing",
                intent=intent,
                sub_agent=sub_agent_name,
                correlation_id=correlation_id
            )
            
            # Validate parameters before execution
            validation_result = await self._validate_parameters(
                intent,
                parameters
            )
            
            if not validation_result['valid']:
                return {
                    'success': False,
                    'message': f"Invalid parameters: {', '.join(validation_result['errors'])}",
                    'validation_errors': validation_result['errors']
                }
            
            # Route to appropriate sub-agent
            result = await self._route_to_agent(
                intent,
                sub_agent_name,
                parameters,
                user_id,
                correlation_id
            )
            
            return result
            
        except Exception as e:
            logger.error(
                f"JiraMaster execution failed",
                error=str(e),
                correlation_id=correlation_id
            )
            return {
                'success': False,
                'message': f'Execution failed: {str(e)}'
            }
    
    async def _route_to_agent(
        self,
        intent: str,
        sub_agent_name: str,
        parameters: Dict[str, Any],
        user_id: str,
        correlation_id: str
    ) -> Dict[str, Any]:
        """Route execution to the appropriate sub-agent"""
        
        # Determine which agent to use based on intent
        if not sub_agent_name:
            sub_agent_name = self._infer_agent_from_intent(intent)
        
        agent = self.agents.get(sub_agent_name)
        
        if not agent:
            return {
                'success': False,
                'message': f"Agent '{sub_agent_name}' not found"
            }
        
        # Execute through the agent
        try:
            result = await agent.execute(
                parameters=parameters,
                user_id=user_id,
                correlation_id=correlation_id
            )
            return result
            
        except Exception as e:
            logger.error(f"Agent execution failed: {e}")
            return {
                'success': False,
                'message': f'Agent execution failed: {str(e)}'
            }
    
    def _infer_agent_from_intent(self, intent: str) -> str:
        """Infer which sub-agent to use based on intent"""
        intent_lower = intent.lower()
        
        if 'create' in intent_lower or 'new' in intent_lower:
            return 'create'
        elif 'update' in intent_lower or 'modify' in intent_lower or 'change' in intent_lower:
            return 'update'
        elif 'delete' in intent_lower or 'remove' in intent_lower:
            return 'delete'
        elif 'sprint' in intent_lower:
            return 'sprint'
        elif 'get' in intent_lower or 'fetch' in intent_lower or 'retrieve' in intent_lower:
            return 'create'  # Reuse create agent for read operations
        else:
            return 'create'  # Default to create agent
    
    async def _validate_parameters(
        self,
        intent: str,
        parameters: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Validate parameters before execution
        
        Returns:
            Validation result with 'valid' boolean and 'errors' list
        """
        errors = []
        
        # Check intent-specific required parameters
        if 'create' in intent.lower():
            if not parameters.get('summary'):
                errors.append("Summary is required for creating an issue")
            # Accept multiple ways project may be provided (project, project_key, project_name_mentioned)
            if not parameters.get('project'):
                # If a project_key was provided, normalize and set it
                project_key = parameters.get('project_key') or parameters.get('project_name_mentioned')
                if project_key:
                    # normalize to uppercase string
                    try:
                        parameters['project'] = str(project_key).strip().upper()
                    except Exception:
                        parameters['project'] = project_key
                else:
                    errors.append("Project key is required")
            
            # Validate summary length
            summary = parameters.get('summary', '')
            if len(summary) < 5:
                errors.append("Summary must be at least 5 characters")
            elif len(summary) > 255:
                errors.append("Summary must not exceed 255 characters")
        
        elif 'update' in intent.lower():
            if not parameters.get('issue_key'):
                errors.append("Issue key is required for updates")
            
            # Validate issue key format
            issue_key = parameters.get('issue_key', '')
            if issue_key and not self._is_valid_issue_key(issue_key):
                errors.append(f"Invalid issue key format: {issue_key}")
        
        elif 'delete' in intent.lower():
            if not parameters.get('issue_key'):
                errors.append("Issue key is required for deletion")
        
        elif 'sprint' in intent.lower():
            # Sprint operations might need board_id or sprint_id
            if not parameters.get('board_id') and not parameters.get('sprint_id'):
                # This might be okay for some sprint queries
                pass
        
        return {
            'valid': len(errors) == 0,
            'errors': errors
        }
    
    def _is_valid_issue_key(self, issue_key: str) -> bool:
        """Validate Jira issue key format (e.g., PROJ-123)"""
        import re
        pattern = r'^[A-Z]+-\d+$'
        return bool(re.match(pattern, issue_key))
    
    async def get_capabilities(self) -> Dict[str, Any]:
        """Get available capabilities of JiraMaster"""
        return {
            'agent_master': 'jira',
            'enabled': self.config.get('enabled', True),
            'capabilities': self.config.get('capabilities', []),
            'sub_agents': list(self.agents.keys())
        }