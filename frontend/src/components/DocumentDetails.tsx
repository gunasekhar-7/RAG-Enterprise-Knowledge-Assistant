import React, { useState, useEffect } from 'react';
import { FileText, ExternalLink, BookOpen, AlertCircle, Loader2 } from 'lucide-react';

interface Citation {
  document_id: string;
  filename: string;
  passage: string;
  page?: number;
  start_char?: number;
  end_char?: number;
  relevance_score?: number;
  tenant_id?: string;
}

interface DocumentDetailsProps {
  documentId: string;
  onClose: () => void;
}

export const DocumentDetails: React.FC<DocumentDetailsProps> = ({ documentId, onClose }) => {
  const [document, setDocument] = useState<any>(null);
  const [citations, setCitations] = useState<Citation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'overview' | 'citations'>('overview');

  useEffect(() => {
    const fetchDocumentDetails = async () => {
      try {
        setLoading(true);
        // Try to fetch document details
        const response = await fetch(`/api/v1/documents/${documentId}`);
        if (!response.ok) {
          throw new Error('Document not found');
        }
        const docData = await response.json();
        setDocument(docData);
        
        // Fetch citations for the document
        const citationsResponse = await fetch(`/api/v1/documents/${documentId}/citations`);
        if (citationsResponse.ok) {
          const citationsData = await citationsResponse.json();
          setCitations(citationsData);
        }
      } catch (err) {
        console.error('Failed to fetch document details:', err);
        setError(err instanceof Error ? err.message : 'Failed to load document details');
      } finally {
        setLoading(false);
      }
    };

    fetchDocumentDetails();
  }, [documentId]);

  const handleDocumentAccess = (citation: Citation) => {
    // Construct the document access URL with authorization
    const baseUrl = `/documents/${citation.document_id}`;
    const params = new URLSearchParams();
    if (citation.page) params.append('page', citation.page.toString());
    if (citation.start_char !== undefined) params.append('start', citation.start_char.toString());
    if (citation.end_char !== undefined) params.append('end', citation.end_char.toString());
    
    const url = params.toString() ? `${baseUrl}?${params.toString()}` : baseUrl;
    window.open(url, '_blank', 'noopener,noreferrer');
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center p-8">
        <Loader2 className="w-8 h-8 text-blue-600 animate-spin" />
        <span className="ml-2 text-gray-600">Loading document details...</span>
      </div>
    );
  }

  if (error) {
    return (
      <div className="p-8 text-center">
        <AlertCircle className="w-12 h-12 text-red-500 mx-auto mb-4" />
        <h3 className="text-lg font-semibold text-gray-800 mb-2">Error Loading Document</h3>
        <p className="text-gray-600 mb-4">{error}</p>
        <button
          onClick={onClose}
          className="px-4 py-2 bg-blue-600 text-white rounded-md hover:bg-blue-700 transition-colors"
        >
          Close
        </button>
      </div>
    );
  }

  if (!document) {
    return (
      <div className="p-8 text-center">
        <FileText className="w-12 h-12 text-gray-400 mx-auto mb-4" />
        <h3 className="text-lg font-semibold text-gray-800 mb-2">Document Not Found</h3>
        <p className="text-gray-600 mb-4">The requested document could not be found.</p>
        <button
          onClick={onClose}
          className="px-4 py-2 bg-blue-600 text-white rounded-md hover:bg-blue-700 transition-colors"
        >
          Close
        </button>
      </div>
    );
  }

  return (
    <div className="bg-white rounded-lg shadow-lg max-w-4xl mx-auto max-h-[80vh] overflow-hidden">
      {/* Header */}
      <div className="bg-gray-50 px-6 py-4 border-b border-gray-200">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <FileText className="w-6 h-6 text-blue-600" />
            <h2 className="text-xl font-semibold text-gray-800">{document.filename}</h2>
          </div>
          <button
            onClick={onClose}
            className="p-2 text-gray-400 hover:text-gray-600 transition-colors"
          >
            ✕
          </button>
        </div>
      </div>

      {/* Tabs */}
      <div className="border-b border-gray-200 bg-gray-50">
        <nav className="flex space-x-8 px-6">
          <button
            onClick={() => setActiveTab('overview')}
            className={`py-3 px-1 border-b-2 font-medium text-sm ${activeTab === "overview" ? "border-blue-500 text-blue-600" : "border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300"}`}
          >
            Overview
          </button>
          <button
            onClick={() => setActiveTab('citations')}
            className={`py-3 px-1 border-b-2 font-medium text-sm ${activeTab === "citations" ? "border-blue-500 text-blue-600" : "border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300"}`}
          >
            Citations ({citations.length})
          </button>
        </nav>
      </div>

      {/* Content */}
      <div className="p-6 max-h-96 overflow-y-auto">
        {activeTab === 'overview' && (
          <div className="space-y-6">
            {/* Status Section */}
            <div>
              <h3 className="text-lg font-semibold text-gray-800 mb-3">Document Status</h3>
              <div className="bg-gray-50 rounded-lg p-4">
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <p className="text-sm text-gray-600 mb-1">Status</p>
                    <span className={`inline-flex px-2 py-1 text-xs font-semibold rounded-full border ${getStatusColor(document.status)}`}>
                      {getStatusLabel(document.status)}
                    </span>
                  </div>
                  <div>
                    <p className="text-sm text-gray-600 mb-1">Token Count</p>
                    <p className="font-medium text-gray-800">{document.token_count.toLocaleString()}</p>
                  </div>
                </div>
                
                {document.processing_started_at && (
                  <div className="mt-4">
                    <p className="text-sm text-gray-600 mb-1">Processing Started</p>
                    <p className="text-sm text-gray-800">{new Date(document.processing_started_at).toLocaleString()}</p>
                  </div>
                )}
                
                {document.processing_completed_at && (
                  <div className="mt-4">
                    <p className="text-sm text-gray-600 mb-1">Processing Completed</p>
                    <p className="text-sm text-gray-800">{new Date(document.processing_completed_at).toLocaleString()}</p>
                  </div>
                )}
              </div>
            </div>

            {/* Error Section */}
            {document.status === 'failed' && document.error_message && (
              <div>
                <h3 className="text-lg font-semibold text-red-800 mb-3">Processing Error</h3>
                <div className="bg-red-50 border border-red-200 rounded-lg p-4">
                  <p className="text-sm text-red-700 whitespace-pre-wrap">{document.error_message}</p>
                </div>
              </div>
            )}

            {/* File Info Section */}
            <div>
              <h3 className="text-lg font-semibold text-gray-800 mb-3">File Information</h3>
              <div className="bg-gray-50 rounded-lg p-4">
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <p className="text-sm text-gray-600 mb-1">Document ID</p>
                    <p className="font-mono text-sm text-gray-800">{document.document_id}</p>
                  </div>
                  <div>
                    <p className="text-sm text-gray-600 mb-1">Uploaded</p>
                    <p className="text-sm text-gray-800">{new Date(document.created_at).toLocaleString()}</p>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}

        {activeTab === 'citations' && (
          <div className="space-y-4">
            <div className="bg-blue-50 border border-blue-200 rounded-lg p-4 mb-4">
              <div className="flex items-center gap-2 mb-2">
                <BookOpen className="w-5 h-5 text-blue-600" />
                <h3 className="text-lg font-semibold text-blue-800">Document Citations</h3>
              </div>
              <p className="text-sm text-blue-700">
                This document has been processed and is available for citation in chat responses. 
                Click any citation below to view the exact source passage.
              </p>
            </div>

            {citations.length === 0 ? (
              <div className="text-center py-8">
                <FileText className="w-12 h-12 text-gray-400 mx-auto mb-4" />
                <p className="text-gray-600">No citations available for this document.</p>
              </div>
            ) : (
              <div className="space-y-3">
                {citations.map((citation, index) => (
                  <div
                    key={index}
                    className="border border-gray-200 rounded-lg p-4 hover:bg-gray-50 transition-colors cursor-pointer"
                    onClick={() => handleDocumentAccess(citation)}
                  >
                    <div className="flex items-start justify-between mb-2">
                      <div className="flex items-center gap-2">
                        <span className="bg-blue-100 text-blue-800 px-2 py-1 rounded text-xs font-medium">
                          Citation {index + 1}
                        </span>
                        {citation.page && (
                          <span className="bg-gray-100 text-gray-700 px-2 py-1 rounded text-xs">
                            Page {citation.page}
                          </span>
                        )}
                        {citation.relevance_score && (
                          <span className="bg-green-100 text-green-800 px-2 py-1 rounded text-xs">
                            {citation.relevance_score.toFixed(2)} relevance
                          </span>
                        )}
                      </div>
                      <ExternalLink className="w-4 h-4 text-gray-400" />
                    </div>
                    
                    <p className="text-sm text-gray-700 mb-2">
                      <strong>Source:</strong> {citation.filename}
                    </p>
                    
                    {citation.passage && (
                      <div className="bg-gray-50 p-3 rounded text-sm text-gray-600 border-l-4 border-blue-400 mb-2">
                        <p className="line-clamp-3">
                          {citation.passage}
                        </p>
                      </div>
                    )}
                    
                    {(citation.start_char !== undefined || citation.end_char !== undefined) && (
                      <div className="flex items-center gap-4 text-xs text-gray-500">
                        {citation.start_char !== undefined && (
                          <span>Char: {citation.start_char}</span>
                        )}
                        {citation.end_char !== undefined && (
                          <span>End: {citation.end_char}</span>
                        )}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

// Helper functions
const getStatusColor = (status: string) => {
  switch (status) {
    case 'queued':
      return 'bg-yellow-100 text-yellow-800 border-yellow-200';
    case 'processing':
      return 'bg-blue-100 text-blue-800 border-blue-200';
    case 'completed':
      return 'bg-green-100 text-green-800 border-green-200';
    case 'failed':
      return 'bg-red-100 text-red-800 border-red-200';
    default:
      return 'bg-gray-100 text-gray-800 border-gray-200';
  }
};

const getStatusLabel = (status: string) => {
  switch (status) {
    case 'queued':
      return 'Queued';
    case 'processing':
      return 'Processing';
    case 'completed':
      return 'Completed';
    case 'failed':
      return 'Failed';
    default:
      return status;
  }
};