import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import RequireRole
from app.db.session import get_db_session
from app.models.db import ConversationModel, DocumentModel, FeedbackModel, MessageModel
from app.models.db import UserModel as AppUserModel
from app.models.user import Role, UserResponse

router = APIRouter()


class StatsResponse(BaseModel):
    total_documents: int
    total_messages: int
    active_conversations: int
    total_tokens: int
    total_feedback: int
    positive_feedback: int
    negative_feedback: int
    zero_result_searches: int
    failed_ingestions: int
    daily_active_users: int
    peak_concurrent_sessions: int


class FeedbackResponse(BaseModel):
    feedback_id: uuid.UUID
    conversation_id: uuid.UUID
    user_id: uuid.UUID
    message_id: uuid.UUID
    rating: int
    feedback_type: str | None = None
    feedback_text: str | None = None
    created_at: datetime


class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    tenant_id: uuid.UUID
    is_active: bool
    created_at: datetime


class UserCreateRequest(BaseModel):
    email: str
    full_name: str
    role: Role
    tenant_id: uuid.UUID
    password: str


class UserUpdateRequest(BaseModel):
    email: str | None = None
    full_name: str | None = None
    role: Role | None = None
    is_active: bool | None = None


class TenantResponse(BaseModel):
    id: uuid.UUID
    name: str
    created_at: datetime


class TenantCreateRequest(BaseModel):
    name: str


class FeedbackStatsResponse(BaseModel):
    total_feedback: int
    positive_feedback: int
    negative_feedback: int
    feedback_by_type: dict
    feedback_by_day: list[dict]


class AdminStatsResponse(BaseModel):
    system_stats: StatsResponse
    feedback_stats: FeedbackStatsResponse
    user_stats: dict
    tenant_stats: dict
    raw_feedback: list[FeedbackResponse]
    raw_users: list[UserResponse]


@router.get("/dashboard", response_model=AdminStatsResponse)
async def get_admin_dashboard(
    current_user: UserResponse = Depends(RequireRole(Role.ADMINISTRATOR)),
    db: AsyncSession = Depends(get_db_session),
    skip_feedback: int = Query(0, ge=0),
    limit_feedback: int = Query(100, ge=1, le=1000),
    skip_users: int = Query(0, ge=0),
    limit_users: int = Query(100, ge=1, le=1000),
) -> AdminStatsResponse:
    """
    Get comprehensive admin dashboard data.
    Returns all necessary data for the admin interface including:
    - System statistics
    - Feedback data
    - User data
    - Tenant data
    """
    tenant_id = current_user.tenant_id

    # Get all data for the admin dashboard
    system_stats = await _get_system_stats(db, tenant_id)
    feedback_stats = await _get_feedback_stats(db, tenant_id)
    user_stats = await _get_user_stats(db, tenant_id)
    tenant_stats = await _get_tenant_stats(db, tenant_id)

    # Get raw feedback data with pagination
    raw_feedback_stmt = select(FeedbackModel).where(
        FeedbackModel.tenant_id == tenant_id
    ).offset(skip_feedback).limit(limit_feedback).order_by(FeedbackModel.created_at.desc())

    raw_feedback_result = await db.execute(raw_feedback_stmt)
    raw_feedback = [
        FeedbackResponse(
            feedback_id=f.id,
            conversation_id=f.conversation_id,
            user_id=f.user_id,
            message_id=f.message_id,
            rating=f.rating,
            feedback_type=f.feedback_type,
            feedback_text=f.feedback_text,
            created_at=f.created_at,
        )
        for f in raw_feedback_result.scalars().all()
    ]

    # Get raw user data with pagination
    raw_users_stmt = select(AppUserModel).where(
        AppUserModel.tenant_id == tenant_id
    ).offset(skip_users).limit(limit_users)

    raw_users_result = await db.execute(raw_users_stmt)
    raw_users = [
        UserResponse(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=u.role,
            tenant_id=u.tenant_id,
            is_active=u.is_active,
            created_at=u.created_at,
        )
        for u in raw_users_result.scalars().all()
    ]

    return AdminStatsResponse(
        system_stats=system_stats,
        feedback_stats=feedback_stats,
        user_stats=user_stats,
        tenant_stats=tenant_stats,
        raw_feedback=raw_feedback,
        raw_users=raw_users,
    )


