import React, { useState, useEffect, useCallback, useRef } from 'react';
import { UploadCloud, FileText, Trash2, Clock, CheckCircle, XCircle, AlertCircle, Loader2, RefreshCw, Eye, } from 'lucide-react';
import { apiClient } from '../api/client';
import { useAuthStore } from '../store/authStore';
import { DocumentDetails } from '../components/DocumentDetails';

interface Document {
  document_id: string;
  filename: string;
  status: string;
  created_at: string;
  token_count: number;
  processing_started_at?: string;
  processing_completed_at?: string;
  error_message?: string;
  storage_key?: string;
  elapsed_seconds?: number;
}

interface DocumentJob {
  document_id: string;
  filename: string;
  status: string;
  created_at: string;
  token_count: number;
  processing_started_at?: string;
  processing_completed_at?: string;
  error_message?: string;
  storage_key?: string;
  elapsed_seconds?: number;
  extra?: any;
}

export const Documents: React.FC = () => {
  const [documents, setDocuments] = useState<Document[]>([]);
  const [isUploading, setIsUploading] = useState(false);
  const [selectedDocument, setSelectedDocument] = useState<Document | null>(null);
  const [isDetailsOpen, setIsDetailsOpen] = useState(false);
  const [isRetrying, setIsRetrying] = useState(false);
  const [showUploadError, setShowUploadError] = useState<string | null>(null);
  const [isUploadingProgress, setIsUploadingProgress] = useState(false);
  const { user } = useAuthStore();

  const jobPollingRef = useRef<{ [key: string]: NodeJS.Timeout | null }>({});
  const lastFetchRef = useRef<number>(0);
  const uploadInputRef = useRef<HTMLInputElement>(null);

  // Enhanced polling for document processing with exponential backoff
  useEffect(() => {
    const fetchDocuments = async () => {
      try {
        const res = await apiClient.get('/documents');
        setDocuments(res.data);
        lastFetchRef.current = Date.now();
        
        // Start/stop individual job polling based on processing status
        res.data.forEach((doc: Document) => {
          if (doc.status === 'processing') {
            if (!jobPollingRef.current[doc.document_id]) {
              jobPollingRef.current[doc.document_id] = setTimeout(() => {
                fetchSingleDocument(doc.document_id);
              }, 5000); // Start with 5 seconds for processing docs
            }
          } else if (jobPollingRef.current[doc.document_id]) {
            const timer = jobPollingRef.current[doc.document_id]; if (timer) clearTimeout(timer);
            jobPollingRef.current[doc.document_id] = null;
          }
        });
        
        // Clean up polling for documents that are no longer in the list
        Object.keys(jobPollingRef.current).forEach((docId) => {
          if (!res.data.some((doc: Document) => doc.document_id === docId)) {
            if (jobPollingRef.current[docId]) {
              clearTimeout(jobPollingRef.current[docId]);
              jobPollingRef.current[docId] = null;
            }
          }
        });
      } catch (err) {
        console.error('Failed to fetch documents:', err);
      }
    };

    // Initial fetch
    fetchDocuments();
    
    // Global poll every 30 seconds for new uploads
    const globalPollTimer = setInterval(fetchDocuments, 30000);
    
    return () => {
      clearInterval(globalPollTimer);
      Object.values(jobPollingRef.current).forEach((timeout) => {
        if (timeout) clearTimeout(timeout);
      });
    };
  }, []);

  const fetchSingleDocument = useCallback(async (documentId: string) => {
    try {
      const response = await apiClient.get<DocumentJob>(`/documents/${documentId}/job`);
      const updatedDoc = response.data;
      
      setDocuments((prev) =>
        prev.map((doc) =>
          doc.document_id === documentId ? { ...doc, ...updatedDoc } : doc
        )
      );
      
      // Schedule next poll if still processing
      if (updatedDoc.status === 'processing') {
        jobPollingRef.current[documentId] = setTimeout(() => {
          fetchSingleDocument(documentId);
        }, 10000); // Faster polling during processing
      }
    } catch (err) {
      console.error(`Failed to fetch job status for document ${documentId}:`, err);
      // If error, schedule retry after longer delay
      if (jobPollingRef.current[documentId]) {
        clearTimeout(jobPollingRef.current[documentId]);
        jobPollingRef.current[documentId] = setTimeout(() => {
          fetchSingleDocument(documentId);
        }, 30000); // Wait 30 seconds before retry on error
      }
    }
  }, []);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    // Validate file type
    const allowedTypes = ['application/pdf', 'text/plain', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'];
    if (!allowedTypes.includes(file.type)) {
      setShowUploadError('Invalid file type. Only PDF, TXT, and DOCX files are allowed.');
      return;
    }

    // Validate file size (10MB limit)
    if (file.size > 10 * 1024 * 1024) {
      setShowUploadError('File size exceeds 10MB limit.');
      return;
    }

    const formData = new FormData();
    formData.append('file', file);

    setIsUploading(true);
    setIsUploadingProgress(true);
    setShowUploadError(null);
    try {
      const res = await apiClient.post('/documents/upload', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      // Immediately start polling for the new document
      if (res.data.document_id) {
        jobPollingRef.current[res.data.document_id] = setTimeout(() => {
          fetchSingleDocument(res.data.document_id);
        }, 5000);
      }
      setShowUploadError(null);
    } catch (err: any) {
      console.error(err);
      let errorMessage = 'Upload failed. Must be Manager+ role and a valid file type.';
      if (err.response?.data?.detail) {
        errorMessage = err.response.data.detail;
      } else if (err.message) {
        errorMessage = err.message;
      }
      setShowUploadError(errorMessage);
    } finally {
      setIsUploading(false);
      setIsUploadingProgress(false);
      // Reset file input
      if (uploadInputRef.current) {
        uploadInputRef.current.value = '';
      }
    }
  };

  const handleDelete = async (id: string) => {
    if (!window.confirm('Are you sure you want to delete this document? This will remove all processed data.')) return;
    try {
      await apiClient.delete(`/documents/${id}`);
      // Stop any active polling for this document
      if (jobPollingRef.current[id]) {
        clearTimeout(jobPollingRef.current[id]);
        jobPollingRef.current[id] = null;
      }
      setDocuments((prev) => prev.filter((doc) => doc.document_id !== id));
    } catch (err: any) {
      console.error(err);
      let errorMessage = 'Delete failed. Must be Administrator role.';
      if (err.response?.data?.detail) {
        errorMessage = err.response.data.detail;
      } else if (err.message) {
        errorMessage = err.message;
      }
      alert(errorMessage);
    }
  };

  const handleRetry = async (docId: string) => {
    if (!window.confirm('Are you sure you want to retry processing this document?')) return;
    setIsRetrying(true);
    try {
      // Call retry endpoint
      await apiClient.post(`/documents/${docId}/retry`);
      // retry count updated
      // Start polling immediately after retry
      jobPollingRef.current[docId] = setTimeout(() => {
        fetchSingleDocument(docId);
      }, 5000);
    } catch (err: any) {
      console.error(err);
      let errorMessage = 'Retry failed. You may need to check document permissions.';
      if (err.response?.data?.detail) {
        errorMessage = err.response.data.detail;
      } else if (err.message) {
        errorMessage = err.message;
      }
      alert(errorMessage);
    } finally {
      setIsRetrying(false);
    }
  };

  const openDocumentDetails = (doc: Document) => {
    setSelectedDocument(doc);
    setIsDetailsOpen(true);
  };

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'queued':
        return <Clock className="w-5 h-5 text-yellow-600" />;
      case 'processing':
        return <Loader2 className="w-5 h-5 text-blue-600 animate-spin" />;
      case 'completed':
        return <CheckCircle className="w-5 h-5 text-green-600" />;
      case 'failed':
        return <XCircle className="w-5 h-5 text-red-600" />;
      default:
        return <FileText className="w-5 h-5 text-gray-400" />;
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

  const formatElapsedTime = (seconds?: number) => {
    if (!seconds) return 'N/A';
    const minutes = Math.floor(seconds / 60);
    const remainingSeconds = seconds % 60;
    if (minutes > 0) {
      return `${minutes}m ${remainingSeconds}s`;
    }
    return `${seconds}s`;
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'Escape' && isDetailsOpen) {
      setIsDetailsOpen(false);
      setSelectedDocument(null);
    }
  };

  return (
    <div className="p-8 h-full overflow-y-auto" onKeyDown={handleKeyDown}>
      <div className="flex justify-between items-center mb-6">
        <div>
          <h2 className="text-2xl font-bold text-gray-800">Document Management</h2>
          <p className="text-sm text-gray-500">Manage knowledge base files for your tenant.</p>
        </div>
        
        {['Manager', 'Administrator'].includes(user?.role || '') && (
          <div className="relative group">
            <input
              type="file"
              ref={uploadInputRef}
              onChange={handleFileUpload}
              disabled={isUploading}
              className="absolute inset-0 w-full h-full opacity-0 cursor-pointer disabled:cursor-not-allowed"
              accept=".pdf,.txt,.docx"
              aria-label="Select file to upload"
            />
            <button
              disabled={isUploading}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  uploadInputRef.current?.click();
                }
              }}
              className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-md hover:bg-blue-700 disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2"
              aria-haspopup="listbox"
              aria-expanded={false}
            >
              <UploadCloud className="w-5 h-5" />
              {isUploadingProgress ? 'Uploading...' : 'Upload Document'}
            </button>
            {showUploadError && (
              <div className="absolute left-0 mt-2 w-full bg-red-50 border border-red-200 text-red-600 px-3 py-2 rounded text-sm z-10">
                <AlertCircle className="w-4 h-4 mr-2" />
                <span>{showUploadError}</span>
              </div>
            )}
          </div>
        )}
      </div>

      <div className="bg-white border border-gray-200 rounded-lg shadow-sm overflow-hidden">
        <div className="p-4">
          {documents.length === 0 ? (
            <div className="text-center py-8">
              <FileText className="w-16 h-16 mx-auto mb-4 opacity-20" />
              <p className="mb-2 text-lg font-medium text-gray-500">No documents found</p>
              <p className="text-sm text-gray-400">Upload one to get started</p>
              <button
                onClick={() => uploadInputRef.current?.click()}
                disabled={isUploading}
                className="mt-4 px-4 py-2 bg-blue-600 text-white rounded-md hover:bg-blue-700 disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                {isUploading ? 'Uploading...' : 'Upload Document'}
              </button>
            </div>
          ) : (
            <table className="min-w-full divide-y divide-gray-200">
              <thead className="bg-gray-50">
                <tr>
                  <th scope="col" className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">File Name</th>
                  <th scope="col" className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Status</th>
                  <th scope="col" className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Progress</th>
                  <th scope="col" className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Elapsed</th>
                  <th scope="col" className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">Date Uploaded</th>
                  <th scope="col" className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">Actions</th>
                </tr>
              </thead>
              <tbody className="bg-white divide-y divide-gray-200">
                {documents.map((doc) => (
                  <tr 
                    key={doc.document_id} 
                    className="hover:bg-gray-50 transition-colors duration-150"
                    onClick={() => {
                      if (doc.status === 'completed') {
                        openDocumentDetails(doc);
                      }
                    }}
                    role="row"
                    aria-selected={doc.status === 'completed'}
                    tabIndex={doc.status === 'completed' ? 0 : -1}
                  >
                    <td className="px-6 py-4 whitespace-nowrap">
                      <div className="flex items-center space-x-3">
                        {getStatusIcon(doc.status)}
                        <div>
                          <span className="text-sm font-medium text-gray-900 block">{doc.filename}</span>
                          {doc.status === 'failed' && doc.error_message && (
                            <div className="text-xs text-red-600 block mt-1 max-w-xs truncate" 
                                 title={doc.error_message}
                                 aria-describedby={`error-${doc.document_id}`}>
                              {doc.error_message}
                            </div>
                          )}
                        </div>
                      </div>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <span className={`px-2 py-1 inline-flex text-xs leading-5 font-semibold rounded-full border ${getStatusColor(doc.status)}`}>
                        {getStatusLabel(doc.status)}
                      </span>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      {doc.status === 'processing' && (
                        <div className="flex items-center space-x-3">
                          <div className="w-32 bg-gray-200 rounded-full h-2.5">
                            <div 
                              className="bg-blue-600 h-2.5 rounded-full transition-all duration-300" 
                              style={{ width: doc.token_count > 0 ? Math.min(100, (doc.token_count / 5000) * 100) : 30 }}
                            ></div>
                          </div>
                          <span className="text-xs text-gray-600">
                            {doc.token_count > 0 ? `${doc.token_count} tokens` : 'Processing...'}
                          </span>
                        </div>
                      )}
                      {doc.status === 'completed' && (
                        <div className="flex items-center space-x-2">
                          <CheckCircle className="w-4 h-4 text-green-600" />
                          <span className="text-xs text-gray-600">
                            {doc.token_count} tokens processed
                          </span>
                        </div>
                      )}
                      {doc.status === 'queued' && (
                        <div className="flex items-center space-x-2">
                          <Clock className="w-4 h-4 text-yellow-600" />
                          <span className="text-xs text-gray-600">Waiting in queue</span>
                        </div>
                      )}
                      {doc.status === 'failed' && (
                        <div className="flex items-center space-x-2">
                          <AlertCircle className="w-4 h-4 text-red-600" />
                          <span className="text-xs text-red-600">Processing failed</span>
                        </div>
                      )}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500 font-mono">
                      {formatElapsedTime(doc.elapsed_seconds)}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                      {new Date(doc.created_at).toLocaleDateString()}
                      <div className="text-xs text-gray-400">
                        {new Date(doc.created_at).toLocaleTimeString()}
                      </div>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-right text-sm font-medium space-x-2">
                      <div className="flex items-center justify-end">
                        {doc.status === 'completed' && (
                          <button 
                            onClick={() => openDocumentDetails(doc)}
                            className="p-1.5 text-blue-600 hover:text-blue-900 transition-colors focus:outline-none focus:ring-2 focus:ring-blue-200"
                            title="View document details and citations"
                            aria-label={`View details for ${doc.filename}`}
                          >
                            <Eye className="w-5 h-5" />
                          </button>
                        )}
                        {doc.status === 'failed' && (
                          <button 
                            onClick={() => handleRetry(doc.document_id)}
                            disabled={isRetrying}
                            className="p-1.5 text-green-600 hover:text-green-900 disabled:opacity-50 transition-colors focus:outline-none focus:ring-2 focus:ring-green-200"
                            title="Retry processing"
                            aria-label={`Retry processing for ${doc.filename}`}
                          >
                            <RefreshCw className="w-5 h-5" />
                          </button>
                        )}
                        {['Administrator'].includes(user?.role || '') && (
                          <button 
                            onClick={() => handleDelete(doc.document_id)}
                            className="p-1.5 text-red-600 hover:text-red-900 transition-colors focus:outline-none focus:ring-2 focus:ring-red-200"
                            title="Delete document"
                            aria-label={`Delete ${doc.filename}`}
                          >
                            <Trash2 className="w-5 h-5" />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      {/* Document Details Panel */}
      {selectedDocument && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm">
          <div className="relative w-full max-w-2xl max-h-[90vh] overflow-hidden">
            <button
              onClick={() => {
                setIsDetailsOpen(false);
                setSelectedDocument(null);
              }}
              className="absolute top-2 right-2 z-20 p-2 rounded-full bg-white/80 hover:bg-white/90 transition-colors"
              aria-label="Close document details"
            >
              <XCircle className="w-6 h-6 text-gray-500 hover:text-gray-700" />
            </button>
            <div className="bg-white rounded-lg shadow-xl overflow-y-auto h-full w-full">
              <DocumentDetails
                documentId={selectedDocument.document_id}
                onClose={() => {
                  setIsDetailsOpen(false);
                  setSelectedDocument(null);
                }}
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
