from PySide6.QtCore import QThread, Signal, QMutex, QWaitCondition
from .text_extractor import TextExtractor
from abnote.logging_config import get_logger
import time

logger = get_logger(__name__)


class OCRWorker(QThread):
    ocr_progress = Signal(str)

    def __init__(self, db):
        super().__init__()
        self.db = db
        self.queue = []
        self.mutex = QMutex()
        self.condition = QWaitCondition()
        self.running = True

    def queue_attachment(self, attachment_id):
        self.mutex.lock()
        if attachment_id not in self.queue:
            self.queue.append(attachment_id)
            self.condition.wakeOne()
        self.mutex.unlock()

    def run(self):
        unprocessed = self.db.get_unprocessed_attachments()
        for att in unprocessed:
            self.queue_attachment(att['id'])

        while self.running:
            self.mutex.lock()

            if not self.queue:
                self.condition.wait(self.mutex)

            if self.queue:
                attachment_id = self.queue.pop(0)
            else:
                attachment_id = None

            self.mutex.unlock()

            if attachment_id:
                self.process_attachment(attachment_id)

            time.sleep(0.1)

    def process_attachment(self, attachment_id):
        try:
            attachment = self.db.get_attachment(attachment_id)
            if not attachment:
                return

            file_path = attachment['file_path']
            file_type = attachment['file_type']
            file_name = attachment['file_name']

            self.ocr_progress.emit(f"Processing {file_name}...")

            text = TextExtractor.extract_text(file_path, file_type)

            self.db.update_attachment_ocr(attachment_id, text)

            if text:
                word_count = len(text.split())
                self.ocr_progress.emit(
                    f"Extracted {word_count} words from {file_name}"
                )
            else:
                self.ocr_progress.emit(
                    f"No text found in {file_name}"
                )

        except Exception as e:
            logger.exception(f"Error processing attachment {attachment_id}: {e}")
            self.ocr_progress.emit(f"Error processing attachment: {e}")

    def stop(self):
        self.mutex.lock()
        self.running = False
        self.condition.wakeOne()
        self.mutex.unlock()