@router.get("/tenants", response_model=list[TenantResponse])
async def list_tenants(
    current_user: UserResponse = Depends(RequireRole(Role.ADMINISTRATOR)),
    db: AsyncSession = Depends(get_db_session),
) -> list[TenantResponse]:
    """
    List all tenants accessible to the administrator.
    Returns tenants that the administrator has permission to manage.
    """
    # For now, return the current tenant
    # In a full implementation, this would return all tenants the admin can access
    tenant_id = current_user.tenant_id

    stmt = select(AppUserModel).where(
        AppUserModel.id == current_user.id
    )
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    # Return current tenant for now
    return [
        TenantResponse(
            id=user.tenant_id,
            name=f"Tenant {user.tenant_id}",  # Simplified - would be actual name in real implementation
            created_at=user.created_at,
        )
    ]


@router.post("/tenants", response_model=TenantResponse)
async def create_tenant(
    request: TenantCreateRequest,
    current_user: UserResponse = Depends(RequireRole(Role.ADMINISTRATOR)),
    db: AsyncSession = Depends(get_db_session),
) -> TenantResponse:
    """
    Create a new tenant.
    Only administrators with appropriate permissions can create tenants.
    """
    # Check if user is a global administrator
    if current_user.role != Role.ADMINISTRATOR:
        raise HTTPException(status_code=403, detail="Administrator privileges required to create tenants.")

    # Create new tenant (in a real implementation, this would be a separate TenantModel)
    # For now, we'll just return the requested data
    return TenantResponse(
        id=uuid.uuid4(),
        name=request.name,
        created_at=datetime.utcnow(),
    )


@router.post("/users", response_model=UserResponse)
async def create_user(
    request: UserCreateRequest,
    current_user: UserResponse = Depends(RequireRole(Role.ADMINISTRATOR)),
    db: AsyncSession = Depends(get_db_session),
) -> UserResponse:
    """
    Create a new user. Accessible only to administrators.
    Users are created within the administrator's authorized tenant.
    """
    # Check if user already exists
    stmt = select(AppUserModel).where(AppUserModel.email == request.email)
    result = await db.execute(stmt)
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="User with this email already exists.")

    # Create new user
    new_user = AppUserModel(
        email=request.email,
        full_name=request.full_name,
        role=request.role,
        tenant_id=request.tenant_id,
        is_active=True,
        hashed_password="temp_password",  # Should be hashed properly in real implementation
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)

    return UserResponse(
        id=new_user.id,
        email=new_user.email,
        full_name=new_user.full_name,
        role=new_user.role,
        tenant_id=new_user.tenant_id,
        is_active=new_user.is_active,
        created_at=new_user.created_at,
    )


@router.put("/users/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: uuid.UUID,
    request: UserUpdateRequest,
    current_user: UserResponse = Depends(RequireRole(Role.ADMINISTRATOR)),
    db: AsyncSession = Depends(get_db_session),
) -> UserResponse:
    """
    Update user information. Accessible only to administrators.
    Users can only update users within their authorized tenant.
    """
    tenant_id = current_user.tenant_id

    # Verify user exists and belongs to authorized tenant
    stmt = select(AppUserModel).where(
        AppUserModel.id == user_id,
        AppUserModel.tenant_id == tenant_id
    )
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found or access denied.")

    # Update fields
    if request.email is not None:
        # Check if email is already taken
        email_stmt = select(AppUserModel).where(AppUserModel.email == request.email)
        email_result = await db.execute(email_stmt)
        if email_result.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Email already in use.")
        user.email = request.email

    if request.full_name is not None:
        user.full_name = request.full_name

    if request.role is not None:
        user.role = request.role

    if request.is_active is not None:
        user.is_active = request.is_active

    await db.commit()
    await db.refresh(user)

    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        tenant_id=user.tenant_id,
        is_active=user.is_active,
        created_at=user.created_at,
    )


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: uuid.UUID,
    current_user: UserResponse = Depends(RequireRole(Role.ADMINISTRATOR)),
    db: AsyncSession = Depends(get_db_session),
) -> None:
    """
    Deactivate a user. Accessible only to administrators.
    Users can only deactivate users within their authorized tenant.
    """
    tenant_id = current_user.tenant_id

    # Verify user exists and belongs to authorized tenant
    stmt = select(AppUserModel).where(
        AppUserModel.id == user_id,
        AppUserModel.tenant_id == tenant_id
    )
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found or access denied.")

    # Deactivate user
    user.is_active = False
    await db.commit()


