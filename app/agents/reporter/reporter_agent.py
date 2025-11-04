"""
Reporter Agent - Validates results and ensures data consistency
"""
from typing import Dict, Any, List
import structlog

logger = structlog.get_logger()


class ReporterAgent:
    """
    Validates execution results and ensures data consistency
    Acts as a quality control layer before returning results to users
    """
    
    def __init__(self, config_loader):
        self.config_loader = config_loader
        self.config = config_loader.get('reporter', {})
        self.validation_enabled = self.config.get('validation_enabled', True)
        self.critical_fields = self.config.get('critical_fields', [])
        
    async def validate_result(
        self,
        result: Dict[str, Any],
        plan: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Validate execution result
        
        Args:
            result: Execution result from agent
            plan: Original execution plan
            
        Returns:
            Validation report
        """
        if not self.validation_enabled:
            return {
                'validated': True,
                'warnings': [],
                'errors': []
            }
        
        validation_report = {
            'validated': True,
            'warnings': [],
            'errors': [],
            'completeness_score': 1.0
        }
        
        try:
            # Check if execution was successful
            if not result.get('success', False):
                validation_report['validated'] = False
                validation_report['errors'].append("Execution failed")
                return validation_report
            
            # Validate data completeness
            data = result.get('data', {})
            intent = plan.get('intent', '')
            
            # Check for missing critical fields based on intent
            if 'create' in intent.lower():
                missing_fields = self._check_create_result(data)
                if missing_fields:
                    validation_report['warnings'].extend([
                        f"Missing field in result: {field}" for field in missing_fields
                    ])
            
            elif 'update' in intent.lower():
                if not data.get('issue_key'):
                    validation_report['errors'].append("Missing issue_key in update result")
                    validation_report['validated'] = False
            
            elif 'delete' in intent.lower():
                if not data.get('deleted'):
                    validation_report['warnings'].append("Delete confirmation not found in result")
            
            # Calculate completeness score
            expected_fields = self._get_expected_fields(intent)
            if expected_fields:
                present_fields = sum(1 for field in expected_fields if field in data)
                validation_report['completeness_score'] = present_fields / len(expected_fields)
            
            # Check for data consistency
            consistency_issues = self._check_data_consistency(data, plan)
            if consistency_issues:
                validation_report['warnings'].extend(consistency_issues)
            
            logger.info(
                "Validation complete",
                validated=validation_report['validated'],
                completeness=validation_report['completeness_score'],
                warnings_count=len(validation_report['warnings'])
            )
            
            return validation_report
            
        except Exception as e:
            logger.error(f"Validation failed: {e}")
            return {
                'validated': False,
                'warnings': [],
                'errors': [f"Validation error: {str(e)}"],
                'completeness_score': 0.0
            }
    
    def _check_create_result(self, data: Dict[str, Any]) -> List[str]:
        """Check if create result has all expected fields"""
        expected = ['issue_key', 'summary', 'status', 'url']
        missing = [field for field in expected if field not in data]
        return missing
    
    def _get_expected_fields(self, intent: str) -> List[str]:
        """Get expected fields based on intent"""
        field_map = {
            'create': ['issue_key', 'summary', 'status', 'url', 'created'],
            'update': ['issue_key', 'summary', 'status', 'updated'],
            'delete': ['issue_key', 'deleted'],
            'sprint': ['sprint_id', 'sprint_name', 'state']
        }
        
        for key, fields in field_map.items():
            if key in intent.lower():
                return fields
        
        return []
    
    def _check_data_consistency(
        self,
        data: Dict[str, Any],
        plan: Dict[str, Any]
    ) -> List[str]:
        """Check for data consistency issues"""
        issues = []
        
        # Example: If user requested high priority but result shows different
        parameters = plan.get('parameters', {})
        
        if 'priority' in parameters and 'priority' in data:
            requested_priority = parameters['priority']
            result_priority = data.get('priority')
            if requested_priority != result_priority:
                issues.append(
                    f"Priority mismatch: requested '{requested_priority}', "
                    f"got '{result_priority}'"
                )
        
        # Check if issue_type matches
        if 'issue_type' in parameters and 'issue_type' in data:
            requested_type = parameters['issue_type']
            result_type = data.get('issue_type')
            if requested_type != result_type:
                issues.append(
                    f"Issue type mismatch: requested '{requested_type}', "
                    f"got '{result_type}'"
                )
        
        return issues
    
    async def generate_confirmation_prompt(
        self,
        plan: Dict[str, Any]
    ) -> str:
        """
        Generate a user-friendly confirmation prompt
        
        Args:
            plan: Execution plan
            
        Returns:
            Confirmation message
        """
        intent = plan.get('intent', '')
        params = plan.get('parameters', {})
        
        if 'create' in intent.lower():
            summary = params.get('summary', 'a new issue')
            project = params.get('project', 'the project')
            issue_type = params.get('issue_type', 'Task')
            
            return (
                f"I'm about to create a {issue_type} in project {project}:\n\n"
                f"Summary: {summary}\n"
                f"Priority: {params.get('priority', 'Medium')}\n\n"
                f"Shall I proceed?"
            )
        
        elif 'update' in intent.lower():
            issue_key = params.get('issue_key', 'the issue')
            fields_to_update = [k for k in params.keys() if k != 'issue_key']
            
            return (
                f"I'm about to update {issue_key}:\n\n"
                f"Fields to update: {', '.join(fields_to_update)}\n\n"
                f"Shall I proceed?"
            )
        
        elif 'delete' in intent.lower():
            issue_key = params.get('issue_key', 'this issue')
            
            return (
                f"⚠️ Warning: You're about to delete {issue_key}.\n"
                f"This action cannot be undone.\n\n"
                f"Are you absolutely sure?"
            )
        
        return "Proceed with this action?"