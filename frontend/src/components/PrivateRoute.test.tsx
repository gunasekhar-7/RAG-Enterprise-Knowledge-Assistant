import { render } from '@testing-library/react';
import { PrivateRoute } from './PrivateRoute';
import { useAuthStore } from '../store/authStore';
import { useLocation } from 'react-router-dom';

// Mock the useAuthStore hook
jest.mock('../store/authStore');
// Mock the useLocation hook
jest.mock('react-router-dom', () => ({
  ...jest.requireActual('react-router-dom'),
  useLocation: jest.fn(),
}));

describe('PrivateRoute Component', () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it('should redirect to login when not authenticated', () => {
    (useAuthStore as unknown as jest.Mock).mockReturnValue({
      isAuthenticated: false,
      isLoading: false,
    });

    const mockLocation = { pathname: '/protected', state: undefined };
    (useLocation as unknown as jest.Mock).mockReturnValue(mockLocation);

    const ChildComponent = () => <div>Child</div>;
    const { container } = render(
      <PrivateRoute>
        <ChildComponent />
      </PrivateRoute>
    );

    expect(container.querySelector('div')).not.toHaveTextContent('Child');
  });

  it('should render children when authenticated', () => {
    (useAuthStore as unknown as jest.Mock).mockReturnValue({
      isAuthenticated: true,
      isLoading: false,
    });

    const mockLocation = { pathname: '/protected', state: undefined };
    (useLocation as unknown as jest.Mock).mockReturnValue(mockLocation);

    const ChildComponent = () => <div>Child</div>;
    const { container } = render(
      <PrivateRoute>
        <ChildComponent />
      </PrivateRoute>
    );

    expect(container.querySelector('div')).toHaveTextContent('Child');
  });
});