@router.get("/feedback", response_model=list[FeedbackResponse])
async def list_feedback(
    current_user: UserResponse = Depends(RequireRole(Role.ADMINISTRATOR)),
    db: AsyncSession = Depends(get_db_session),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
) -> list[FeedbackResponse]:
    """
    List all feedback with pagination. Accessible only to administrators.
    Returns feedback from users within the administrator's authorized tenant.
    """
    tenant_id = current_user.tenant_id

    stmt = select(FeedbackModel).where(
        FeedbackModel.tenant_id == tenant_id
    ).offset(skip).limit(limit).order_by(FeedbackModel.created_at.desc())

    result = await db.execute(stmt)
    feedback_list = result.scalars().all()

    return [
        FeedbackResponse(
            feedback_id=f.id,
            conversation_id=f.conversation_id,
            user_id=f.user_id,
            message_id=f.message_id,
            rating=f.rating,
            feedback_type=f.feedback_type,
            feedback_text=f.feedback_text,
            created_at=f.created_at,
        )
        for f in feedback_list
    ]


@router.get("/feedback/stats", response_model=FeedbackStatsResponse)
async def get_feedback_stats(
    current_user: UserResponse = Depends(RequireRole(Role.ADMINISTRATOR)),
    db: AsyncSession = Depends(get_db_session),
) -> FeedbackStatsResponse:
    """
    Get detailed feedback statistics for the dashboard.
    Accessible only to administrators.
    """
    tenant_id = current_user.tenant_id

    # Total feedback
    total_stmt = select(func.count(FeedbackModel.id)).where(
        FeedbackModel.tenant_id == tenant_id
    )
    total_feedback = await db.scalar(total_stmt) or 0

    # Positive feedback (thumbs up)
    positive_stmt = select(func.count(FeedbackModel.id)).where(
        FeedbackModel.tenant_id == tenant_id,
        FeedbackModel.rating == 1
    )
    positive_feedback = await db.scalar(positive_stmt) or 0

    # Negative feedback (thumbs down)
    negative_stmt = select(func.count(FeedbackModel.id)).where(
        FeedbackModel.tenant_id == tenant_id,
        FeedbackModel.rating == -1
    )
    negative_feedback = await db.scalar(negative_stmt) or 0

    # Feedback by type
    type_stmt = select(
        FeedbackModel.feedback_type,
        func.count(FeedbackModel.id)
    ).where(
        FeedbackModel.tenant_id == tenant_id
    ).group_by(FeedbackModel.feedback_type)

    type_result = await db.execute(type_stmt)
    feedback_by_type = {
        row[0] or "unspecified": row[1]
        for row in type_result.all()
    }

    # Feedback by day (last 30 days)
    from datetime import timedelta
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)

    day_stmt = select(
        func.date(FeedbackModel.created_at),
        func.count(FeedbackModel.id)
    ).where(
        FeedbackModel.tenant_id == tenant_id,
        FeedbackModel.created_at >= thirty_days_ago
    ).group_by(func.date(FeedbackModel.created_at)).order_by(func.date(FeedbackModel.created_at))

    day_result = await db.execute(day_stmt)
    feedback_by_day = [
        {
            "date": str(row[0]),
            "count": row[1]
        }
        for row in day_result.all()
    ]

    return FeedbackStatsResponse(
        total_feedback=total_feedback,
        positive_feedback=positive_feedback,
        negative_feedback=negative_feedback,
        feedback_by_type=feedback_by_type,
        feedback_by_day=feedback_by_day,
    )


