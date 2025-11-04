# scripts/init_db.py
"""Initialize database with tables and seed data"""
import asyncio
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database.session import init_db
from app.database.models import User, Config
from app.database.session import AsyncSessionLocal
import structlog

logger = structlog.get_logger()

async def create_tables():
    """Create all database tables"""
    await init_db()
    logger.info("Database tables created")

async def seed_data():
    """Seed initial data"""
    async with AsyncSessionLocal() as session:
        # Create default and test users
        users = [
            User(
                id="default-user-001",
                email="admin@example.com",
                name="Admin User",
                is_active=True
            ),
            User(
                id="test-user",
                email="test@example.com", 
                name="Test User",
                is_active=True
            )
        ]
        for user in users:
            session.add(user)
        
        # Create default configs
        config = Config(
            key="system.version",
            value={"version": "1.0.0"},
            description="System version",
            config_type="system"
        )
        session.add(config)
        
        await session.commit()
        logger.info("Seed data created")

async def main():
    logger.info("Starting database initialization...")
    await create_tables()
    await seed_data()
    logger.info("Database initialization complete!")

if __name__ == "__main__":
    asyncio.run(main())
