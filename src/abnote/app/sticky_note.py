from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTextEdit,
    QLineEdit, QPushButton, QSizeGrip, QMenu, QFileDialog, QLabel, QApplication, QFrame,
    QDialog, QScrollArea, QFontComboBox, QSpinBox, QDialogButtonBox, QFormLayout, QMessageBox,
    QCheckBox
)
from PySide6.QtCore import Qt, Signal, QTimer, QRect, QSettings
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextImageFormat, QPixmap, QBrush, QTextCursor, QPainter, QIcon
from PIL import Image
import os
from abnote.logging_config import get_logger

logger = get_logger(__name__)

# TODO: Let user customize these somehow
COLORS = {
    'Yellow': '#FFFFA5',
    'Pink': '#FFCCE5',
    'Blue': '#CCE5FF',
    'Green': '#CCFFCC',
    'Orange': '#FFCC80',
    'Purple': '#E5CCFF',
}


def get_settings():
    """Get global QSettings instance."""
    return QSettings("ABNote", "ABNote")


def get_default_font():
    """Get default font family from settings."""
    settings = get_settings()
    return settings.value("default_font", "Sans Serif")


def get_default_font_size():
    """Get default font size from settings."""
    settings = get_settings()
    return int(settings.value("default_font_size", 10))


def get_paste_as_plain_text():
    """Get whether to always paste as plain text."""
    settings = get_settings()
    settings.sync()  # Ensure we read fresh values
    value = settings.value("paste_as_plain_text", False)
    # Handle various ways QSettings might store booleans
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.lower() in ('true', '1', 'yes')
    return bool(value)


class SettingsDialog(QDialog):
    """Dialog for changing default note settings."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(300)

        layout = QVBoxLayout(self)

        # Form layout for settings
        form = QFormLayout()

        # Font family
        self.font_combo = QFontComboBox()
        current_font = get_default_font()
        self.font_combo.setCurrentFont(QFont(current_font))
        form.addRow("Default Font:", self.font_combo)

        # Font size
        self.size_spin = QSpinBox()
        self.size_spin.setRange(6, 72)
        self.size_spin.setValue(get_default_font_size())
        self.size_spin.setSuffix(" pt")
        form.addRow("Default Size:", self.size_spin)

        layout.addLayout(form)

        # Paste as plain text option
        self.paste_plain_check = QCheckBox("Always paste as plain text")
        self.paste_plain_check.setChecked(get_paste_as_plain_text())
        layout.addWidget(self.paste_plain_check)

        # Note about existing notes
        note_label = QLabel("Note: Font changes only affect new text, not existing notes.")
        note_label.setStyleSheet("color: gray; font-style: italic;")
        note_label.setWordWrap(True)
        layout.addWidget(note_label)

        # Buttons
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def save_and_accept(self):
        settings = get_settings()
        settings.setValue("default_font", self.font_combo.currentFont().family())
        settings.setValue("default_font_size", self.size_spin.value())
        settings.setValue("paste_as_plain_text", self.paste_plain_check.isChecked())
        settings.sync()  # Ensure settings are written immediately
        self.accept()


class TitleBar(QFrame):
    """Custom title bar that handles dragging and editing on the title text."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.NoFrame)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            # Start native window move
            self.window().windowHandle().startSystemMove()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            # Delegate to parent StickyNote for title editing
            self.window().start_title_edit()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)


class ResizeGrip(QSizeGrip):
    """A custom resize grip that blends better with note styles."""

    def paintEvent(self, event):
        from PySide6.QtGui import QPainter, QPen
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # Draw diagonal grip lines
        pen = QPen(QColor(0, 0, 0, 80))
        pen.setWidth(1)
        painter.setPen(pen)

        w = self.width()
        h = self.height()

        # Draw 3 diagonal lines
        for offset in [4, 8, 12]:
            painter.drawLine(w - offset, h, w, h - offset)

        painter.end()


class ZoomScrollArea(QScrollArea):
    """Scroll area that ignores wheel events (for zoom handling by parent)."""

    def wheelEvent(self, event):
        # Pass wheel events to parent for zoom handling
        event.ignore()


