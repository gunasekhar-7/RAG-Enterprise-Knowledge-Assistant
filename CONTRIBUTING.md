# Contributing to RAG Enterprise Knowledge Assistant

Thank you for considering contributing to this project! Please read the following guidelines to help us maintain a high-quality codebase.

## Development Setup

1. Fork the repository and clone your fork locally.
2. Ensure you have the following installed:
   - Docker and Docker Compose
   - Node.js (v18 or later)
   - Python (v3.12 or later)
   - Git

3. Copy the example environment file and adjust as needed:
   ```bash
   cp .env.example .env
   ```

4. Start the infrastructure services (PostgreSQL, Redis, MinIO):
   ```bash
   docker compose up -d
   ```

5. Backend setup:
   ```bash
   cd backend
   python -m venv .venv
   source .venv/bin/activate  # On Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   alembic upgrade head  # Apply database migrations
   ```

6. Frontend setup:
   ```bash
   cd frontend
   npm install
   ```

## Running the Application

To run the full stack in development:

1. Start the backend:
   ```bash
   cd backend
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```

2. Start the frontend:
   ```bash
   cd frontend
   npm run dev
   ```

The application will be available at:
- Frontend: http://localhost:5173
- Backend API: http://localhost:8000
- API Docs: http://localhost:8000/docs

## Running Tests

### Backend Tests
```bash
cd backend
pytest
```

### Frontend Tests
```bash
cd frontend
npm test
```

### Linting

### Backend
```bash
cd backend
ruff check .
```

### Frontend
```bash
cd frontend
npm run lint
```

## Making Changes

1. Create a new branch for your feature or bugfix:
   ```bash
   git checkout -b feature/your-feature-name
   ```

2. Make your changes, ensuring you follow the existing code style.
3. Add tests for any new functionality.
4. Run the test suite to ensure nothing is broken.
5. Commit your changes with a clear and descriptive message.
6. Push to your fork and open a pull request.

## Code Style

- Backend: Follows PEP 8 with Ruff for linting.
- Frontend: Follows TypeScript ESLint rules and Prettier formatting.

## Reporting Issues

Please use the issue templates provided in the `.github/ISSUE_TEMPLATE` directory to report bugs or request features.

## License

By contributing, you agree that your contributions will be licensed under the MIT License.

Thank you for your contribution!