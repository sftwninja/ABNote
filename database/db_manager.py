import sqlite3
import os
import re
from datetime import datetime
from pathlib import Path
import shutil
from bs4 import BeautifulSoup

DEFAULT_COLOR = '#FFFFA5'  # Yellow


def html_to_plain_text(html):
    """Convert HTML to plain text for search indexing using BeautifulSoup."""
    if not html:
        return ''
    soup = BeautifulSoup(html, 'lxml')
    # Remove style and script elements entirely
    for element in soup(['style', 'script']):
        element.decompose()
    # Get text with spaces between elements
    text = soup.get_text(separator=' ')
    # Collapse multiple whitespace
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


class DatabaseManager:
    def __init__(self):
        data_dir = os.environ.get('XDG_DATA_HOME',
                                  os.path.expanduser('~/.local/share'))
        self.app_dir = Path(data_dir) / 'notes-app'
        self.app_dir.mkdir(parents=True, exist_ok=True)

        self.db_path = self.app_dir / 'notes.db'
        self.attachments_dir = self.app_dir / 'attachments'
        self.attachments_dir.mkdir(exist_ok=True)

        self.init_database()
        self.migrate_database()

    def get_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_database(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT,
                pos_x INTEGER DEFAULT 100,
                pos_y INTEGER DEFAULT 100,
                width INTEGER DEFAULT 300,
                height INTEGER DEFAULT 300,
                color TEXT DEFAULT '#FFFFA5',
                is_visible INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                modified_at TEXT NOT NULL
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS attachments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                note_id INTEGER,
                file_name TEXT,
                file_path TEXT,
                file_type TEXT,
                ocr_text TEXT,
                ocr_processed INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE
            )
        ''')

        cursor.execute('''
            CREATE VIRTUAL TABLE IF NOT EXISTS search_index USING fts5(
                note_id UNINDEXED,
                title,
                content,
                attachment_text,
                tokenize='porter unicode61'
            )
        ''')

        conn.commit()
        conn.close()

    def migrate_database(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute("PRAGMA table_info(notes)")
        columns = [col[1] for col in cursor.fetchall()]

        if 'pos_x' not in columns:
            cursor.execute('ALTER TABLE notes ADD COLUMN pos_x INTEGER DEFAULT 100')
            cursor.execute('ALTER TABLE notes ADD COLUMN pos_y INTEGER DEFAULT 100')
            cursor.execute('ALTER TABLE notes ADD COLUMN width INTEGER DEFAULT 300')
            cursor.execute('ALTER TABLE notes ADD COLUMN height INTEGER DEFAULT 300')
            cursor.execute(f"ALTER TABLE notes ADD COLUMN color TEXT DEFAULT '{DEFAULT_COLOR}'")
            cursor.execute('ALTER TABLE notes ADD COLUMN is_visible INTEGER DEFAULT 1')

        if 'is_pinned' not in columns:
            cursor.execute('ALTER TABLE notes ADD COLUMN is_pinned INTEGER DEFAULT 1')

        if 'is_archived' not in columns:
            cursor.execute('ALTER TABLE notes ADD COLUMN is_archived INTEGER DEFAULT 0')

        conn.commit()
        conn.close()

        # Rebuild search index to use plain text
        self.rebuild_search_index()

    def rebuild_search_index(self):
        """Rebuild search index with plain text content (strips HTML)."""
        conn = self.get_connection()
        cursor = conn.cursor()

        # Get all notes
        cursor.execute('SELECT id, title, content FROM notes')
        notes = cursor.fetchall()

        for note in notes:
            note_id = note['id']
            title = note['title']
            plain_content = html_to_plain_text(note['content'])

            # Get attachment OCR text
            cursor.execute(
                'SELECT GROUP_CONCAT(ocr_text, " ") as all_ocr FROM attachments '
                'WHERE note_id=? AND ocr_text IS NOT NULL',
                (note_id,)
            )
            result = cursor.fetchone()
            attachment_text = result['all_ocr'] if result['all_ocr'] else ''

            # Update search index
            cursor.execute(
                'UPDATE search_index SET title=?, content=?, attachment_text=? '
                'WHERE note_id=?',
                (title, plain_content, attachment_text, note_id)
            )

        conn.commit()
        conn.close()

    def create_note(self, title='New Note', content='', pos_x=100, pos_y=100,
                    width=300, height=300, color=DEFAULT_COLOR):
        conn = self.get_connection()
        cursor = conn.cursor()

        now = datetime.now().isoformat()
        cursor.execute(
            'INSERT INTO notes (title, content, pos_x, pos_y, width, height, color, is_visible, created_at, modified_at) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)',
            (title, content, pos_x, pos_y, width, height, color, now, now)
        )

        note_id = cursor.lastrowid

        # Store plain text (without HTML) in search index
        plain_content = html_to_plain_text(content)
        cursor.execute(
            'INSERT INTO search_index (note_id, title, content, attachment_text) '
            'VALUES (?, ?, ?, ?)',
            (note_id, title, plain_content, '')
        )

        conn.commit()
        conn.close()
        return note_id

    def update_note(self, note_id, title, content):
        conn = self.get_connection()
        cursor = conn.cursor()

        now = datetime.now().isoformat()
        cursor.execute(
            'UPDATE notes SET title=?, content=?, modified_at=? WHERE id=?',
            (title, content, now, note_id)
        )

        cursor.execute(
            'SELECT GROUP_CONCAT(ocr_text, " ") as all_ocr FROM attachments '
            'WHERE note_id=? AND ocr_text IS NOT NULL',
            (note_id,)
        )
        result = cursor.fetchone()
        attachment_text = result['all_ocr'] if result['all_ocr'] else ''

        # Store plain text (without HTML) in search index
        plain_content = html_to_plain_text(content)
        cursor.execute(
            'UPDATE search_index SET title=?, content=?, attachment_text=? '
            'WHERE note_id=?',
            (title, plain_content, attachment_text, note_id)
        )

        conn.commit()
        conn.close()

    def update_note_geometry(self, note_id, pos_x, pos_y, width, height):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute(
            'UPDATE notes SET pos_x=?, pos_y=?, width=?, height=? WHERE id=?',
            (pos_x, pos_y, width, height, note_id)
        )

        conn.commit()
        conn.close()

    def update_note_color(self, note_id, color):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('UPDATE notes SET color=? WHERE id=?', (color, note_id))

        conn.commit()
        conn.close()

    def update_note_visibility(self, note_id, is_visible):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('UPDATE notes SET is_visible=? WHERE id=?', (1 if is_visible else 0, note_id))

        conn.commit()
        conn.close()

    def update_note_pinned(self, note_id, is_pinned):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('UPDATE notes SET is_pinned=? WHERE id=?', (1 if is_pinned else 0, note_id))

        conn.commit()
        conn.close()

    def get_note(self, note_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('SELECT * FROM notes WHERE id=?', (note_id,))
        note = cursor.fetchone()

        conn.close()
        return dict(note) if note else None

    def get_all_notes(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('SELECT * FROM notes WHERE is_archived=0 ORDER BY modified_at DESC')
        notes = [dict(row) for row in cursor.fetchall()]

        conn.close()
        return notes

    def get_archived_notes(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('SELECT * FROM notes WHERE is_archived=1 ORDER BY modified_at DESC')
        notes = [dict(row) for row in cursor.fetchall()]

        conn.close()
        return notes

    def archive_note(self, note_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute(
            'UPDATE notes SET is_archived=1, is_visible=0 WHERE id=?',
            (note_id,)
        )

        conn.commit()
        conn.close()

    def unarchive_note(self, note_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute(
            'UPDATE notes SET is_archived=0, is_visible=1 WHERE id=?',
            (note_id,)
        )

        conn.commit()
        conn.close()

    def get_visible_notes(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('SELECT * FROM notes WHERE is_visible=1 ORDER BY modified_at DESC')
        notes = [dict(row) for row in cursor.fetchall()]

        conn.close()
        return notes

    def search_notes(self, query):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute(
            'SELECT * FROM notes WHERE title LIKE ? '
            'ORDER BY modified_at DESC',
            (f'%{query}%',)
        )
        notes = [dict(row) for row in cursor.fetchall()]

        conn.close()
        return notes

    def search_archived_notes(self, query):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute(
            'SELECT * FROM notes WHERE is_archived=1 AND title LIKE ? '
            'ORDER BY modified_at DESC',
            (f'%{query}%',)
        )
        notes = [dict(row) for row in cursor.fetchall()]

        conn.close()
        return notes

    def full_text_search(self, query, include_archived=False):
        conn = self.get_connection()
        cursor = conn.cursor()

        archive_filter = "" if include_archived else "AND notes.is_archived=0"

        cursor.execute(f'''
            SELECT
                notes.id,
                notes.title,
                notes.modified_at,
                notes.is_archived,
                snippet(search_index, 1, '<b>', '</b>', '...', 32) as title_snippet,
                snippet(search_index, 2, '<b>', '</b>', '...', 64) as content_snippet,
                bm25(search_index) as rank
            FROM search_index
            JOIN notes ON search_index.note_id = notes.id
            WHERE search_index MATCH ? {archive_filter}
            ORDER BY rank
        ''', (query,))

        results = [dict(row) for row in cursor.fetchall()]

        conn.close()
        return results

    def delete_note(self, note_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('DELETE FROM search_index WHERE note_id=?', (note_id,))

        cursor.execute('SELECT file_path FROM attachments WHERE note_id=?', (note_id,))
        attachments = cursor.fetchall()
        for att in attachments:
            file_path = Path(att['file_path'])
            if file_path.exists():
                file_path.unlink()

        cursor.execute('DELETE FROM notes WHERE id=?', (note_id,))

        conn.commit()
        conn.close()

    def save_attachment(self, note_id, source_path, file_type='document'):
        file_name = os.path.basename(source_path)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        dest_name = f"{timestamp}_{file_name}"
        dest_path = self.attachments_dir / dest_name

        shutil.copy2(source_path, dest_path)

        conn = self.get_connection()
        cursor = conn.cursor()
        now = datetime.now().isoformat()

        cursor.execute(
            'INSERT INTO attachments (note_id, file_name, file_path, file_type, created_at) '
            'VALUES (?, ?, ?, ?, ?)',
            (note_id, file_name, str(dest_path), file_type, now)
        )

        attachment_id = cursor.lastrowid
        conn.commit()
        conn.close()

        return attachment_id

    def get_attachment(self, attachment_id):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute('SELECT * FROM attachments WHERE id=?', (attachment_id,))
        attachment = cursor.fetchone()

        conn.close()
        return dict(attachment) if attachment else None

    def update_attachment_ocr(self, attachment_id, ocr_text):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute(
            'UPDATE attachments SET ocr_text=?, ocr_processed=1 WHERE id=?',
            (ocr_text, attachment_id)
        )

        cursor.execute('SELECT note_id FROM attachments WHERE id=?', (attachment_id,))
        result = cursor.fetchone()

        if result:
            note_id = result['note_id']

            cursor.execute('SELECT title, content FROM notes WHERE id=?', (note_id,))
            note = cursor.fetchone()

            cursor.execute(
                'SELECT GROUP_CONCAT(ocr_text, " ") as all_ocr FROM attachments '
                'WHERE note_id=? AND ocr_text IS NOT NULL',
                (note_id,)
            )
            ocr_result = cursor.fetchone()
            attachment_text = ocr_result['all_ocr'] if ocr_result['all_ocr'] else ''

            cursor.execute(
                'UPDATE search_index SET attachment_text=? WHERE note_id=?',
                (attachment_text, note_id)
            )

        conn.commit()
        conn.close()

    def get_unprocessed_attachments(self):
        conn = self.get_connection()
        cursor = conn.cursor()

        cursor.execute(
            'SELECT * FROM attachments WHERE ocr_processed=0 '
            'AND file_type IN ("image", "pdf")'
        )
        attachments = [dict(row) for row in cursor.fetchall()]

        conn.close()
        return attachments
