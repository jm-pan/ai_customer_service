import { getAuthHeaders, requestJson } from './client';

export type KnowledgeDocument = {
  id: number;
  file_name: string;
  display_name: string;
  route_id: string | null;
  route_label: string;
  file_type: string;
  status: string;
  chunk_count: number;
  created_at: string;
  error_summary: string | null;
};

export type KnowledgeRouteOption = {
  route_id: string;
  route_label: string;
  domain: string;
};

export type KnowledgeDocumentListResult = {
  items: KnowledgeDocument[];
  route_options: KnowledgeRouteOption[];
};

export type KnowledgeMetadataPreview = {
  display_name: string;
  route_id: string | null;
  route_label: string;
  assignment_strategy: string;
};

/**
 * 查询知识库文档列表。
 *
 * @param baseUrl 后端基础地址。
 * @param token 当前登录令牌。
 * @returns 知识库文档列表和可选路由。
 */
export async function fetchKnowledgeDocuments(baseUrl: string, token: string | null): Promise<KnowledgeDocumentListResult> {
  const response = await requestJson<{ items?: KnowledgeDocument[]; route_options?: KnowledgeRouteOption[] }>(`${baseUrl}/api/v1/knowledge`, {
    headers: {
      ...getAuthHeaders(token),
    },
  });
  return {
    items: response.items ?? [],
    route_options: response.route_options ?? [],
  };
}

/**
 * 上传知识库文档并创建入库任务。
 *
 * @param baseUrl 后端基础地址。
 * @param token 当前登录令牌。
 * @param file 待上传的文件。
 * @param routeId 知识库路由 ID，传入 auto 时由后端自动分类。
 * @param displayName 文档中文名，空字符串时由后端自动生成。
 * @returns 已创建的知识文档摘要；后台向量化未完成时状态为 processing。
 */
export async function uploadKnowledgeDocument(
  baseUrl: string,
  token: string | null,
  file: File,
  routeId: string,
  displayName: string,
): Promise<KnowledgeDocument> {
  const formData = new FormData();
  formData.append('file', file);
  formData.append('route_id', routeId);
  if (displayName.trim()) {
    formData.append('display_name', displayName.trim());
  }

  const response = await fetch(`${baseUrl}/api/v1/knowledge/upload`, {
    method: 'POST',
    headers: {
      ...getAuthHeaders(token),
    },
    body: formData,
  });

  if (!response.ok) {
    throw new Error(await readErrorMessage(response));
  }

  return (await response.json()) as KnowledgeDocument;
}

/**
 * 预览知识文档的中文名和知识库路由。
 *
 * @param baseUrl 后端基础地址。
 * @param token 当前登录令牌。
 * @param file 待预览的文档文件。
 * @param routeId 用户手动选择的路由；传入 auto 时由后端自动识别。
 * @returns 后端按上传同款规则生成的中文名和路由元数据。
 */
export async function previewKnowledgeDocumentMetadata(
  baseUrl: string,
  token: string | null,
  file: File,
  routeId: string,
): Promise<KnowledgeMetadataPreview> {
  const formData = new FormData();
  formData.append('file', file);
  formData.append('route_id', routeId);

  const response = await fetch(`${baseUrl}/api/v1/knowledge/metadata-preview`, {
    method: 'POST',
    headers: {
      ...getAuthHeaders(token),
    },
    body: formData,
  });

  if (!response.ok) {
    throw new Error(await readErrorMessage(response));
  }

  return (await response.json()) as KnowledgeMetadataPreview;
}

/**
 * 删除指定知识库文档。
 *
 * @param baseUrl 后端基础地址。
 * @param token 当前登录令牌。
 * @param documentId 文档 ID。
 * @returns 删除结果摘要。
 */
export async function deleteKnowledgeDocument(
  baseUrl: string,
  token: string | null,
  documentId: number,
): Promise<{ document_id: number; status: string }> {
  return requestJson<{ document_id: number; status: string }>(`${baseUrl}/api/v1/knowledge/${documentId}`, {
    method: 'DELETE',
    headers: {
      ...getAuthHeaders(token),
    },
  });
}

/**
 * 读取知识库操作失败时的错误信息。
 *
 * @param response 非 2xx 的 fetch 响应。
 * @returns 可展示给用户的错误消息。
 */
async function readErrorMessage(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: unknown; message?: unknown };
    const detail = data.detail ?? data.message;
    return typeof detail === 'string' ? detail : `请求失败：${response.status}`;
  } catch {
    return `请求失败：${response.status}`;
  }
}
