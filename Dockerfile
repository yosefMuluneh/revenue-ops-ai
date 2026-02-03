FROM python:3.11-slim

# Install uv directly from the official binaries
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Set working directory
WORKDIR /app

# Enable bytecode compilation for faster startups
ENV UV_COMPILE_BYTECODE=1
# Copy only the files needed for installation to cache layers
COPY pyproject.toml uv.lock ./

# Install dependencies without installing the project itself (for caching)
RUN uv sync --frozen --no-install-project

# Copy the rest of your code
COPY . .

# Final sync to include the project code
RUN uv sync --frozen

# Use 'uv run' to ensure the virtualenv is active
CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]