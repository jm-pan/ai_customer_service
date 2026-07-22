from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id, get_db
from app.schemas.knowledge import KnowledgeDocumentListItem, KnowledgeDocumentListResponse, KnowledgeMetadataPreviewResponse
from app.services.knowledge_metadata_service import KnowledgeMetadataService
from app.services.knowledge_service import KnowledgeService

router = APIRouter()


@router.get("")
async def list_knowledge(
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> KnowledgeDocumentListResponse:
    """查询知识文档列表。

    说明:
        返回当前有效的知识文档列表，供前端展示和后续删除操作使用。
    """
    _ = user_id
    service = KnowledgeService(db)
    metadata_service = KnowledgeMetadataService()
    documents = service.list_documents()
    return KnowledgeDocumentListResponse(
        route_options=metadata_service.available_route_options(),
        items=[
            _build_document_item(document, metadata_service)
            for document in documents
        ]
    )


@router.post("/upload", response_model=KnowledgeDocumentListItem)
async def upload_knowledge(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    route_id: str | None = Form(default=None),
    display_name: str | None = Form(default=None),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> KnowledgeDocumentListItem:
    """上传知识文档并创建后台向量化任务。

    参数:
        background_tasks: FastAPI 后台任务调度器，用于异步推进文档向量化。
        file: 前端上传的文档文件。
        route_id: 前端选择的知识库路由 ID；为空或 auto 时由后端自动识别。
        display_name: 前端填写的中文名；为空时由后端自动生成。
        user_id: 当前登录用户 ID。
        db: 数据库会话。

    返回:
        已创建的知识文档摘要，后台未处理完成时状态为 processing。
    """
    service = KnowledgeService(db)
    try:
        document, replace_document_id, should_process = await service.create_pending_upload_document(
            file,
            user_id,
            preferred_route_id=route_id,
            preferred_display_name=display_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if should_process:
        background_tasks.add_task(KnowledgeService.process_pending_document, document.id, replace_document_id)

    return _build_document_item(document, KnowledgeMetadataService())


@router.post("/metadata-preview", response_model=KnowledgeMetadataPreviewResponse)
async def preview_knowledge_metadata(
    file: UploadFile = File(...),
    route_id: str | None = Form(default=None),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> KnowledgeMetadataPreviewResponse:
    """预览知识文档中文名与路由归属。

    参数:
        file: 前端选择但尚未正式入库的文档文件。
        route_id: 前端选择的知识库路由 ID；为空或 auto 时自动识别。
        user_id: 当前登录用户 ID。
        db: 数据库会话。

    返回:
        可直接填充到上传表单的中文名、路由和生成策略。
    """
    _ = user_id
    service = KnowledgeService(db)
    try:
        metadata = await service.preview_document_metadata(file, preferred_route_id=route_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return KnowledgeMetadataPreviewResponse(
        display_name=metadata.display_name,
        route_id=metadata.route_id,
        route_label=metadata.route_label,
        assignment_strategy=metadata.assignment_strategy,
    )


@router.delete("/{document_id}")
async def delete_knowledge(
    document_id: int,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> dict[str, int | str]:
    """删除知识文档并同步清理向量数据。

    参数:
        document_id: 知识文档 ID。
        user_id: 当前登录用户 ID。
        db: 数据库会话。

    返回:
        删除结果摘要。
    """
    _ = user_id
    service = KnowledgeService(db)
    try:
        document = service.delete_document(document_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {"document_id": document.id, "status": document.status}


def _build_document_item(document, metadata_service: KnowledgeMetadataService) -> KnowledgeDocumentListItem:
    """构造知识文档列表项响应。

    参数:
        document: 数据库中的知识文档实体。
        metadata_service: 知识库元数据服务，用于补齐旧数据缺失字段。

    返回:
        前端可直接展示的知识文档列表项。
    """
    metadata = metadata_service.build_document_item_metadata(document)
    return KnowledgeDocumentListItem(
        id=document.id,
        file_name=document.file_name,
        display_name=metadata.display_name,
        route_id=metadata.route_id,
        route_label=metadata.route_label,
        file_type=document.file_type,
        status=document.status,
        chunk_count=document.chunk_count,
        created_at=document.created_at.isoformat(),
        error_summary=document.error_summary,
    )
