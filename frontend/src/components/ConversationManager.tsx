import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { Edit2, Trash2, Plus, Loader2, Check, X, MessageSquare, AlertCircle } from 'lucide-react';
import { apiClient } from '../api/client';

interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

interface ConversationListResponse {
  conversations: Conversation[];
  total: number;
}

interface ConversationResponse {
  conversation_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export const ConversationManager: React.FC = () => {
  const navigate = useNavigate();
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isCreating, setIsCreating] = useState(false);
  const [isUpdatingTitle, setIsUpdatingTitle] = useState<string | null>(null);
  const [isDeleting, setIsDeleting] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);

  const editingTitleRef = useRef<{ [key: string]: HTMLInputElement | null }>({});

  const fetchConversations = useCallback(async () => {
    try {
      const response = await apiClient.get<ConversationListResponse>('/chat/conversations');
      setConversations(response.data.conversations);
      setError(null);
    } catch (err) {
      console.error('Failed to fetch conversations:', err);
      setError('Failed to load conversations');
      setConversations([]);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchConversations();
  }, [fetchConversations]);

  const createConversation = useCallback(async () => {
    try {
      setIsCreating(true);
      setError(null);
      const response = await apiClient.post<ConversationResponse>('/chat/conversations');
      const newConv: Conversation = {
        id: response.data.conversation_id,
        title: response.data.title,
        created_at: response.data.created_at,
        updated_at: response.data.updated_at,
      };
      setConversations((prev) => [newConv, ...prev]);
    } catch (err) {
      console.error('Failed to create conversation:', err);
      setError('Failed to create new conversation');
    } finally {
      setIsCreating(false);
    }
  }, []);

  const updateConversationTitle = useCallback(async (conversationId: string, title: string) => {
    try {
      setIsUpdatingTitle(conversationId);
      setError(null);
      await apiClient.put(`/chat/conversations/${conversationId}`, { title });
      setConversations((prev) =>
        prev.map((conv) =>
          conv.id === conversationId ? { ...conv, title, updated_at: new Date().toISOString() } : conv
        )
      );
    } catch (err) {
      console.error('Failed to update conversation title:', err);
      setError('Failed to update conversation title');
    } finally {
      setIsUpdatingTitle(null);
    }
  }, []);

  const deleteConversation = useCallback(async (conversationId: string) => {
    if (!confirm('Are you sure you want to delete this conversation? This action cannot be undone.')) {
      return;
    }
    try {
      setIsDeleting(conversationId);
      setError(null);
      await apiClient.delete(`/chat/conversations/${conversationId}`);
      setConversations((prev) => prev.filter((conv) => conv.id !== conversationId));
    } catch (err) {
      console.error('Failed to delete conversation:', err);
      setError('Failed to delete conversation');
    } finally {
      setIsDeleting(null);
    }
  }, []);

  const startEditing = (conversationId: string) => {
    setExpanded(conversationId);
    setTimeout(() => {
      editingTitleRef.current[conversationId]?.focus();
      editingTitleRef.current[conversationId]?.select();
    }, 50);
  };

  const handleKeyDown = (e: React.KeyboardEvent, conversationId: string, title: string) => {
    if (e.key === 'Enter') {
      updateConversationTitle(conversationId, title);
      setExpanded(null);
    } else if (e.key === 'Escape') {
      setExpanded(null);
    }
  };

  return (
    <div className="bg-white border-r border-gray-200 flex flex-col h-full w-80">
      <div className="p-4 border-b border-gray-200 flex items-center justify-between">
        <h2 className="text-lg font-semibold text-gray-800 flex items-center gap-2">
          <MessageSquare className="w-5 h-5 text-blue-600" />
          Conversations
        </h2>
        <button
          onClick={createConversation}
          disabled={isCreating}
          className="flex items-center gap-1.5 px-3 py-1.5 bg-blue-600 text-white rounded-md hover:bg-blue-700 disabled:opacity-50 text-sm font-medium transition-colors"
        >
          {isCreating ? (
            <Loader2 className="w-4 h-4 animate-spin" />
          ) : (
            <>
              <Plus className="w-4 h-4" />
              New
            </>
          )}
        </button>
      </div>

      {error && (
        <div className="p-3 bg-red-50 border-b border-red-200 text-sm text-red-600 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 flex-shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {isLoading ? (
        <div className="flex-1 flex items-center justify-center p-8">
          <Loader2 className="w-6 h-6 animate-spin text-blue-600" />
        </div>
      ) : conversations.length === 0 ? (
        <div className="flex-1 flex flex-col items-center justify-center p-8 text-center text-gray-500">
          <MessageSquare className="w-12 h-12 text-gray-300 mb-2" />
          <p className="text-sm">No conversations yet.</p>
          <p className="text-xs text-gray-400 mt-1">Start a new conversation to begin.</p>
        </div>
      ) : (
        <ul className="flex-1 overflow-y-auto divide-y divide-gray-100">
          {conversations.map((conversation) => (
            <li
              key={conversation.id}
              className={`group hover:bg-gray-50 transition-colors ${
                expanded === conversation.id ? 'bg-blue-50/50' : ''
              }`}
            >
              <div className="p-3 flex items-center justify-between">
                <div className="flex-1 min-w-0 pr-2">
                  {expanded === conversation.id ? (
                    <input
                      ref={(el) => (editingTitleRef.current[conversation.id] = el)}
                      defaultValue={conversation.title}
                      onKeyDown={(e) =>
                        handleKeyDown(
                          e,
                          conversation.id,
                          editingTitleRef.current[conversation.id]?.value || ''
                        )
                      }
                      onBlur={() => setExpanded(null)}
                      className="w-full px-2 py-1 text-sm font-medium text-gray-900 border border-blue-300 rounded focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  ) : (
                    <button
                      onClick={() => navigate(`/chat/${conversation.id}`)}
                      className="w-full text-left hover:text-blue-600 transition-colors focus:outline-none focus:underline"
                    >
                      <p className="font-medium text-gray-900 truncate">{conversation.title}</p>
                      <p className="text-xs text-gray-500 mt-1">
                        {new Date(conversation.updated_at).toLocaleDateString()} • Last updated
                      </p>
                    </button>
                  )}
                </div>

                <div className="flex items-center gap-1.5 opacity-0 group-hover:opacity-100 transition-opacity">
                  {expanded === conversation.id ? (
                    <>
                      <button
                        onClick={() =>
                          updateConversationTitle(
                            conversation.id,
                            editingTitleRef.current[conversation.id]?.value || conversation.title
                          )
                        }
                        disabled={isUpdatingTitle === conversation.id}
                        className="p-1 text-green-600 hover:bg-green-50 rounded"
                      >
                        {isUpdatingTitle === conversation.id ? (
                          <Loader2 className="w-4 h-4 animate-spin" />
                        ) : (
                          <Check className="w-4 h-4" />
                        )}
                      </button>
                      <button
                        onClick={() => setExpanded(null)}
                        className="p-1 text-gray-600 hover:bg-gray-100 rounded"
                      >
                        <X className="w-4 h-4" />
                      </button>
                    </>
                  ) : (
                    <>
                      <button
                        onClick={() => startEditing(conversation.id)}
                        className="p-1 text-gray-500 hover:text-blue-600 hover:bg-blue-50 rounded"
                      >
                        <Edit2 className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => deleteConversation(conversation.id)}
                        disabled={isDeleting === conversation.id}
                        className="p-1 text-gray-500 hover:text-red-600 hover:bg-red-50 rounded disabled:opacity-50"
                      >
                        {isDeleting === conversation.id ? (
                          <Loader2 className="w-4 h-4 animate-spin" />
                        ) : (
                          <Trash2 className="w-4 h-4" />
                        )}
                      </button>
                    </>
                  )}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}

      <div className="p-3 bg-gray-50 border-t border-gray-200 text-xs text-gray-500">
        {conversations.length} {conversations.length === 1 ? 'conversation' : 'conversations'}
      </div>
    </div>
  );
};