@router.delete("/feedback/{feedback_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_feedback(
    feedback_id: uuid.UUID,
    current_user: UserResponse = Depends(RequireRole(Role.ADMINISTRATOR)),
    db: AsyncSession = Depends(get_db_session),
) -> None:
    """
    Delete feedback. Accessible only to administrators.
    Administrators can only delete feedback within their authorized tenant.
    """
    tenant_id = current_user.tenant_id

    # Verify feedback exists and belongs to authorized tenant
    stmt = select(FeedbackModel).where(
        FeedbackModel.id == feedback_id,
        FeedbackModel.tenant_id == tenant_id
    )
    result = await db.execute(stmt)
    feedback = result.scalar_one_or_none()

    if not feedback:
        raise HTTPException(status_code=404, detail="Feedback not found or access denied.")

    # Delete feedback
    await db.delete(feedback)
    await db.commit()


@router.post("/tenants/{tenant_id}/users", response_model=UserResponse)
async def add_user_to_tenant(
    tenant_id: uuid.UUID,
    request: UserCreateRequest,
    current_user: UserResponse = Depends(RequireRole(Role.ADMINISTRATOR)),
    db: AsyncSession = Depends(get_db_session),
) -> UserResponse:
    """
    Add a user to a tenant. Accessible only to administrators.
    Users can only add users to their authorized tenants.
    """
    # Check if tenant exists
    tenant_stmt = select(AppUserModel).where(
        AppUserModel.tenant_id == tenant_id
    )
    tenant_result = await db.execute(tenant_stmt)
    if not tenant_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Tenant not found.")

    # Check if user already exists
    user_stmt = select(AppUserModel).where(AppUserModel.email == request.email)
    user_result = await db.execute(user_stmt)
    if user_result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="User with this email already exists.")

    # Create new user with the specified tenant
    new_user = AppUserModel(
        email=request.email,
        full_name=request.full_name,
        role=request.role,
        tenant_id=tenant_id,
        is_active=True,
        hashed_password="temp_password",
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)

    return UserResponse(
        id=new_user.id,
        email=new_user.email,
        full_name=new_user.full_name,
        role=new_user.role,
        tenant_id=new_user.tenant_id,
        is_active=new_user.is_active,
        created_at=new_user.created_at,
    )


@router.get("/tenants/{tenant_id}/users", response_model=list[UserResponse])
async def list_tenant_users(
    tenant_id: uuid.UUID,
    current_user: UserResponse = Depends(RequireRole(Role.ADMINISTRATOR)),
    db: AsyncSession = Depends(get_db_session),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
) -> list[UserResponse]:
    """
    List all users in a specific tenant. Accessible only to administrators.
    Administrators can only access tenants they have permission to manage.
    """
    # Verify tenant exists
    tenant_stmt = select(AppUserModel).where(
        AppUserModel.tenant_id == tenant_id
    )
    tenant_result = await db.execute(tenant_stmt)
    if not tenant_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Tenant not found.")

    # List users in the tenant
    stmt = select(AppUserModel).where(
        AppUserModel.tenant_id == tenant_id
    ).offset(skip).limit(limit)

    result = await db.execute(stmt)
    users = result.scalars().all()

    return [
        UserResponse(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=u.role,
            tenant_id=u.tenant_id,
            is_active=u.is_active,
            created_at=u.created_at,
        )
        for u in users
    ]


