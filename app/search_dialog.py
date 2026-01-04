from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLineEdit, QListWidget,
    QListWidgetItem, QPushButton, QLabel, QHBoxLayout, QCheckBox
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
import re
from bs4 import BeautifulSoup


class SearchDialog(QDialog):
    note_selected = Signal(int)  # Emits note_id when a note is selected

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.selected_note_id = None
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.init_ui()

    def init_ui(self):
        self.setWindowTitle("Search ABNote")
        self.setMinimumSize(600, 400)

        layout = QVBoxLayout(self)

        search_layout = QHBoxLayout()
        search_layout.addWidget(QLabel("Search:"))

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Enter search terms")
        self.search_input.textChanged.connect(self.perform_search)
        search_layout.addWidget(self.search_input)

        layout.addLayout(search_layout)

        # Options row
        options_layout = QHBoxLayout()

        self.include_attachments = QCheckBox("Search attachments")
        self.include_attachments.setChecked(True)
        self.include_attachments.stateChanged.connect(lambda: self.perform_search(self.search_input.text()))
        options_layout.addWidget(self.include_attachments)

        self.include_archived = QCheckBox("Include archived")
        self.include_archived.stateChanged.connect(lambda: self.perform_search(self.search_input.text()))
        options_layout.addWidget(self.include_archived)

        options_layout.addStretch()
        layout.addLayout(options_layout)

        self.results_list = QListWidget()
        self.results_list.itemDoubleClicked.connect(self.on_result_selected)
        layout.addWidget(self.results_list)

        self.info_label = QLabel("Enter search terms to find notes")
        self.info_label.setStyleSheet("color: gray;")
        layout.addWidget(self.info_label)

        button_layout = QHBoxLayout()
        button_layout.addStretch()

        open_button = QPushButton("Open")
        open_button.clicked.connect(self.on_result_selected)
        button_layout.addWidget(open_button)

        cancel_button = QPushButton("Cancel")
        cancel_button.clicked.connect(self.reject)
        button_layout.addWidget(cancel_button)

        layout.addLayout(button_layout)

        self.search_input.setFocus()

    def _format_snippet(self, snippet):
        """Clean up snippet and format match markers."""
        if not snippet:
            return None
        # Clean HTML if present
        soup = BeautifulSoup(snippet, 'lxml')
        for element in soup(['style', 'script']):
            element.decompose()
        text = soup.get_text(separator=' ')
        text = re.sub(r'\s+', ' ', text).strip()
        # Convert << >> markers to visual highlighting
        text = text.replace('<<', '[').replace('>>', ']')
        return text if text else None

    def perform_search(self, query):
        self.results_list.clear()

        if not query or len(query) < 2:
            self.info_label.setText("Enter at least 2 characters to search")
            return

        include_archived = self.include_archived.isChecked()
        include_attachments = self.include_attachments.isChecked()
        results = self.db.full_text_search(
            query,
            include_archived=include_archived,
            include_attachments=include_attachments
        )

        if not results:
            self.info_label.setText("No results found")
            return

        self.info_label.setText(f"Found {len(results)} result(s)")

        for result in results:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, result['id'])

            title = result['title']
            if result.get('is_archived'):
                title = f"[Archived] {title}"

            # Build match description showing where matches were found
            match_parts = []

            # Check title match
            title_snippet = self._format_snippet(result.get('title_snippet'))
            if title_snippet and '<<' in result.get('title_snippet', ''):
                match_parts.append(f"Title: ...{title_snippet}...")

            # Check content match
            content_snippet = self._format_snippet(result.get('content_snippet'))
            if content_snippet and '<<' in result.get('content_snippet', ''):
                match_parts.append(f"Content: ...{content_snippet}...")

            # Check attachment match
            attachment_snippet = result.get('attachment_snippet')
            if attachment_snippet and '<<' in attachment_snippet:
                matching_attachments = result.get('matching_attachments', [])
                if matching_attachments:
                    for att in matching_attachments:
                        filename = att['file_name']
                        snippet = att['snippet'].replace('<<', '[').replace('>>', ']')
                        match_parts.append(f"[{filename}]: {snippet}")
                else:
                    match_parts.append("Matches in [Attachment]")

            # Combine title and match info
            if match_parts:
                text = f"{title}\n" + "\n".join(match_parts)
            else:
                text = title

            item.setText(text)

            font = QFont()
            font.setBold(True)
            item.setFont(font)

            self.results_list.addItem(item)

    def on_result_selected(self):
        current = self.results_list.currentItem()
        if current:
            note_id = current.data(Qt.UserRole)
            self.note_selected.emit(note_id)
            self.close()
