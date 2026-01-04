# ABNote

A sticky notes application for Linux with rich text editing, image embedding, file attachments, and OCR-aided full-text search.

## Features

- **Rich Text Editing**: Bold, italic, fonts, colors
- **Image Embedding**: Paste or drag images directly into notes
- **File Attachments**: Attach PDFs and other files to notes
- **OCR Search**: Full-text search across notes and attached images/PDFs
- **Archive**: Archive old notes without deleting them
- **System Tray**: Runs quietly in your system tray

## Installation

### Arch Linux (AUR)

WIP

### AppImage

Download the latest AppImage from the [releases page](https://github.com/sftwninja/ABNote/releases).
WIP

```bash
chmod +x ABNote-*.AppImage
./ABNote-*.AppImage
```

### From Source

```bash
git clone https://github.com/sftwninja/ABNote.git
cd ABNote
pip install .
```

## Dependencies

### Python Dependencies
- PySide6 (Qt6 bindings)
- Pillow (image processing)
- pytesseract (OCR)
- pdfplumber (PDF text extraction)
- PyMuPDF (PDF rendering)
- beautifulsoup4 + lxml (HTML parsing)
- python-xlib (X11 window management)

### System Dependencies
- **tesseract-ocr**: Required for OCR functionality
  - Debian/Ubuntu: `sudo apt install tesseract-ocr tesseract-ocr-eng`
  - Arch Linux: `sudo pacman -S tesseract tesseract-data-eng`
  - Fedora: `sudo dnf install tesseract tesseract-langpack-eng`

## Usage

Launch ABNote from your application menu or run:

```bash
abnote
```

The application runs in the system tray. Right-click the tray icon to:
- Create new notes
- Show/hide all notes
- Search notes
- View archived notes
- Quit

## Keyboard Shortcuts

| Shortcut | Action |
|----------|--------|
| Ctrl+B | Bold |
| Ctrl+I | Italic |
| Ctrl+U | Underline |
| Ctrl+P | Toggle pin (always-on-top) |
| Ctrl+Shift+V | Paste without formatting |
| Ctrl+Scroll | Resize selected text |

Double-click the title bar to edit the note title.

## Data Storage

- **Notes & Attachments**: `~/.local/share/abnote/`
- **Logs**: `~/.abnote/logs/abnote.log`
- **Settings**: Managed by Qt (`~/.config/ABNote/`)

## License

This project is licensed under the GNU General Public License v3.0 - see the [LICENSE](LICENSE) file for details.