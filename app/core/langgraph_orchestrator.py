"""
LangGraph-based Orchestrator
Implements the agent workflow as a directed graph
"""
from typing import Dict, Any, List
import structlog
from datetime import datetime
from langgraph.graph import StateGraph, END
from langchain_core.messages import HumanMessage, AIMessage

from app.core.graph_state import AgentState
from app.core.langgraph_planner import LangGraphPlanner
from app.core.context_manager import ContextManager
from app.agentmasters.jira_master import JiraMaster
from app.agents.reporter.reporter_agent import ReporterAgent
from app.utils.config_loader import ConfigLoader

logger = structlog.get_logger()


class LangGraphOrchestrator:
    """
    LangGraph-based Orchestrator
    
    Defines a graph workflow:
    START → Load Context → Analyze → Route Decision → Execute → Validate → Format → END
    """
    
    def __init__(self, config_loader: ConfigLoader):
        self.config_loader = config_loader
        self.planner = LangGraphPlanner(config_loader)
        self.context_manager = ContextManager()
        self.reporter = ReporterAgent(config_loader)
        
        # Initialize agent masters
        self.agent_masters: Dict[str, Any] = {}
        
        # Build the graph
        self.graph = self._build_graph()
        self.app = self.graph.compile()
    
    async def initialize(self):
        """Initialize all components"""
        try:
            # Initialize Jira Master
            self.agent_masters['jira'] = JiraMaster(self.config_loader)
            await self.agent_masters['jira'].initialize()
            logger.info("JiraMaster initialized")
            
            logger.info("LangGraph Orchestrator initialization complete")
            
        except Exception as e:
            logger.error(f"Failed to initialize orchestrator: {e}")
            raise
    
    def _build_graph(self) -> StateGraph:
        """
        Build the LangGraph workflow
        
        Graph structure:
        START → load_context → analyze_query → should_clarify? 
                                              → should_confirm?
                                              → execute_action → validate_result → format_response → END
        """
        # Create graph
        workflow = StateGraph(AgentState)
        
        # Add nodes
        workflow.add_node("load_context", self.load_context_node)
        workflow.add_node("analyze_query", self.analyze_query_node)
        workflow.add_node("clarify", self.clarify_node)
        workflow.add_node("confirm", self.confirm_node)
        workflow.add_node("execute", self.execute_node)
        workflow.add_node("validate", self.validate_node)
        workflow.add_node("format_response", self.format_response_node)
        workflow.add_node("handle_error", self.error_node)
        
        # Define edges
        workflow.set_entry_point("load_context")
        
        # load_context → analyze_query
        workflow.add_edge("load_context", "analyze_query")
        
        # analyze_query → conditional routing
        workflow.add_conditional_edges(
            "analyze_query",
            self.route_after_analysis,
            {
                "clarify": "clarify",
                "confirm": "confirm",
                "execute": "execute",
                "error": "handle_error"
            }
        )
        
        # clarify → END
        workflow.add_edge("clarify", END)
        
        # confirm → END
        workflow.add_edge("confirm", END)
        
        # execute → validate
        workflow.add_edge("execute", "validate")
        
        # validate → format_response
        workflow.add_edge("validate", "format_response")
        
        # format_response → END
        workflow.add_edge("format_response", END)
        
        # handle_error → END
        workflow.add_edge("handle_error", END)
        
        return workflow
    
    async def load_context_node(self, state: AgentState) -> AgentState:
        """Node: Load conversation context"""
        try:
            logger.info("Loading context", user_id=state['user_id'])
            
            context = await self.context_manager.get_context(
                state['user_id'],
                state.get('conversation_id')
            )
            
            state['context'] = context
            state['conversation_history'] = context.get('messages', [])
            
            # Add user message to messages list
            state['messages'] = [HumanMessage(content=state['user_query'])]
            
            logger.info("Context loaded", messages_count=len(state['conversation_history']))
            return state
            
        except Exception as e:
            logger.error(f"Failed to load context: {e}")
            state['errors'].append(f"Context loading failed: {str(e)}")
            return state
    
    async def analyze_query_node(self, state: AgentState) -> AgentState:
        """Node: Analyze query using LLM"""
        try:
            logger.info("Analyzing query")
            state = await self.planner.analyze(state)
            return state
            
        except Exception as e:
            logger.error(f"Query analysis failed: {e}")
            state['errors'].append(f"Analysis failed: {str(e)}")
            state['next_action'] = 'error'
            return state
    
    def route_after_analysis(self, state: AgentState) -> str:
        """Conditional routing after analysis"""
        next_action = state.get('next_action', 'execute')
        logger.info(f"Routing to: {next_action}")
        return next_action
    
    async def clarify_node(self, state: AgentState) -> AgentState:
        """Node: Request clarification from user"""
        logger.info("Requesting clarification")
        
        clarification_msg = "Could you provide more details?"
        if state.get('missing_parameters'):
            clarification_msg = f"I need more information: {', '.join(state['missing_parameters'])}"
        
        state['final_response'] = {
            'success': False,
            'needs_clarification': True,
            'message': clarification_msg,
            'missing_parameters': state.get('missing_parameters', [])
        }
        
        return state
    
    async def confirm_node(self, state: AgentState) -> AgentState:
        """Node: Request user confirmation"""
        logger.info("Requesting confirmation")
        
        confirmation_msg = await self.reporter.generate_confirmation_prompt({
            'intent': state.get('intent', ''),
            'parameters': state.get('parameters', {})
        })
        
        state['final_response'] = {
            'success': False,
            'needs_confirmation': True,
            'message': confirmation_msg,
            'action_summary': {
                'intent': state.get('intent'),
                'parameters': state.get('parameters', {})
            }
        }
        
        return state
    
    async def execute_node(self, state: AgentState) -> AgentState:
        """Node: Execute action via AgentMaster"""
        try:
            logger.info("Executing action", agent_master=state.get('agent_master'))
            
            agent_master_name = state.get('agent_master', 'jira')
            agent_master = self.agent_masters.get(agent_master_name)
            
            if not agent_master:
                raise Exception(f"Agent master '{agent_master_name}' not found")
            
            # Create plan dict for agent master
            plan = {
                'intent': state.get('intent'),
                'sub_agent': state.get('sub_agent'),
                'parameters': state.get('parameters', {}),
                'execution_plan': state.get('execution_plan', [])
            }
            
            # Execute
            result = await agent_master.execute(
                plan=plan,
                user_id=state['user_id'],
                correlation_id=state['correlation_id']
            )
            
            state['execution_result'] = result
            
            # Add result to messages
            state['messages'].append(AIMessage(content=str(result)))
            
            logger.info("Execution complete", success=result.get('success'))
            return state
            
        except Exception as e:
            logger.error(f"Execution failed: {e}")
            state['errors'].append(f"Execution failed: {str(e)}")
            state['execution_result'] = {
                'success': False,
                'message': f'Execution failed: {str(e)}'
            }
            return state
    
    async def validate_node(self, state: AgentState) -> AgentState:
        """Node: Validate execution result"""
        try:
            logger.info("Validating result")
            
            validation_result = await self.reporter.validate_result(
                state.get('execution_result', {}),
                {
                    'intent': state.get('intent'),
                    'parameters': state.get('parameters', {})
                }
            )
            
            state['validation_result'] = validation_result
            
            logger.info(
                "Validation complete",
                validated=validation_result.get('validated'),
                completeness=validation_result.get('completeness_score')
            )
            
            return state
            
        except Exception as e:
            logger.error(f"Validation failed: {e}")
            state['errors'].append(f"Validation failed: {str(e)}")
            return state
    
    async def format_response_node(self, state: AgentState) -> AgentState:
        """Node: Format final response"""
        logger.info("Formatting response")
        
        result = state.get('execution_result', {})
        validation = state.get('validation_result', {})
        
        state['final_response'] = {
            'success': result.get('success', False),
            'message': result.get('message', ''),
            'data': result.get('data', {}),
            'validation': validation,
            'metadata': {
                'correlation_id': state['correlation_id'],
                'intent': state.get('intent'),
                'confidence': state.get('confidence'),
                'agent_master': state.get('agent_master')
            }
        }
        
        # Save context
        await self.context_manager.save_context(
            state['user_id'],
            state.get('conversation_id'),
            {
                'last_query': state['user_query'],
                'last_intent': state.get('intent'),
                'last_result': result
            }
        )
        
        return state
    
    async def error_node(self, state: AgentState) -> AgentState:
        """Node: Handle errors"""
        logger.error("Error node reached", errors=state.get('errors', []))
        
        error_message = '; '.join(state.get('errors', ['An unknown error occurred']))
        
        state['final_response'] = {
            'success': False,
            'message': 'An error occurred while processing your request.',
            'error': error_message,
            'metadata': {
                'correlation_id': state['correlation_id']
            }
        }
        
        return state
    
    async def process_query(
        self,
        user_query: str,
        user_id: str,
        conversation_id: str = None,
        correlation_id: str = None,
        confirmed: bool = False
    ) -> Dict[str, Any]:
        """
        Process user query through the LangGraph workflow
        
        Args:
            user_query: User's natural language query
            user_id: User identifier
            conversation_id: Optional conversation ID
            correlation_id: Request correlation ID
            confirmed: Whether user confirmed the action
            
        Returns:
            Final response dictionary
        """
        start_time = datetime.utcnow()
        
        try:
            logger.info(
                "Processing query via LangGraph",
                user_id=user_id,
                correlation_id=correlation_id,
                query_preview=user_query[:100]
            )
            
            # Initialize state
            initial_state: AgentState = {
                'user_query': user_query,
                'user_id': user_id,
                'conversation_id': conversation_id,
                'correlation_id': correlation_id or str(datetime.utcnow().timestamp()),
                'messages': [],
                'intent': None,
                'confidence': 0.0,
                'agent_master': None,
                'sub_agent': None,
                'parameters': {},
                'missing_parameters': [],
                'execution_plan': [],
                'current_step': 0,
                'requires_confirmation': False,
                'requires_clarification': False,
                'confirmed': confirmed,
                'context': {},
                'conversation_history': [],
                'execution_result': None,
                'validation_result': None,
                'final_response': None,
                'errors': [],
                'retry_count': 0,
                'metadata': {},
                'next_action': None
            }
            
            # Run through the graph
            final_state = await self.app.ainvoke(initial_state)
            
            # Extract final response
            response = final_state.get('final_response', {
                'success': False,
                'message': 'No response generated'
            })
            
            execution_time = (datetime.utcnow() - start_time).total_seconds() * 1000
            response.setdefault('metadata', {})['execution_time_ms'] = execution_time
            
            logger.info(
                "Query processing complete",
                success=response.get('success'),
                execution_time_ms=execution_time
            )
            
            return response
            
        except Exception as e:
            logger.error(
                "Query processing failed",
                error=str(e),
                correlation_id=correlation_id,
                exc_info=True
            )
            
            execution_time = (datetime.utcnow() - start_time).total_seconds() * 1000
            
            return {
                'success': False,
                'message': 'An error occurred while processing your request.',
                'error': str(e),
                'metadata': {
                    'correlation_id': correlation_id,
                    'execution_time_ms': execution_time
                }
            }
    
    async def get_status(self) -> Dict[str, Any]:
        """Get orchestrator status"""
        return {
            'status': 'healthy',
            'orchestrator_type': 'langgraph',
            'agent_masters': {
                name: 'active' for name in self.agent_masters.keys()
            },
            'graph_nodes': list(self.graph.nodes.keys())
        }