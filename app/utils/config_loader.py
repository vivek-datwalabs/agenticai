"""
Dynamic configuration loader with hot-reload capability
"""
import os
import yaml
import json
from typing import Dict, Any, Optional
from pathlib import Path
import asyncio
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileModifiedEvent
import structlog

logger = structlog.get_logger()


class ConfigFileHandler(FileSystemEventHandler):
    """Handles file system events for config files"""
    
    def __init__(self, config_loader: 'ConfigLoader'):
        self.config_loader = config_loader
        self.debounce_timers: Dict[str, asyncio.Task] = {}
    
    def on_modified(self, event: FileModifiedEvent):
        if event.is_directory:
            return
        
        file_path = event.src_path
        if file_path.endswith(('.yaml', '.yml', '.json')):
            logger.info(f"Config file modified: {file_path}")
            
            # Debounce reload (wait 1 second for multiple changes)
            if file_path in self.debounce_timers:
                self.debounce_timers[file_path].cancel()
            
            loop = asyncio.get_event_loop()
            self.debounce_timers[file_path] = loop.create_task(
                self._debounced_reload(file_path)
            )
    
    async def _debounced_reload(self, file_path: str):
        await asyncio.sleep(1)
        await self.config_loader.reload_config(file_path)


class ConfigLoader:
    """Manages loading and hot-reloading of configuration files"""
    
    def __init__(self, config_dir: str = "app/config"):
        self.config_dir = Path(config_dir)
        self.configs: Dict[str, Any] = {}
        self.observer: Optional[Observer] = None
        self._lock = asyncio.Lock()
        
    async def load_all_configs(self):
        """Load all configuration files"""
        async with self._lock:
            # Load main settings
            self.configs['settings'] = await self._load_yaml(
                self.config_dir / 'settings.yaml'
            )
            
            # Load agent configs
            agent_configs = {}
            agents_dir = self.config_dir / 'agents'
            if agents_dir.exists():
                for config_file in agents_dir.glob('*.yaml'):
                    agent_name = config_file.stem
                    agent_configs[agent_name] = await self._load_yaml(config_file)
            self.configs['agents'] = agent_configs
            
            # Load prompts
            prompts = {}
            prompts_dir = self.config_dir / 'prompts'
            if prompts_dir.exists():
                for prompt_file in prompts_dir.glob('*.yaml'):
                    prompt_name = prompt_file.stem
                    prompts[prompt_name] = await self._load_yaml(prompt_file)
            self.configs['prompts'] = prompts
            
            logger.info("All configurations loaded successfully")
            
    async def reload_config(self, file_path: str):
        """Reload a specific configuration file"""
        async with self._lock:
            try:
                file_path = Path(file_path)
                config_data = await self._load_yaml(file_path)
                
                # Update the appropriate config section
                if 'agents' in str(file_path):
                    agent_name = file_path.stem
                    self.configs['agents'][agent_name] = config_data
                    logger.info(f"Reloaded agent config: {agent_name}")
                    
                elif 'prompts' in str(file_path):
                    prompt_name = file_path.stem
                    self.configs['prompts'][prompt_name] = config_data
                    logger.info(f"Reloaded prompt: {prompt_name}")
                    
                elif file_path.name == 'settings.yaml':
                    self.configs['settings'] = config_data
                    logger.info("Reloaded main settings")
                    
            except Exception as e:
                logger.error(f"Failed to reload config {file_path}: {e}")
    
    async def _load_yaml(self, file_path: Path) -> Dict[str, Any]:
        """Load a YAML file"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return yaml.safe_load(f)
        except Exception as e:
            logger.error(f"Error loading YAML {file_path}: {e}")
            return {}
    
    async def _load_json(self, file_path: Path) -> Dict[str, Any]:
        """Load a JSON file"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Error loading JSON {file_path}: {e}")
            return {}
    
    def get(self, key: str, default: Any = None) -> Any:
        """Get a configuration value by key"""
        keys = key.split('.')
        value = self.configs
        
        for k in keys:
            if isinstance(value, dict):
                value = value.get(k)
                if value is None:
                    return default
            else:
                return default
                
        return value
    
    def get_agent_config(self, agent_name: str) -> Dict[str, Any]:
        """Get configuration for a specific agent"""
        return self.configs.get('agents', {}).get(agent_name, {})
    
    def get_prompt(self, prompt_name: str) -> str:
        """Get a system prompt"""
        prompt_data = self.configs.get('prompts', {}).get(prompt_name, {})
        return prompt_data.get('system_prompt', '')
    
    def start_watching(self):
        """Start watching config files for changes"""
        if self.observer is None:
            self.observer = Observer()
            handler = ConfigFileHandler(self)
            self.observer.schedule(handler, str(self.config_dir), recursive=True)
            self.observer.start()
            logger.info("Config file watcher started")
    
    def stop_watching(self):
        """Stop watching config files"""
        if self.observer:
            self.observer.stop()
            self.observer.join()
            logger.info("Config file watcher stopped")