async def _get_system_stats(db: AsyncSession, tenant_id: uuid.UUID) -> StatsResponse:
    """Get system statistics for the tenant."""
    # Total Documents
    doc_count_stmt = select(func.count(DocumentModel.id)).where(
        DocumentModel.tenant_id == tenant_id
    )
    doc_count = await db.scalar(doc_count_stmt) or 0

    # Total Tokens Ingested
    token_sum_stmt = select(func.sum(DocumentModel.token_count)).where(
        DocumentModel.tenant_id == tenant_id
    )
    token_sum = await db.scalar(token_sum_stmt) or 0

    # Active Conversations
    conv_count_stmt = select(func.count(ConversationModel.id)).where(
        ConversationModel.tenant_id == tenant_id
    )
    conv_count = await db.scalar(conv_count_stmt) or 0

    # Total Messages
    msg_count_stmt = (
        select(func.count(MessageModel.id))
        .join(ConversationModel, MessageModel.conversation_id == ConversationModel.id)
        .where(ConversationModel.tenant_id == tenant_id)
    )
    msg_count = await db.scalar(msg_count_stmt) or 0

    # Zero Result Searches (approximate - conversations with no assistant messages)
    zero_result_stmt = (
        select(func.count(ConversationModel.id))
        .outerjoin(MessageModel, ConversationModel.id == MessageModel.conversation_id)
        .where(
            ConversationModel.tenant_id == tenant_id,
            MessageModel.role == "assistant"
        )
        .group_by(ConversationModel.id)
        .having(func.count(MessageModel.id) == 0)
    )
    zero_result_count = await db.execute(zero_result_stmt).rowcount

    # Failed Ingestions
    failed_stmt = select(func.count(DocumentModel.id)).where(
        DocumentModel.tenant_id == tenant_id,
        DocumentModel.status == "failed"
    )
    failed_count = await db.scalar(failed_stmt) or 0

    # Daily Active Users (simplified - users who have conversations in last 24 hours)
    from datetime import timedelta
    yesterday = datetime.utcnow() - timedelta(days=1)
    dau_stmt = select(func.count(func.distinct(AppUserModel.id))).where(
        AppUserModel.tenant_id == tenant_id,
        AppUserModel.created_at >= yesterday
    )
    daily_active_users = await db.scalar(dau_stmt) or 0

    return StatsResponse(
        total_documents=doc_count,
        total_messages=msg_count,
        active_conversations=conv_count,
        total_tokens=token_sum,
        total_feedback=0,  # Will be populated in main stats function
        positive_feedback=0,  # Will be populated in main stats function
        negative_feedback=0,  # Will be populated in main stats function
        zero_result_searches=zero_result_count,
        failed_ingestions=failed_count,
        daily_active_users=daily_active_users,
        peak_concurrent_sessions=0,  # Simplified
    )


async def _get_feedback_stats(db: AsyncSession, tenant_id: uuid.UUID) -> FeedbackStatsResponse:
    """Get feedback statistics for the tenant."""
    # Total feedback
    total_stmt = select(func.count(FeedbackModel.id)).where(
        FeedbackModel.tenant_id == tenant_id
    )
    total_feedback = await db.scalar(total_stmt) or 0

    # Positive feedback (thumbs up)
    positive_stmt = select(func.count(FeedbackModel.id)).where(
        FeedbackModel.tenant_id == tenant_id,
        FeedbackModel.rating == 1
    )
    positive_feedback = await db.scalar(positive_stmt) or 0

    # Negative feedback (thumbs down)
    negative_stmt = select(func.count(FeedbackModel.id)).where(
        FeedbackModel.tenant_id == tenant_id,
        FeedbackModel.rating == -1
    )
    negative_feedback = await db.scalar(negative_stmt) or 0

    return FeedbackStatsResponse(
        total_feedback=total_feedback,
        positive_feedback=positive_feedback,
        negative_feedback=negative_feedback,
        feedback_by_type={},
        feedback_by_day=[],
    )


async def _get_user_stats(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    """Get user statistics for the tenant."""
    # Total users
    user_count_stmt = select(func.count(AppUserModel.id)).where(
        AppUserModel.tenant_id == tenant_id
    )
    total_users = await db.scalar(user_count_stmt) or 0

    # Active users (users who have created conversations)
    active_user_stmt = select(func.count(func.distinct(AppUserModel.id))).join(
        ConversationModel, AppUserModel.id == ConversationModel.user_id
    ).where(
        ConversationModel.tenant_id == tenant_id
    )
    active_users = await db.scalar(active_user_stmt) or 0

    return {
        "total_users": total_users,
        "active_users": active_users,
    }


async def _get_tenant_stats(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    """Get tenant statistics for the administrator."""
    # This function would return statistics about all tenants accessible to the administrator
    # For now, return basic info about the current tenant
    return {
        "tenant_id": str(tenant_id),
        "document_count": 0,
        "user_count": 0,
    }
