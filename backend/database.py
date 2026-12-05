import sqlite3
import os
import json
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

import envfile  # noqa: F401  — ARIA_DB_PATH may come from the repo-root .env

_DEFAULT_DB_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "data", "aria.db"))
DB_PATH = os.path.abspath(os.environ.get("ARIA_DB_PATH", "").strip() or _DEFAULT_DB_PATH)

def get_db_connection() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def init_db():
    conn = get_db_connection()
    with conn:
        # Projects
        conn.execute("""
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
        """)

        # Conversations
        conn.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                project_id TEXT,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE SET NULL
            );
        """)

        # Messages
        conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                source_refs TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );
        """)

        # Memories (The infinite memory core)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,          -- 'preference', 'decision', 'fact', 'contact', 'workflow'
                value TEXT NOT NULL,         -- The memory content
                scope TEXT DEFAULT 'global', -- 'global', 'project', 'finance', 'travel', etc.
                confidence REAL DEFAULT 1.0,
                effective_at TEXT,
                source_refs TEXT,
                supersedes_id TEXT,
                deleted_at TEXT,
                created_at TEXT NOT NULL
            );
        """)

        # FTS5 full-text search table for memories
        conn.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
                id UNINDEXED,
                kind,
                value,
                scope,
                content='memories',
                content_rowid='rowid'
            );
        """)

        # Tasks (Action cards / background jobs)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                goal TEXT NOT NULL,
                scope TEXT DEFAULT 'general',
                state TEXT NOT NULL,        -- 'pending_approval', 'approved', 'running', 'completed', 'failed', 'cancelled'
                action_type TEXT,           -- 'browser_action', 'email_draft', 'sync', 'reminder'
                action_payload TEXT,        -- JSON string of parameters for 1-tap execution
                result TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
        """)

        # Task execution events / audit trail
        conn.execute("""
            CREATE TABLE IF NOT EXISTS task_events (
                id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                kind TEXT NOT NULL,         -- 'created', 'approved', 'step', 'checkpoint', 'completed', 'failed'
                detail TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
            );
        """)

        # Handoff sessions (browser runs started from chat or the handoff sheet)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS handoff_sessions (
                id TEXT PRIMARY KEY,
                conversation_id TEXT,
                title TEXT NOT NULL,
                goal TEXT NOT NULL,
                target_url TEXT,
                preset TEXT,                 -- 'shopping', 'research', 'travel', 'reservation', 'custom'
                state TEXT NOT NULL,        -- 'queued', 'running', 'paused', 'waiting_approval', 'completed', 'failed', 'cancelled'
                current_step INTEGER DEFAULT 0,
                total_steps INTEGER DEFAULT 0,
                current_action TEXT,
                current_screenshot_url TEXT,
                cursor_x INTEGER,
                cursor_y INTEGER,
                result_summary TEXT,
                result_data TEXT,           -- JSON string of structured listings/extracted items
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE SET NULL
            );
        """)

        # Handoff Steps (Granular action audit trail with screenshot snapshots)
        columns = {row[1] for row in conn.execute('PRAGMA table_info(handoff_sessions)')}
        if 'command_data' not in columns:
            conn.execute('ALTER TABLE handoff_sessions ADD COLUMN command_data TEXT')

        conn.execute("""
            CREATE TABLE IF NOT EXISTS handoff_steps (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                step_number INTEGER NOT NULL,
                action_type TEXT NOT NULL,  -- 'navigate', 'click', 'type', 'scroll', 'extract', 'checkpoint', 'finish'
                description TEXT NOT NULL,
                target TEXT,
                cursor_x INTEGER,
                cursor_y INTEGER,
                screenshot_url TEXT,
                status TEXT NOT NULL,       -- 'running', 'success', 'failed'
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES handoff_sessions(id) ON DELETE CASCADE
            );
        """)

        # Settings
        conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
        """)

        # Clean up any stale running sessions interrupted by server restarts
        conn.execute("UPDATE handoff_sessions SET state = 'cancelled', current_action = 'Unterbrochen' WHERE state = 'running';")

        # Example rows below are fixtures for a fresh database. They are not
        # observations from email, calendar, or the browser.
        cur = conn.execute("SELECT COUNT(*) FROM projects")
        if cur.fetchone()[0] == 0:
            now = datetime.now(timezone.utc).isoformat()
            conn.execute(
                "INSERT INTO projects (id, name, description, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                ("default", "Life Operating System", "Example project. Creating and editing projects is not wired up yet.", now, now)
            )

        # Example action card. approve_task() only marks it complete.
        cur = conn.execute("SELECT COUNT(*) FROM tasks")
        if cur.fetchone()[0] == 0:
            now = datetime.now(timezone.utc).isoformat()
            task_id = "task_init_1"
            payload = json.dumps({
                "action": "daily_briefing",
                "sources": ["email", "calendar", "notes"],
                "target_time": "09:00",
                "demo": True
            })
            conn.execute("""
                INSERT INTO tasks (id, title, goal, scope, state, action_type, action_payload, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                task_id,
                "Beispiel: Morgen-Briefing",
                "Demo-Karte für Example User (example@example.com). Es werden keine E-Mails oder Termine gelesen. Bestätigen markiert sie nur als erledigt.",
                "daily_workflow",
                "pending_approval",
                "briefing",
                payload,
                now,
                now
            ))
            conn.execute("""
                INSERT INTO task_events (id, task_id, kind, detail, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, ("evt_init_1", task_id, "created", "Example card seeded for a fresh database. Approving it does not run a briefing.", now))

        # Example memories so a fresh list is not blank. Chat extraction adds separate rows.
        cur = conn.execute("SELECT COUNT(*) FROM memories WHERE deleted_at IS NULL")
        if cur.fetchone()[0] == 0:
            now = datetime.now(timezone.utc).isoformat()
            memories_seed = [
                ("mem_1", "preference", "Beispiel: Example User bevorzugt kurze Antworten.", "communication", now),
                ("mem_2", "preference", "Beispiel: Example User, example@example.com. Keine echte Adresse.", "ui", now),
                ("mem_3", "fact", "Beispiel: Example City. Kein echter Standort.", "system", now)
            ]
            for m_id, kind, val, scope, dt in memories_seed:
                conn.execute("""
                    INSERT INTO memories (id, kind, value, scope, confidence, created_at)
                    VALUES (?, ?, ?, ?, 1.0, ?)
                """, (m_id, kind, val, scope, dt))
                # Sync to FTS5
                conn.execute("""
                    INSERT INTO memories_fts (id, kind, value, scope)
                    VALUES (?, ?, ?, ?)
                """, (m_id, kind, val, scope))

    conn.close()

if __name__ == "__main__":
    init_db()
    print("Database initialized successfully at", DB_PATH)
