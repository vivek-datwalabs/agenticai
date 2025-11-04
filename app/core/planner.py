"""
Query analyzer and execution planner
Uses LLM to understand user intent and create execution plans
"""
import json
import re
from typing import Dict, Any, List, Optional, Tuple
import structlog
from anthropic import AsyncAnthropic
import os

logger = structlog.get_logger()


class Planner:
    """Analyzes queries and creates execution plans"""
    
    def __init__(self, config_loader):
        self.config_loader = config_loader
        self.llm_provider = os.getenv("LLM_PROVIDER", "anthropic")
        
        if self.llm_provider == "anthropic":
            self.client = AsyncAnthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
            self.model = os.getenv("ANTHROPIC_MODEL", "claude-3-sonnet-20240229")
        else:
            # OpenAI implementation can be added here
            pass
        
        self.system_prompt = config_loader.get_prompt("orchestrator_prompt")
    
    async def analyze_query(
        self,
        user_query: str,
        context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Analyze user query and determine intent
        
        Args:
            user_query: The user's natural language query
            context: Conversation context and history
            
        Returns:
            Analysis results with intent, parameters, and execution plan
        """
        try:
            # Build prompt with context
            analysis_prompt = self._build_analysis_prompt(user_query, context)
            
            # Call LLM
            response = await self._call_llm(analysis_prompt)
            
            # Parse and validate response
            plan = self._parse_llm_response(response)
            
            # Enhance with heuristics
            plan = self._enhance_with_heuristics(plan, user_query, context)
            
            logger.info(
                "Query analyzed",
                intent=plan.get("intent"),
                confidence=plan.get("confidence"),
                agent=plan.get("agent_master")
            )
            
            return plan
            
        except Exception as e:
            logger.error(f"Query analysis failed: {e}")
            return self._get_fallback_plan(user_query)
    
    def _build_analysis_prompt(
        self,
        user_query: str,
        context: Optional[Dict[str, Any]]
    ) -> str:
        """Build the analysis prompt for the LLM"""
        
        context_str = ""
        if context:
            context_str = f"\n\nConversation Context:\n{json.dumps(context, indent=2)}"
        
        prompt = f"""Analyze the following user query and create an execution plan.

User Query: "{user_query}"
{context_str}

Provide a detailed analysis in JSON format with:
1. Primary intent
2. Confidence score (0-1)
3. Target agent master
4. Sub-agent to use
5. Extracted parameters
6. Missing parameters that need clarification
7. Step-by-step execution plan
8. Whether confirmation is required
9. Any clarification questions for the user

Return ONLY valid JSON, no other text."""

        return prompt
    
    async def _call_llm(self, prompt: str) -> str:
        """Call the LLM with the analysis prompt"""
        try:
            if self.llm_provider == "anthropic":
                response = await self.client.messages.create(
                    model=self.model,
                    max_tokens=4096,
                    temperature=0.7,
                    system=self.system_prompt,
                    messages=[
                        {"role": "user", "content": prompt}
                    ]
                )
                return response.content[0].text
            else:
                # OpenAI implementation
                pass
                
        except Exception as e:
            logger.error(f"LLM call failed: {e}")
            raise
    
    def _parse_llm_response(self, response: str) -> Dict[str, Any]:
        """Parse and validate LLM response"""
        try:
            # Extract JSON from response (handle markdown code blocks)
            json_match = re.search(r'```json\s*(.*?)\s*```', response, re.DOTALL)
            if json_match:
                json_str = json_match.group(1)
            else:
                # Try to find JSON object directly
                json_match = re.search(r'\{.*\}', response, re.DOTALL)
                json_str = json_match.group(0) if json_match else response
            
            plan = json.loads(json_str)
            
            # Validate required fields
            required_fields = ['intent', 'confidence', 'agent_master']
            for field in required_fields:
                if field not in plan:
                    logger.warning(f"Missing required field: {field}")
                    plan[field] = self._get_default_value(field)
            
            return plan
            
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse LLM response as JSON: {e}")
            logger.debug(f"Raw response: {response}")
            return self._get_fallback_plan("")
    
    def _enhance_with_heuristics(
        self,
        plan: Dict[str, Any],
        query: str,
        context: Optional[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Apply rule-based heuristics to improve the plan"""
        
        query_lower = query.lower()
        
        # Detect Jira issue keys
        issue_key_pattern = r'\b[A-Z]+-\d+\b'
        issue_keys = re.findall(issue_key_pattern, query)
        if issue_keys and 'parameters' in plan:
            plan['parameters']['issue_keys'] = issue_keys
        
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
            'issue': 'Bug',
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
        
        # Detect actions that require confirmation
        destructive_actions = ['delete', 'remove', 'close', 'cancel']
        for action in destructive_actions:
            if action in query_lower:
                plan['requires_confirmation'] = True
                break
        
        # Add default project if not specified
        if context and 'default_project' in context:
            if 'parameters' in plan and 'project' not in plan['parameters']:
                plan['parameters']['project'] = context['default_project']
        
        return plan
    
    def _get_fallback_plan(self, query: str) -> Dict[str, Any]:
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
    
    def should_ask_for_confirmation(self, plan: Dict[str, Any]) -> Tuple[bool, str]:
        """
        Determine if user confirmation is needed
        
        Returns:
            (needs_confirmation, confirmation_message)
        """
        if not plan.get('requires_confirmation', False):
            return False, ""
        
        intent = plan.get('intent', '')
        params = plan.get('parameters', {})
        
        if 'delete' in intent.lower():
            issue_key = params.get('issue_key', 'this issue')
            return True, f"Are you sure you want to delete {issue_key}? This action cannot be undone."
        
        if 'create' in intent.lower():
            summary = params.get('summary', 'a new issue')
            project = params.get('project', 'the project')
            return True, f"Create a new issue '{summary}' in project {project}?"
        
        if 'update' in intent.lower():
            issue_key = params.get('issue_key', 'this issue')
            return True, f"Proceed with updating {issue_key}?"
        
        return True, "Proceed with this action?"