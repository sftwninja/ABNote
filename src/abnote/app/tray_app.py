from PySide6.QtWidgets import QSystemTrayIcon, QMenu, QApplication
from PySide6.QtGui import QIcon, QAction, QPixmap, QPainter, QColor
from PySide6.QtCore import QObject
from .sticky_note import StickyNote
from .search_dialog import SearchDialog
from abnote.database.db_manager import DatabaseManager
from abnote.ocr.ocr_worker import OCRWorker
from abnote.logging_config import get_logger

logger = get_logger(__name__)


class TrayApp(QObject):
    def __init__(self):
        super().__init__()
        self.db = DatabaseManager()
        self.ocr_worker = OCRWorker(self.db)
        self.notes = {}  # note_id -> StickyNote widget

        # Clean up orphaned attachments on startup
        cleaned = self.db.cleanup_orphaned_attachments()
        if cleaned > 0:
            logger.info(f"Cleaned up {cleaned} orphaned attachment(s)")

        self.init_tray()
        self.load_visible_notes()
        self.ocr_worker.start()

    def init_tray(self):
        self.tray = QSystemTrayIcon(self.create_icon(), parent=self)
        self.tray.setToolTip("ABNote")

        menu = QMenu()

        new_action = QAction("New Note", self)
        new_action.triggered.connect(self.create_new_note)
        menu.addAction(new_action)

        menu.addSeparator()

        show_all_action = QAction("Show All Notes", self)
        show_all_action.triggered.connect(self.show_all_notes)
        menu.addAction(show_all_action)

        hide_all_action = QAction("Hide All Notes", self)
        hide_all_action.triggered.connect(self.hide_all_notes)
        menu.addAction(hide_all_action)

        menu.addSeparator()

        search_action = QAction("Search Notes...", self)
        search_action.triggered.connect(self.show_search)
        menu.addAction(search_action)

        archive_action = QAction("View Archive...", self)
        archive_action.triggered.connect(self.show_archive)
        menu.addAction(archive_action)

        menu.addSeparator()

        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(self.quit_app)
        menu.addAction(quit_action)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.on_tray_activated)
        self.tray.show()

    def create_icon(self):
        # It's a note icon with 3 lines you can barely see unless you're on a monster DPI
        pixmap = QPixmap(64, 64)
        pixmap.fill(QColor(0, 0, 0, 0))

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)

        # Yellow note background
        painter.setBrush(QColor("#FFFFA5"))
        painter.setPen(QColor("#C0C000"))
        painter.drawRoundedRect(4, 4, 56, 56, 4, 4)

        # Lines on the note
        painter.setPen(QColor("#888888"))
        painter.drawLine(12, 20, 52, 20)
        painter.drawLine(12, 32, 52, 32)
        painter.drawLine(12, 44, 40, 44)

        painter.end()

        return QIcon(pixmap)

    def load_visible_notes(self):
        notes = self.db.get_visible_notes()
        for note_data in notes:
            self.open_note(note_data)

    def open_note(self, note_data):
        note_id = note_data['id']
        if note_id in self.notes:
            self.notes[note_id].show()
            self.notes[note_id].raise_()
            return

        # Pass cascade offset for fallback positioning
        cascade_offset = len(self.notes) * 30
        note = StickyNote(self.db, self.ocr_worker, note_id=note_id, note_data=note_data,
                         cascade_offset=cascade_offset)
        note.closed.connect(self.on_note_closed)
        note.deleted.connect(self.on_note_deleted)
        note.archived.connect(self.on_note_archived)
        note.unarchived.connect(self.on_note_unarchived)
        note.show()
        self.notes[note_id] = note

    def create_new_note(self):
        # Stagger new notes slightly
        # If using Wayland, this won't work, but it'll still stagger
        offset = len(self.notes) * 30
        pos_x = 100 + (offset % 300)
        pos_y = 100 + (offset % 200)

        note_id = self.db.create_note(
            title="New Note",
            content="",
            pos_x=pos_x,
            pos_y=pos_y
        )

        note_data = self.db.get_note(note_id)
        self.open_note(note_data)

    def show_all_notes(self):
        all_notes = self.db.get_all_notes()
        for note_data in all_notes:
            self.db.update_note_visibility(note_data['id'], True)
            self.open_note(note_data)

    def hide_all_notes(self):
        for note_id, note in list(self.notes.items()):
            self.db.update_note_visibility(note_id, False)
            note.close()  # Close properly (triggers save and cleanup)
            note.deleteLater()  # Schedule for deletion
        self.notes.clear()

    def show_search(self):
        self._search_dialog = SearchDialog(self.db)
        self._search_dialog.note_selected.connect(self._on_search_result_selected)
        self._search_dialog.destroyed.connect(lambda: setattr(self, '_search_dialog', None))
        self._search_dialog.show()

    def _on_search_result_selected(self, note_id):
        note_data = self.db.get_note(note_id)
        if note_data:
            self.db.update_note_visibility(note_id, True)
            self.open_note(note_data)

    def on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self.create_new_note()

    def on_note_closed(self, note_id):
        if note_id in self.notes:
            self.notes[note_id].deleteLater()
            del self.notes[note_id]

    def on_note_deleted(self, note_id):
        if note_id in self.notes:
            self.notes[note_id].deleteLater()
            del self.notes[note_id]

    def on_note_archived(self, note_id):
        if note_id in self.notes:
            self.notes[note_id].deleteLater()
            del self.notes[note_id]

    def on_note_unarchived(self, note_id):
        # Note stays open and becomes editable; no action needed here
        pass

    def show_archive(self):
        from .archive_dialog import ArchiveDialog
        try:
            self._archive_dialog = ArchiveDialog(self.db)
            if self._archive_dialog is None:
                logger.error("ArchiveDialog() returned None")
                return
            self._archive_dialog.note_restored.connect(self._on_note_restored)
            self._archive_dialog.note_opened.connect(self._on_archive_note_opened)
            self._archive_dialog.destroyed.connect(lambda: setattr(self, '_archive_dialog', None))
            self._archive_dialog.show()
        except Exception as e:
            logger.exception(f"Error showing archive: {e}")

    def _on_note_restored(self, note_id):
        note_data = self.db.get_note(note_id)
        if note_data:
            self.db.update_note_visibility(note_id, True)
            self.open_note(note_data)

    def _on_archive_note_opened(self, note_id):
        """Open archived note for viewing without unarchiving."""
        note_data = self.db.get_note(note_id)
        if note_data:
            self.open_note(note_data)

    def quit_app(self):
        # Save all notes before quitting
        for note in self.notes.values():
            note.save_note()
            note.save_geometry()

        self.ocr_worker.stop()
        self.ocr_worker.wait()
        self.tray.hide()
        QApplication.quit()
