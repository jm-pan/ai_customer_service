from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id, get_db
from app.models.user import User
from app.schemas.admin import AdminDashboardResponse, AdminSessionDetailResponse, AdminSessionListResponse
from app.services.admin_service import AdminService

router = APIRouter()


def require_admin_user_id(
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> int:
    """校验当前用户是否允许访问管理后台。

    参数:
        user_id: 已通过登录态解析出的当前用户 ID。
        db: 数据库会话，用于读取用户角色。

    返回:
        通过管理权限校验的用户 ID。

    异常:
        HTTPException: 当前用户不是管理员角色时抛出。
    """
    user = db.get(User, user_id)
    if user is None or user.status != "active" or user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="当前账号没有管理后台权限")
    return user_id


@router.get("/dashboard", response_model=AdminDashboardResponse)
async def get_dashboard(
    _: int = Depends(require_admin_user_id),
    db: Session = Depends(get_db),
) -> AdminDashboardResponse:
    """获取管理后台概览数据。

    参数:
        _: 已通过校验的管理员用户 ID，占位用于触发权限依赖。
        db: 数据库会话。

    返回:
        管理后台概览数据。
    """
    return AdminService(db).build_dashboard()


@router.get("/sessions", response_model=AdminSessionListResponse)
async def list_all_sessions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    _: int = Depends(require_admin_user_id),
    db: Session = Depends(get_db),
) -> AdminSessionListResponse:
    """分页查询全量会话记录。

    参数:
        page: 页码。
        page_size: 每页条数。
        _: 已通过校验的管理员用户 ID，占位用于触发权限依赖。
        db: 数据库会话。

    返回:
        全量会话分页列表。
    """
    return AdminService(db).list_sessions(page=page, page_size=page_size)


@router.get("/sessions/{session_id}", response_model=AdminSessionDetailResponse)
async def get_admin_session_detail(
    session_id: int,
    _: int = Depends(require_admin_user_id),
    db: Session = Depends(get_db),
) -> AdminSessionDetailResponse:
    """查询任意用户会话详情。

    参数:
        session_id: 会话 ID。
        _: 已通过校验的管理员用户 ID，占位用于触发权限依赖。
        db: 数据库会话。

    返回:
        管理后台会话详情。
    """
    detail = AdminService(db).get_session_detail(session_id)
    if detail is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    return detail
