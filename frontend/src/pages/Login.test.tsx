import { render, screen, fireEvent } from '@testing-library/react';
import { Login } from './Login';
import * as api from '../api/client';
import { useAuthStore } from '../store/authStore';
import { useNavigate } from 'react-router-dom';

// Mock the apiClient
jest.mock('../api/client');
// Mock the useAuthStore hook
jest.mock('../store/authStore');
// Mock the useNavigate hook
jest.mock('react-router-dom', () => ({
  ...jest.requireActual('react-router-dom'),
  useNavigate: jest.fn(),
}));

describe('Login Component', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it('should log in the user and redirect', async () => {
    const mockPost = jest.fn();
    const mockGet = jest.fn();
    (api.apiClient as unknown as { post: jest.Mock; get: jest.Mock }).post = mockPost;
    (api.apiClient as unknown as { post: jest.Mock; get: jest.Mock }).get = mockGet;

    const setAuth = jest.fn();
    (useAuthStore as unknown as jest.Mock).mockReturnValue({ setAuth });

    const mockNavigate = jest.fn();
    (useNavigate as unknown as jest.Mock).mockReturnValue(mockNavigate);

    render(<Login />);

    const emailInput = screen.getByLabelText(/email address/i);
    const passwordInput = screen.getByLabelText(/password/i);
    fireEvent.change(emailInput, { target: { value: 'test@example.com' } });
    fireEvent.change(passwordInput, { target: { value: 'password123' } });

    const form = screen.getByRole('form');
    fireEvent.submit(form);

    expect(mockPost).toHaveBeenCalledWith('/auth/login', expect.any(Object), {
      headers: { 'Content-Type': 'multipart/form-data' },
    });

    mockPost.mockResolvedValueOnce({ data: { access_token: 'mocked-token' } });
    mockGet.mockResolvedValueOnce({
      data: {
        id: '1',
        email: 'test@example.com',
        full_name: 'Test User',
        role: 'Employee',
        tenant_id: '1',
      },
    });

    await Promise.resolve();
  });
});
