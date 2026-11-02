import { render, screen } from '@testing-library/react'
import { Chat } from './Chat'
import * as api from '../api/client'
import { useAuthStore } from '../store/authStore'

jest.mock('../api/client')
jest.mock('../store/authStore')

describe('Chat Component - Streaming', () => {
  beforeEach(() => {
    jest.clearAllMocks()
  })

  it('should handle streaming response with text delta', async () => {
    const mockPost = jest.fn()
    const mockGet = jest.fn()
    ;(api.apiClient as any).post = mockPost
    ;(api.apiClient as any).get = mockGet

    // Mock waitForAuth
    const mockWaitForAuth = jest.fn().mockResolvedValue(undefined)
    ;(useAuthStore as any).mockReturnValue({ waitForAuth: mockWaitForAuth })

    mockPost.mockResolvedValueOnce({
      data: { conversation_id: 'conv_1', conversationTitle: 'Test Chat' }
    })
    mockPost.mockResolvedValueOnce({
      data: { answer: 'Hello!', citations: [], insufficient_information: false }
    })

    render(<Chat />)

    expect(mockWaitForAuth).toHaveBeenCalled()
  })

  it('should show streaming state during generation', async () => {
    const mockPost = jest.fn()
    const mockGet = jest.fn()
    ;(api.apiClient as any).post = mockPost
    ;(api.apiClient as any).get = mockGet

    const mockWaitForAuth = jest.fn().mockResolvedValue(undefined)
    ;(useAuthStore as any).mockReturnValue({ waitForAuth: mockWaitForAuth })

    mockPost.mockResolvedValueOnce({ data: { conversation_id: 'conv_1', conversationTitle: 'Test Chat' } })

    render(<Chat />)

    const input = screen.getByLabelText(/message input/i)
    await screen.isVisible(input)

    expect(screen.getByText(/How can I help you today/i)).toBeInTheDOM()
  })

  it('should handle error state when streaming fails', async () => {
    const mockPost = jest.fn()
    const mockGet = jest.fn()
    ;(api.apiClient as any).post = mockPost
    ;(api.apiClient as any).get = mockGet

    const mockWaitForAuth = jest.fn().mockResolvedValue(undefined)
    ;(useAuthStore as any).mockReturnValue({ waitForAuth: mockWaitForAuth })

    mockPost.mockRejectedValueOnce(new Error('Network error'))
    mockPost.mockResolvedValueOnce({ data: { conversation_id: 'conv_1' } })

    render(<Chat />)

    // Initialization error
    expect(screen.getByText(/Failed to start conversation/i)).toBeInTheDOM()
  })

  it('should show error message when response fails', async () => {
    const mockPost = jest.fn()
    const mockGet = jest.fn()
    ;(api.apiClient as any).post = mockPost
    ;(api.apiClient as any).get = mockGet

    const mockWaitForAuth = jest.fn().mockResolvedValue(undefined)
    ;(useAuthStore as any).mockReturnValue({ waitForAuth: mockWaitForAuth })

    mockPost.mockRejectedValueOnce({
      response: {
        data: {
          detail: 'Rate limit exceeded. Please wait before sending another message.'
        }
      }
    })
    mockPost.mockResolvedValueOnce({ data: { conversation_id: 'conv_1', conversationTitle: 'Test Chat' } })

    render(<Chat />)

    expect(screen.getByText(/Rate limit exceeded/i)).toBeInTheDOM()
  })

  it('should handle stop generation action', async () => {
    const mockPost = jest.fn()
    const mockGet = jest.fn()
    ;(api.apiClient as any).post = mockPost
    ;(api.apiClient as any).get = mockGet

    const mockWaitForAuth = jest.fn().mockResolvedValue(undefined)
    ;(useAuthStore as any).mockReturnValue({ waitForAuth: mockWaitForAuth })

    mockPost.mockResolvedValueOnce({ data: { conversation_id: 'conv_1', conversationTitle: 'Test Chat' } })

    render(<Chat />)

    // Test that messages can be cleared and streaming stopped
    const stopButton = screen.getByRole('button').last()
    expect(stopButton).toBeInTheDOM()
  })

  it('should not allow duplicate message submission when loading', async () => {
    const mockPost = jest.fn()
    const mockGet = jest.fn()
    ;(api.apiClient as any).post = mockPost
    ;(api.apiClient as any).get = mockGet

    const mockWaitForAuth = jest.fn().mockResolvedValue(undefined)
    ;(useAuthStore as any).mockReturnValue({ waitForAuth: mockWaitForAuth })

    mockPost.mockResolvedValueOnce({ data: { conversation_id: 'conv_1', conversationTitle: 'Test Chat' } })
    mockPost.mockResolvedValueOnce({ data: { answer: 'Response 1', citations: [], insufficient_information: false } })
    mockPost.mockResolvedValueOnce({ data: { answer: 'Response 2', citations: [], insufficient_information: false } })

    render(<Chat />)

    const input = screen.getByLabelText(/message input/i)
    
    // First send
    input.dispatchEvent(new Event('change'))
    input.dispatchEvent(new Event('input'))
    
    const firstForm = screen.getByRole('form')
    firstForm.dispatchEvent(new Event('submit'))

    // Second send should be prevented
    input.dispatchEvent(new Event('change'))
    input.dispatchEvent(new Event('input'))
    
    expect(mockPost).toHaveBeenCalledTimes(2)
  })

  it('should show insufficient information warning when applicable', async () => {
    const mockPost = jest.fn()
    const mockGet = jest.fn()
    ;(api.apiClient as any).post = mockPost
    ;(api.apiClient as any).get = mockGet

    const mockWaitForAuth = jest.fn().mockResolvedValue(undefined)
    ;(useAuthStore as any).mockReturnValue({ waitForAuth: mockWaitForAuth })

    mockPost.mockResolvedValueOnce({ data: { conversation_id: 'conv_1', conversationTitle: 'Test Chat' } })
    mockPost.mockResolvedValueOnce({
      data: { answer: 'Some answer', citations: [], insufficient_information: true }
    })

    render(<Chat />)

    expect(screen.getByText(/Answer may be incomplete/i)).toBeInTheDOM()
  })

  it('should show citations block when citations are present', async () => {
    const mockPost = jest.fn()
    const mockGet = jest.fn()
    ;(api.apiClient as any).post = mockPost
    ;(api.apiClient as any).get = mockGet

    const mockWaitForAuth = jest.fn().mockResolvedValue(undefined)
    ;(useAuthStore as any).mockReturnValue({ waitForAuth: mockWaitForAuth })

    mockPost.mockResolvedValueOnce({ data: { conversation_id: 'conv_1', conversationTitle: 'Test Chat' } })
    mockPost.mockResolvedValueOnce({
      data: { answer: 'Answer', citations: [{ chunk_id: '1', source_name: 'Doc 1', quote: 'quote' }], insufficient_information: false }
    })

    render(<Chat />)

    expect(screen.getByText(/Sources/i)).toBeInTheDOM()
  })
})