#!/bin/bash

# SiteScribe Full Stack Setup & Run Script
# Sets up Python backend + Node.js frontend and runs both

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$SCRIPT_DIR/backend"
FRONTEND_DIR="$SCRIPT_DIR/frontend"
VENV_DIR="$BACKEND_DIR/venv"
REQUIREMENTS_FILE="$BACKEND_DIR/api/requirements.txt"

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${BLUE}╔════════════════════════════════════════╗${NC}"
echo -e "${BLUE}║         SiteScribe Full Setup          ║${NC}"
echo -e "${BLUE}╚════════════════════════════════════════╝${NC}"
echo

# ============================================
# BACKEND SETUP
# ============================================
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}  BACKEND SETUP (Python)${NC}"
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo

# Check if valid venv exists
if [ -f "$VENV_DIR/bin/activate" ]; then
    echo -e "${GREEN}✓${NC} Virtual environment exists"
    source "$VENV_DIR/bin/activate"
else
    # Find Python 3.10+ (prefers 3.12 LTS)
    find_python() {
        for cmd in python3.12 python3 python; do
            if command -v "$cmd" &> /dev/null; then
                version=$("$cmd" --version 2>&1 | grep -oP '\d+\.\d+')
                major=$(echo "$version" | cut -d. -f1)
                minor=$(echo "$version" | cut -d. -f2)
                if [[ "$major" -eq 3 && "$minor" -ge 10 ]]; then
                    echo "$cmd"
                    return 0
                fi
            fi
        done
        return 1
    }

    PYTHON_CMD=$(find_python)

    if [ -z "$PYTHON_CMD" ]; then
        echo -e "${RED}Error: Python 3.10+ not found.${NC}"
        echo "Please install Python 3.12 (LTS) or higher."
        echo "  Ubuntu/Debian: sudo apt install python3.12 python3.12-venv"
        echo "  Fedora: sudo dnf install python3.12"
        echo "  macOS: brew install python@3.12"
        exit 1
    fi

    PYTHON_VERSION=$($PYTHON_CMD --version)
    echo -e "${GREEN}✓${NC} Found $PYTHON_VERSION"

    # Remove broken venv if it exists
    if [ -d "$VENV_DIR" ]; then
        echo -e "${YELLOW}→${NC} Removing broken virtual environment..."
        rm -rf "$VENV_DIR"
    fi

    echo -e "${GREEN}→${NC} Creating virtual environment..."
    $PYTHON_CMD -m venv "$VENV_DIR"
    echo -e "${GREEN}✓${NC} Virtual environment created"
    source "$VENV_DIR/bin/activate"

    echo -e "${GREEN}→${NC} Upgrading pip..."
    pip install --upgrade pip --quiet

    if [ -f "$REQUIREMENTS_FILE" ]; then
        echo -e "${GREEN}→${NC} Installing Python dependencies..."
        pip install -r "$REQUIREMENTS_FILE"
        echo -e "${GREEN}✓${NC} Python dependencies installed!"
    else
        echo -e "${RED}Error: $REQUIREMENTS_FILE not found${NC}"
        exit 1
    fi
fi

echo

# ============================================
# FRONTEND SETUP
# ============================================
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}  FRONTEND SETUP (Node.js)${NC}"
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo

# Check Node.js
if ! command -v node &> /dev/null; then
    echo -e "${RED}Error: Node.js is not installed.${NC}"
    echo "Please install Node.js 18+ from https://nodejs.org/"
    exit 1
fi

NODE_VERSION=$(node --version)
NPM_VERSION=$(npm --version)
echo -e "${GREEN}✓${NC} Found Node.js $NODE_VERSION, npm $NPM_VERSION"

cd "$FRONTEND_DIR"
echo -e "${GREEN}→${NC} Installing npm dependencies..."
npm install
echo -e "${GREEN}✓${NC} npm dependencies installed!"

echo

# ============================================
# START SERVERS
# ============================================
echo -e "${BLUE}╔════════════════════════════════════════╗${NC}"
echo -e "${BLUE}║       Starting SiteScribe              ║${NC}"
echo -e "${BLUE}╚════════════════════════════════════════╝${NC}"
echo
echo -e "  Backend API:  ${YELLOW}http://localhost:8000${NC}"
echo -e "  Frontend:     ${YELLOW}http://localhost:3000${NC}"
echo
echo -e "Press ${YELLOW}Ctrl+C${NC} to stop all servers."
echo

# Start backend in background
cd "$BACKEND_DIR/api"
source "$VENV_DIR/bin/activate"
uvicorn main:app --reload --host 0.0.0.0 --port 8000 &
BACKEND_PID=$!

# Start frontend
cd "$FRONTEND_DIR"
npm run dev &
FRONTEND_PID=$!

# Cleanup on exit
cleanup() {
    echo
    echo -e "${YELLOW}Shutting down...${NC}"
    kill $BACKEND_PID 2>/dev/null
    kill $FRONTEND_PID 2>/dev/null
    exit 0
}

trap cleanup SIGINT SIGTERM

# Wait for both processes
wait

1