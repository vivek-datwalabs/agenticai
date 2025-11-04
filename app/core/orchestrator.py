"""
Main orchestrator - coordinates all agent masters and manages workflow
"""
from typing import Dict, Any, Optional
import asyncio
import structlog
from datetime import datetime

from app.core.planner import Planner
from app.core.context_manager import ContextManager
from app.core.state_manager import StateManager
from app.core.executor import Executor
from app.agentmasters.jira_master import JiraMaster
from app.agents.reporter.reporter_agent import ReporterAgent
from app.utils.config_loader import ConfigLoader

logger = structlog.get_logger()


class Orchestrator:
    """
    Main orchestrator that:
    1. Receives user queries
    2. Plans execution using Planner
    3. Routes to appropriate AgentMaster
    4. Validates with Reporter
    5. Returns formatted response
    """
    
    def __init__(self, config_loader: ConfigLoader):
        self.config_loader = config_loader
        self.planner = Planner(config_loader)
        self.context_manager = ContextManager()
        self.state_manager = StateManager()
        self.executor = Executor()
        
        # Initialize agent masters
        self.agent_masters: Dict[str, Any] = {}
        self.reporter = None
        
    async def initialize(self):
        """Initialize all agent masters and components"""
        try:
            # Initialize Jira Master
            self.agent_masters['jira'] = JiraMaster(self.config_loader)
            await self.agent_masters['jira'].initialize()
            logger.info("JiraMaster initialized")
            
            # Initialize Reporter
            self.reporter = ReporterAgent(self.config_loader)
            logger.info("ReporterAgent initialized")
            
            # Future: Initialize other masters
            # self.agent_masters['confluence'] = ConfluenceMaster(...)
            # self.agent_masters['outlook'] = OutlookMaster(...)
            
            logger.info("Orchestrator initialization complete")
            
        except Exception as e:
            logger.error(f"Failed to initialize orchestrator: {e}")
            raise
    
    async def process_query(
        self,
        user_query: str,
        user_id: str,
        conversation_id: Optional[str] = None,
        correlation_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Main entry point for processing user queries
        
        Args:
            user_query: User's natural language query
            user_id: User identifier
            conversation_id: Optional conversation ID for context
            correlation_id: Request correlation ID for tracing
            
        Returns:
            Structured response with results and metadata
        """
        start_time = datetime.utcnow()
        
        try:
            logger.info(
                "Processing query",
                user_id=user_id,
                conversation_id=conversation_id,
                correlation_id=correlation_id,
                query_preview=user_query[:100]
            )
            
            # Step 1: Load conversation context
            context = await self.context_manager.get_context(user_id, conversation_id)
            
            # Step 2: Analyze query and create plan
            plan = await self.planner.analyze_query(user_query, context)
            
            # Step 3: Check if clarification needed
            if plan.get('requires_additional_info'):
                return self._create_clarification_response(plan)
            
            # Step 4: Check if confirmation needed
            needs_confirmation, confirmation_msg = self.planner.should_ask_for_confirmation(plan)
            if needs_confirmation and not context.get('confirmed'):
                return self._create_confirmation_request(plan, confirmation_msg)
            
            # Step 5: Route to appropriate agent master
            result = await self._route_to_agent_master(plan, user_id, correlation_id)
            
            # Step 6: Validate result with Reporter
            validation_result = await self.reporter.validate_result(result, plan)
            
            # Step 7: Save context for future interactions
            await self.context_manager.save_context(
                user_id,
                conversation_id,
                {
                    'last_query': user_query,
                    'last_plan': plan,
                    'last_result': result
                }
            )
            
            # Step 8: Format and return response
            execution_time = (datetime.utcnow() - start_time).total_seconds() * 1000
            
            return {
                'success': result.get('success', False),
                'message': result.get('message', ''),
                'data': result.get('data', {}),
                'validation': validation_result,
                'metadata': {
                    'correlation_id': correlation_id,
                    'execution_time_ms': execution_time,
                    'agent_master': plan.get('agent_master'),
                    'confidence': plan.get('confidence')
                }
            }
            
        except Exception as e:
            logger.error(
                "Query processing failed",
                error=str(e),
                user_id=user_id,
                correlation_id=correlation_id,
                exc_info=True
            )
            
            return {
                'success': False,
                'message': 'An error occurred while processing your request.',
                'error': str(e),
                'metadata': {
                    'correlation_id': correlation_id,
                    'execution_time_ms': (datetime.utcnow() - start_time).total_seconds() * 1000
                }
            }
    
    async def _route_to_agent_master(
        self,
        plan: Dict[str, Any],
        user_id: str,
        correlation_id: str
    ) -> Dict[str, Any]:
        """Route the execution plan to the appropriate agent master"""
        
        agent_master_name = plan.get('agent_master', 'jira')
        
        # Get the agent master
        agent_master = self.agent_masters.get(agent_master_name)
        
        if not agent_master:
            logger.error(f"Agent master not found: {agent_master_name}")
            return {
                'success': False,
                'message': f"Service '{agent_master_name}' is not available"
            }
        
        # Execute through the agent master
        try:
            result = await agent_master.execute(
                plan=plan,
                user_id=user_id,
                correlation_id=correlation_id
            )
            return result
            
        except Exception as e:
            logger.error(
                f"Agent master execution failed",
                agent_master=agent_master_name,
                error=str(e)
            )
            return {
                'success': False,
                'message': f'Failed to execute action: {str(e)}'
            }
    
    def _create_clarification_response(self, plan: Dict[str, Any]) -> Dict[str, Any]:
        """Create a response requesting clarification"""
        return {
            'success': False,
            'needs_clarification': True,
            'message': plan.get(
                'clarification_needed',
                'Could you provide more details?'
            ),
            'missing_parameters': plan.get('parameters', {}).get('missing_params', []),
            'metadata': {
                'requires_clarification': True
            }
        }
    
    def _create_confirmation_request(
        self,
        plan: Dict[str, Any],
        confirmation_msg: str
    ) -> Dict[str, Any]:
        """Create a response requesting user confirmation"""
        return {
            'success': False,
            'needs_confirmation': True,
            'message': confirmation_msg,
            'action_summary': {
                'intent': plan.get('intent'),
                'parameters': plan.get('parameters', {})
            },
            'metadata': {
                'requires_confirmation': True
            }
        }
    
    async def handle_confirmation(
        self,
        user_id: str,
        conversation_id: str,
        confirmed: bool
    ) -> Dict[str, Any]:
        """Handle user's confirmation response"""
        
        if not confirmed:
            return {
                'success': False,
                'message': 'Action cancelled by user.'
            }
        
        # Get the pending plan from context
        context = await self.context_manager.get_context(user_id, conversation_id)
        last_plan = context.get('last_plan')
        
        if not last_plan:
            return {
                'success': False,
                'message': 'No pending action to confirm.'
            }
        
        # Mark as confirmed and re-process
        context['confirmed'] = True
        await self.context_manager.save_context(user_id, conversation_id, context)
        
        # Execute the confirmed plan
        result = await self._route_to_agent_master(
            last_plan,
            user_id,
            context.get('correlation_id', '')
        )
        
        return result
    
    async def get_status(self) -> Dict[str, Any]:
        """Get orchestrator status"""
        return {
            'status': 'healthy',
            'agent_masters': {
                name: 'active' for name in self.agent_masters.keys()
            },
            'components': {
                'planner': 'active',
                'context_manager': 'active',
                'state_manager': 'active',
                'executor': 'active',
                'reporter': 'active'
            }
        }