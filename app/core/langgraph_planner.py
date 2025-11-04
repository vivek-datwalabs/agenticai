"""
LangGraph-based Planner
Uses LangChain and LangGraph for query analysis and planning
"""
import json
import re
from typing import Dict, Any
import structlog
from langchain_anthropic import ChatAnthropic
from langchain_openai import ChatOpenAI
try:
    from langchain_openai import AzureOpenAI
except Exception:
    AzureOpenAI = None
try:
    # Prefer the official OpenAI SDK's Azure client when available to target
    # Azure deployment endpoints exactly the same way as your working example.
    from openai import AzureOpenAI as OpenAISDKAzureClient
except Exception:
    OpenAISDKAzureClient = None
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import ChatPromptTemplate
import os

from app.core.graph_state import AgentState

logger = structlog.get_logger()


class LangGraphPlanner:
    """Query analyzer and planner using LangChain/LangGraph"""
    
    def __init__(self, config_loader):
        self.config_loader = config_loader
        self.llm_provider = os.getenv("LLM_PROVIDER", "openai")
        
        # Initialize LLM
        if self.llm_provider == "anthropic":
            self.llm = ChatAnthropic(
                model=os.getenv("ANTHROPIC_MODEL", "claude-3-sonnet-20240229"),
                anthropic_api_key=os.getenv("ANTHROPIC_API_KEY"),
                temperature=0.7,
                max_tokens=4096
            )
        else:
            # Support Azure OpenAI (Cognitive Services) if OPENAI_URL is provided.
            openai_url = os.getenv("OPENAI_URL")
            if openai_url:
                api_version = os.getenv("OPENAI_API_VERSION", "2024-12-01-preview")
                api_key = os.getenv("OPENAI_API_KEY")
                deployment = os.getenv("OPENAI_DEPLOYMENT_NAME", os.getenv("OPENAI_MODEL", "gpt-4.1-mini"))

                # If the official OpenAI SDK's AzureOpenAI client is available, use it
                # and wrap it in a tiny async adapter so calls go to the exact
                # /openai/deployments/{deployment}/... endpoints like in your working code.
                if OpenAISDKAzureClient is not None:
                    client = OpenAISDKAzureClient(
                        api_version=api_version,
                        azure_endpoint=openai_url,
                        api_key=api_key,
                    )

                    class _AzureSDKWrapper:
                        """Async wrapper around OpenAI Azure SDK client to provide
                        a minimal `ainvoke(messages)` compatible interface used by
                        the planner.
                        """
                        def __init__(self, sdk_client, deployment_name):
                            self._client = sdk_client
                            self._deployment = deployment_name

                        async def ainvoke(self, messages):
                            # Convert LangChain message objects to OpenAI SDK format
                            msg_payload = []
                            for m in messages:
                                role = getattr(m, 'type', None) or getattr(m, 'role', None)
                                # LangChain SystemMessage/ HumanMessage use 'content' attribute
                                content = getattr(m, 'content', str(m))
                                # Map SystemMessage -> system, HumanMessage -> user
                                if isinstance(m, SystemMessage):
                                    role = 'system'
                                elif isinstance(m, HumanMessage):
                                    role = 'user'
                                msg_payload.append({"role": role, "content": content})

                            # Run blocking SDK call in a thread to avoid blocking the event loop
                            import asyncio

                            def _call():
                                return self._client.chat.completions.create(
                                    model=self._deployment,
                                    messages=msg_payload,
                                    max_completion_tokens=4096,
                                )

                            completion = await asyncio.to_thread(_call)
                            # completion.choices[0].message.content mirrors the SDK shape
                            content = None
                            try:
                                content = completion.choices[0].message.content
                            except Exception:
                                # Fallback: stringify the whole completion
                                content = str(completion)

                            class _Resp:
                                def __init__(self, content):
                                    self.content = content

                            return _Resp(content)

                    self.llm = _AzureSDKWrapper(client, deployment)
                else:
                    # Configure environment so underlying OpenAI client (and LangChain) will use Azure endpoint
                    os.environ.setdefault("OPENAI_API_TYPE", "azure")
                    os.environ.setdefault("OPENAI_API_BASE", openai_url)
                    os.environ.setdefault("OPENAI_API_VERSION", api_version)
                    # Use deployment name as model identifier for Azure
                    self.llm = ChatOpenAI(
                        model=deployment,
                        openai_api_key=api_key,
                        temperature=0.7,
                        max_tokens=4096
                    )
            else:
                # Standard OpenAI usage (non-Azure)
                self.llm = ChatOpenAI(
                    model=os.getenv("OPENAI_MODEL", "gpt-4-mini"),
                    openai_api_key=os.getenv("OPENAI_API_KEY"),
                    temperature=0.7,
                    max_tokens=4096
                )
        
        self.system_prompt = config_loader.get_prompt("orchestrator_prompt")
        self.parser = JsonOutputParser()
    
    async def analyze(self, state: AgentState) -> AgentState:
        """
        Analyze user query and update state with intent and parameters
        
        This is a LangGraph node that processes the state.
        """
        try:
            logger.info("Analyzing query", user_query=state['user_query'][:100])
            
            # Build analysis prompt
            prompt = self._build_analysis_prompt(
                state['user_query'],
                state.get('context', {})
            )
            
            # Call LLM
            messages = [
                SystemMessage(content=self.system_prompt),
                HumanMessage(content=prompt)
            ]
            
            response = await self.llm.ainvoke(messages)
            
            # Parse response
            plan = self._parse_llm_response(response.content)
            
            # Apply heuristics
            plan = self._enhance_with_heuristics(
                plan,
                state['user_query'],
                state.get('context', {})
            )
            
            # Update state
            state['intent'] = plan.get('intent', 'unknown')
            state['confidence'] = plan.get('confidence', 0.5)
            state['agent_master'] = plan.get('agent_master', 'jira')
            state['sub_agent'] = plan.get('sub_agent', 'create')
            state['parameters'] = plan.get('parameters', {})
            state['missing_parameters'] = plan.get('parameters', {}).get('missing_params', [])
            state['execution_plan'] = plan.get('execution_plan', [])
            state['requires_confirmation'] = plan.get('requires_confirmation', False)
            state['requires_clarification'] = plan.get('requires_additional_info', False)
            
            # Add analysis to messages
            state['messages'].append(response)
            
            # Determine next action
            if state['requires_clarification']:
                state['next_action'] = 'clarify'
            elif state['requires_confirmation'] and not state.get('confirmed', False):
                state['next_action'] = 'confirm'
            else:
                state['next_action'] = 'execute'
            
            logger.info(
                "Query analyzed",
                intent=state['intent'],
                confidence=state['confidence'],
                next_action=state['next_action']
            )
            
            return state
            
        except Exception as e:
            logger.error(f"Query analysis failed: {e}")
            state['errors'].append(f"Analysis failed: {str(e)}")
            state['next_action'] = 'error'
            return state
    
    def _build_analysis_prompt(self, user_query: str, context: Dict[str, Any]) -> str:
        """Build the analysis prompt for the LLM"""
        context_str = ""
        if context:
            context_str = f"\n\nConversation Context:\n{json.dumps(context, indent=2)}"
        
        prompt = f"""Analyze the following user query and create an execution plan.

User Query: "{user_query}"
{context_str}

Provide a detailed analysis in JSON format with:
1. Primary intent (create_jira_issue, update_jira_issue, delete_jira_issue, get_jira_issue, search_jira_issues, get_sprint_info, etc.)
2. Confidence score (0.0-1.0)
3. Target agent master (jira, confluence, outlook, pinecone)
4. Sub-agent to use (create, update, delete, sprint, etc.)
5. Extracted parameters
6. Missing parameters that need clarification
7. Step-by-step execution plan
8. Whether confirmation is required
9. Any clarification questions for the user

Return ONLY valid JSON, no other text.

Example output:
{{
  "intent": "create_jira_issue",
  "confidence": 0.95,
  "agent_master": "jira",
  "sub_agent": "create",
  "parameters": {{
    "summary": "Login issue",
    "priority": "High",
    "issue_type": "Bug",
    "project": "PROJ",
    "missing_params": []
  }},
  "execution_plan": [
    {{"step": 1, "action": "validate_parameters", "agent": "reporter"}},
    {{"step": 2, "action": "create_issue", "agent": "jira_create"}},
    {{"step": 3, "action": "format_response", "agent": "templator"}}
  ],
  "requires_confirmation": true,
  "requires_additional_info": false,
  "clarification_needed": null
}}"""

        return prompt
    
    def _parse_llm_response(self, response: str) -> Dict[str, Any]:
        """Parse and validate LLM response"""
        try:
            # Extract JSON from response
            json_match = re.search(r'```json\s*(.*?)\s*```', response, re.DOTALL)
            if json_match:
                json_str = json_match.group(1)
            else:
                json_match = re.search(r'\{.*\}', response, re.DOTALL)
                json_str = json_match.group(0) if json_match else response
            
            plan = json.loads(json_str)
            
            # Validate required fields
            required_fields = ['intent', 'confidence', 'agent_master']
            for field in required_fields:
                if field not in plan:
                    plan[field] = self._get_default_value(field)
            
            return plan
            
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse LLM response: {e}")
            return self._get_fallback_plan()
    
    def _enhance_with_heuristics(
        self,
        plan: Dict[str, Any],
        query: str,
        context: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Apply rule-based heuristics to improve the plan"""
        query_lower = query.lower()
        
        # Detect Jira issue keys
        issue_key_pattern = r'\b[A-Z]+-\d+\b'
        issue_keys = re.findall(issue_key_pattern, query)
        if issue_keys:
            if 'parameters' not in plan:
                plan['parameters'] = {}
            plan['parameters']['issue_key'] = issue_keys[0]
        
        # Detect priority keywords
        priority_map = {
            'urgent': 'Highest',
            'high priority': 'High',
            'asap': 'Highest',
            'critical': 'Highest',
            'low priority': 'Low'
        }
        for keyword, priority in priority_map.items():
            if keyword in query_lower:
                if 'parameters' not in plan:
                    plan['parameters'] = {}
                plan['parameters']['priority'] = priority
                break
        
        # Detect issue types
        issue_type_keywords = {
            'bug': 'Bug',
            'defect': 'Bug',
            'story': 'Story',
            'feature': 'Story',
            'task': 'Task',
            'epic': 'Epic'
        }
        for keyword, issue_type in issue_type_keywords.items():
            if keyword in query_lower:
                if 'parameters' not in plan:
                    plan['parameters'] = {}
                plan['parameters']['issue_type'] = issue_type
                break
        
        # Detect destructive actions
        destructive_actions = ['delete', 'remove', 'close', 'cancel']
        for action in destructive_actions:
            if action in query_lower:
                plan['requires_confirmation'] = True
                break
        
        # Add default project from context
        if context and 'default_project' in context:
            if 'parameters' in plan and 'project' not in plan['parameters']:
                plan['parameters']['project'] = context['default_project']
        
        return plan
    
    def _get_fallback_plan(self) -> Dict[str, Any]:
        """Return a fallback plan when analysis fails"""
        return {
            'intent': 'unknown',
            'confidence': 0.0,
            'agent_master': 'none',
            'sub_agent': 'none',
            'parameters': {},
            'execution_plan': [],
            'requires_confirmation': False,
            'requires_additional_info': True,
            'clarification_needed': "I couldn't understand your request. Could you please rephrase it?"
        }
    
    def _get_default_value(self, field: str) -> Any:
        """Get default value for a field"""
        defaults = {
            'intent': 'unknown',
            'confidence': 0.5,
            'agent_master': 'jira',
            'sub_agent': 'create',
            'parameters': {},
            'execution_plan': [],
            'requires_confirmation': False
        }
        return defaults.get(field, None)