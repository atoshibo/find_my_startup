#!/bin/bash

# Setup script for Global Startup Radar

echo "Setting up Global Startup Radar..."

# Create data directories
mkdir -p backend/data/raw_pages
mkdir -p backend/data/exports
mkdir -p worker/data/raw_pages
mkdir -p worker/data/exports

# Copy .env.example if .env doesn't exist
if [ ! -f .env ]; then
    echo "Creating .env file from .env.example..."
    cp .env.example .env
    echo "Please edit .env and add your API keys!"
fi

# Initialize backend database
echo "Initializing database..."
cd backend
python -m backend.db.init_db
cd ..

echo "Setup complete!"
echo "Next steps:"
echo "1. Edit .env and add your API keys"
echo "2. Run 'docker-compose up' to start all services"
echo "3. Or run services individually (see README.md)"


