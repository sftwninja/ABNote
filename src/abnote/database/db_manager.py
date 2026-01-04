import sqlite3
import os
import re
import hashlib
from datetime import datetime, timedelta
from pathlib import Path
import shutil
from bs4 import BeautifulSoup
from abnote.logging_config import get_logger

logger = get_logger(__name__)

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
        self.app_dir = Path(data_dir) / 'abnote'
        self.app_dir.mkdir(parents=True, exist_ok=True)

        self.db_path = self.app_dir / 'notes.db'
        self.attachments_dir = self.app_dir / 'attachments'
        self.attachments_dir.mkdir(exist_ok=True)
        self.thumbnails_dir = self.app_dir / 'thumbnails'
        self.thumbnails_dir.mkdir(exist_ok=True)

        logger.info(f"Database path: {self.db_path}")
        self.init_database()
        self.migrate_database()

    def get_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def compute_file_hash(self, file_path):
        """Compute SHA-256 hash of file contents for deduplication."""
        sha256 = hashlib.sha256()
        with open(file_path, 'rb') as f:
            for chunk in iter(lambda: f.read(8192), b''):
                sha256.update(chunk)
        return sha256.hexdigest()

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

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS attachment_refs (
                attachment_id INTEGER,
                note_id INTEGER,
                PRIMARY KEY (attachment_id, note_id),
                FOREIGN KEY (attachment_id) REFERENCES attachments(id) ON DELETE CASCADE,
                FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE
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

        # Attachment storage management columns
        cursor.execute("PRAGMA table_info(attachments)")
        att_columns = [col[1] for col in cursor.fetchall()]

        if 'content_hash' not in att_columns:
            cursor.execute('ALTER TABLE attachments ADD COLUMN content_hash TEXT')
            cursor.execute('ALTER TABLE attachments ADD COLUMN unreferenced_at TEXT')

            # Backfill content hashes for existing attachments
            cursor.execute('SELECT id, file_path FROM attachments')
            for row in cursor.fetchall():
                file_path = Path(row['file_path'])
                if file_path.exists():
                    content_hash = self.compute_file_hash(str(file_path))
                    cursor.execute(
                        'UPDATE attachments SET content_hash=? WHERE id=?',
                        (content_hash, row['id'])
                    )

            # Backfill attachment_refs from existing note content
            self._backfill_attachment_refs(cursor)

        conn.commit()
        conn.close()

        # Rebuild search index to use plain text
        self.rebuild_search_index()

    def _backfill_attachment_refs(self, cursor):
        """Create refs for existing attachments based on note content."""
        cursor.execute('SELECT id, content FROM notes')
        notes = cursor.fetchall()

        for note in notes:
            note_id = note['id']
            content = note['content'] or ''

            # Extract paths from HTML
            paths = set()
            for match in re.finditer(r'src="([^"]+)"', content):
                paths.add(match.group(1))
            for match in re.finditer(r'href="file://([^"]+)"', content):
                paths.add(match.group(1))

            # Find matching attachments and create refs
            cursor.execute('SELECT id, file_path FROM attachments WHERE note_id=?', (note_id,))
            for att in cursor.fetchall():
                if att['file_path'] in paths:
                    cursor.execute(
                        'INSERT OR IGNORE INTO attachment_refs (attachment_id, note_id) VALUES (?, ?)',
                        (att['id'], note_id)
                    )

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

            # Get attachment OCR text from currently-referenced attachments only
            cursor.execute(
                'SELECT GROUP_CONCAT(a.ocr_text, " ") as all_ocr FROM attachments a '
                'JOIN attachment_refs r ON a.id = r.attachment_id '
                'WHERE r.note_id=? AND a.ocr_text IS NOT NULL',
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

        # Get OCR text only from attachments referenced by this note
        cursor.execute(
            'SELECT GROUP_CONCAT(a.ocr_text, " ") as all_ocr '
            'FROM attachments a '
            'JOIN attachment_refs r ON a.id = r.attachment_id '
            'WHERE r.note_id = ? AND a.ocr_text IS NOT NULL',
            (note_id,)
        )
        result = cursor.fetchone()
        attachment_text = result['all_ocr'] if result and result['all_ocr'] else ''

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

    def full_text_search(self, query, include_archived=False, include_attachments=True):
        conn = self.get_connection()
        cursor = conn.cursor()

        archive_filter = "" if include_archived else "AND notes.is_archived=0"

        # Build column filter for FTS5
        # Columns: 0=note_id (unindexed), 1=title, 2=content, 3=attachment_text
        if include_attachments:
            # Search all indexed columns
            fts_query = query
        else:
            # Only search title and content columns
            fts_query = f'{{title content}}: {query}'

        cursor.execute(f'''
            SELECT
                notes.id,
                notes.title,
                notes.modified_at,
                notes.is_archived,
                snippet(search_index, 1, '<<', '>>', '...', 32) as title_snippet,
                snippet(search_index, 2, '<<', '>>', '...', 64) as content_snippet,
                snippet(search_index, 3, '<<', '>>', '...', 64) as attachment_snippet,
                bm25(search_index) as rank
            FROM search_index
            JOIN notes ON search_index.note_id = notes.id
            WHERE search_index MATCH ? {archive_filter}
            ORDER BY rank
        ''', (fts_query,))

        results_raw = [dict(row) for row in cursor.fetchall()]

        # Deduplicate by note_id (FTS5 can return duplicates for multi-term queries)
        seen_ids = set()
        results = []
        for row in results_raw:
            if row['id'] not in seen_ids:
                seen_ids.add(row['id'])
                results.append(row)

        # For results with attachment matches, find which attachment(s) matched
        search_terms = query.lower().split()
        for result in results:
            if result.get('attachment_snippet') and '<<' in result['attachment_snippet']:
                # Find attachments for this note that contain the search term
                # Use attachment_refs to get only currently-referenced attachments
                cursor.execute(
                    'SELECT DISTINCT a.file_name, a.ocr_text FROM attachments a '
                    'JOIN attachment_refs r ON a.id = r.attachment_id '
                    'WHERE r.note_id=? AND a.ocr_text IS NOT NULL',
                    (result['id'],)
                )
                # Use dict to deduplicate by filename
                matching_attachments = {}
                for row in cursor.fetchall():
                    file_name = row['file_name']
                    if file_name in matching_attachments:
                        continue  # Already found this attachment
                    ocr_text = row['ocr_text'] or ''
                    ocr_text_lower = ocr_text.lower()
                    for term in search_terms:
                        pos = ocr_text_lower.find(term)
                        if pos != -1:
                            # Extract snippet around the match
                            start = max(0, pos - 30)
                            end = min(len(ocr_text), pos + len(term) + 30)
                            snippet = ocr_text[start:end]
                            # Clean up whitespace
                            snippet = re.sub(r'\s+', ' ', snippet).strip()
                            # Add markers around the matched term
                            snippet_lower = snippet.lower()
                            term_pos = snippet_lower.find(term)
                            if term_pos != -1:
                                snippet = (snippet[:term_pos] + '<<' +
                                          snippet[term_pos:term_pos+len(term)] + '>>' +
                                          snippet[term_pos+len(term):])
                            prefix = '...' if start > 0 else ''
                            suffix = '...' if end < len(ocr_text) else ''
                            matching_attachments[file_name] = {
                                'file_name': file_name,
                                'snippet': f"{prefix}{snippet}{suffix}"
                            }
                            break  # Only need one match per attachment
                result['matching_attachments'] = list(matching_attachments.values())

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
        """Save an attachment, reusing existing file if content matches."""
        file_name = os.path.basename(source_path)
        content_hash = self.compute_file_hash(source_path)

        conn = self.get_connection()
        cursor = conn.cursor()

        # Check for existing attachment with same content
        cursor.execute(
            'SELECT id, file_path FROM attachments WHERE content_hash=?',
            (content_hash,)
        )
        existing = cursor.fetchone()

        if existing:
            if Path(existing['file_path']).exists():
                # Reuse existing attachment (file verified to exist), just add reference
                attachment_id = existing['id']
                self._add_attachment_ref(cursor, attachment_id, note_id)
                # Clear unreferenced_at since it's now referenced
                cursor.execute(
                    'UPDATE attachments SET unreferenced_at=NULL WHERE id=?',
                    (attachment_id,)
                )
                conn.commit()
                conn.close()
                return attachment_id
            else:
                # Stale record - file was deleted but record remains; clean it up
                cursor.execute('DELETE FROM attachments WHERE id=?', (existing['id'],))

        # No valid duplicate - save new file and create record
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        dest_name = f"{timestamp}_{file_name}"
        dest_path = self.attachments_dir / dest_name

        shutil.copy2(source_path, dest_path)

        now = datetime.now().isoformat()
        cursor.execute(
            'INSERT INTO attachments (note_id, file_name, file_path, file_type, content_hash, created_at) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            (note_id, file_name, str(dest_path), file_type, content_hash, now)
        )

        attachment_id = cursor.lastrowid
        self._add_attachment_ref(cursor, attachment_id, note_id)
        conn.commit()
        conn.close()

        return attachment_id

    def _add_attachment_ref(self, cursor, attachment_id, note_id):
        """Add a reference from note to attachment (idempotent)."""
        cursor.execute(
            'INSERT OR IGNORE INTO attachment_refs (attachment_id, note_id) VALUES (?, ?)',
            (attachment_id, note_id)
        )

    def _remove_attachment_ref(self, cursor, attachment_id, note_id):
        """Remove reference. If no refs remain, set unreferenced_at."""
        cursor.execute(
            'DELETE FROM attachment_refs WHERE attachment_id=? AND note_id=?',
            (attachment_id, note_id)
        )
        # Check if any refs remain
        cursor.execute(
            'SELECT COUNT(*) FROM attachment_refs WHERE attachment_id=?',
            (attachment_id,)
        )
        count = cursor.fetchone()[0]

        if count == 0:
            cursor.execute(
                'UPDATE attachments SET unreferenced_at=? WHERE id=?',
                (datetime.now().isoformat(), attachment_id)
            )

    def update_note_attachment_refs(self, note_id, content_html):
        """Parse HTML and update attachment references for this note."""
        conn = self.get_connection()
        cursor = conn.cursor()

        # Extract all file paths from HTML (img src and a href)
        paths = set()

        # Find img sources
        for match in re.finditer(r'src="([^"]+)"', content_html):
            paths.add(match.group(1))

        # Find file:// links
        for match in re.finditer(r'href="file://([^"]+)"', content_html):
            paths.add(match.group(1))

        # Also check for thumbnail paths (PDF previews)
        for match in re.finditer(r'src="([^"]*thumbnails[^"]*)"', content_html):
            # For thumbnails, we need to find the corresponding PDF
            thumb_path = match.group(1)
            pdf_path = self.get_pdf_for_thumbnail(thumb_path)
            if pdf_path:
                paths.add(pdf_path)

        # Get all current refs for this note
        cursor.execute(
            'SELECT a.id, a.file_path FROM attachments a '
            'JOIN attachment_refs r ON a.id = r.attachment_id '
            'WHERE r.note_id = ?',
            (note_id,)
        )
        current_refs = cursor.fetchall()

        current_attachment_ids = {row['id'] for row in current_refs}
        referenced_attachment_ids = set()

        # Find which attachments are referenced by paths in HTML
        for ref in current_refs:
            if ref['file_path'] in paths:
                referenced_attachment_ids.add(ref['id'])

        # Remove refs for attachments no longer in HTML
        for att_id in current_attachment_ids - referenced_attachment_ids:
            self._remove_attachment_ref(cursor, att_id, note_id)
            logger.debug(f"Removed attachment ref {att_id} from note {note_id}")

        # Always sync the search index with current attachment refs
        # This ensures consistency even if a previous update failed
        cursor.execute(
            'SELECT GROUP_CONCAT(a.ocr_text, " ") as all_ocr '
            'FROM attachments a '
            'JOIN attachment_refs r ON a.id = r.attachment_id '
            'WHERE r.note_id = ? AND a.ocr_text IS NOT NULL',
            (note_id,)
        )
        result = cursor.fetchone()
        attachment_text = result['all_ocr'] if result and result['all_ocr'] else ''

        cursor.execute(
            'UPDATE search_index SET attachment_text = ? WHERE note_id = ?',
            (attachment_text, note_id)
        )

        conn.commit()
        conn.close()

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

        # Find all notes that reference this attachment and update their search index
        cursor.execute(
            'SELECT note_id FROM attachment_refs WHERE attachment_id=?',
            (attachment_id,)
        )
        note_ids = [row['note_id'] for row in cursor.fetchall()]

        for note_id in note_ids:
            # Get OCR text from all attachments referenced by this note
            cursor.execute(
                'SELECT GROUP_CONCAT(a.ocr_text, " ") as all_ocr '
                'FROM attachments a '
                'JOIN attachment_refs r ON a.id = r.attachment_id '
                'WHERE r.note_id = ? AND a.ocr_text IS NOT NULL',
                (note_id,)
            )
            ocr_result = cursor.fetchone()
            attachment_text = ocr_result['all_ocr'] if ocr_result and ocr_result['all_ocr'] else ''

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

    def generate_pdf_thumbnail(self, pdf_path, max_width=250):
        """Generate a thumbnail image from the first page of a PDF.

        Returns the path to the thumbnail image, or None if generation fails.
        """
        try:
            import fitz  # PyMuPDF

            pdf_path = Path(pdf_path)
            if not pdf_path.exists():
                return None

            # Create thumbnail filename based on PDF name
            thumbnail_name = pdf_path.stem + '_thumb.png'
            thumbnail_path = self.thumbnails_dir / thumbnail_name

            # Open PDF and render first page
            doc = fitz.open(pdf_path)
            if len(doc) == 0:
                doc.close()
                return None

            page = doc[0]

            # Calculate zoom to achieve desired width
            page_width = page.rect.width
            zoom = max_width / page_width
            matrix = fitz.Matrix(zoom, zoom)

            # Render page to pixmap
            pix = page.get_pixmap(matrix=matrix)

            # Save as PNG
            pix.save(str(thumbnail_path))

            doc.close()
            return str(thumbnail_path)

        except Exception:
            return None

    def get_pdf_for_thumbnail(self, thumbnail_path):
        """Given a thumbnail path, find the original PDF path.

        Returns the PDF path if found, None otherwise.
        """
        thumbnail_path = Path(thumbnail_path)
        if not thumbnail_path.exists():
            return None

        # Thumbnail naming: originalname_thumb.png -> look for originalname.pdf
        if thumbnail_path.stem.endswith('_thumb'):
            pdf_stem = thumbnail_path.stem[:-6]  # Remove '_thumb'

            # Search attachments for matching PDF
            conn = self.get_connection()
            cursor = conn.cursor()
            cursor.execute(
                "SELECT file_path FROM attachments WHERE file_type='pdf'"
            )
            for row in cursor.fetchall():
                pdf_path = Path(row['file_path'])
                if pdf_path.stem == pdf_stem:
                    conn.close()
                    return str(pdf_path)
            conn.close()

        return None

    def cleanup_orphaned_attachments(self):
        """Delete attachments unreferenced for > 24 hours."""
        conn = self.get_connection()
        cursor = conn.cursor()

        cutoff = (datetime.now() - timedelta(hours=24)).isoformat()

        # Find attachments to delete
        cursor.execute(
            'SELECT id, file_path FROM attachments '
            'WHERE unreferenced_at IS NOT NULL AND unreferenced_at < ?',
            (cutoff,)
        )
        orphans = cursor.fetchall()

        cleaned = 0
        for orphan in orphans:
            # Delete file from disk
            file_path = Path(orphan['file_path'])
            if file_path.exists():
                file_path.unlink()

            # Delete thumbnail if PDF
            self._cleanup_thumbnail_for_attachment(orphan['file_path'])

            # Delete database record (cascade will remove refs)
            cursor.execute('DELETE FROM attachments WHERE id=?', (orphan['id'],))
            cleaned += 1

        conn.commit()
        conn.close()
        return cleaned

    def _cleanup_thumbnail_for_attachment(self, attachment_path):
        """Delete thumbnail for a PDF attachment."""
        attachment_path = Path(attachment_path)
        if attachment_path.suffix.lower() == '.pdf':
            thumbnail_path = self.thumbnails_dir / f"{attachment_path.stem}_thumb.png"
            if thumbnail_path.exists():
                thumbnail_path.unlink()
