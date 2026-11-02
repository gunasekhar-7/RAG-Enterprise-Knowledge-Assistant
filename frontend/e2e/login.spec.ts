import { test, expect } from '@playwright/test';

test.describe('Login Flow', () => {
  test('should allow a user to login and redirect to the dashboard', async ({ page }) => {
    // Mock the login API call
    await page.route('**/api/v1/auth/login', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          access_token: 'mocked-token',
        }),
      });
    });

    // Mock the auth/me API call
    await page.route('**/api/v1/auth/me', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: '1',
          email: 'test@example.com',
          full_name: 'Test User',
          role: 'Employee',
          tenant_id: '1',
        }),
      });
    });

    // Visit the login page
    await page.goto('/login');

    // Fill in the login form
    await page.fill('input[type="email"]', 'test@example.com');
    await page.fill('input[type="password"]', 'password123');

    // Submit the form
    await page.click('button[type="submit"]');

    // Wait for navigation to the dashboard or chat page
    await expect(page).toHaveURL(/.*\/(dashboard|chat)/, { timeout: 5000 });
  });
});
