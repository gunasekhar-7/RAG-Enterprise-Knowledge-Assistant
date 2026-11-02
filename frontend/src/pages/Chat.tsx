import React, { useState, useEffect, useCallback, useRef } from 'react';
import { Send, Loader2, BookOpen, AlertCircle, MessageSquare, X } from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import { apiClient, waitForAuth } from '../api/client';
import { ConversationManager } from '../components/ConversationManager';

interface Citation {
  chunk_id: string;
  source_name: string;
  quote?: string;
}

interface Message {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  citations?: Citation[];
  insufficient_information?: boolean;
}

export const Chat: React.FC = () => {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [isInitializing, setIsInitializing] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showConversationList, setShowConversationList] = useState(false);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [streamingState, setStreamingState] = useState<{ isStreaming: boolean; currentContent: string }>({ isStreaming: false, currentContent: '' });
  
  const abortControllerRef = useRef<AbortController | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const currentContentRef = useRef<string>('');

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  useEffect(() => {
    currentContentRef.current = streamingState.currentContent;
  }, [streamingState.currentContent]);

  const initConversation = useCallback(async (): Promise<string | null> => {
    if (conversationId) return conversationId;

    const promise = (async () => {
      try {
        setIsInitializing(true);
        setError(null);

        await waitForAuth();

        const res = await apiClient.post<{ conversation_id: string }>('/chat/conversations');

        const newConversationId = res.data.conversation_id;
        setConversationId(newConversationId);
        return newConversationId;
      } catch (err) {
        console.error('Failed to initialize conversation:', err);
        setError('Failed to start conversation. Please refresh the page.');
        return null;
      } finally {
        setIsInitializing(false);
      }
    })();

    return promise;
  }, [conversationId]);

  useEffect(() => {
    initConversation();
  }, [initConversation]);

  const stopStreaming = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    setStreamingState({ isStreaming: false, currentContent: '' });
  }, []);

  const handleSend = useCallback(async (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim()) return;

    if (isLoading || streamingState.isStreaming) {
      setError('A response is already in progress. Please wait or stop the current generation.');
      return;
    }

    const userMsg: Message = { id: Date.now().toString(), role: 'user', content: input };
    setMessages(prev => [...prev, userMsg]);
    setInput('');
    setError(null);
    setIsLoading(true);

    try {
      const currentConversationId = conversationId || await initConversation();

      if (!currentConversationId) {
        throw new Error('Conversation not available');
      }

      const abortController = new AbortController();
      abortControllerRef.current = abortController;

      currentContentRef.current = '';

      const stream = await fetch(`/api/v1/chat/conversations/${currentConversationId}/messages/stream`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${localStorage.getItem('access_token') || ''}`,
        },
        body: JSON.stringify({ message: input }),
        signal: abortController.signal,
      });

      if (!stream.ok) {
        const errorData = await stream.json().catch(() => ({}));
        throw new Error(errorData.detail || `Server returned ${stream.status}`);
      }

      const reader = stream.body?.getReader();
      if (!reader) {
        throw new Error('Streaming not supported');
      }

      setStreamingState({ isStreaming: true, currentContent: '' });

      let buffer = '';
      
      while (!abortController.signal.aborted) {
        const { done, value } = await reader.read();
        
        if (done) break;

        const chunkStr = new TextDecoder().decode(value);
        buffer += chunkStr;

        const SSE_LINES = buffer.split('\n').filter(line => line.startsWith('data: '));
        buffer = buffer.split('\n').pop() || '';

        for (const line of SSE_LINES) {
          const payload = line.slice(6).trim();
          if (!payload) continue;

          try {
            const parsed = JSON.parse(payload);

            if (parsed.type === 'text' && parsed.delta) {
              setStreamingState(prev => ({
                isStreaming: prev.isStreaming,
                currentContent: prev.currentContent + parsed.delta,
              }));
            } else if (parsed.type === 'metadata') {
              const assistantMsg: Message = {
                id: (Date.now() + 1).toString(),
                role: 'assistant',
                content: currentContentRef.current || '',
                citations: parsed.citations || [],
                insufficient_information: parsed.insufficient_information || false,
              };
              setMessages(prev => [...prev, assistantMsg]);
              setStreamingState({ isStreaming: false, currentContent: '' });
              reader.cancel();
              return;
            } else if (parsed.type === 'error') {
              setError(parsed.message || 'An error occurred while generating the response.');
              setStreamingState({ isStreaming: false, currentContent: '' });
              reader.cancel();
              return;
            } else if (parsed.type === 'done') {
              setStreamingState({ isStreaming: false, currentContent: '' });
              reader.cancel();
              return;
            }
          } catch (parseErr) {
            console.error('Failed to parse streaming message:', parseErr);
          }
        }
      }

      setStreamingState({ isStreaming: false, currentContent: '' });
    } catch (err: any) {
      if (err.name !== 'AbortError') {
        setError(err.response?.data?.detail || err.message || 'An error occurred while generating the response.');
      }
      setStreamingState({ isStreaming: false, currentContent: '' });
    } finally {
      setIsLoading(false);
      abortControllerRef.current = null;
    }
  }, [input, conversationId, isLoading, streamingState.isStreaming, initConversation]);

  useEffect(() => {
    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
    };
  }, []);

  if (isInitializing) {
    return (
      <div className="flex flex-col h-full bg-white">
        <div className="px-8 py-4 border-b border-gray-200 flex justify-between items-center bg-white shadow-sm z-10">
          <div>
            <h2 className="text-xl font-bold text-gray-800">Enterprise Assistant</h2>
            <p className="text-sm text-gray-500">Ask questions securely against your internal knowledge base.</p>
          </div>
          <button
            onClick={() => setShowConversationList(!showConversationList)}
            className="p-2 text-gray-600 hover:text-gray-800 rounded-md hover:bg-gray-100"
            aria-label="Show conversation list"
          >
            <MessageSquare className="w-5 h-5" />
          </button>
        </div>
        <div className="flex-1 flex items-center justify-center bg-gray-50/50">
          <div className="text-center">
            <Loader2 className="w-10 h-10 text-blue-600 animate-spin mx-auto mb-4" />
            <p className="text-gray-500">Initializing secure chat session...</p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full bg-white">
      <div className="px-8 py-4 border-b border-gray-200 flex justify-between items-center bg-white shadow-sm z-10">
        <div>
          <h2 className="text-xl font-bold text-gray-800">Enterprise Assistant</h2>
          <p className="text-sm text-gray-500">Ask questions securely against your internal knowledge base.</p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => setShowConversationList(!showConversationList)}
            className="p-2 text-gray-600 hover:text-gray-800 rounded-md hover:bg-gray-100"
            aria-label="Show conversation list"
          >
            <MessageSquare className="w-5 h-5" />
          </button>
        </div>
      </div>

      {showConversationList && (
        <div className="absolute inset-y-0 left-0 w-80 bg-gray-50 border-r border-gray-200 z-20 transform transition-transform duration-300">
          <div className="p-4">
            <button
              onClick={() => setShowConversationList(false)}
              className="text-gray-600 hover:text-gray-800 mb-4"
            >
              ✕
            </button>
            <ConversationManager />
          </div>
        </div>
      )}

      <div className="flex-1 overflow-y-auto p-8 bg-gray-50/50 ml-80">
        {messages.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-gray-400 space-y-4">
            <BookOpen className="w-16 h-16 opacity-20" />
            <p className="text-lg">How can I help you today?</p>
          </div>
        ) : (
          <div className="max-w-4xl mx-auto space-y-8">
            {messages.map((msg) => (
              <div key={msg.id} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                <div className={`max-w-[85%] rounded-2xl px-6 py-4 ${
                  msg.role === 'user'
                    ? 'bg-blue-600 text-white shadow-md'
                    : 'bg-white border border-gray-200 shadow-sm text-gray-800'
                }`}>
                  <div className="prose prose-sm max-w-none">
                    {msg.role === 'user' ? msg.content : <ReactMarkdown>{msg.content}</ReactMarkdown>}
                  </div>

                  {msg.insufficient_information && (
                    <div className="mt-4 flex items-center gap-2 text-amber-600 bg-amber-50 p-2 rounded text-sm border border-amber-200">
                      <AlertCircle className="w-4 h-4" />
                      Answer may be incomplete due to missing documents.
                    </div>
                  )}

                  {msg.citations && msg.citations.length > 0 && (
                    <div className="mt-4 pt-4 border-t border-gray-100">
                      <p className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-2">Sources</p>
                      <div className="flex flex-wrap gap-2">
                        {msg.citations.map((cite, idx) => (
                          <div key={idx} className="inline-flex items-center gap-1 bg-gray-50 border border-gray-200 px-2 py-1 rounded text-xs text-gray-600">
                            <BookOpen className="w-3 h-3" />
                            {cite.source_name}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            ))}

            {streamingState.isStreaming && (
              <div className="flex justify-start">
                <div className="bg-white border border-gray-200 shadow-sm rounded-2xl px-6 py-4 flex items-center gap-3">
                  <span className="text-gray-500 text-sm font-medium" aria-live="polite" aria-atomic="true">
                    {streamingState.currentContent === '' ? 'Generating response...' : streamingState.currentContent}
                  </span>
                  <button
                    onClick={() => {
                      stopStreaming();
                    }}
                    className="ml-4 p-2 text-gray-600 rounded-md hover:bg-gray-100 transition-colors"
                    aria-label="Stop generation"
                    title="Stop generation"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>
              </div>
            )}

            {error && (
              <div className="flex justify-center">
                <div className="bg-red-50 text-red-600 px-4 py-3 rounded-lg border border-red-200 flex items-center gap-2 max-w-md w-full" role="alert">
                  <AlertCircle className="w-5 h-5 flex-shrink-0" />
                  <p className="text-sm">{error}</p>
                </div>
              </div>
            )}

            <div ref={messagesEndRef} />
          </div>
        )}
      </div>

      <div className="p-6 bg-white border-t border-gray-200 ml-80">
        <form onSubmit={handleSend} className="max-w-4xl mx-auto relative flex items-center">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={isLoading || streamingState.isStreaming || isInitializing}
            placeholder="Ask about company policies, technical specs, or documents..."
            className="w-full bg-gray-50 border border-gray-300 text-gray-900 text-sm rounded-xl focus:ring-blue-500 focus:border-blue-500 block p-4 pr-12 shadow-sm disabled:opacity-50"
            aria-label="Message input"
            aria-describedby="chat-instruction"
          />
          <button
            type="submit"
            disabled={isLoading || streamingState.isStreaming || !input.trim()}
            className="absolute right-2 p-2 text-white bg-blue-600 rounded-lg hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
            aria-disabled={isLoading || streamingState.isStreaming || !input.trim()}
          >
            <Send className="w-5 h-5" />
          </button>
        </form>
        <p className="text-center text-xs text-gray-400 mt-3" id="chat-instruction">
          AI-generated content may be incorrect. Always verify against source documents.
        </p>
      </div>
    </div>
  );
};