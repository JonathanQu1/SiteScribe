#!/bin/bash
# ============================================
# SiteScribe - End-to-End Startup Script
# ============================================
# Starts both the backend API and frontend server
#
# Usage:
#   ./start_all.sh           # Start both services
#   ./start_all.sh --backend # Start only backend
#   ./start_all.sh --frontend # Start only frontend
#   ./start_all.sh --stop    # Stop all services
#   ./start_all.sh --setup   # Setup only (create venv, install deps)
# ============================================

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Get project root directory
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$PROJECT_ROOT/backend"
BACKEND_API_DIR="$PROJECT_ROOT/backend/api"
FRONTEND_DIR="$PROJECT_ROOT/frontend"
VENV_DIR="$PROJECT_ROOT/.venv"

# Default ports
BACKEND_PORT=${BACKEND_PORT:-8000}
FRONTEND_PORT=${FRONTEND_PORT:-3000}

# PID files for tracking processes
PID_DIR="$PROJECT_ROOT/.pids"
BACKEND_PID_FILE="$PID_DIR/backend.pid"
FRONTEND_PID_FILE="$PID_DIR/frontend.pid"

# Log directory
LOG_DIR="$PROJECT_ROOT/logs"

print_header() {
    echo -e "${BLUE}"
    echo "============================================"
    echo "         SiteScribe Startup Script         "
    echo "============================================"
    echo -e "${NC}"
}

print_status() {
    echo -e "${GREEN}[✓]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[!]${NC} $1"
}

print_error() {
    echo -e "${RED}[✗]${NC} $1"
}

# Check if a port is in use
is_port_in_use() {
    lsof -i:$1 >/dev/null 2>&1
}

# Ensure directories exist
ensure_dirs() {
    mkdir -p "$PID_DIR"
    mkdir -p "$LOG_DIR"
}

# Setup Python virtual environment
setup_venv() {
    if [ ! -d "$VENV_DIR" ]; then
        echo -e "${BLUE}Creating Python virtual environment...${NC}"
        python3 -m venv "$VENV_DIR"
        print_status "Virtual environment created at $VENV_DIR"
    else
        print_status "Virtual environment already exists"
    fi
}

# Activate virtual environment
activate_venv() {
    if [ -d "$VENV_DIR" ]; then
        source "$VENV_DIR/bin/activate"
        return 0
    else
        print_warning "No virtual environment found at $VENV_DIR"
        return 1
    fi
}

# Install Python dependencies
install_python_deps() {
    echo -e "${BLUE}Installing Python dependencies...${NC}"
    
    if [ ! -f "$BACKEND_API_DIR/requirements.txt" ]; then
        print_error "requirements.txt not found at $BACKEND_API_DIR"
        return 1
    fi
    
    # Activate venv first
    activate_venv || return 1
    
    # Upgrade pip
    pip install --upgrade pip > /dev/null 2>&1
    
    # Install requirements
    pip install -r "$BACKEND_API_DIR/requirements.txt"
    
    if [ $? -eq 0 ]; then
        print_status "Python dependencies installed successfully"
    else
        print_error "Failed to install Python dependencies"
        return 1
    fi
}

# Install Node.js dependencies
install_node_deps() {
    echo -e "${BLUE}Installing Node.js dependencies...${NC}"
    
    if [ ! -d "$FRONTEND_DIR" ]; then
        print_error "Frontend directory not found at $FRONTEND_DIR"
        return 1
    fi
    
    cd "$FRONTEND_DIR"
    
    if [ ! -f "package.json" ]; then
        print_error "package.json not found in frontend directory"
        return 1
    fi
    
    npm install
    
    if [ $? -eq 0 ]; then
        print_status "Node.js dependencies installed successfully"
    else
        print_error "Failed to install Node.js dependencies"
        return 1
    fi
    
    cd "$PROJECT_ROOT"
}

