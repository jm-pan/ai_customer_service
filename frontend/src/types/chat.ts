export type ChatReference = {
  document_id: number;
  document_name: string;
  chunk_id: string;
  chunk_index: number;
  snippet: string;
  score: number;
};

export type ChatMessage = {
  id: number;
  role: 'user' | 'assistant' | 'system';
  content: string;
  intent?: string | null;
  intent_confidence?: number | null;
  intent_detail?: string | null;
  retrieval_status: string | null;
  created_at: string;
  references: ChatReference[];
  suggestions?: string[];
  feedback_rating?: 'like' | 'dislike' | null;
};
