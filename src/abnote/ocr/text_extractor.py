import pytesseract
from PIL import Image
import pdfplumber
from abnote.logging_config import get_logger

logger = get_logger(__name__)


class TextExtractor:
    @staticmethod
    def extract_from_image(image_path):
        try:
            image = Image.open(image_path)
            text = pytesseract.image_to_string(image)
            return text.strip()
        except Exception as e:
            logger.error(f"Error extracting text from image {image_path}: {e}")
            return ""

    @staticmethod
    def extract_from_pdf(pdf_path):
        try:
            text_parts = []
            with pdfplumber.open(pdf_path) as pdf:
                for page in pdf.pages:
                    page_text = page.extract_text()
                    if page_text:
                        text_parts.append(page_text)

            return "\n".join(text_parts).strip()
        except Exception as e:
            logger.error(f"Error extracting text from PDF {pdf_path}: {e}")
            return ""

    @staticmethod
    def extract_text(file_path, file_type):
        if file_type == 'image':
            return TextExtractor.extract_from_image(file_path)
        elif file_type == 'pdf':
            return TextExtractor.extract_from_pdf(file_path)
        else:
            return ""