class ImagePreviewDialog(QDialog):
    """Dialog for previewing images with zoom and pan."""

    def __init__(self, image_path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Image Preview")
        self.setMinimumSize(400, 300)
        self.resize(800, 600)
        self.setAttribute(Qt.WA_DeleteOnClose)  # Clean up when closed

        self.zoom_factor = 1.0
        self.pan_start = None
        self.image_path = image_path

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # Scroll area for panning (wheel events passed to parent for zoom)
        self.scroll_area = ZoomScrollArea()
        self.scroll_area.setWidgetResizable(False)
        self.scroll_area.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.scroll_area)

        # Image label
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignCenter)
        self.scroll_area.setWidget(self.image_label)

        # Load and display image
        self.original_pixmap = QPixmap(image_path)
        self._fit_to_window()
        self._update_image()

        # Instructions
        hint = QLabel("Scroll to zoom \u2022 Drag to pan \u2022 Escape to close")
        hint.setAlignment(Qt.AlignCenter)
        hint.setStyleSheet("background: rgba(0,0,0,0.7); color: white; padding: 4px;")
        layout.addWidget(hint)

    def _fit_to_window(self):
        """Calculate zoom factor to fit image in window."""
        if self.original_pixmap.isNull():
            return

        # Account for dialog size minus some padding for the hint bar
        available_width = self.width() - 20
        available_height = self.height() - 50

        img_width = self.original_pixmap.width()
        img_height = self.original_pixmap.height()

        if img_width > 0 and img_height > 0:
            scale_x = available_width / img_width
            scale_y = available_height / img_height
            self.zoom_factor = min(scale_x, scale_y, 1.0)  # Don't upscale small images

    def _update_image(self):
        if self.original_pixmap.isNull():
            self.image_label.setText("Could not load image")
            return

        scaled = self.original_pixmap.scaled(
            int(self.original_pixmap.width() * self.zoom_factor),
            int(self.original_pixmap.height() * self.zoom_factor),
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation
        )
        self.image_label.setPixmap(scaled)
        self.image_label.resize(scaled.size())

    def wheelEvent(self, event):
        # Zoom with scroll wheel
        delta = event.angleDelta().y()
        if delta > 0:
            self.zoom_factor *= 1.15
        else:
            self.zoom_factor /= 1.15

        # Clamp zoom
        self.zoom_factor = max(0.1, min(10.0, self.zoom_factor))
        self._update_image()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.pan_start = event.position().toPoint()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.pan_start is not None:
            delta = event.position().toPoint() - self.pan_start
            self.pan_start = event.position().toPoint()

            h_bar = self.scroll_area.horizontalScrollBar()
            v_bar = self.scroll_area.verticalScrollBar()
            h_bar.setValue(h_bar.value() - delta.x())
            v_bar.setValue(v_bar.value() - delta.y())

    def mouseReleaseEvent(self, event):
        self.pan_start = None
        self.setCursor(Qt.ArrowCursor)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
        elif event.key() == Qt.Key_Plus or event.key() == Qt.Key_Equal:
            self.zoom_factor *= 1.15
            self.zoom_factor = min(10.0, self.zoom_factor)
            self._update_image()
        elif event.key() == Qt.Key_Minus:
            self.zoom_factor /= 1.15
            self.zoom_factor = max(0.1, self.zoom_factor)
            self._update_image()
        elif event.key() == Qt.Key_0:
            self.zoom_factor = 1.0
            self._update_image()
        else:
            super().keyPressEvent(event)


