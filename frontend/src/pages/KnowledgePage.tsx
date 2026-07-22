import { useEffect, useRef, useState, type ChangeEvent } from 'react';

import {
  deleteKnowledgeDocument,
  fetchKnowledgeDocuments,
  previewKnowledgeDocumentMetadata,
  uploadKnowledgeDocument,
  type KnowledgeDocument,
  type KnowledgeRouteOption,
} from '../api/knowledge';
import { getApiBaseUrl } from '../config';

const API_BASE_URL = getApiBaseUrl();

/**
 * 知识库页面。
 *
 * 当前第一版主要展示预置知识库，并预留后续上传能力。
 */
export function KnowledgePage({ token }: { token: string | null }) {
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [routeOptions, setRouteOptions] = useState<KnowledgeRouteOption[]>([]);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState('auto');
  const [displayName, setDisplayName] = useState('');
  const [isUploading, setIsUploading] = useState(false);
  const [isPreviewingMetadata, setIsPreviewingMetadata] = useState(false);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    /**
     * 加载当前用户可见的知识库文档。
     *
     * 返回:
     *     无返回值，函数内部负责更新页面状态。
     */
    async function loadDocuments() {
      if (!token) {
        setDocuments([]);
        setRouteOptions([]);
        setNotice('');
        return;
      }
      try {
        setError('');
        const result = await fetchKnowledgeDocuments(API_BASE_URL, token);
        setDocuments(result.items);
        setRouteOptions(result.route_options);
      } catch (err) {
        setError(err instanceof Error ? err.message : '加载知识库失败');
      }
    }

    void loadDocuments();
  }, [token]);

  useEffect(() => {
    if (!token || !hasProcessingDocuments(documents)) {
      return undefined;
    }

    /**
     * 轮询处理中的知识文档状态。
     *
     * 返回:
     *     无返回值，函数内部负责刷新知识库列表。
     */
    async function pollProcessingDocuments() {
      try {
        const result = await fetchKnowledgeDocuments(API_BASE_URL, token);
        setDocuments(result.items);
        setRouteOptions(result.route_options);
      } catch (pollError) {
        setError(pollError instanceof Error ? pollError.message : '刷新知识库处理状态失败');
      }
    }

    const timer = window.setTimeout(() => {
      void pollProcessingDocuments();
    }, 1600);
    return () => window.clearTimeout(timer);
  }, [documents, token]);

  /**
   * 处理文件选择变化，并清空旧文件残留的中文名。
   *
   * @param event 文件选择框变更事件。
   * @returns 无返回值，函数内部负责同步上传表单状态。
   */
  function handleSelectedFileChange(event: ChangeEvent<HTMLInputElement>) {
    setSelectedFile(event.target.files?.[0] ?? null);
    setDisplayName('');
    setNotice('');
    setError('');
  }

  /**
   * 预览生成中文名和知识库路由。
   *
   * 返回:
   *     无返回值，函数内部通过后端预览接口填充中文名和路由选择。
   */
  async function handleGenerateMetadata() {
    if (!token) {
      setError('请先登录后再生成中文名');
      return;
    }
    if (!selectedFile) {
      setError('请先选择一个文档');
      return;
    }

    try {
      setError('');
      setNotice('');
      setIsPreviewingMetadata(true);
      const preview = await previewKnowledgeDocumentMetadata(API_BASE_URL, token, selectedFile, selectedRouteId);
      setDisplayName(preview.display_name);
      if (selectedRouteId === 'auto' && preview.route_id) {
        setSelectedRouteId(preview.route_id);
      }
      setNotice(`已生成中文名：${preview.display_name}；路由：${preview.route_label}`);
    } catch (previewError) {
      setError(previewError instanceof Error ? previewError.message : '生成中文名失败');
    } finally {
      setIsPreviewingMetadata(false);
    }
  }

  /**
   * 上传知识库文档并刷新列表。
   *
   * 返回:
   *     无返回值，函数内部负责更新页面状态。
   */
  async function handleUpload() {
    if (!token) {
      setError('请先登录后再上传文档');
      return;
    }
    if (!selectedFile) {
      setError('请先选择一个文档');
      return;
    }

    try {
      setError('');
      setNotice('');
      setIsUploading(true);
      const uploadedDocument = await uploadKnowledgeDocument(API_BASE_URL, token, selectedFile, selectedRouteId, displayName);
      setDocuments((currentDocuments) => mergeKnowledgeDocuments(uploadedDocument, currentDocuments));
      setNotice(
        uploadedDocument.status === 'processing'
          ? `已提交入库任务，系统正在解析并向量化：${selectedFile.name}`
          : `已上传并完成向量化：${selectedFile.name}`,
      );
      setSelectedFile(null);
      setSelectedRouteId('auto');
      setDisplayName('');
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
      const result = await fetchKnowledgeDocuments(API_BASE_URL, token);
      setDocuments(result.items);
      setRouteOptions(result.route_options);
    } catch (uploadError) {
      setError(uploadError instanceof Error ? uploadError.message : '上传文档失败');
    } finally {
      setIsUploading(false);
    }
  }

  /**
   * 删除指定知识文档。
   *
   * @param documentId 文档 ID。
   * @param fileName 文件名。
   * @returns 无返回值，函数内部负责刷新列表。
   */
  async function handleDelete(documentId: number, fileName: string) {
    if (!token) {
      setError('请先登录后再删除文档');
      return;
    }
    if (!window.confirm(`确认删除知识文档「${fileName}」吗？`)) {
      return;
    }

    try {
      setError('');
      setNotice('');
      setDeletingId(documentId);
      await deleteKnowledgeDocument(API_BASE_URL, token, documentId);
      setNotice(`已删除知识文档：${fileName}`);
      const result = await fetchKnowledgeDocuments(API_BASE_URL, token);
      setDocuments(result.items);
      setRouteOptions(result.route_options);
    } catch (deleteError) {
      setError(deleteError instanceof Error ? deleteError.message : '删除知识文档失败');
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <section className="knowledge-page">
      <header className="chat-header">
        <div>
          <div className="hero-badge">Knowledge</div>
          <h2>知识库</h2>
        </div>
      </header>

      <div className="knowledge-status-area" aria-live="polite">
        {!token ? <p className="inline-error">请先登录后查看知识库。</p> : null}
        {error ? <p className="inline-error">{error}</p> : null}
        {notice ? <p className="inline-notice">{notice}</p> : null}
      </div>

      <div className="knowledge-toolbar">
        <div className="knowledge-file-picker">
          <label className="knowledge-file-input-shell">
            <input
              ref={fileInputRef}
              className="knowledge-file-input"
              type="file"
              accept=".txt,.md,.pdf"
              onChange={handleSelectedFileChange}
              disabled={!token}
            />
            <span className="knowledge-file-button">选择文件</span>
            <span className="knowledge-file-name" title={selectedFile ? selectedFile.name : '未选择文件'}>
              {selectedFile ? selectedFile.name : '未选择文件'}
            </span>
          </label>
        </div>
        <div className="knowledge-field knowledge-name-field">
          <span className="knowledge-label-text">中文名</span>
          <div className="knowledge-input-with-action">
            <input
              type="text"
              value={displayName}
              onChange={(event) => setDisplayName(event.target.value)}
              placeholder="可手动填写，也可自动生成"
              disabled={!token}
            />
            <button
              type="button"
              className="secondary knowledge-generate-button"
              onClick={() => void handleGenerateMetadata()}
              disabled={!token || !selectedFile || isPreviewingMetadata}
            >
              {isPreviewingMetadata ? '生成中...' : '自动生成'}
            </button>
          </div>
        </div>
        <label>
          知识库路由
          <select value={selectedRouteId} onChange={(event) => setSelectedRouteId(event.target.value)} disabled={!token}>
            <option value="auto">自动识别</option>
            {routeOptions.map((route) => (
              <option key={route.route_id} value={route.route_id}>
                {route.route_label}
              </option>
            ))}
          </select>
        </label>
        <div className="knowledge-toolbar-actions">
          <button type="button" onClick={() => void handleUpload()} disabled={!token || !selectedFile || isUploading || isPreviewingMetadata}>
            {isUploading ? '上传中...' : '上传并入库'}
          </button>
        </div>
      </div>

      <div className="knowledge-grid">
        {documents.length === 0 ? (
          <div className="knowledge-empty">
            <h3>暂无文档</h3>
            <p>请先上传知识文档，或者等待启动时自动导入的种子文档完成初始化。</p>
          </div>
        ) : (
          documents.map((item) => (
            <article key={item.id} className="knowledge-card">
              <div className="knowledge-card-header">
                <div className="knowledge-card-title">
                  <strong title={item.display_name}>{item.display_name}</strong>
                  <span title={item.file_name}>{item.file_name}</span>
                </div>
                <button
                  type="button"
                  className="secondary"
                  onClick={() => void handleDelete(item.id, item.file_name)}
                  disabled={deletingId === item.id}
                >
                  {deletingId === item.id ? '删除中...' : '删除'}
                </button>
              </div>
              <p>所属知识库：{item.route_label}</p>
              <p>类型：{item.file_type}</p>
              <p>
                状态：<span className={`knowledge-status-badge ${item.status}`}>{formatKnowledgeStatus(item.status)}</span>
              </p>
              <p>片段数：{item.chunk_count}</p>
              <p>上传时间：{item.created_at}</p>
              {item.error_summary ? <p className="inline-error">{item.error_summary}</p> : null}
            </article>
          ))
        )}
      </div>
    </section>
  );
}