# Full setup: create venv and install all dependencies
setup_all() {
    echo -e "${BLUE}Setting up SiteScribe...${NC}"
    echo ""
    
    # Check for Python
    if ! command -v python3 &> /dev/null; then
        print_error "Python 3 is not installed. Please install Python 3.9+ first."
        exit 1
    fi
    
    # Check for Node.js
    if ! command -v node &> /dev/null; then
        print_error "Node.js is not installed. Please install Node.js 18+ first."
        exit 1
    fi
    
    # Check for npm
    if ! command -v npm &> /dev/null; then
        print_error "npm is not installed. Please install npm first."
        exit 1
    fi
    
    print_status "Python version: $(python3 --version)"
    print_status "Node version: $(node --version)"
    print_status "npm version: $(npm --version)"
    echo ""
    
    # Setup Python
    setup_venv
    install_python_deps
    echo ""
    
    # Setup Node.js
    install_node_deps
    echo ""
    
    print_status "Setup complete!"
    echo ""
    echo -e "  ${YELLOW}To start SiteScribe:${NC} ./start_all.sh"
    echo ""
}

# Check if setup is needed and run it
ensure_setup() {
    local needs_setup=false
    
    # Check if venv exists
    if [ ! -d "$VENV_DIR" ]; then
        needs_setup=true
    fi
    
    # Check if node_modules exists
    if [ ! -d "$FRONTEND_DIR/node_modules" ]; then
        needs_setup=true
    fi
    
    if [ "$needs_setup" = true ]; then
        echo -e "${YELLOW}First time setup detected. Installing dependencies...${NC}"
        echo ""
        setup_all
    fi
}

# Stop services
stop_services() {
    echo -e "${YELLOW}Stopping SiteScribe services...${NC}"
    
    # Stop backend
    if [ -f "$BACKEND_PID_FILE" ]; then
        BACKEND_PID=$(cat "$BACKEND_PID_FILE")
        if kill -0 "$BACKEND_PID" 2>/dev/null; then
            kill "$BACKEND_PID" 2>/dev/null || true
            print_status "Backend stopped (PID: $BACKEND_PID)"
        fi
        rm -f "$BACKEND_PID_FILE"
    fi
    
    # Stop frontend
    if [ -f "$FRONTEND_PID_FILE" ]; then
        FRONTEND_PID=$(cat "$FRONTEND_PID_FILE")
        if kill -0 "$FRONTEND_PID" 2>/dev/null; then
            kill "$FRONTEND_PID" 2>/dev/null || true
            print_status "Frontend stopped (PID: $FRONTEND_PID)"
        fi
        rm -f "$FRONTEND_PID_FILE"
    fi
    
    # Also kill any processes on the ports
    if is_port_in_use $BACKEND_PORT; then
        print_warning "Killing process on port $BACKEND_PORT"
        lsof -ti:$BACKEND_PORT | xargs kill -9 2>/dev/null || true
    fi
    
    if is_port_in_use $FRONTEND_PORT; then
        print_warning "Killing process on port $FRONTEND_PORT"
        lsof -ti:$FRONTEND_PORT | xargs kill -9 2>/dev/null || true
    fi
    
    print_status "All services stopped"
}

# Start backend
start_backend() {
    echo -e "${BLUE}Starting Backend API...${NC}"
    
    ensure_dirs
    
    # Ensure venv exists and dependencies are installed
    if [ ! -d "$VENV_DIR" ]; then
        print_warning "Virtual environment not found. Running setup..."
        setup_venv
        install_python_deps
    fi
    
    # Check if port is already in use
    if is_port_in_use $BACKEND_PORT; then
        print_warning "Port $BACKEND_PORT is already in use"
        read -p "Kill existing process? (y/n) " -n 1 -r
        echo
        if [[ $REPLY =~ ^[Yy]$ ]]; then
            lsof -ti:$BACKEND_PORT | xargs kill -9 2>/dev/null || true
            sleep 1
        else
            print_error "Cannot start backend - port in use"
            return 1
        fi
    fi
    
    cd "$BACKEND_API_DIR"
    
    # Activate virtual environment
    if ! activate_venv; then
        print_error "Failed to activate virtual environment"
        return 1
    fi
    print_status "Activated virtual environment"
    
    # Set environment variables
    export PORT=$BACKEND_PORT
    
    # Start the backend server in background (with venv activated)
    "$VENV_DIR/bin/python" main.py > "$LOG_DIR/backend.log" 2>&1 &
    BACKEND_PID=$!
    echo $BACKEND_PID > "$BACKEND_PID_FILE"
    
    # Wait a moment and check if it started
    sleep 2
    if kill -0 "$BACKEND_PID" 2>/dev/null; then
        print_status "Backend started on http://localhost:$BACKEND_PORT (PID: $BACKEND_PID)"
    else
        print_error "Backend failed to start. Check $LOG_DIR/backend.log for details"
        return 1
    fi
    
    cd "$PROJECT_ROOT"
}

