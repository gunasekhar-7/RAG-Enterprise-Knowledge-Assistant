#!/usr/bin/env python
"""
Development-only seed script for demo users.

Creates a demo tenant with three users:
- admin@example.com (Administrator)
- manager@example.com (Manager)  
- employee@example.com (Employee)

All with password: password123

Safe to run multiple times - uses ON CONFLICT DO NOTHING logic.
Only runs in development environment (ENVIRONMENT != production).
"""
import asyncio
import os
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import get_password_hash
from app.db.session import async_sessionmaker, engine
from app.models.db import UserModel
from app.models.user import Role


async def seed_users():
    """Seed demo users idempotently."""
    # Safety check - only run in development
    if settings.ENVIRONMENT == "production":
        print("❌ Refusing to seed in production environment")
        return

    async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with async_session() as session:
        # Create a common tenant
        tenant_id = uuid.UUID("00000000-0000-0000-0000-000000000001")
        
        users_to_create = [
            {
                "email": "admin@example.com",
                "full_name": "Administrator",
                "hashed_password": get_password_hash("password123"),
                "role": Role.ADMINISTRATOR,
                "tenant_id": tenant_id,
            },
            {
                "email": "manager@example.com",
                "full_name": "Manager User",
                "hashed_password": get_password_hash("password123"),
                "role": Role.MANAGER,
                "tenant_id": tenant_id,
            },
            {
                "email": "employee@example.com",
                "full_name": "Employee User",
                "hashed_password": get_password_hash("password123"),
                "role": Role.EMPLOYEE,
                "tenant_id": tenant_id,
            },
        ]

        seeded_count = 0
        for user_data in users_to_create:
            # Use upsert to make idempotent
            stmt = insert(UserModel).values(
                id=uuid.uuid4(),
                **user_data
            ).on_conflict_do_nothing(index_elements=["email"])
            
            result = await session.execute(stmt)
            if result.rowcount > 0:
                seeded_count += 1

        await session.commit()
        
        if seeded_count > 0:
            print(f"[OK] Successfully seeded {seeded_count} demo users.")
        else:
            print("[INFO] Demo users already exist, skipping.")


if __name__ == "__main__":
    # Load environment from .env file
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent.parent / ".env")
    
    asyncio.run(seed_users())
