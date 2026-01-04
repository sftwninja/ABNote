from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QSplitter, QWidget,
    QLineEdit, QListWidget, QListWidgetItem, QPushButton,
    QLabel, QTextEdit, QMessageBox
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
import re
from bs4 import BeautifulSoup


class NotePreviewWidget(QWidget):
    """Widget for displaying a read-only preview of a note."""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.title_label = QLabel()
        self.title_label.setWordWrap(True)
        layout.addWidget(self.title_label)

        self.content_view = QTextEdit()
        self.content_view.setReadOnly(True)
        layout.addWidget(self.content_view)

        self.clear_preview()

    def set_note(self, note_data):
        if note_data is None:
            self.clear_preview()
            return

        self.title_label.setText(note_data.get('title', 'Untitled'))
        self.content_view.setHtml(note_data.get('content', ''))

        color = note_data.get('color', '#FFFFA5')
        darker_color = QColor(color).darker(110).name()
        self.setStyleSheet(f"""
            NotePreviewWidget {{
                background-color: {color};
                border-radius: 4px;
            }}
            NotePreviewWidget QLabel {{
                background-color: {darker_color};
                color: #333;
                font-weight: bold;
                font-size: 11pt;
                padding: 6px;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
            }}
            NotePreviewWidget QTextEdit {{
                background-color: {color};
                border: none;
                color: #333;
            }}
        """)

    def clear_preview(self):
        self.title_label.setText("")
        self.content_view.clear()
        self.setStyleSheet("""
            NotePreviewWidget {
                background-color: transparent;
            }
            NotePreviewWidget QLabel {
                background-color: transparent;
            }
            NotePreviewWidget QTextEdit {
                background-color: transparent;
                border: none;
            }
        """)


class ArchiveDialog(QDialog):
    """Dialog for browsing and managing archived notes."""

    note_restored = Signal(int)
    note_opened = Signal(int)  # View note without unarchiving

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.archived_notes = []
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.init_ui()
        self.load_archived_notes()

    def init_ui(self):
        self.setWindowTitle("ABNote Archive")
        self.setMinimumSize(800, 500)
        self.resize(900, 600)

        layout = QVBoxLayout(self)

        # Main splitter
        splitter = QSplitter(Qt.Horizontal)

        # Left pane - note list
        left_pane = QWidget()
        left_layout = QVBoxLayout(left_pane)
        left_layout.setContentsMargins(0, 0, 0, 0)

        # Search bar
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter archived notes by title...")
        self.search_input.textChanged.connect(self.filter_notes)
        left_layout.addWidget(self.search_input)

        # Notes list
        self.notes_list = QListWidget()
        self.notes_list.itemSelectionChanged.connect(self.on_note_selected)
        self.notes_list.itemDoubleClicked.connect(self.view_note)
        left_layout.addWidget(self.notes_list)

        # Action buttons
        button_layout = QHBoxLayout()

        self.view_btn = QPushButton("View")
        self.view_btn.clicked.connect(self.view_note)
        self.view_btn.setEnabled(False)
        button_layout.addWidget(self.view_btn)

        self.restore_btn = QPushButton("Restore")
        self.restore_btn.clicked.connect(self.restore_note)
        self.restore_btn.setEnabled(False)
        button_layout.addWidget(self.restore_btn)

        self.delete_btn = QPushButton("Delete Permanently")
        self.delete_btn.clicked.connect(self.delete_permanently)
        self.delete_btn.setEnabled(False)
        button_layout.addWidget(self.delete_btn)

        left_layout.addLayout(button_layout)

        # Right pane - note preview
        self.preview = NotePreviewWidget()

        # Add to splitter
        splitter.addWidget(left_pane)
        splitter.addWidget(self.preview)
        splitter.setSizes([300, 600])

        layout.addWidget(splitter)

        # Close button
        close_layout = QHBoxLayout()
        close_layout.addStretch()
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        close_layout.addWidget(close_btn)
        layout.addLayout(close_layout)

    def load_archived_notes(self):
        self.archived_notes = self.db.get_archived_notes()
        self.populate_list(self.archived_notes)

    def populate_list(self, notes):
        self.notes_list.clear()

        if not notes:
            item = QListWidgetItem("No archived notes")
            item.setFlags(Qt.NoItemFlags)
            item.setForeground(QColor("#888888"))
            self.notes_list.addItem(item)
            self.view_btn.setEnabled(False)
            self.restore_btn.setEnabled(False)
            self.delete_btn.setEnabled(False)
            self.preview.clear_preview()
            return

        for note in notes:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, note['id'])

            title = note.get('title', 'Untitled')

            # Create blurb from content
            content = note.get('content', '')
            if content:
                soup = BeautifulSoup(content, 'lxml')
                for element in soup(['style', 'script']):
                    element.decompose()
                plain_text = soup.get_text(separator=' ')
                plain_text = re.sub(r'\s+', ' ', plain_text).strip()
                blurb = plain_text[:60] + '...' if len(plain_text) > 60 else plain_text
            else:
                blurb = "(empty)"

            item.setText(f"{title}\n{blurb}")

            font = QFont()
            font.setBold(True)
            item.setFont(font)

            self.notes_list.addItem(item)

    def filter_notes(self, query):
        if not query:
            self.populate_list(self.archived_notes)
        else:
            filtered = self.db.search_archived_notes(query)
            self.populate_list(filtered)

    def on_note_selected(self):
        current = self.notes_list.currentItem()
        if current and current.data(Qt.UserRole):
            note_id = current.data(Qt.UserRole)
            note_data = self.db.get_note(note_id)
            self.preview.set_note(note_data)
            self.view_btn.setEnabled(True)
            self.restore_btn.setEnabled(True)
            self.delete_btn.setEnabled(True)
        else:
            self.preview.clear_preview()
            self.view_btn.setEnabled(False)
            self.restore_btn.setEnabled(False)
            self.delete_btn.setEnabled(False)

    def view_note(self):
        """Open the archived note as a read-only sticky note without unarchiving."""
        current = self.notes_list.currentItem()
        if not current or not current.data(Qt.UserRole):
            return

        note_id = current.data(Qt.UserRole)
        self.note_opened.emit(note_id)

    def restore_note(self):
        current = self.notes_list.currentItem()
        if not current or not current.data(Qt.UserRole):
            return

        note_id = current.data(Qt.UserRole)
        self.db.unarchive_note(note_id)
        self.note_restored.emit(note_id)

        # Remove from list and refresh
        self.archived_notes = [n for n in self.archived_notes if n['id'] != note_id]
        self.populate_list(self.archived_notes)
        self.preview.clear_preview()

    def delete_permanently(self):
        current = self.notes_list.currentItem()
        if not current or not current.data(Qt.UserRole):
            return

        note_id = current.data(Qt.UserRole)

        reply = QMessageBox.warning(
            self,
            "Delete Note",
            "Are you sure you want to permanently delete this note?\n\n"
            "This action cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            self.db.delete_note(note_id)

            # Remove from list and refresh
            self.archived_notes = [n for n in self.archived_notes if n['id'] != note_id]
            self.populate_list(self.archived_notes)
            self.preview.clear_preview()
