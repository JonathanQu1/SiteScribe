#!/bin/bash
# Start the SiteScribe API server

# Activate virtual environment if it exists
if [ -d "../.venv" ]; then
    source ../.venv/bin/activate
fi

# Set default port if not set
export PORT=${PORT:-8000}

# Run the server
python main.py