/**
 * 合并上传接口返回的知识文档，避免同一文档在列表中重复出现。
 *
 * @param nextDocument 上传接口返回的最新文档。
 * @param currentDocuments 当前页面中的知识文档列表。
 * @returns 合并后的知识文档列表。
 */
function mergeKnowledgeDocuments(nextDocument: KnowledgeDocument, currentDocuments: KnowledgeDocument[]): KnowledgeDocument[] {
  const existingIndex = currentDocuments.findIndex((document) => document.id === nextDocument.id);
  if (existingIndex < 0) {
    return [nextDocument, ...currentDocuments];
  }
  return currentDocuments.map((document) => (document.id === nextDocument.id ? nextDocument : document));
}

/**
 * 判断知识库列表中是否仍有后台处理中的文档。
 *
 * @param documents 知识文档列表。
 * @returns 存在处理中或待处理状态时返回 true。
 */
function hasProcessingDocuments(documents: KnowledgeDocument[]): boolean {
  return documents.some((document) => document.status === 'processing');
}

/**
 * 格式化知识文档状态。
 *
 * @param status 后端返回的知识文档状态枚举。
 * @returns 面向用户展示的中文状态。
 */
function formatKnowledgeStatus(status: string): string {
  const statusLabels: Record<string, string> = {
    processing: '处理中',
    ready: '就绪',
    failed: '失败',
    deleted: '已删除',
  };
  return statusLabels[status] ?? status;
}
