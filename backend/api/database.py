"""
SQLite Database Module for SiteScribe API

Persists datasets and their progress to SQLite for robustness and resumability.
"""

import sqlite3
import json
import logging
from pathlib import Path
from typing import Dict, List, Optional
from datetime import datetime
from contextlib import contextmanager

logger = logging.getLogger(__name__)


class DatasetDB:
    """SQLite database for storing datasets and their progress."""
    
    def __init__(self, db_path: str = "datasets.db"):
        """
        Initialize the database.
        
        Args:
            db_path: Path to SQLite database file
        """
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
    
    def _init_db(self):
        """Initialize database schema."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            
            # Datasets table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS datasets (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    progress REAL NOT NULL DEFAULT 0.0,
                    user_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    error TEXT,
                    websites_json TEXT NOT NULL
                )
            """)
            
            # Create indexes for faster queries
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_datasets_user_id 
                ON datasets(user_id)
            """)
            
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_datasets_status 
                ON datasets(status)
            """)
            
            # Website URLs table - stores all URLs scraped for each website in a dataset
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS website_urls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dataset_id TEXT NOT NULL,
                    website_index INTEGER NOT NULL,
                    url TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(dataset_id, website_index, url),
                    FOREIGN KEY (dataset_id) REFERENCES datasets(id) ON DELETE CASCADE
                )
            """)
            
            # Create indexes for faster queries
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_website_urls_dataset_website 
                ON website_urls(dataset_id, website_index)
            """)
            
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_website_urls_url 
                ON website_urls(url)
            """)
            
            # Chat sessions table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS chat_sessions (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    dataset_ids_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            
            # Create indexes for chat sessions
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_chat_sessions_user_id 
                ON chat_sessions(user_id)
            """)
            
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_chat_sessions_updated_at 
                ON chat_sessions(updated_at DESC)
            """)
            
            # Chat messages table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS chat_messages (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    icon_url TEXT,
                    FOREIGN KEY (session_id) REFERENCES chat_sessions(id) ON DELETE CASCADE
                )
            """)
            
            # Add icon_url column if it doesn't exist (migration for existing databases)
            try:
                cursor.execute("ALTER TABLE chat_messages ADD COLUMN icon_url TEXT")
            except Exception:
                # Column already exists, ignore
                pass
            
            # Add sources_type column if it doesn't exist (migration for existing databases)
            try:
                cursor.execute("ALTER TABLE chat_messages ADD COLUMN sources_type TEXT")
            except Exception:
                # Column already exists, ignore
                pass
            
            # Create indexes for chat messages
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_chat_messages_session_id 
                ON chat_messages(session_id)
            """)
            
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_chat_messages_timestamp 
                ON chat_messages(timestamp ASC)
            """)
            
            # Query logs table - stores detailed logs of each query
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS query_logs (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    session_id TEXT,
                    question TEXT NOT NULL,
                    dataset_ids_json TEXT NOT NULL,
                    retrieved_documents_json TEXT NOT NULL,
                    filtered_documents_json TEXT NOT NULL,
                    llm_prompt_json TEXT NOT NULL,
                    llm_response TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            
            # Create indexes for query logs
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_query_logs_user_id 
                ON query_logs(user_id)
            """)
            
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_query_logs_session_id 
                ON query_logs(session_id)
            """)
            
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_query_logs_created_at 
                ON query_logs(created_at DESC)
            """)
            
            conn.commit()
            logger.info(f"Database initialized at {self.db_path}")
    
    @contextmanager
    def _get_connection(self):
        """Get a database connection with proper error handling."""
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row  # Enable column access by name
        try:
            yield conn
        except Exception as e:
            conn.rollback()
            logger.error(f"Database error: {e}")
            raise
        finally:
            conn.close()
    
    def create_dataset(
        self,
        dataset_id: str,
        name: str,
        websites: List[Dict],
        user_id: Optional[str] = None,
        status: str = "pending",
        progress: float = 0.0
    ) -> Dict:
        """
        Create a new dataset.
        
        Args:
            dataset_id: Unique dataset ID
            name: Dataset name
            websites: List of website configurations
            user_id: Optional user ID
            status: Initial status (default: "pending")
            progress: Initial progress (default: 0.0)
            
        Returns:
            Dataset dictionary
        """
        now = datetime.now().isoformat()
        
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO datasets (
                    id, name, status, progress, user_id, 
                    created_at, updated_at, websites_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                dataset_id,
                name,
                status,
                progress,
                user_id,
                now,
                now,
                json.dumps(websites)
            ))
            conn.commit()
        
        return self.get_dataset(dataset_id)
    
    def get_dataset(self, dataset_id: str) -> Optional[Dict]:
        """
        Get a dataset by ID.
        
        Args:
            dataset_id: Dataset ID
            
        Returns:
            Dataset dictionary or None if not found
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM datasets WHERE id = ?
            """, (dataset_id,))
            
            row = cursor.fetchone()
            if not row:
                return None
            
            return self._row_to_dict(row)
    
    def get_datasets(self, user_id: Optional[str] = None) -> List[Dict]:
        """
        Get all datasets, optionally filtered by user_id.
        
        Args:
            user_id: Optional user ID to filter by
            
        Returns:
            List of dataset dictionaries
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            
            if user_id:
                cursor.execute("""
                    SELECT * FROM datasets 
                    WHERE user_id = ? 
                    ORDER BY created_at DESC
                """, (user_id,))
            else:
                cursor.execute("""
                    SELECT * FROM datasets 
                    ORDER BY created_at DESC
                """)
            
            rows = cursor.fetchall()
            return [self._row_to_dict(row) for row in rows]
    
    def dataset_exists_by_name(self, name: str, user_id: Optional[str] = None) -> bool:
        """
        Check if a dataset with the given name already exists for the user.
        
        Args:
            name: Dataset name to check
            user_id: Optional user ID to filter by (if None, checks across all users)
            
        Returns:
            True if a dataset with this name exists, False otherwise
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            
            if user_id:
                cursor.execute("""
                    SELECT COUNT(*) FROM datasets 
                    WHERE name = ? AND user_id = ?
                """, (name, user_id))
            else:
                cursor.execute("""
                    SELECT COUNT(*) FROM datasets 
                    WHERE name = ?
                """, (name,))
            
            count = cursor.fetchone()[0]
            return count > 0
    
    def update_dataset(
        self,
        dataset_id: str,
        status: Optional[str] = None,
        progress: Optional[float] = None,
        error: Optional[str] = None,
        websites: Optional[List[Dict]] = None
    ) -> Optional[Dict]:
        """
        Update a dataset.
        
        Args:
            dataset_id: Dataset ID
            status: Optional new status
            progress: Optional new progress
            error: Optional error message
            websites: Optional updated websites list
            
        Returns:
            Updated dataset dictionary or None if not found
        """
        updates = []
        params = []
        
        if status is not None:
            updates.append("status = ?")
            params.append(status)
        
        if progress is not None:
            updates.append("progress = ?")
            params.append(progress)
        
        if error is not None:
            updates.append("error = ?")
            params.append(error)
        
        if websites is not None:
            updates.append("websites_json = ?")
            params.append(json.dumps(websites))
        
        if not updates:
            return self.get_dataset(dataset_id)
        
        updates.append("updated_at = ?")
        params.append(datetime.now().isoformat())
        params.append(dataset_id)
        
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(f"""
                UPDATE datasets 
                SET {', '.join(updates)}
                WHERE id = ?
            """, params)
            conn.commit()
        
        return self.get_dataset(dataset_id)
    
    def update_website_status(
        self,
        dataset_id: str,
        website_index: int,
        status: Optional[str] = None,
        progress: Optional[float] = None,
        error: Optional[str] = None
    ) -> Optional[Dict]:
        """
        Update a specific website's status within a dataset.
        
        Args:
            dataset_id: Dataset ID
            website_index: Index of the website in the websites list
            status: Optional new status
            progress: Optional new progress
            error: Optional error message
            
        Returns:
            Updated dataset dictionary or None if not found
        """
        dataset = self.get_dataset(dataset_id)
        if not dataset:
            return None
        
        websites = dataset["websites"]
        if website_index >= len(websites):
            logger.warning(f"Website index {website_index} out of range for dataset {dataset_id}")
            return dataset
        
        # Update the website
        if status is not None:
            websites[website_index]["status"] = status
        if progress is not None:
            websites[website_index]["progress"] = progress
        if error is not None:
            websites[website_index]["error"] = error
        
        return self.update_dataset(dataset_id, websites=websites)
    
    def delete_dataset(self, dataset_id: str) -> bool:
        """
        Delete a dataset.
        
        Args:
            dataset_id: Dataset ID
            
        Returns:
            True if deleted, False if not found
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM datasets WHERE id = ?", (dataset_id,))
            conn.commit()
            return cursor.rowcount > 0
    
    def get_processing_datasets(self) -> List[Dict]:
        """
        Get all datasets that are currently processing or pending.
        
        Returns:
            List of dataset dictionaries
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM datasets 
                WHERE status IN ('pending', 'processing')
                ORDER BY created_at ASC
            """)
            rows = cursor.fetchall()
            return [self._row_to_dict(row) for row in rows]
    
    def add_urls_to_website(
        self,
        dataset_id: str,
        website_index: int,
        urls: List[str]
    ) -> int:
        """
        Add URLs to a website in a dataset.
        Duplicate URLs are ignored (UNIQUE constraint).
        
        Args:
            dataset_id: Dataset ID
            website_index: Index of the website in the websites list
            urls: List of URLs to add
            
        Returns:
            Number of URLs actually added (excluding duplicates)
        """
        if not urls:
            return 0
        
        now = datetime.now().isoformat()
        added_count = 0
        
        with self._get_connection() as conn:
            cursor = conn.cursor()
            for url in urls:
                url = url.strip()
                if not url or not url.startswith(('http://', 'https://')):
                    continue
                
                try:
                    cursor.execute("""
                        INSERT OR IGNORE INTO website_urls 
                        (dataset_id, website_index, url, created_at)
                        VALUES (?, ?, ?, ?)
                    """, (dataset_id, website_index, url, now))
                    if cursor.rowcount > 0:
                        added_count += 1
                except Exception as e:
                    logger.warning(f"Error adding URL {url} to database: {e}")
            
            conn.commit()
        
        if added_count > 0:
            logger.info(f"Added {added_count} URL(s) to dataset {dataset_id}, website_index {website_index}")
        
        return added_count
    
    def get_website_urls(
        self,
        dataset_id: str,
        website_index: Optional[int] = None
    ) -> List[str]:
        """
        Get all URLs for a website (or all websites) in a dataset.
        
        Args:
            dataset_id: Dataset ID
            website_index: Optional website index. If None, returns URLs for all websites.
            
        Returns:
            List of URLs
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            
            if website_index is not None:
                cursor.execute("""
                    SELECT url FROM website_urls
                    WHERE dataset_id = ? AND website_index = ?
                    ORDER BY created_at ASC
                """, (dataset_id, website_index))
            else:
                cursor.execute("""
                    SELECT url FROM website_urls
                    WHERE dataset_id = ?
                    ORDER BY website_index ASC, created_at ASC
                """, (dataset_id,))
            
            rows = cursor.fetchall()
            return [row[0] for row in rows]
    
    def delete_website_urls(
        self,
        dataset_id: str,
        website_index: int,
        urls: Optional[List[str]] = None
    ) -> int:
        """
        Delete URLs from a website.
        
        Args:
            dataset_id: Dataset ID
            website_index: Index of the website
            urls: Optional list of URLs to delete. If None, deletes all URLs for the website.
            
        Returns:
            Number of URLs deleted
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            
            if urls is None:
                # Delete all URLs for this website
                cursor.execute("""
                    DELETE FROM website_urls
                    WHERE dataset_id = ? AND website_index = ?
                """, (dataset_id, website_index))
            else:
                # Delete specific URLs
                placeholders = ','.join(['?'] * len(urls))
                cursor.execute(f"""
                    DELETE FROM website_urls
                    WHERE dataset_id = ? AND website_index = ? 
                    AND url IN ({placeholders})
                """, (dataset_id, website_index, *urls))
            
            deleted_count = cursor.rowcount
            conn.commit()
            
            if deleted_count > 0:
                logger.info(f"Deleted {deleted_count} URL(s) from dataset {dataset_id}, website_index {website_index}")
            
            return deleted_count
    
    def _row_to_dict(self, row: sqlite3.Row) -> Dict:
        """Convert a database row to a dictionary."""
        return {
            "id": row["id"],
            "name": row["name"],
            "status": row["status"],
            "progress": row["progress"],
            "user_id": row["user_id"],
            "createdAt": row["created_at"],
            "error": row["error"],
            "websites": json.loads(row["websites_json"])
        }
    
    # Chat session methods
    def create_chat_session(
        self,
        session_id: str,
        user_id: str,
        name: str,
        dataset_ids: List[str]
    ) -> Dict:
        """
        Create a new chat session.
        
        Args:
            session_id: Unique session ID
            user_id: User ID
            name: Session name
            dataset_ids: List of dataset IDs
            
        Returns:
            Chat session dictionary
        """
        now = datetime.now().isoformat()
        
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO chat_sessions (
                    id, user_id, name, dataset_ids_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                session_id,
                user_id,
                name,
                json.dumps(dataset_ids),
                now,
                now
            ))
            conn.commit()
        
        return self.get_chat_session(session_id, user_id)
    
    def get_chat_session(self, session_id: str, user_id: str) -> Optional[Dict]:
        """
        Get a chat session by ID.
        
        Args:
            session_id: Session ID
            user_id: User ID (for verification)
            
        Returns:
            Chat session dictionary with messages or None if not found
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM chat_sessions 
                WHERE id = ? AND user_id = ?
            """, (session_id, user_id))
            
            row = cursor.fetchone()
            if not row:
                return None
            
            # Get messages for this session
            cursor.execute("""
                SELECT * FROM chat_messages 
                WHERE session_id = ?
                ORDER BY timestamp ASC
            """, (session_id,))
            
            message_rows = cursor.fetchall()
            messages = []
            for msg in message_rows:
                message_dict = {
                    "id": msg["id"],
                    "role": msg["role"],
                    "content": msg["content"],
                    "timestamp": msg["timestamp"]
                }
                # Handle icon_url - may not exist in older database rows
                try:
                    message_dict["icon_url"] = msg["icon_url"]
                except (KeyError, IndexError):
                    message_dict["icon_url"] = None
                # Handle sources_type - may not exist in older database rows
                try:
                    message_dict["sources_type"] = msg["sources_type"]
                except (KeyError, IndexError):
                    message_dict["sources_type"] = None
                messages.append(message_dict)
            
            return {
                "id": row["id"],
                "name": row["name"],
                "datasetIds": json.loads(row["dataset_ids_json"]),
                "messages": messages,
                "createdAt": row["created_at"],
                "updatedAt": row["updated_at"]
            }
    
    def get_chat_sessions(self, user_id: str) -> List[Dict]:
        """
        Get all chat sessions for a user.
        
        Args:
            user_id: User ID
            
        Returns:
            List of chat session dictionaries (without messages for performance)
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM chat_sessions 
                WHERE user_id = ?
                ORDER BY updated_at DESC
            """, (user_id,))
            
            rows = cursor.fetchall()
            return [
                {
                    "id": row["id"],
                    "name": row["name"],
                    "datasetIds": json.loads(row["dataset_ids_json"]),
                    "messages": [],  # Don't load messages in list view
                    "createdAt": row["created_at"],
                    "updatedAt": row["updated_at"]
                }
                for row in rows
            ]
    
    def update_chat_session(
        self,
        session_id: str,
        user_id: str,
        name: Optional[str] = None,
        dataset_ids: Optional[List[str]] = None
    ) -> Optional[Dict]:
        """
        Update a chat session.
        
        Args:
            session_id: Session ID
            user_id: User ID (for verification)
            name: Optional new name
            dataset_ids: Optional new dataset IDs
            
        Returns:
            Updated chat session dictionary or None if not found
        """
        updates = []
        params = []
        
        if name is not None:
            updates.append("name = ?")
            params.append(name)
        
        if dataset_ids is not None:
            updates.append("dataset_ids_json = ?")
            params.append(json.dumps(dataset_ids))
        
        if not updates:
            return self.get_chat_session(session_id, user_id)
        
        updates.append("updated_at = ?")
        params.append(datetime.now().isoformat())
        params.extend([session_id, user_id])
        
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(f"""
                UPDATE chat_sessions 
                SET {', '.join(updates)}
                WHERE id = ? AND user_id = ?
            """, params)
            conn.commit()
            
            if cursor.rowcount == 0:
                return None
        
        return self.get_chat_session(session_id, user_id)
    
    def delete_chat_session(self, session_id: str, user_id: str) -> bool:
        """
        Delete a chat session and all its messages.
        
        Args:
            session_id: Session ID
            user_id: User ID (for verification)
            
        Returns:
            True if deleted, False if not found
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                DELETE FROM chat_sessions 
                WHERE id = ? AND user_id = ?
            """, (session_id, user_id))
            conn.commit()
            return cursor.rowcount > 0
    
    def add_chat_message(
        self,
        message_id: str,
        session_id: str,
        role: str,
        content: str,
        icon_url: Optional[str] = None,
        sources_type: Optional[str] = None
    ) -> Dict:
        """
        Add a message to a chat session.
        
        Args:
            message_id: Unique message ID
            session_id: Session ID
            role: Message role ('user' or 'assistant')
            content: Message content
            icon_url: Optional icon URL for assistant messages
            sources_type: Optional sources type ('external' or 'internal') for assistant messages
            
        Returns:
            Message dictionary
        """
        now = datetime.now().isoformat()
        
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO chat_messages (
                    id, session_id, role, content, timestamp, icon_url, sources_type
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (message_id, session_id, role, content, now, icon_url, sources_type))
            
            # Update session's updated_at timestamp
            cursor.execute("""
                UPDATE chat_sessions 
                SET updated_at = ?
                WHERE id = ?
            """, (now, session_id))
            
            conn.commit()
        
        return {
            "id": message_id,
            "role": role,
            "content": content,
            "timestamp": now,
            "icon_url": icon_url,
            "sources_type": sources_type
        }