class MultiMediaTextEdit(QTextEdit):
    """Text area with various multimedia features"""

    image_double_clicked = Signal(str)
    file_link_clicked = Signal(str)  # Emits file path when a file link is double-clicked
    files_dropped = Signal(list)  # Emits list of file paths when files are dropped

    def _validate_and_strip_missing_files(self, html):
        """Check for missing file references in HTML and strip them, returning cleaned HTML and missing count."""
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, 'lxml')
        missing_count = 0

        # Check img tags
        for img in soup.find_all('img'):
            src = img.get('src', '')
            if src and not src.startswith(('http://', 'https://', 'data:')):
                # Check if this is a PDF thumbnail
                if '/thumbnails/' in src and src.endswith('_thumb.png'):
                    # Derive PDF path from thumbnail path
                    pdf_path = src.replace('/thumbnails/', '/attachments/').replace('_thumb.png', '.pdf')
                    if not os.path.exists(pdf_path):
                        img.decompose()
                        missing_count += 1
                elif not os.path.exists(src):
                    # Regular image - check if it exists
                    img.decompose()
                    missing_count += 1

        # Check file:// links
        for a in soup.find_all('a'):
            href = a.get('href', '')
            if href.startswith('file://'):
                file_path = href[7:]  # Remove 'file://' prefix
                if not os.path.exists(file_path):
                    a.decompose()
                    missing_count += 1

        return str(soup), missing_count

    def keyPressEvent(self, event):
        # Use line breaks instead of paragraph breaks for more predictable behavior
        if event.key() == Qt.Key_Return and event.modifiers() == Qt.NoModifier:
            self.textCursor().insertText("\n")
            return
        # Ctrl+Shift+V for paste without text formatting
        if event.key() == Qt.Key_V and event.modifiers() == (Qt.ControlModifier | Qt.ShiftModifier):
            self.paste_without_text_formatting()
            return
        super().keyPressEvent(event)

    def _strip_text_formatting(self, html):
        """Strip text formatting from HTML but preserve images, applying default font."""
        from bs4 import BeautifulSoup, NavigableString, Comment
        import re

        # Remove clipboard markers
        html = re.sub(r'<!--\s*StartFragment\s*-->', '', html)
        html = re.sub(r'<!--\s*EndFragment\s*-->', '', html)

        soup = BeautifulSoup(html, 'lxml')

        # Remove HTML comments
        for comment in soup.find_all(string=lambda t: isinstance(t, Comment)):
            comment.extract()

        # Get default formatting
        default_font = get_default_font()
        default_size = get_default_font_size()
        default_style = f"font-family: '{default_font}'; font-size: {default_size}pt; color: #333333;"

        # Remove style and script tags entirely
        for tag in soup(['style', 'script']):
            tag.decompose()

        # Strip attributes from tags, but preserve img src and width
        for tag in soup.find_all(True):
            if tag.name == 'img':
                # Keep src and width for images
                src = tag.get('src')
                width = tag.get('width')
                new_attrs = {}
                if src:
                    new_attrs['src'] = src
                if width:
                    new_attrs['width'] = width
                else:
                    # Set a reasonable max width if not specified
                    new_attrs['width'] = '250'
                tag.attrs = new_attrs
            else:
                tag.attrs = {}

        # Unwrap all formatting tags but keep content
        for tag_name in ['font', 'span', 'b', 'strong', 'i', 'em', 'u', 's', 'strike']:
            for tag in soup.find_all(tag_name):
                tag.unwrap()

        # Convert paragraphs and divs to line breaks
        for tag_name in ['p', 'div', 'br']:
            for tag in soup.find_all(tag_name):
                if tag_name != 'br':
                    tag.insert_after(soup.new_string('\n'))
                tag.unwrap()

        # Get body content
        body = soup.find('body')
        if body:
            content = body
        else:
            content = soup

        # Build clean HTML with default styling applied to text
        result_parts = []
        for element in content.children:
            if isinstance(element, NavigableString):
                text = str(element)
                # Skip fragment markers that might have slipped through
                if 'StartFragment' in text or 'EndFragment' in text:
                    continue
                if text.strip():
                    result_parts.append(f'<span style="{default_style}">{text}</span>')
                else:
                    result_parts.append(text)
            elif element.name == 'img':
                result_parts.append(str(element))
            else:
                # For any other tags, get text and wrap with style
                text = element.get_text()
                # Skip fragment markers
                if 'StartFragment' in text or 'EndFragment' in text:
                    continue
                if text.strip():
                    result_parts.append(f'<span style="{default_style}">{text}</span>')

        result = ''.join(result_parts)
        # Clean up excessive whitespace/newlines
        result = re.sub(r'\n\s*\n', '\n', result)
        result = re.sub(r'\n', '<br>', result)
        return result.strip()

    def paste_without_text_formatting(self):
        """Paste clipboard contents with text formatting stripped but images/etc preserved."""
        clipboard = QApplication.clipboard()
        mime_data = clipboard.mimeData()

        if mime_data.hasHtml():
            clean_html = self._strip_text_formatting(mime_data.html())
            clean_html, missing = self._validate_and_strip_missing_files(clean_html)
            self.textCursor().insertHtml(clean_html)
            if missing > 0:
                self._show_cleaned_up_message(missing)
        elif mime_data.hasText():
            # Plain text - just insert with default format
            fmt = QTextCharFormat()
            fmt.setFont(QFont(get_default_font(), get_default_font_size()))
            fmt.setForeground(QColor("#333333"))
            self.textCursor().insertText(mime_data.text(), fmt)

    def _strip_background_colors(self, html):
        """Strip background colors from HTML while preserving other formatting."""
        from bs4 import BeautifulSoup
        import re

        soup = BeautifulSoup(html, 'lxml')

        # Remove background-color from inline styles
        for tag in soup.find_all(True):
            if tag.has_attr('style'):
                style = tag['style']
                # Remove background-color and background properties
                style = re.sub(r'background-color\s*:\s*[^;]+;?\s*', '', style)
                style = re.sub(r'background\s*:\s*[^;]+;?\s*', '', style)
                if style.strip():
                    tag['style'] = style
                else:
                    del tag['style']
            # Remove bgcolor attribute (older HTML)
            if tag.has_attr('bgcolor'):
                del tag['bgcolor']

        return str(soup)

    def _show_cleaned_up_message(self, count):
        """Show message about cleaned up attachments."""
        msg = QMessageBox(self)
        msg.setWindowTitle("Attachments Unavailable")
        if count == 1:
            msg.setText("1 attachment was cleaned up and couldn't be pasted.")
        else:
            msg.setText(f"{count} attachments were cleaned up and couldn't be pasted.")
        msg.setIcon(QMessageBox.Information)
        msg.exec()

    def insertFromMimeData(self, source):
        """Override paste to optionally strip text formatting based on settings."""
        if get_paste_as_plain_text():
            if source.hasHtml():
                clean_html = self._strip_text_formatting(source.html())
                clean_html, missing = self._validate_and_strip_missing_files(clean_html)
                self.textCursor().insertHtml(clean_html)
                if missing > 0:
                    self._show_cleaned_up_message(missing)
            else:
                # Plain text - just insert with default format
                fmt = QTextCharFormat()
                fmt.setFont(QFont(get_default_font(), get_default_font_size()))
                fmt.setForeground(QColor("#333333"))
                self.textCursor().insertText(source.text(), fmt)
        else:
            # Normal paste but strip background colors
            if source.hasHtml():
                clean_html = self._strip_background_colors(source.html())
                clean_html, missing = self._validate_and_strip_missing_files(clean_html)
                self.textCursor().insertHtml(clean_html)
                if missing > 0:
                    self._show_cleaned_up_message(missing)
            else:
                super().insertFromMimeData(source)

    def mouseDoubleClickEvent(self, event):
        cursor = self.cursorForPosition(event.position().toPoint())

        # Check character at cursor position (charFormat gives format of char before cursor)
        char_format = cursor.charFormat()
        if char_format.isImageFormat():
            image_format = char_format.toImageFormat()
            image_path = image_format.name()
            if image_path:
                self.image_double_clicked.emit(image_path)
                event.accept()
                return

        # Also check character after cursor (for clicks near left edge of image)
        test_cursor = QTextCursor(cursor)
        test_cursor.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 1)
        if test_cursor.hasSelection():
            char_format = test_cursor.charFormat()
            if char_format.isImageFormat():
                image_format = char_format.toImageFormat()
                image_path = image_format.name()
                if image_path:
                    self.image_double_clicked.emit(image_path)
                    event.accept()
                    return

        # Check for file links
        anchor = self.anchorAt(event.position().toPoint())
        if anchor and anchor.startswith('file://'):
            file_path = anchor[7:]  # Remove 'file://' prefix
            self.file_link_clicked.emit(file_path)
            event.accept()
            return

        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event):
        if event.modifiers() == Qt.ControlModifier:
            cursor = self.textCursor()
            if cursor.hasSelection():
                delta = event.angleDelta().y()
                char_format = cursor.charFormat()
                current_size = char_format.fontPointSize()
                if current_size == 0:
                    current_size = self.font().pointSize()

                if delta > 0:
                    new_size = min(current_size + 1, 72)
                else:
                    new_size = max(current_size - 1, 6)

                fmt = QTextCharFormat()
                fmt.setFontPointSize(new_size)
                cursor.mergeCharFormat(fmt)
                event.accept()
                return

        super().wheelEvent(event)

    def dragEnterEvent(self, event):
        """Accept drag events with file URLs."""
        if event.mimeData().hasUrls():
            # Check if any of the URLs are local files
            for url in event.mimeData().urls():
                if url.isLocalFile():
                    event.acceptProposedAction()
                    return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        """Accept drag move events with file URLs."""
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile():
                    event.acceptProposedAction()
                    return
        super().dragMoveEvent(event)

    def dropEvent(self, event):
        """Handle file drops by emitting signal with file paths."""
        if event.mimeData().hasUrls():
            file_paths = []
            for url in event.mimeData().urls():
                if url.isLocalFile():
                    file_paths.append(url.toLocalFile())
            if file_paths:
                self.files_dropped.emit(file_paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)


