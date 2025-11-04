"""
LangGraph State Definition
Defines the state that flows through the agent graph
"""
from typing import TypedDict, List, Dict, Any, Optional, Annotated
from langchain_core.messages import BaseMessage
import operator


class AgentState(TypedDict):
    """
    State that flows through the LangGraph agent workflow
    
    This state is passed between nodes in the graph and accumulates
    information as it flows through the system.
    """
    # Input
    user_query: str
    user_id: str
    conversation_id: Optional[str]
    correlation_id: str
    
    # Messages for LLM conversations
    messages: Annotated[List[BaseMessage], operator.add]
    
    # Analysis results
    intent: Optional[str]
    confidence: float
    agent_master: Optional[str]
    sub_agent: Optional[str]
    
    # Extracted parameters
    parameters: Dict[str, Any]
    missing_parameters: List[str]
    
    # Execution plan
    execution_plan: List[Dict[str, Any]]
    current_step: int
    
    # Flags
    requires_confirmation: bool
    requires_clarification: bool
    confirmed: bool
    
    # Context
    context: Dict[str, Any]
    conversation_history: List[Dict[str, Any]]
    
    # Results
    execution_result: Optional[Dict[str, Any]]
    validation_result: Optional[Dict[str, Any]]
    final_response: Optional[Dict[str, Any]]
    
    # Error handling
    errors: List[str]
    retry_count: int
    
    # Metadata
    metadata: Dict[str, Any]
    
    # Control flow
    next_action: Optional[str]  # Which node to visit next