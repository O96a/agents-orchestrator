# Contributing to Agents Orchestrator

Thank you for your interest in contributing to Agents Orchestrator! This document provides guidelines and instructions for contributing.

## Table of Contents

- [Code of Conduct](#code-of-conduct)
- [Getting Started](#getting-started)
- [Development Setup](#development-setup)
- [How to Contribute](#how-to-contribute)
- [Pull Request Process](#pull-request-process)
- [Coding Standards](#coding-standards)
- [Testing Guidelines](#testing-guidelines)
- [Documentation](#documentation)
- [Community](#community)

## Code of Conduct

This project and everyone participating in it is governed by our commitment to providing a welcoming and inclusive environment. By participating, you are expected to uphold this standard. Please be respectful, constructive, and professional in all interactions.

## Getting Started

1. **Fork the repository** on GitHub
2. **Clone your fork** locally:
   ```bash
   git clone https://github.com/YOUR_USERNAME/agents-orchestrator.git
   cd agents-orchestrator
   ```
3. **Set up the upstream remote**:
   ```bash
   git remote add upstream https://github.com/ORIGINAL_OWNER/agents-orchestrator.git
   ```

## Development Setup

### Prerequisites

- **Docker** and **Docker Compose** (v2.0+)
- **Python 3.12+** (for local development)
- **Node.js 18+** and **pnpm** (for dashboard development)
- **Ollama** (for local LLM inference)

### Quick Start

```bash
# Copy environment template
cp .env.example .env

# Edit .env with your settings
# Required: POSTGRES_PASSWORD, REDIS_PASSWORD, SECRET_KEY

# Start development stack
docker compose -f infra/docker/compose.dev.yml up -d

# Install Python dependencies (for local development)
pip install -r apps/api/requirements.txt

# Install dashboard dependencies
cd apps/dashboard && pnpm install && cd ../..

# Run tests
pytest tests/
```

### Environment Variables

See `.env.example` for all available configuration options. Key variables:

| Variable | Description | Required |
|----------|-------------|----------|
| `POSTGRES_PASSWORD` | PostgreSQL superuser password | Yes |
| `REDIS_PASSWORD` | Redis authentication password | Yes |
| `SECRET_KEY` | FastAPI session encryption key | Yes |
| `OLLAMA_BASE_URL` | Ollama API endpoint | No (default: http://host.docker.internal:11434) |

## How to Contribute

### Reporting Bugs

1. **Search existing issues** to avoid duplicates
2. **Use the bug report template** when creating new issues
3. **Include detailed information**:
   - Steps to reproduce
   - Expected vs actual behavior
   - Environment details (OS, Docker version, etc.)
   - Relevant logs or screenshots

### Suggesting Enhancements

1. **Search existing issues** for similar suggestions
2. **Use the feature request template**
3. **Describe the use case** and expected behavior
4. **Explain why this would benefit** the project

### Submitting Code Changes

1. **Create a feature branch** from `main`:
   ```bash
   git checkout -b feature/your-feature-name
   ```

2. **Make your changes** following our coding standards

3. **Add or update tests** for your changes

4. **Update documentation** if needed

5. **Commit with clear messages**:
   ```
   feat: add support for custom agent templates
   fix: resolve memory leak in metrics collector
   docs: update API reference for new endpoints
   ```

## Pull Request Process

1. **Ensure all tests pass**:
   ```bash
   pytest tests/ --cov=apps/api --cov-report=term-missing
   ```

2. **Update the CHANGELOG** (if applicable)

3. **Request review** from maintainers

4. **Address review feedback** promptly

5. **Maintain a clean commit history** (squash if needed)

### PR Checklist

- [ ] Code follows project style guidelines
- [ ] All new code has appropriate tests
- [ ] All tests pass locally
- [ ] Documentation updated (if applicable)
- [ ] CHANGELOG updated (if applicable)
- [ ] No new warnings or errors
- [ ] PR description clearly describes changes

## Coding Standards

### Python

- **Style**: Follow [PEP 8](https://peps.python.org/pep-0008/) with line length 100
- **Formatting**: Use [Black](https://black.readthedocs.io/) for formatting
- **Imports**: Use `isort` for import sorting
- **Type hints**: Required for all function signatures
- **Docstrings**: Use Google-style docstrings for public APIs

```python
def example_function(param: str, optional: int = 0) -> dict[str, Any]:
    """Brief description of function.

    Longer description if needed.

    Args:
        param: Description of param.
        optional: Description of optional parameter.

    Returns:
        Description of return value.

    Raises:
        ValueError: When param is invalid.
    """
    ...
```

### TypeScript/React

- **Style**: Follow the existing codebase patterns
- **Formatting**: Use Prettier with project config
- **Components**: Use functional components with hooks
- **Types**: Prefer explicit types over `any`

### Docker

- **Images**: Use specific version tags, not `latest`
- **Security**: Run containers as non-root user
- **Layers**: Minimize layers, use multi-stage builds

## Testing Guidelines

### Unit Tests

- Place tests in `tests/unit/` mirroring the source structure
- Use `pytest` fixtures for common setup
- Mock external dependencies (Docker, Redis, PostgreSQL)
- Aim for >80% code coverage

### Integration Tests

- Place tests in `tests/integration/`
- Use test containers or mocks for external services
- Clean up resources after tests

### Running Tests

```bash
# All tests
pytest tests/

# Specific test file
pytest tests/unit/test_agent_core.py

# With coverage
pytest tests/ --cov=apps/api --cov-report=html

# Verbose output
pytest tests/ -v --tb=short
```

## Documentation

### Code Documentation

- **Docstrings**: Required for all public modules, classes, and functions
- **Comments**: Use for "why", not "what"
- **Type hints**: Self-documenting code

### Project Documentation

- **README.md**: Keep updated with new features
- **docs/**: Architecture decisions, roadmap, phase docs
- **API docs**: Update OpenAPI schemas and descriptions

## Community

- **Issues**: Use GitHub Issues for bug reports and feature requests
- **Discussions**: Use GitHub Discussions for questions and ideas
- **Pull Requests**: Submit contributions via PRs

---

Thank you for contributing to Agents Orchestrator! 🚀