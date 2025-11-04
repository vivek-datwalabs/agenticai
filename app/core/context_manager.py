"""
Context Manager - Handles short-term and long-term memory
Uses Redis for short-term and PostgreSQL for long-term storage
"""
import json
from typing import Dict, Any, Optional, List
import redis.asyncio as redis
from datetime import datetime, timedelta
import structlog
import os

from app.database.session import AsyncSessionLocal
from app.database.models import Memory, Message, Conversation
from sqlalchemy import select, and_

logger = structlog.get_logger()


class ContextManager:
    """Manages conversation context and memory"""
    
    def __init__(self):
        self.redis_url = os.getenv("REDIS_URL", "redis://default:xIe6dfwja6yjo4c4rYtuJogHw6HHedQL@redis-13118.c301.ap-south-1-1.ec2.redns.redis-cloud.com:13118")
        self.redis_client: Optional[redis.Redis] = None
        self.short_term_ttl = int(os.getenv("SHORT_TERM_MEMORY_TTL", "3600"))
        self.max_context_messages = int(os.getenv("MAX_CONTEXT_MESSAGES", "10"))
    
    async def _get_redis(self) -> redis.Redis:
        """Get or create Redis connection"""
        if self.redis_client is None:
            self.redis_client = redis.from_url(
                self.redis_url,
                encoding="utf-8",
                decode_responses=True
            )
        return self.redis_client
    
    async def get_context(
        self,
        user_id: str,
        conversation_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Get conversation context including history and user preferences
        
        Args:
            user_id: User identifier
            conversation_id: Optional conversation identifier
            
        Returns:
            Context dictionary with history and preferences
        """
        try:
            context = {
                'user_id': user_id,
                'conversation_id': conversation_id,
                'messages': [],
                'preferences': {},
                'facts': {}
            }
            
            # Get short-term context from Redis
            if conversation_id:
                redis_key = f"context:{user_id}:{conversation_id}"
                redis_client = await self._get_redis()
                cached_context = await redis_client.get(redis_key)
                
                if cached_context:
                    context.update(json.loads(cached_context))
                    logger.debug(f"Retrieved cached context for {conversation_id}")
            
            # Get conversation history from DB
            if conversation_id:
                messages = await self._get_conversation_messages(conversation_id)
                context['messages'] = messages[-self.max_context_messages:]
            
            # Get long-term user preferences and facts
            preferences = await self._get_user_memories(user_id, 'preference')
            facts = await self._get_user_memories(user_id, 'fact')
            
            context['preferences'] = preferences
            context['facts'] = facts
            
            # Add default project if user has one
            if 'default_project' in preferences:
                context['default_project'] = preferences['default_project']
            
            return context
            
        except Exception as e:
            logger.error(f"Failed to get context: {e}")
            return {
                'user_id': user_id,
                'conversation_id': conversation_id,
                'messages': [],
                'preferences': {},
                'facts': {}
            }
    
    async def save_context(
        self,
        user_id: str,
        conversation_id: Optional[str],
        context_update: Dict[str, Any]
    ):
        """
        Save context to short-term memory (Redis)
        
        Args:
            user_id: User identifier
            conversation_id: Conversation identifier
            context_update: Context data to save
        """
        try:
            if not conversation_id:
                return
            
            redis_key = f"context:{user_id}:{conversation_id}"
            redis_client = await self._get_redis()
            
            # Get existing context
            existing = await redis_client.get(redis_key)
            if existing:
                context = json.loads(existing)
                context.update(context_update)
            else:
                context = context_update
            
            # Save to Redis with TTL
            await redis_client.setex(
                redis_key,
                self.short_term_ttl,
                json.dumps(context)
            )
            
            logger.debug(f"Saved context for {conversation_id}")
            
        except Exception as e:
            logger.error(f"Failed to save context: {e}")
    
    async def save_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        metadata: Optional[Dict[str, Any]] = None
    ):
        """
        Save a message to the database
        
        Args:
            conversation_id: Conversation identifier
            role: Message role (user, assistant, system)
            content: Message content
            metadata: Additional metadata
        """
        try:
            async with AsyncSessionLocal() as session:
                message = Message(
                    conversation_id=conversation_id,
                    role=role,
                    content=content,
                    metadata=metadata or {}
                )
                session.add(message)
                await session.commit()
                
                logger.debug(f"Saved message to conversation {conversation_id}")
                
        except Exception as e:
            logger.error(f"Failed to save message: {e}")
    
    async def save_user_memory(
        self,
        user_id: str,
        key: str,
        value: Any,
        memory_type: str = 'fact',
        importance: int = 5,
        expires_at: Optional[datetime] = None
    ):
        """
        Save a long-term memory for a user
        
        Args:
            user_id: User identifier
            key: Memory key
            value: Memory value
            memory_type: Type of memory (preference, fact, context)
            importance: Importance score (1-10)
            expires_at: Optional expiration date
        """
        try:
            async with AsyncSessionLocal() as session:
                # Check if memory exists
                stmt = select(Memory).where(
                    and_(Memory.user_id == user_id, Memory.key == key)
                )
                result = await session.execute(stmt)
                existing_memory = result.scalar_one_or_none()
                
                if existing_memory:
                    # Update existing
                    existing_memory.value = value
                    existing_memory.memory_type = memory_type
                    existing_memory.importance = importance
                    existing_memory.expires_at = expires_at
                    existing_memory.updated_at = datetime.utcnow()
                else:
                    # Create new
                    memory = Memory(
                        user_id=user_id,
                        key=key,
                        value=value,
                        memory_type=memory_type,
                        importance=importance,
                        expires_at=expires_at
                    )
                    session.add(memory)
                
                await session.commit()
                logger.debug(f"Saved memory for user {user_id}: {key}")
                
        except Exception as e:
            logger.error(f"Failed to save memory: {e}")
    
    async def _get_conversation_messages(
        self,
        conversation_id: str
    ) -> List[Dict[str, Any]]:
        """Get messages for a conversation"""
        try:
            async with AsyncSessionLocal() as session:
                stmt = (
                    select(Message)
                    .where(Message.conversation_id == conversation_id)
                    .order_by(Message.created_at)
                )
                result = await session.execute(stmt)
                messages = result.scalars().all()
                
                return [
                    {
                        'role': msg.role,
                        'content': msg.content,
                        'metadata': msg.metadata,
                        'created_at': msg.created_at.isoformat()
                    }
                    for msg in messages
                ]
                
        except Exception as e:
            logger.error(f"Failed to get messages: {e}")
            return []
    
    async def _get_user_memories(
        self,
        user_id: str,
        memory_type: str
    ) -> Dict[str, Any]:
        """Get user memories of a specific type"""
        try:
            async with AsyncSessionLocal() as session:
                stmt = (
                    select(Memory)
                    .where(
                        and_(
                            Memory.user_id == user_id,
                            Memory.memory_type == memory_type
                        )
                    )
                    .order_by(Memory.importance.desc())
                )
                result = await session.execute(stmt)
                memories = result.scalars().all()
                
                # Filter out expired memories
                now = datetime.utcnow()
                valid_memories = [
                    m for m in memories
                    if m.expires_at is None or m.expires_at > now
                ]
                
                return {
                    mem.key: mem.value
                    for mem in valid_memories
                }
                
        except Exception as e:
            logger.error(f"Failed to get memories: {e}")
            return {}
    
    async def clear_context(self, user_id: str, conversation_id: str):
        """Clear context from Redis"""
        try:
            redis_key = f"context:{user_id}:{conversation_id}"
            redis_client = await self._get_redis()
            await redis_client.delete(redis_key)
            logger.debug(f"Cleared context for {conversation_id}")
        except Exception as e:
            logger.error(f"Failed to clear context: {e}")
    
    async def close(self):
        """Close Redis connection"""
        if self.redis_client:
            await self.redis_client.close()