# Start frontend
start_frontend() {
    echo -e "${BLUE}Starting Frontend...${NC}"
    
    ensure_dirs
    
    # Check if frontend directory exists
    if [ ! -d "$FRONTEND_DIR" ]; then
        print_error "Frontend directory not found at $FRONTEND_DIR"
        return 1
    fi
    
    # Ensure node_modules exists
    if [ ! -d "$FRONTEND_DIR/node_modules" ]; then
        print_warning "node_modules not found. Installing dependencies..."
        install_node_deps
    fi
    
    # Check if port is already in use
    if is_port_in_use $FRONTEND_PORT; then
        print_warning "Port $FRONTEND_PORT is already in use"
        read -p "Kill existing process? (y/n) " -n 1 -r
        echo
        if [[ $REPLY =~ ^[Yy]$ ]]; then
            lsof -ti:$FRONTEND_PORT | xargs kill -9 2>/dev/null || true
            sleep 1
        else
            print_error "Cannot start frontend - port in use"
            return 1
        fi
    fi
    
    cd "$FRONTEND_DIR"
    
    # Start the frontend server in background
    npm run dev > "$LOG_DIR/frontend.log" 2>&1 &
    FRONTEND_PID=$!
    echo $FRONTEND_PID > "$FRONTEND_PID_FILE"
    
    # Wait a moment and check if it started
    sleep 3
    if kill -0 "$FRONTEND_PID" 2>/dev/null; then
        print_status "Frontend started on http://localhost:$FRONTEND_PORT (PID: $FRONTEND_PID)"
    else
        print_error "Frontend failed to start. Check $LOG_DIR/frontend.log for details"
        return 1
    fi
    
    cd "$PROJECT_ROOT"
}

# Print service status
print_service_urls() {
    echo ""
    echo -e "${GREEN}============================================${NC}"
    echo -e "${GREEN}        SiteScribe is now running!         ${NC}"
    echo -e "${GREEN}============================================${NC}"
    echo ""
    echo -e "  ${BLUE}Frontend:${NC}  http://localhost:$FRONTEND_PORT"
    echo -e "  ${BLUE}Backend:${NC}   http://localhost:$BACKEND_PORT"
    echo -e "  ${BLUE}API Docs:${NC}  http://localhost:$BACKEND_PORT/docs"
    echo ""
    echo -e "  ${YELLOW}Logs:${NC}"
    echo -e "    Backend:  $LOG_DIR/backend.log"
    echo -e "    Frontend: $LOG_DIR/frontend.log"
    echo ""
    echo -e "  ${YELLOW}To stop:${NC} ./start_all.sh --stop"
    echo ""
}

# Main
print_header

case "$1" in
    --stop)
        stop_services
        ;;
    --setup)
        setup_all
        ;;
    --backend)
        start_backend
        echo ""
        echo -e "  ${BLUE}Backend:${NC}   http://localhost:$BACKEND_PORT"
        echo -e "  ${BLUE}API Docs:${NC}  http://localhost:$BACKEND_PORT/docs"
        echo ""
        ;;
    --frontend)
        start_frontend
        echo ""
        echo -e "  ${BLUE}Frontend:${NC}  http://localhost:$FRONTEND_PORT"
        echo ""
        ;;
    --help|-h)
        echo "Usage: ./start_all.sh [option]"
        echo ""
        echo "Options:"
        echo "  (no option)   Start both frontend and backend (auto-setup if needed)"
        echo "  --setup       Setup only: create venv and install all dependencies"
        echo "  --backend     Start only the backend API"
        echo "  --frontend    Start only the frontend"
        echo "  --stop        Stop all services"
        echo "  --help        Show this help message"
        echo ""
        echo "Environment Variables:"
        echo "  BACKEND_PORT  Backend API port (default: 8000)"
        echo "  FRONTEND_PORT Frontend port (default: 3000)"
        echo ""
        echo "First Run:"
        echo "  The script will automatically create a Python virtual environment"
        echo "  and install all dependencies on first run."
        echo ""
        echo "  Or run './start_all.sh --setup' to setup without starting services."
        ;;
    *)
        # Start both services
        start_backend
        start_frontend
        print_service_urls
        ;;
esac