class StickyNote(QWidget):
    closed = Signal(int)
    deleted = Signal(int)
    archived = Signal(int)
    unarchived = Signal(int)

    def __init__(self, db, ocr_worker, note_id=None, note_data=None, cascade_offset=0):
        super().__init__()
        self.db = db
        self.ocr_worker = ocr_worker
        self.note_id = note_id
        self._drag_pos = None
        self._cascade_offset = cascade_offset

        self.is_pinned = True  # Default to pinned
        self.is_archived = False  # Default to not archived
        self.setAttribute(Qt.WA_TranslucentBackground, False)

        if note_data:
            self.init_from_data(note_data)
        else:
            self.color = COLORS['Yellow']
            self.setGeometry(100, 100, 300, 300)

        self._apply_pinned_state()

        self.init_ui()
        self.apply_color()

        # Make archived notes read-only and hide color button
        if self.is_archived:
            self.text_edit.setReadOnly(True)
            self.color_btn.hide()

        self.save_timer = QTimer()
        self.save_timer.setSingleShot(True)
        self.save_timer.timeout.connect(self.save_note)

        # Periodic geometry save (works around startSystemMove not triggering moveEvent, thanks Wayland)
        self._last_geometry = None
        self._geometry_check_timer = QTimer()
        self._geometry_check_timer.timeout.connect(self._check_geometry_changed)
        self._geometry_check_timer.start(1000)  # Check every second

    def init_from_data(self, data):
        self.note_id = data['id']
        self.color = data.get('color', COLORS['Yellow'])
        self.is_pinned = bool(data.get('is_pinned', 1))
        self.is_archived = bool(data.get('is_archived', 0))

        pos_x = data.get('pos_x', 100)
        pos_y = data.get('pos_y', 100)
        width = data.get('width', 300)
        height = data.get('height', 300)

        # Check if saved position is visible on any screen
        if self.is_position_valid(pos_x, pos_y, width, height):
            self.setGeometry(pos_x, pos_y, width, height)
        else:
            # Fall back to cascade position
            cascade_x = 100 + (self._cascade_offset % 300)
            cascade_y = 100 + (self._cascade_offset % 200)
            self.setGeometry(cascade_x, cascade_y, width, height)

    def is_position_valid(self, x, y, width, height):
        """Check if at least part of the note would be visible on screen."""
        note_rect = QRect(x, y, width, height)

        # Need at least the title bar (top 30px) visible to be able to drag
        min_visible = 30

        for screen in QApplication.screens():
            screen_rect = screen.availableGeometry()
            # Check if enough of the note intersects with this screen
            intersection = note_rect.intersected(screen_rect)
            if intersection.width() >= 50 and intersection.height() >= min_visible:
                return True

        return False

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(0)

        # Title bar
        self.title_bar = TitleBar()
        self.title_bar.setFixedHeight(28)
        self.title_bar.setObjectName("titleBar")
        self.title_bar.setAutoFillBackground(True)
        title_layout = QHBoxLayout(self.title_bar)
        title_layout.setContentsMargins(4, 2, 4, 2)
        title_layout.setSpacing(4)

        # Pin indicator (visible/darker when pinned, transparent when not)
        self.pin_indicator = QLabel("P")
        self.pin_indicator.setFixedSize(20, 20)
        self.pin_indicator.setAlignment(Qt.AlignCenter)
        self.pin_indicator.setObjectName("pinIndicator")
        title_layout.addWidget(self.pin_indicator)

        # Archive indicator (visible when archived)
        self.archive_indicator = QLabel("A")
        self.archive_indicator.setFixedSize(20, 20)
        self.archive_indicator.setAlignment(Qt.AlignCenter)
        self.archive_indicator.setObjectName("archiveIndicator")
        title_layout.addWidget(self.archive_indicator)

        # Color button
        self.color_btn = QPushButton()
        self.color_btn.setFixedSize(20, 20)
        self.color_btn.setObjectName("colorBtn")
        self.color_btn.clicked.connect(self.show_color_menu)
        title_layout.addWidget(self.color_btn)

        # Title label (double-click to edit)
        self.title_label = QLabel("New Note")
        self.title_label.setObjectName("titleLabel")
        self.title_label.setAttribute(Qt.WA_TransparentForMouseEvents)  # Let clicks pass through
        title_layout.addWidget(self.title_label, 1)

        # Title edit (hidden by default)
        self.title_edit = QLineEdit()
        self.title_edit.setObjectName("titleEdit")
        self.title_edit.hide()
        self.title_edit.editingFinished.connect(self.finish_title_edit)
        title_layout.addWidget(self.title_edit, 1)

        # Menu button
        self.menu_btn = QPushButton("...")
        self.menu_btn.setFixedSize(24, 20)
        self.menu_btn.setObjectName("menuBtn")
        self.menu_btn.clicked.connect(self.show_note_menu)
        title_layout.addWidget(self.menu_btn)

        # Close button
        close_btn = QPushButton("x")
        close_btn.setFixedSize(24, 20)
        close_btn.setObjectName("closeBtn")
        close_btn.clicked.connect(self.hide_note)
        title_layout.addWidget(close_btn)

        layout.addWidget(self.title_bar)

        # Content area
        self.text_edit = MultiMediaTextEdit()
        self.text_edit.setObjectName("contentEdit")
        self.text_edit.setAcceptRichText(True)
        self._apply_default_font()
        self.text_edit.textChanged.connect(self.schedule_save)
        self.text_edit.image_double_clicked.connect(self.show_image_preview)
        self.text_edit.file_link_clicked.connect(self.open_file_location)
        self.text_edit.files_dropped.connect(self.handle_dropped_files)
        layout.addWidget(self.text_edit)

        # Bottom bar with resize grip
        bottom_bar = QWidget()
        bottom_bar.setFixedHeight(16)
        bottom_layout = QHBoxLayout(bottom_bar)
        bottom_layout.setContentsMargins(0, 0, 0, 0)
        bottom_layout.addStretch()

        self.size_grip = ResizeGrip(self)
        self.size_grip.setFixedSize(16, 16)
        bottom_layout.addWidget(self.size_grip)

        layout.addWidget(bottom_bar)

        # Load existing data
        if self.note_id:
            note = self.db.get_note(self.note_id)
            if note:
                self.title_label.setText(note['title'] or "New Note")
                self.text_edit.blockSignals(True)
                self.text_edit.setHtml(note['content'])
                self.text_edit.blockSignals(False)
                # Reset cursor format to defaults for new typing
                self._apply_default_font()

    def _create_colored_icon(self):
        """Create a square icon filled with the note's color."""
        pixmap = QPixmap(64, 64)
        pixmap.fill(QColor(self.color))

        # Add a subtle border
        painter = QPainter(pixmap)
        darker = QColor(self.color).darker(120)
        painter.setPen(darker)
        painter.drawRect(0, 0, 63, 63)
        painter.end()

        return QIcon(pixmap)

    def apply_color(self):
        # Update taskbar icon
        self.setWindowIcon(self._create_colored_icon())

        darker_color = QColor(self.color).darker(110)
        darker = darker_color.name()

        title_bar_style = f"""
            TitleBar {{
                background-color: {darker};
                border-top-left-radius: 3px;
                border-top-right-radius: 3px;
            }}
        """

        # Style pin indicator based on pinned state
        if self.is_pinned:
            pin_style = """
                #pinIndicator {
                    background-color: rgba(0,0,0,0.25);
                    color: rgba(255,255,255,0.8);
                    font-weight: bold;
                    font-size: 10pt;
                    border-radius: 3px;
                }
            """
        else:
            pin_style = """
                #pinIndicator {
                    background-color: transparent;
                    color: transparent;
                }
            """

        # Show/hide archive indicator based on archived state
        if self.is_archived:
            self.archive_indicator.show()
            archive_style = """
                #archiveIndicator {
                    background-color: rgba(0,0,0,0.25);
                    color: rgba(255,255,255,0.8);
                    font-weight: bold;
                    font-size: 10pt;
                    border-radius: 3px;
                }
            """
        else:
            self.archive_indicator.hide()
            archive_style = ""

        # Set title bar background and button styles directly
        self.title_bar.setStyleSheet(title_bar_style + pin_style + archive_style + """
            #colorBtn, #menuBtn, #closeBtn {
                background: transparent;
                border: none;
                font-weight: bold;
                color: #333333;
            }
            #colorBtn:hover, #menuBtn:hover {
                background-color: rgba(0,0,0,0.1);
            }
            #closeBtn:hover {
                background-color: rgba(255,0,0,0.3);
            }
        """)

        self.setStyleSheet(f"""
            StickyNote {{
                background-color: {self.color};
                border: 1px solid {darker};
                border-radius: 4px;
            }}
            #titleLabel {{
                font-weight: bold;
                font-size: 11pt;
                background: transparent;
                color: #333333;
            }}
            #titleEdit {{
                background: rgba(255,255,255,0.8);
                border: 1px solid rgba(0,0,0,0.3);
                font-weight: bold;
                font-size: 11pt;
                color: #333333;
            }}
            #contentEdit {{
                background-color: {self.color};
                border: none;
                font-size: 10pt;
                color: #333333;
            }}
            QSizeGrip {{
                background: transparent;
            }}
        """)

    def mouseDoubleClickEvent(self, event):
        # Check if double-click is on title label area
        title_rect = self.title_label.geometry()
        title_bar_rect = self.title_label.parent().geometry()

        # Adjust for title bar position
        click_pos = event.position()
        if click_pos.y() < 30:  # In title bar, do title edit
            self.start_title_edit()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        # Ctrl+P to toggle pinned state
        if event.modifiers() == Qt.ControlModifier and event.key() == Qt.Key_P:
            self.toggle_pinned()
            event.accept()
        else:
            super().keyPressEvent(event)

    def start_title_edit(self):
        if self.is_archived:
            return  # Don't allow title editing on archived notes
        self.title_edit.setText(self.title_label.text())
        self.title_label.hide()
        self.title_edit.show()
        self.title_edit.setFocus()
        self.title_edit.selectAll()

    def finish_title_edit(self):
        new_title = self.title_edit.text() or "New Note"
        self.title_label.setText(new_title)
        self.title_edit.hide()
        self.title_label.show()
        self.schedule_save()

    def _apply_pinned_state(self):
        """Apply window flags based on pinned state."""
        if self.is_pinned:
            self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Window)
        else:
            self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)

    def toggle_pinned(self):
        """Toggle the pinned/always-on-top state."""
        self.is_pinned = not self.is_pinned

        # Use Xlib to toggle _NET_WM_STATE_ABOVE without window recreation
        # If we support Wayland in the future, then... uhhhhh [WIP]
        try:
            from Xlib import display, X
            from Xlib.protocol import event

            d = display.Display()
            x11_id = int(self.winId()) & 0xFFFFFFFF
            window = d.create_resource_object('window', x11_id)
            root = d.screen().root

            # Get atoms
            NET_WM_STATE = d.intern_atom('_NET_WM_STATE')
            NET_WM_STATE_ABOVE = d.intern_atom('_NET_WM_STATE_ABOVE')

            # Send client message to change state (1 = add, 0 = remove)
            action = 1 if self.is_pinned else 0

            client_event = event.ClientMessage(
                window=window,
                client_type=NET_WM_STATE,
                data=(32, [action, NET_WM_STATE_ABOVE, 0, 1, 0])
            )

            root.send_event(client_event, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
            d.sync()
            d.close()
        except Exception:
            # Fallback to Qt method if Xlib fails
            self.setWindowFlag(Qt.WindowStaysOnTopHint, self.is_pinned)
            self.show()

        # Update visual indicator
        self.apply_color()

        if self.note_id:
            self.db.update_note_pinned(self.note_id, self.is_pinned)

    def _check_geometry_changed(self):
        """Periodically check if geometry changed and save if needed."""
        if not self.note_id:
            return
        current = (self.x(), self.y(), self.width(), self.height())
        if self._last_geometry != current:
            self._last_geometry = current
            self.save_geometry()

    def show_color_menu(self):
        menu = QMenu(self)
        for name, hex_color in COLORS.items():
            action = menu.addAction(name)
            action.setData(hex_color)
        action = menu.exec(self.color_btn.mapToGlobal(self.color_btn.rect().bottomLeft()))
        if action:
            self.color = action.data()
            self.apply_color()
            if self.note_id:
                self.db.update_note_color(self.note_id, self.color)

    def show_image_preview(self, image_path):
        """Open image preview dialog, or open PDF in default viewer if it's a PDF thumbnail."""
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl

        # Check if this is a PDF thumbnail
        pdf_path = self.db.get_pdf_for_thumbnail(image_path)
        if pdf_path:
            if not os.path.exists(pdf_path):
                QMessageBox.warning(
                    self, "File Not Found",
                    f"The PDF file no longer exists:\n{os.path.basename(pdf_path)}"
                )
                return
            # Open PDF in default viewer
            QDesktopServices.openUrl(QUrl.fromLocalFile(pdf_path))
            return

        # Regular image -> check if it exists
        if not os.path.exists(image_path):
            QMessageBox.warning(
                self, "File Not Found",
                f"The image file no longer exists:\n{os.path.basename(image_path)}"
            )
            return

        # Regular image preview
        self._image_preview = ImagePreviewDialog(image_path, self)
        self._image_preview.destroyed.connect(lambda: setattr(self, '_image_preview', None))
        self._image_preview.show()

    def open_file_location(self, file_path):
        """Open the containing folder with the file selected."""
        import subprocess

        if not os.path.exists(file_path):
            QMessageBox.warning(
                self, "File Not Found",
                f"The attachment file no longer exists:\n{os.path.basename(file_path)}"
            )
            return

        # Try using D-Bus FileManager1 interface to select the file
        try:
            subprocess.run([
                'dbus-send', '--session', '--print-reply',
                '--dest=org.freedesktop.FileManager1',
                '/org/freedesktop/FileManager1',
                'org.freedesktop.FileManager1.ShowItems',
                f'array:string:file://{file_path}',
                'string:'
            ], check=True, capture_output=True)
            return
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass

        # Fallback: just open the containing directory
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        parent_dir = os.path.dirname(file_path)
        QDesktopServices.openUrl(QUrl.fromLocalFile(parent_dir))

    def show_note_menu(self):
        menu = QMenu(self)

        if self.is_archived:
            # Archived notes have limited menu options
            unarchive_action = menu.addAction("Unarchive Note")
            unarchive_action.triggered.connect(self.unarchive_note)

            delete_action = menu.addAction("Delete Note")
            delete_action.triggered.connect(self.delete_note)
        else:
            # Full menu for non-archived notes
            bold_action = menu.addAction("Bold (Ctrl+B)")
            bold_action.triggered.connect(self.toggle_bold)

            italic_action = menu.addAction("Italic (Ctrl+I)")
            italic_action.triggered.connect(self.toggle_italic)

            underline_action = menu.addAction("Underline (Ctrl+U)")
            underline_action.triggered.connect(self.toggle_underline)

            clear_format_action = menu.addAction("Clear Formatting")
            clear_format_action.triggered.connect(self.clear_formatting)

            if not get_paste_as_plain_text():
                paste_plain_action = menu.addAction("Paste without Formatting (Ctrl+Shift+V)")
                paste_plain_action.triggered.connect(self.text_edit.paste_without_text_formatting)

            menu.addSeparator()

            image_action = menu.addAction("Insert Image...")
            image_action.triggered.connect(self.insert_image)

            attach_action = menu.addAction("Attach File...")
            attach_action.triggered.connect(self.attach_file)

            menu.addSeparator()

            pin_action = menu.addAction("Pin to Top (Ctrl+P)")
            pin_action.setCheckable(True)
            pin_action.setChecked(self.is_pinned)
            pin_action.triggered.connect(self.toggle_pinned)

            menu.addSeparator()

            archive_action = menu.addAction("Archive Note")
            archive_action.triggered.connect(self.archive_note)

            delete_action = menu.addAction("Delete Note")
            delete_action.triggered.connect(self.delete_note)

            menu.addSeparator()

            settings_action = menu.addAction("Settings...")
            settings_action.triggered.connect(self.show_settings)

        # Show menu at cursor position
        from PySide6.QtGui import QCursor
        menu.exec(QCursor.pos())

    def show_settings(self):
        dialog = SettingsDialog(self)
        if dialog.exec():
            # Apply new defaults to this note's text edit
            self._apply_default_font()

    def _apply_default_font(self):
        """Apply default font and size to the text edit for new text."""
        font = QFont(get_default_font(), get_default_font_size())
        self.text_edit.setFont(font)

        # Also set current char format so new text uses these settings
        fmt = QTextCharFormat()
        fmt.setFont(font)
        fmt.setForeground(QColor("#333333"))
        self.text_edit.setCurrentCharFormat(fmt)

    def toggle_bold(self):
        fmt = QTextCharFormat()
        cursor = self.text_edit.textCursor()
        if cursor.charFormat().fontWeight() == QFont.Bold:
            fmt.setFontWeight(QFont.Normal)
        else:
            fmt.setFontWeight(QFont.Bold)
        cursor.mergeCharFormat(fmt)
        self.text_edit.mergeCurrentCharFormat(fmt)

    def toggle_italic(self):
        fmt = QTextCharFormat()
        fmt.setFontItalic(not self.text_edit.textCursor().charFormat().fontItalic())
        self.text_edit.textCursor().mergeCharFormat(fmt)
        self.text_edit.mergeCurrentCharFormat(fmt)

    def toggle_underline(self):
        fmt = QTextCharFormat()
        fmt.setFontUnderline(not self.text_edit.textCursor().charFormat().fontUnderline())
        self.text_edit.textCursor().mergeCharFormat(fmt)
        self.text_edit.mergeCurrentCharFormat(fmt)

    def clear_formatting(self):
        """Clear formatting for new text. A little jank."""
        cursor = self.text_edit.textCursor()
        if cursor.hasSelection():
            # Get selected HTML to preserve images
            selection_start = cursor.selectionStart()
            selection_end = cursor.selectionEnd()

            # Iterate through each position and clear formatting
            cursor.setPosition(selection_start)
            while cursor.position() < selection_end:
                cursor.setPosition(cursor.position() + 1, QTextCursor.KeepAnchor)
                char_fmt = cursor.charFormat()

                # Skip images
                if not char_fmt.isImageFormat():
                    fmt = QTextCharFormat()
                    fmt.setFontWeight(QFont.Normal)
                    fmt.setFontItalic(False)
                    fmt.setFontUnderline(False)
                    fmt.setFontStrikeOut(False)
                    fmt.setFontPointSize(get_default_font_size())
                    fmt.setFontFamily(get_default_font())
                    fmt.setBackground(QBrush())  # Clear background (transparent/inherit)
                    fmt.setForeground(QColor("#333333"))
                    cursor.setCharFormat(fmt)

                cursor.setPosition(cursor.position())

            # Also clear block/paragraph background
            cursor.setPosition(selection_start)
            cursor.setPosition(selection_end, QTextCursor.KeepAnchor)
            from PySide6.QtGui import QTextBlockFormat
            block_fmt = QTextBlockFormat()
            block_fmt.setBackground(QBrush())  # Clear background (transparent/inherit)
            cursor.mergeBlockFormat(block_fmt)

    def insert_image(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Insert Image", "",
            "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)"
        )
        if file_path:
            self.ensure_note_exists()

            max_width = 250
            with Image.open(file_path) as image:
                img_width = image.width
                if image.width > max_width:
                    img_width = max_width

            attachment_id = self.db.save_attachment(self.note_id, file_path, 'image')
            self.ocr_worker.queue_attachment(attachment_id)

            attachment = self.db.get_attachment(attachment_id)
            cursor = self.text_edit.textCursor()
            img_format = QTextImageFormat()
            img_format.setName(attachment['file_path'])
            img_format.setWidth(img_width)
            cursor.insertImage(img_format)

    def embed_pdf(self, file_path):
        """Embed a PDF with a thumbnail preview."""
        self.ensure_note_exists()

        attachment_id = self.db.save_attachment(self.note_id, file_path, 'pdf')
        self.ocr_worker.queue_attachment(attachment_id)

        attachment = self.db.get_attachment(attachment_id)

        # Generate thumbnail
        thumbnail_path = self.db.generate_pdf_thumbnail(attachment['file_path'])

        cursor = self.text_edit.textCursor()
        if thumbnail_path:
            # Embed thumbnail image
            img_format = QTextImageFormat()
            img_format.setName(thumbnail_path)
            cursor.insertImage(img_format)
        else:
            # Fallback to link if thumbnail generation fails
            cursor.insertHtml(
                f'<br><a href="file://{attachment["file_path"]}">[{attachment["file_name"]}]</a><br>'
            )

    def attach_file(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "Attach File", "", "All Files (*)")
        if file_path:
            ext = os.path.splitext(file_path)[1].lower()

            if ext == '.pdf':
                self.embed_pdf(file_path)
            elif ext in ['.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp']:
                self.ensure_note_exists()
                # Same as insert_image logic
                max_width = 250
                try:
                    with Image.open(file_path) as image:
                        img_width = image.width
                        if image.width > max_width:
                            img_width = max_width
                except Exception:
                    img_width = max_width

                attachment_id = self.db.save_attachment(self.note_id, file_path, 'image')
                self.ocr_worker.queue_attachment(attachment_id)

                attachment = self.db.get_attachment(attachment_id)
                cursor = self.text_edit.textCursor()
                img_format = QTextImageFormat()
                img_format.setName(attachment['file_path'])
                img_format.setWidth(img_width)
                cursor.insertImage(img_format)
            else:
                self.ensure_note_exists()
                attachment_id = self.db.save_attachment(self.note_id, file_path, 'document')
                attachment = self.db.get_attachment(attachment_id)
                cursor = self.text_edit.textCursor()
                cursor.insertHtml(
                    f'<br><a href="file://{attachment["file_path"]}">[{attachment["file_name"]}]</a><br>'
                )

    def handle_dropped_files(self, file_paths):
        """Handle files dropped onto the text area."""
        if self.is_archived:
            return

        for file_path in file_paths:
            if not os.path.exists(file_path):
                continue

            ext = os.path.splitext(file_path)[1].lower()

            # Embed images directly
            if ext in ['.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp']:
                self.ensure_note_exists()

                # Calculate scaled width
                max_width = 250
                try:
                    with Image.open(file_path) as image:
                        img_width = image.width
                        if image.width > max_width:
                            img_width = max_width
                except Exception:
                    img_width = max_width

                attachment_id = self.db.save_attachment(self.note_id, file_path, 'image')
                self.ocr_worker.queue_attachment(attachment_id)

                attachment = self.db.get_attachment(attachment_id)
                cursor = self.text_edit.textCursor()
                img_format = QTextImageFormat()
                img_format.setName(attachment['file_path'])
                img_format.setWidth(img_width)
                cursor.insertImage(img_format)
            elif ext == '.pdf':
                # Embed PDF with thumbnail
                self.embed_pdf(file_path)
            else:
                # Attach other files as links
                self.ensure_note_exists()
                attachment_id = self.db.save_attachment(self.note_id, file_path, 'document')
                attachment = self.db.get_attachment(attachment_id)
                cursor = self.text_edit.textCursor()
                cursor.insertHtml(
                    f'<br><a href="file://{attachment["file_path"]}">[{attachment["file_name"]}]</a><br>'
                )

    def ensure_note_exists(self):
        if not self.note_id:
            self.note_id = self.db.create_note(
                title=self.title_label.text(),
                content=self.text_edit.toHtml(),
                pos_x=self.x(),
                pos_y=self.y(),
                width=self.width(),
                height=self.height(),
                color=self.color
            )

    def schedule_save(self):
        self.save_timer.start(500)

    def save_note(self):
        title = self.title_label.text() or "New Note"
        content = self.text_edit.toHtml()

        if self.note_id:
            self.db.update_note(self.note_id, title, content)
            # Update attachment references (for cleanup of removed attachments)
            self.db.update_note_attachment_refs(self.note_id, content)
        else:
            self.note_id = self.db.create_note(
                title=title,
                content=content,
                pos_x=self.x(),
                pos_y=self.y(),
                width=self.width(),
                height=self.height(),
                color=self.color
            )

    def save_geometry(self):
        if self.note_id:
            self.db.update_note_geometry(
                self.note_id,
                self.x(), self.y(),
                self.width(), self.height()
            )

    def is_utilized(self):
        """Check if note has been utilized (has content, title changed, or attachments)."""
        # Check if title was changed from default
        if self.title_label.text() != "New Note":
            return True

        # Check if there's any actual content (plain text)
        plain_text = self.text_edit.toPlainText().strip()
        if plain_text:
            return True

        return False

    def hide_note(self):
        # If note hasn't been utilized, silently delete it without prompting
        if not self.is_utilized():
            if self.note_id:
                self.db.delete_note(self.note_id)
                self.deleted.emit(self.note_id)
            self.close()
            return

        self.save_geometry()
        if self.note_id:
            self.db.update_note_visibility(self.note_id, False)
        self.hide()
        self.closed.emit(self.note_id)

    def archive_note(self):
        if self.note_id:
            self.db.archive_note(self.note_id)
            self.archived.emit(self.note_id)
        self.close()

    def unarchive_note(self):
        if self.note_id:
            self.db.unarchive_note(self.note_id)
            self.is_archived = False
            self.text_edit.setReadOnly(False)
            self.color_btn.show()
            self.apply_color()  # Update archive indicator
            self.unarchived.emit(self.note_id)

    def delete_note(self):
        if self.note_id:
            msg = QMessageBox(self)
            msg.setWindowTitle("Delete Note")
            msg.setText("Are you sure you want to permanently delete this note?")

            delete_btn = msg.addButton("Delete Permanently", QMessageBox.DestructiveRole)
            archive_btn = msg.addButton("Archive Instead", QMessageBox.AcceptRole)
            msg.addButton("Cancel", QMessageBox.RejectRole)

            msg.exec()

            if msg.clickedButton() == delete_btn:
                self.db.delete_note(self.note_id)
                self.deleted.emit(self.note_id)
                self.close()
            elif msg.clickedButton() == archive_btn:
                self.archive_note()
            # Cancel does nothing
        else:
            self.close()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(100, self.save_geometry)

    def closeEvent(self, event):
        # Stop timers to prevent memory leaks
        self.save_timer.stop()
        self._geometry_check_timer.stop()

        self.save_note()
        self.save_geometry()
        super().closeEvent(event)
