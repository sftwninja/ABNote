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
        self.setWindowTitle("Search Notes")
        self.setMinimumSize(600, 400)

        layout = QVBoxLayout(self)

        search_layout = QHBoxLayout()
        search_layout.addWidget(QLabel("Search:"))

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Enter search terms (searches titles, content, and attachments)"
        )
        self.search_input.textChanged.connect(self.perform_search)
        search_layout.addWidget(self.search_input)

        self.include_archived = QCheckBox("Include archived")
        self.include_archived.stateChanged.connect(lambda: self.perform_search(self.search_input.text()))
        search_layout.addWidget(self.include_archived)

        layout.addLayout(search_layout)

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

    def perform_search(self, query):
        self.results_list.clear()

        if not query or len(query) < 2:
            self.info_label.setText("Enter at least 2 characters to search")
            return

        include_archived = self.include_archived.isChecked()
        results = self.db.full_text_search(query, include_archived=include_archived)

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

            if result.get('content_snippet'):
                snippet = result['content_snippet']
                # Use BeautifulSoup to extract clean text
                soup = BeautifulSoup(snippet, 'lxml')
                for element in soup(['style', 'script']):
                    element.decompose()
                snippet = soup.get_text(separator=' ')
                snippet = re.sub(r'\s+', ' ', snippet).strip()
                text = f"{title}\n{snippet}"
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
