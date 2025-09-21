# Standard library imports
import hashlib
import io
import json
import logging
import os
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

# Third-party imports - Core
import streamlit as st

# Third-party imports - Image processing
import fitz  # PyMuPDF
import pytesseract
from PIL import Image, ImageFilter

# Third-party imports - PDF generation (conditional)
try:
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    
    REPORTLAB_AVAILABLE = True
except ImportError:
    REPORTLAB_AVAILABLE = False

# ---------------- DATA CLASSES ----------------
@dataclass
class Config:
    """Application configuration constants."""
    # Paths
    TESSERACT_PATH: str = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    CACHE_DIR: str = "cache"
    LOG_DIR: str = "logs"
    LOG_FILE: str = "logs/ocr_app.log"
    
    # OCR Settings
    DEFAULT_DPI: int = 250
    MIN_DPI: int = 150
    MAX_DPI: int = 400
    DPI_STEP: int = 50
    
    # PDF Settings
    DEFAULT_WORDS_PER_PAGE: int = 400
    MIN_WORDS_PER_PAGE: int = 200
    MAX_WORDS_PER_PAGE: int = 600
    WORDS_PER_PAGE_STEP: int = 50
    
    # Cache Settings
    CACHE_MAX_AGE_HOURS: int = 24
    
    # UI Settings
    TEXT_PREVIEW_LENGTH: int = 500
    PROGRESS_UPDATE_FREQUENCY: int = 1
    
    # OCR Configuration
    TESSERACT_CONFIG: str = '--oem 3 --psm 6'
    
    # Font Settings
    PDF_FONT_SIZE: int = 11
    PDF_LEADING: int = 14
    PDF_MARGIN_INCHES: float = 1.0

@dataclass
class FileMetadata:
    """Metadata for processed files."""
    filename: str
    language: str
    dpi: int
    pages: int
    words_per_page: int
    created_at: str = ""
    file_hash: str = ""

@dataclass
class CacheData:
    """Cache file data structure."""
    extracted_texts: List[str]
    metadata: FileMetadata
    created_at: str
    version: str = "1.0"

@dataclass 
class CachedFileInfo:
    """Information about a cached file."""
    filename: str
    hash: str
    created: datetime
    page_count: int
    original_filename: str
    cache_data: Dict

@dataclass
class ProcessingProgress:
    """Progress tracking for OCR processing."""
    current_page: int
    total_pages: int
    message: str
    
    @property
    def progress_percentage(self) -> float:
        """Calculate progress as percentage."""
        return self.current_page / self.total_pages if self.total_pages > 0 else 0.0

# Initialize configuration
config = Config()

# Language mappings
SUPPORTED_LANGS = {
    "English": "eng",
    "Greek": "ell", 
    "Greek + English": "ell+eng"
}

# Greek character ranges for Unicode detection
GREEK_CHAR_RANGES = [
    (0x370, 0x3FF),   # Greek and Coptic
    (0x1F00, 0x1FFF)  # Greek Extended
]

# Common OCR corruption mappings for Greek text
GREEK_OCR_REPLACEMENTS = {
    '■': '?', '□': '?', '▪': '?',
    '°': 'ο', '0': 'ο', 'O': 'Ο', 'o': 'ο',
    'A': 'Α', 'B': 'Β', 'E': 'Ε', 'H': 'Η',
    'I': 'Ι', 'K': 'Κ', 'M': 'Μ', 'N': 'Ν',
    'P': 'Ρ', 'T': 'Τ', 'X': 'Χ', 'Y': 'Υ', 'Z': 'Ζ'
}

# PDF Font paths to try for Unicode support
UNICODE_FONT_PATHS = [
    r"C:\Windows\Fonts\DejaVuSans.ttf",
    r"C:\Windows\Fonts\Arial.ttf",
    r"C:\Windows\Fonts\Times.ttf"
]

# Configure Tesseract
pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_PATH

# ---------------- LOGGING SETUP ----------------
def setup_logging() -> logging.Logger:
    """Configure application logging."""
    # Create directories
    os.makedirs(config.LOG_DIR, exist_ok=True)
    os.makedirs(config.CACHE_DIR, exist_ok=True)
    
    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(config.LOG_FILE),
            logging.StreamHandler()
        ]
    )
    return logging.getLogger(__name__)

# Initialize logger
logger = setup_logging()

# ---------------- CUSTOM EXCEPTIONS ----------------
class OCRError(Exception):
    """Raised when OCR processing fails."""
    pass

class PDFGenerationError(Exception):
    """Raised when PDF generation fails."""
    pass

class CacheError(Exception):
    """Raised when cache operations fail."""
    pass

class FontRegistrationError(Exception):
    """Raised when font registration fails."""
    pass

# ---------------- DEPENDENCY CHECKING ----------------
def check_dependencies() -> Dict[str, bool]:
    """
    Check availability of all required and optional dependencies.
    
    Returns:
        Dictionary with dependency availability status.
    """
    dependencies = {
        'tesseract': False,
        'reportlab': REPORTLAB_AVAILABLE,
        'pymupdf': False,
        'pil': False,
        'streamlit': False
    }
    
    # Check Tesseract
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        dependencies['tesseract'] = True
    except Exception:
        pass
    
    # Check PyMuPDF
    try:
        import fitz
        dependencies['pymupdf'] = True
    except Exception:
        pass
    
    # Check PIL
    try:
        from PIL import Image
        dependencies['pil'] = True
    except Exception:
        pass
    
    # Check Streamlit
    try:
        import streamlit
        dependencies['streamlit'] = True
    except Exception:
        pass
    
    return dependencies

def log_dependency_status() -> None:
    """Log the status of all dependencies."""
    deps = check_dependencies()
    logger = logging.getLogger(__name__)
    
    for dep, available in deps.items():
        status = "Available" if available else "Missing"
        level = logging.INFO if available else logging.WARNING
        logger.log(level, f"{dep.title()}: {status}")
    
    if deps['reportlab']:
        logger.info("ReportLab available for Unicode PDF generation")
    else:
        logger.warning("ReportLab not available, falling back to PyMuPDF")

# Log dependency status on startup
log_dependency_status()

# ---------------- UTILITY FUNCTIONS ----------------
def get_file_hash(file_bytes: bytes) -> str:
    """
    Optimize image for better OCR accuracy.
    
    Args:
        image: PIL Image object to optimize.
        dpi: Target DPI for optimization. If None, uses config default.
        
    Returns:
        Optimized PIL Image object.
    """
    if dpi is None:
        dpi = config.DEFAULT_DPI
    
    # Convert to RGB if necessary
    if image.mode not in ('RGB', 'L'):
        image = image.convert('RGB')
    
    # Resize based on DPI (assuming original is 72 DPI)
    if dpi != 72:
        width, height = image.size
        scale_factor = dpi / 72
        new_width = int(width * scale_factor)
        new_height = int(height * scale_factor)
        image = image.resize((new_width, new_height), Image.Resampling.LANCZOS)
    
    # Convert to grayscale for better OCR
    if image.mode != 'L':
        image = image.convert('L')
    
    # Apply slight sharpening
    image = image.filter(ImageFilter.UnsharpMask(radius=1, percent=150, threshold=3))
    
    return image

# ---------------- SESSION STATE MANAGEMENT ----------------
def initialize_session_state() -> None:
    """Initialize session state variables."""
    session_defaults = {
        'extracted_texts': None,
        'file_hash': None,
        'metadata': None,
        'processing_stage': 'upload'
    }
    
    for key, default_value in session_defaults.items():
        if key not in st.session_state:
            st.session_state[key] = default_value

def reset_session() -> None:
    """Reset session state for new upload."""
    st.session_state.processing_stage = 'upload'
    st.session_state.extracted_texts = None
    st.session_state.file_hash = None
    st.session_state.metadata = None
    st.rerun()

# ---------------- CACHE MANAGEMENT ----------------
def save_cached_text(file_hash: str, extracted_texts: List[str], metadata: FileMetadata) -> None:
    """Save extracted text to cache."""
    try:
        cache_data = {
            'extracted_texts': extracted_texts,
            'metadata': metadata.__dict__,
            'created_at': datetime.now().isoformat(),
            'version': '1.0'
        }
        
        cache_file = os.path.join(config.CACHE_DIR, f"{file_hash}.json")
        with open(cache_file, 'w', encoding='utf-8') as f:
            json.dump(cache_data, f, ensure_ascii=False, indent=2)
        
        logger.info(f"Cached text for file hash: {file_hash}")
        
    except (IOError, OSError) as e:
        logger.error(f"File system error saving cache: {e}")
        raise CacheError(f"Failed to save cache: {e}")
    except (TypeError, ValueError) as e:
        logger.error(f"Data serialization error: {e}")
        raise CacheError(f"Failed to serialize cache data: {e}")

def load_cached_text(file_hash: str) -> Tuple[Optional[List[str]], Optional[Dict]]:
    """Load extracted text from cache."""
    try:
        cache_file = os.path.join(config.CACHE_DIR, f"{file_hash}.json")
        
        if not os.path.exists(cache_file):
            return None, None
            
        with open(cache_file, 'r', encoding='utf-8') as f:
            cache_data = json.load(f)
        
        logger.info(f"Loaded cached text for file hash: {file_hash}")
        return cache_data['extracted_texts'], cache_data.get('metadata', {})
        
    except (IOError, OSError) as e:
        logger.error(f"File system error loading cache: {e}")
        return None, None
    except json.JSONDecodeError as e:
        logger.error(f"JSON decode error loading cache: {e}")
        return None, None
    except KeyError as e:
        logger.error(f"Invalid cache data structure: {e}")
        return None, None

def get_cached_files() -> List[CachedFileInfo]:
    """Get list of cached files with metadata."""
    cached_files = []
    
    try:
        if not os.path.exists(config.CACHE_DIR):
            return cached_files
            
        for filename in os.listdir(config.CACHE_DIR):
            if filename.endswith('.json'):
                file_path = os.path.join(config.CACHE_DIR, filename)
                
                try:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        cache_data = json.load(f)
                    
                    file_stat = os.stat(file_path)
                    created_time = datetime.fromtimestamp(file_stat.st_mtime)
                    
                    cached_file_info = CachedFileInfo(
                        filename=filename,
                        hash=filename.replace('.json', ''),
                        created=created_time,
                        page_count=len(cache_data.get('extracted_texts', [])),
                        original_filename=cache_data.get('metadata', {}).get('filename', 'Unknown'),
                        cache_data=cache_data
                    )
                    cached_files.append(cached_file_info)
                    
                except Exception as e:
                    logger.error(f"Error reading cache file {filename}: {e}")
                    continue
        
        # Sort by creation time, newest first
        cached_files.sort(key=lambda x: x.created, reverse=True)
        
    except Exception as e:
        logger.error(f"Error getting cached files: {e}")
    
    return cached_files

# ---------------- SESSION STATE MANAGEMENT ----------------

# ---------------- CONSTANTS & CONFIGURATION ----------------
@dataclass
class Config:
    """Application configuration constants."""
    # Paths
    TESSERACT_PATH: str = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    CACHE_DIR: str = "cache"
    LOG_DIR: str = "logs"
    LOG_FILE: str = "logs/ocr_app.log"
    
    # OCR Settings
    DEFAULT_DPI: int = 250
    MIN_DPI: int = 150
    MAX_DPI: int = 400
    DPI_STEP: int = 50
    
    # PDF Settings
    DEFAULT_WORDS_PER_PAGE: int = 400
    MIN_WORDS_PER_PAGE: int = 200
    MAX_WORDS_PER_PAGE: int = 600
    WORDS_PER_PAGE_STEP: int = 50
    
    # Cache Settings
    CACHE_MAX_AGE_HOURS: int = 24
    
    # UI Settings
    TEXT_PREVIEW_LENGTH: int = 500
    PROGRESS_UPDATE_FREQUENCY: int = 1
    
    # OCR Configuration
    TESSERACT_CONFIG: str = '--oem 3 --psm 6'
    
    # Font Settings
    PDF_FONT_SIZE: int = 11
    PDF_LEADING: int = 14
    PDF_MARGIN_INCHES: float = 1.0

@dataclass
class FileMetadata:
    """Metadata for processed files."""
    filename: str
    language: str
    dpi: int
    pages: int
    words_per_page: int
    created_at: str = ""
    file_hash: str = ""

@dataclass
class CacheData:
    """Cache file data structure."""
    extracted_texts: List[str]
    metadata: FileMetadata
    created_at: str
    version: str = "1.0"

@dataclass 
class CachedFileInfo:
    """Information about a cached file."""
    filename: str
    hash: str
    created: datetime
    page_count: int
    original_filename: str
    cache_data: Dict

@dataclass
class ProcessingProgress:
    """Progress tracking for OCR processing."""
    current_page: int
    total_pages: int
    message: str
    
    @property
    def progress_percentage(self) -> float:
        """Calculate progress as percentage."""
        return self.current_page / self.total_pages if self.total_pages > 0 else 0.0

# Initialize configuration
config = Config()

# Language mappings
SUPPORTED_LANGS = {
    "English": "eng",
    "Greek": "ell", 
    "Greek + English": "ell+eng"
}

# Greek character ranges for Unicode detection
GREEK_CHAR_RANGES = [
    (0x370, 0x3FF),   # Greek and Coptic
    (0x1F00, 0x1FFF)  # Greek Extended
]

# Common OCR corruption mappings for Greek text
GREEK_OCR_REPLACEMENTS = {
    '■': '?', '□': '?', '▪': '?',
    '°': 'ο', '0': 'ο', 'O': 'Ο', 'o': 'ο',
    'A': 'Α', 'B': 'Β', 'E': 'Ε', 'H': 'Η',
    'I': 'Ι', 'K': 'Κ', 'M': 'Μ', 'N': 'Ν',
    'P': 'Ρ', 'T': 'Τ', 'X': 'Χ', 'Y': 'Υ', 'Z': 'Ζ'
}

# PDF Font paths to try for Unicode support
UNICODE_FONT_PATHS = [
    r"C:\Windows\Fonts\DejaVuSans.ttf",
    r"C:\Windows\Fonts\Arial.ttf",
    r"C:\Windows\Fonts\Times.ttf"
]

# Configure Tesseract
pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_PATH

# ---------------- LOGGING SETUP ----------------
def setup_logging() -> logging.Logger:
    """Configure application logging."""
    # Create directories
    os.makedirs(config.LOG_DIR, exist_ok=True)
    os.makedirs(config.CACHE_DIR, exist_ok=True)
    
    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(config.LOG_FILE),
            logging.StreamHandler()
        ]
    )
    return logging.getLogger(__name__)

# Initialize logger
logger = setup_logging()

# Log dependency status on startup
log_dependency_status()

# ---------------- CUSTOM EXCEPTIONS ----------------
class OCRError(Exception):
    """Raised when OCR processing fails."""
    pass

class PDFGenerationError(Exception):
    """Raised when PDF generation fails."""
    pass

class CacheError(Exception):
    """Raised when cache operations fail."""
    pass

class FontRegistrationError(Exception):
    """Raised when font registration fails."""
    pass

# ---------------- UTILITY FUNCTIONS ----------------
def get_file_hash(file_bytes: bytes) -> str:
    """Generate a unique hash for the uploaded file."""
    return hashlib.md5(file_bytes).hexdigest()

def clear_old_cache(max_age_hours: Optional[int] = None) -> None:
    """
    Remove cache files older than specified hours.
    
    Args:
        max_age_hours: Maximum age in hours for cache files. If None, uses config default.
        
    Raises:
        OSError: If there's an issue accessing the cache directory.
    """
    if max_age_hours is None:
        max_age_hours = config.CACHE_MAX_AGE_HOURS
        
    try:
        current_time = datetime.now()
        if not os.path.exists(config.CACHE_DIR):
            return
            
        for filename in os.listdir(config.CACHE_DIR):
            if filename.endswith('.json'):
                file_path = os.path.join(config.CACHE_DIR, filename)
                file_time = datetime.fromtimestamp(os.path.getmtime(file_path))
                
                if current_time - file_time > timedelta(hours=max_age_hours):
                    os.remove(file_path)
                    logger.info(f"Removed old cache file: {filename}")
                    
    except (OSError, IOError) as e:
        logger.error(f"Error clearing old cache: {e}")
        raise

def has_greek_text(text: str) -> bool:
    """
    Check if text contains Greek characters.
    
    Args:
        text: Text to check for Greek characters.
        
    Returns:
        True if Greek characters are found, False otherwise.
    """
    for char in text:
        char_code = ord(char)
        for start, end in GREEK_CHAR_RANGES:
            if start <= char_code <= end:
                return True
    return False

def clean_greek_text(text: str) -> str:
    """
    Clean and fix common Greek OCR issues.
    
    Args:
        text: Text to clean.
        
    Returns:
        Cleaned text with OCR corrections applied.
    """
    if not text:
        return text
    
    cleaned_text = text
    for old, new in GREEK_OCR_REPLACEMENTS.items():
        cleaned_text = cleaned_text.replace(old, new)
    
    # Ensure proper UTF-8 encoding
    try:
        cleaned_text = cleaned_text.encode('utf-8', errors='replace').decode('utf-8')
    except UnicodeError:
        logger.warning("Failed to encode text as UTF-8")
    
    return cleaned_text

def create_transformation_matrix(dpi: int) -> fitz.Matrix:
    """
    Create transformation matrix for PDF page rendering.
    
    Args:
        dpi: Target DPI for rendering.
        
    Returns:
        Transformation matrix for the specified DPI.
    """
    scale_factor = dpi / 72
    return fitz.Matrix(scale_factor, scale_factor)

def process_pdf_page_to_image(page: fitz.Page, dpi: int) -> Image.Image:
    """
    Convert PDF page to optimized PIL image.
    
    Args:
        page: PyMuPDF page object.
        dpi: Target DPI for image rendering.
        
    Returns:
        Optimized PIL Image object.
        
    Raises:
        IOError: If image conversion fails.
    """
    try:
        mat = create_transformation_matrix(dpi)
        pix = page.get_pixmap(matrix=mat)
        img_data = pix.tobytes("png")
        
        image = Image.open(io.BytesIO(img_data))
        return optimize_image_for_ocr(image, dpi)
    except Exception as e:
        logger.error(f"Failed to convert PDF page to image: {e}")
        raise IOError(f"PDF page conversion failed: {e}")

def perform_ocr_on_image(image: Image.Image, lang_code: str) -> str:
    """
    Perform OCR on a PIL image.
    
    Args:
        image: PIL Image object to process.
        lang_code: Tesseract language code (e.g., 'eng', 'ell').
        
    Returns:
        Extracted text string.
        
    Raises:
        OCRError: If OCR processing fails.
    """
    try:
        img_byte_arr = io.BytesIO()
        image.save(img_byte_arr, format='PNG')
        img_byte_arr = img_byte_arr.getvalue()
        
        ocr_config = f'{config.TESSERACT_CONFIG} -l {lang_code}'
        
        text = pytesseract.image_to_string(
            Image.open(io.BytesIO(img_byte_arr)), 
            config=ocr_config
        )
        # Ensure proper UTF-8 encoding
        return text.encode('utf-8', errors='replace').decode('utf-8').strip()
    except pytesseract.TesseractError as e:
        logger.error(f"Tesseract OCR failed: {e}")
        raise OCRError(f"OCR processing failed: {e}")
    except (IOError, OSError) as e:
        logger.error(f"Image processing failed: {e}")
        raise OCRError(f"Image processing failed: {e}")
    except Exception as e:
        logger.error(f"Unexpected OCR error: {e}")
        return ""

def update_progress(progress_bar, status_text, current: int, total: int, message: str) -> None:
    """
    Update progress indicators.
    
    Args:
        progress_bar: Streamlit progress bar object.
        status_text: Streamlit text object for status updates.
        current: Current progress value.
        total: Total expected value.
        message: Status message to display.
    """
    progress_bar.progress(current / total)
    status_text.text(f"{message} ({current}/{total})")

def extract_text_from_pdf(pdf_bytes: bytes, lang_code: str = "eng", dpi: Optional[int] = None) -> List[str]:
    """
    Extract text from PDF using OCR with language support.
    
    Args:
        pdf_bytes: PDF file as bytes.
        lang_code: Tesseract language code.
        dpi: Target DPI for image rendering.
        
    Returns:
        List of extracted text strings, one per page.
        
    Raises:
        IOError: If PDF cannot be opened or processed.
    """
    if dpi is None:
        dpi = config.DEFAULT_DPI
        
    extracted_texts = []
    pdf_document = None
    
    try:
        pdf_document = fitz.open(stream=pdf_bytes, filetype="pdf")
        total_pages = len(pdf_document)
        
        if total_pages == 0:
            logger.warning("PDF has no pages")
            return []
        
        # Create progress indicators
        progress_bar = st.progress(0)
        status_text = st.empty()
        
        # Pre-allocate list for better memory usage
        extracted_texts = [""] * total_pages
        
        for page_num in range(total_pages):
            try:
                update_progress(
                    progress_bar, status_text, 
                    page_num + 1, total_pages, 
                    f"Processing page {page_num + 1}"
                )
                
                page = pdf_document[page_num]
                
                # Convert page to optimized image
                optimized_image = process_pdf_page_to_image(page, dpi)
                
                # Perform OCR
                text = perform_ocr_on_image(optimized_image, lang_code)
                
                extracted_texts[page_num] = text
                
                if text:
                    logger.info(f"Extracted {len(text)} characters from page {page_num + 1}")
                else:
                    logger.warning(f"No text extracted from page {page_num + 1}")
                
            except Exception as e:
                logger.error(f"Error processing page {page_num + 1}: {e}")
                extracted_texts[page_num] = ""
                
        progress_bar.empty()
        status_text.empty()
        
        non_empty_pages = sum(1 for text in extracted_texts if text.strip())
        logger.info(f"Text extraction completed. Total pages: {total_pages}, Non-empty pages: {non_empty_pages}")
        
    except Exception as e:
        logger.error(f"Error in PDF text extraction: {e}")
        st.error(f"Error extracting text from PDF: {e}")
        raise IOError(f"PDF processing failed: {e}")
    finally:
        if pdf_document:
            pdf_document.close()
        
    return extracted_texts

def process_pdf_page_to_image(page: fitz.Page, dpi: int) -> Image.Image:
    """
    Convert PDF page to optimized PIL image with memory optimization.
    
    Args:
        page: PyMuPDF page object.
        dpi: Target DPI for image rendering.
        
    Returns:
        Optimized PIL Image object.
        
    Raises:
        IOError: If image conversion fails.
    """
    pix = None
    try:
        mat = create_transformation_matrix(dpi)
        pix = page.get_pixmap(matrix=mat)
        img_data = pix.tobytes("png")
        
        # Use context manager to ensure proper cleanup
        with io.BytesIO(img_data) as img_buffer:
            image = Image.open(img_buffer)
            # Create a copy to avoid issues with the buffer being closed
            image = image.copy()
            
        return optimize_image_for_ocr(image, dpi)
    except Exception as e:
        logger.error(f"Failed to convert PDF page to image: {e}")
        raise IOError(f"PDF page conversion failed: {e}")
    finally:
        # Explicitly clean up PyMuPDF resources
        if pix:
            pix = None

def combine_extracted_texts(extracted_texts: List[str]) -> str:
    """
    Efficiently combine extracted texts with memory optimization.
    
    Args:
        extracted_texts: List of text strings to combine.
        
    Returns:
        Combined text string.
    """
    # Filter empty texts first to avoid unnecessary operations
    non_empty_texts = [text for text in extracted_texts if text.strip()]
    
    if not non_empty_texts:
        return ""
    
    # Use join for memory-efficient string concatenation
    return " ".join(non_empty_texts)

# ---------------- TEXT PROCESSING ----------------
def split_text_into_pages(text: str, words_per_page: int = None) -> List[str]:
    """Split text into logical pages based on word count."""
    if words_per_page is None:
        words_per_page = config.DEFAULT_WORDS_PER_PAGE
        
    words = text.split()
    pages = []
    
    current_page = []
    current_word_count = 0
    
    for word in words:
        current_page.append(word)
        current_word_count += 1
        
        if current_word_count >= words_per_page:
            pages.append(" ".join(current_page))
            current_page = []
            current_word_count = 0
    
    # Add remaining words as last page
    if current_page:
        pages.append(" ".join(current_page))
    
    return pages

def escape_text_for_reportlab(text: str) -> str:
    """Escape text for ReportLab XML/HTML compatibility."""
    return (text
            .replace('&', '&amp;')
            .replace('<', '&lt;')
            .replace('>', '&gt;'))

def try_register_unicode_font() -> Tuple[bool, str]:
    """Try to register a Unicode-compatible font for PDF generation."""
    try:
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfbase import pdfmetrics
        
        for font_path in UNICODE_FONT_PATHS:
            if os.path.exists(font_path):
                try:
                    pdfmetrics.registerFont(TTFont('UnicodeFont', font_path))
                    logger.info(f"Registered Unicode font: {font_path}")
                    return True, 'UnicodeFont'
                except Exception as e:
                    logger.warning(f"Failed to register font {font_path}: {e}")
                    continue
        
        logger.info("Using Helvetica as fallback font")
        return False, 'Helvetica'
        
    except Exception as e:
        logger.warning(f"Font registration failed: {e}, using default")
        return False, 'Helvetica'

def create_reportlab_style(has_greek: bool) -> ParagraphStyle:
    """Create appropriate paragraph style for ReportLab PDF generation."""
    styles = getSampleStyleSheet()
    
    if has_greek:
        font_registered, font_name = try_register_unicode_font()
        
        return ParagraphStyle(
            'GreekNormal',
            parent=styles['Normal'],
            fontSize=config.PDF_FONT_SIZE,
            leading=config.PDF_LEADING,
            alignment=TA_LEFT,
            spaceAfter=6,
            wordWrap='LTR',
            fontName=font_name
        )
    else:
        return ParagraphStyle(
            'CustomNormal',
            parent=styles['Normal'],
            fontSize=config.PDF_FONT_SIZE,
            leading=config.PDF_LEADING,
            alignment=TA_LEFT,
            spaceAfter=6,
            wordWrap='LTR'
        )

# ---------------- PDF GENERATION ----------------
def build_text_pdf_reportlab(extracted_texts: List[str], words_per_page: Optional[int] = None) -> bytes:
    """
    Build PDF using ReportLab with proper Unicode support and memory optimization.
    
    Args:
        extracted_texts: List of text strings from OCR.
        words_per_page: Target words per page.
        
    Returns:
        PDF as bytes.
        
    Raises:
        PDFGenerationError: If PDF generation fails.
    """
    if not REPORTLAB_AVAILABLE:
        raise PDFGenerationError("ReportLab is not available")
    
    if words_per_page is None:
        words_per_page = config.DEFAULT_WORDS_PER_PAGE
    
    buffer = io.BytesIO()
    
    try:
        doc = SimpleDocTemplate(
            buffer, 
            pagesize=A4, 
            topMargin=config.PDF_MARGIN_INCHES*inch, 
            bottomMargin=config.PDF_MARGIN_INCHES*inch
        )
        
        # Combine all text efficiently
        all_text = combine_extracted_texts(extracted_texts)
        
        if not all_text.strip():
            raise PDFGenerationError("No text content to generate PDF")
        
        # Check if we have Greek text and create appropriate style
        has_greek = has_greek_text(all_text)
        if has_greek:
            logger.info("Greek text detected, using Unicode-compatible font strategy")
        
        normal_style = create_reportlab_style(has_greek)
        
        # Split into logical pages
        text_pages = split_text_into_pages(all_text, words_per_page)
        
        story = []
        
        for i, page_text in enumerate(text_pages):
            if page_text.strip():
                try:
                    # For Greek text, ensure proper encoding and escaping
                    if has_greek:
                        page_text = page_text.encode('utf-8', errors='replace').decode('utf-8')
                    
                    # Escape XML/HTML characters for ReportLab
                    page_text = escape_text_for_reportlab(page_text)
                    
                    para = Paragraph(page_text, normal_style)
                    story.append(para)
                    
                    # Add page break except for last page
                    if i < len(text_pages) - 1:
                        story.append(Spacer(1, 0.5*inch))
                        
                except Exception as e:
                    logger.error(f"Error creating paragraph for page {i+1}: {e}")
                    # If ReportLab fails with Greek, fall back to PyMuPDF for this document
                    logger.info("ReportLab failed with Greek text, falling back to PyMuPDF")
                    buffer.close()
                    return build_text_pdf_pymupdf(extracted_texts, words_per_page)
        
        # Build PDF
        doc.build(story)
        
        pdf_bytes = buffer.getvalue()
        logger.info(f"Built PDF with ReportLab: {len(text_pages)} pages, {len(pdf_bytes)} bytes, Greek support: {has_greek}")
        
        return pdf_bytes
        
    except Exception as e:
        logger.error(f"Error building PDF with ReportLab: {e}")
        # If ReportLab fails, fall back to PyMuPDF
        return build_text_pdf_pymupdf(extracted_texts, words_per_page)
    finally:
        buffer.close()

def build_text_pdf_pymupdf(extracted_texts: List[str], words_per_page: Optional[int] = None) -> bytes:
    """Fallback PDF builder using PyMuPDF with better Unicode support."""
    if words_per_page is None:
        words_per_page = config.DEFAULT_WORDS_PER_PAGE
        
    # Combine all text efficiently
    all_text = combine_extracted_texts(extracted_texts)
    
    # Check for Greek text
    has_greek = has_greek_text(all_text)
    
    # Split into logical pages
    text_pages = split_text_into_pages(all_text, words_per_page)
    
    # Create new PDF
    pdf_doc = fitz.open()
    
    for page_text in text_pages:
        if page_text.strip():
            page = pdf_doc.new_page()
            
            # Set text properties
            text_rect = fitz.Rect(50, 50, 550, 750)  # Margins
            
            # Choose font based on content
            if has_greek:
                # Try different fonts for Greek text support
                fonts_to_try = ["times", "helv", "cour"]
                font_used = "helv"  # default
                
                for font in fonts_to_try:
                    try:
                        # Test if font can handle the text
                        test_rect = fitz.Rect(0, 0, 100, 100)
                        temp_page = pdf_doc.new_page()
                        result = temp_page.insert_textbox(
                            test_rect,
                            page_text[:100],  # Test with first 100 chars
                            fontsize=11,
                            fontname=font
                        )
                        pdf_doc.delete_page(temp_page.number)  # Remove test page
                        
                        if result >= 0:  # Success
                            font_used = font
                            break
                    except:
                        continue
                
                logger.info(f"Using font '{font_used}' for Greek text in PyMuPDF")
            else:
                font_used = "helv"
            
            # Insert text with error handling
            try:
                # Ensure proper UTF-8 encoding
                page_text = page_text.encode('utf-8', errors='replace').decode('utf-8')
                
                result = page.insert_textbox(
                    text_rect,
                    page_text,
                    fontsize=11,
                    color=(0, 0, 0),
                    fontname=font_used,
                    align=0
                )
                
                if result < 0:
                    logger.warning(f"Text insertion failed with code {result}, trying fallback")
                    # Fallback: try with ASCII-safe text
                    safe_text = page_text.encode('ascii', errors='replace').decode('ascii')
                    page.insert_textbox(
                        text_rect,
                        safe_text,
                        fontsize=11,
                        color=(0, 0, 0),
                        fontname="helv",
                        align=0
                    )
                    
            except Exception as e:
                logger.error(f"Error inserting text in PyMuPDF: {e}")
                # Last resort: try with basic ASCII
                try:
                    safe_text = page_text.encode('ascii', errors='replace').decode('ascii')
                    page.insert_textbox(
                        text_rect,
                        safe_text,
                        fontsize=11,
                        color=(0, 0, 0),
                        fontname="helv",
                        align=0
                    )
                except:
                    logger.error("Failed to insert any text on page")
    
    # Get PDF bytes
    pdf_bytes = pdf_doc.tobytes()
    pdf_doc.close()
    
    logger.info(f"Built PDF with PyMuPDF: {len(text_pages)} pages, {len(pdf_bytes)} bytes, Greek support: {has_greek}")
    return pdf_bytes

def generate_pdf_from_cache(filename: str, words_per_page: int):
    """Generate PDF from cached text."""
    if not st.session_state.extracted_texts:
        st.error("No cached text found!")
        return
    
    try:
        with st.spinner("Generating PDF..."):
            # Try ReportLab first for better Unicode support
            if REPORTLAB_AVAILABLE:
                pdf_bytes = build_text_pdf_reportlab(st.session_state.extracted_texts, words_per_page)
                method = "ReportLab"
            else:
                pdf_bytes = build_text_pdf_pymupdf(st.session_state.extracted_texts, words_per_page)
                method = "PyMuPDF"
            
            st.success(f"✅ PDF generated successfully using {method}!")
            
            # Provide download
            st.download_button(
                label="📄 Download PDF",
                data=pdf_bytes,
                file_name=filename,
                mime="application/pdf",
                use_container_width=True
            )
            
    except Exception as e:
        logger.error(f"Error generating PDF: {e}")
        st.error(f"Error generating PDF: {e}")

def process_pdf_workflow(uploaded_file, file_bytes: bytes, file_hash: str, lang_code: str, dpi: int, words_per_page: int):
    """Complete PDF processing workflow."""
    try:
        with st.spinner("Extracting text from PDF..."):
            # Extract text
            extracted_texts = extract_text_from_pdf(file_bytes, lang_code, dpi)
            
            if not any(text.strip() for text in extracted_texts):
                st.error("❌ No text could be extracted from the PDF. The document might be image-only or encrypted.")
                return
            
            # Create metadata using dataclass
            metadata = FileMetadata(
                filename=uploaded_file.name,
                language=lang_code,
                dpi=dpi,
                pages=len(extracted_texts),
                words_per_page=words_per_page,
                created_at=datetime.now().isoformat(),
                file_hash=file_hash
            )
            
            save_cached_text(file_hash, extracted_texts, metadata)
            
            # Store in session state
            st.session_state.extracted_texts = extracted_texts
            st.session_state.file_hash = file_hash
            st.session_state.metadata = metadata.__dict__  # Convert to dict for session state
            st.session_state.processing_stage = 'pdf_ready'
            
            st.success("✅ Text extraction completed!")
            st.rerun()
            
    except Exception as e:
        logger.error(f"Error in PDF workflow: {e}")
        st.error(f"Error processing PDF: {e}")

# ---------------- UI FUNCTIONS ----------------
def show_cached_content(words_per_page):
    """Display cached content with clean styling."""
    st.markdown("""
    <div style='padding: 1.5rem; border-radius: 8px; margin: 2rem 0 1rem 0; 
                border: 1px solid #ddd;'>
        <h3 style='color: white; text-align: center; margin: 0;'>📋 Loaded from Cache</h3>
    </div>
    """, unsafe_allow_html=True)
    
    metadata = st.session_state.metadata or {}
    total_chars = sum(len(text) for text in st.session_state.extracted_texts)
    total_words = len(" ".join(st.session_state.extracted_texts).split())
    
    # Clean metrics display
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("📄 Original File", metadata.get('filename', 'Unknown'))
    with col2:
        st.metric("📑 Pages", len(st.session_state.extracted_texts))
    with col3:
        st.metric("📝 Words", f"{total_words:,}")
    with col4:
        st.metric("🌍 Language", metadata.get('language', 'Unknown'))
    
    st.markdown("<div style='height: 1.5rem;'></div>", unsafe_allow_html=True)
    
    # Text preview with clean styling
    combined_text = " ".join(st.session_state.extracted_texts)
    preview_text = combined_text[:500] + "..." if len(combined_text) > 500 else combined_text
    
    st.markdown("**📖 Text Preview (first 500 characters):**")
    st.text_area(
        "Preview", 
        preview_text, 
        height=150, 
        disabled=True,
        label_visibility="collapsed"
    )
    
    st.markdown("<div style='height: 1.5rem;'></div>", unsafe_allow_html=True)
    
    # Consistent action buttons
    col_a, col_b, col_c = st.columns(3)
    with col_a:
        if st.button("📄 Generate PDF", type="primary", use_container_width=True):
            generate_pdf_from_cache("cached_file.pdf", words_per_page)
    
    with col_b:
        # Show download text button directly
        all_text = "\n\n".join(st.session_state.extracted_texts)
        st.download_button(
            label="📝 Download Text",
            data=all_text.encode('utf-8'),
            file_name="extracted_text.txt",
            mime="text/plain",
            use_container_width=True
        )
    
    with col_c:
        if st.button("🔄 Upload New File", use_container_width=True):
            reset_session()

def show_upload_area(lang_code, dpi, words_per_page):
    """Display upload area with modern styling."""
    # Create a clean upload header
    st.markdown("""
    <div style='padding: 1.5rem; border-radius: 8px; margin: 2rem 0 1rem 0; 
                border: 1px solid #ddd; text-align: center;'>
        <h3 style='color: white; margin-bottom: 0.5rem;'>📂 Upload Your PDF Document</h3>
        <p style='color: white; font-size: 1rem; margin: 0;'>
            Select a PDF file to extract text with advanced OCR technology
        </p>
    </div>
    """, unsafe_allow_html=True)
    
    # Full-width upload widget with better styling
    uploaded_file = st.file_uploader(
        "Choose PDF file",
        type=["pdf"],
        help="Select a PDF file to extract text from",
        label_visibility="collapsed"
    )
    
    if uploaded_file:
        # Calculate file hash
        file_bytes = uploaded_file.read()
        file_hash = get_file_hash(file_bytes)
        
        # Check if we have cached results
        cached_texts, cached_metadata = load_cached_text(file_hash)
        
        st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
        
        if cached_texts:
            st.success(f"File uploaded: **{uploaded_file.name}**")
            st.info("Found cached OCR results! You can proceed directly to PDF generation.")
            
            # Store in session state
            st.session_state.extracted_texts = cached_texts
            st.session_state.file_hash = file_hash
            st.session_state.metadata = cached_metadata
            st.session_state.processing_stage = 'pdf_ready'
            st.rerun()
        else:
            st.success(f"File uploaded: **{uploaded_file.name}**")
            
            st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
            
            # Process button with consistent styling
            if st.button("🚀 Extract Text & Create PDF", type="primary", use_container_width=True):
                process_pdf_workflow(uploaded_file, file_bytes, file_hash, lang_code, dpi, words_per_page)

def reset_session():
    """Reset session state for new upload."""
    st.session_state.processing_stage = 'upload'
    st.session_state.extracted_texts = None
    st.session_state.file_hash = None
    st.session_state.metadata = None
    st.rerun()

# ---------------- UI COMPONENTS ----------------
def render_app_header() -> None:
    """Render the main application header."""
    st.markdown("""
    <div style='text-align: center; padding: 1.5rem 0; 
                border-radius: 8px; margin-bottom: 2rem;
                border: 1px solid #ddd;'>
        <h1 style='color: white; font-size: 2.5rem; margin-bottom: 0.5rem;'>📄 PDF OCR Text Extractor</h1>
        <p style='color: white; font-size: 1.1rem; margin-bottom: 0;'>Convert PDF documents to clean, searchable text with intelligent page distribution</p>
    </div>
    """, unsafe_allow_html=True)

def render_dependency_status() -> None:
    """Render dependency status indicators."""
    if REPORTLAB_AVAILABLE:
        st.success("ReportLab available - Full Unicode/Greek text support enabled")
    else:
        st.warning("ReportLab not installed - Limited Unicode support (install with: pip install reportlab)")
    
    st.markdown("<div style='height: 1.5rem;'></div>", unsafe_allow_html=True)

def render_language_selector() -> str:
    """
    Render language selection widget.
    
    Returns:
        Selected language code.
    """
    lang_label = st.selectbox(
        "**OCR Language**",
        list(SUPPORTED_LANGS.keys()),
        index=0,
        help="Select the primary language of your document"
    )
    return SUPPORTED_LANGS[lang_label]

def render_quality_settings() -> Tuple[int, int]:
    """
    Render quality settings widgets.
    
    Returns:
        Tuple of (dpi, words_per_page).
    """
    dpi = st.slider(
        "**Image Quality (DPI)**", 
        min_value=config.MIN_DPI, 
        max_value=config.MAX_DPI, 
        value=config.DEFAULT_DPI, 
        step=config.DPI_STEP,
        help="Higher DPI = better quality but slower processing"
    )
    
    st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
    
    words_per_page = st.slider(
        "**Words per Page**",
        min_value=config.MIN_WORDS_PER_PAGE,
        max_value=config.MAX_WORDS_PER_PAGE,
        value=config.DEFAULT_WORDS_PER_PAGE,
        step=config.WORDS_PER_PAGE_STEP,
        help="Target number of words per page in output PDF"
    )
    
    return dpi, words_per_page

def render_cache_selector(cached_files: List[CachedFileInfo]) -> Optional[CachedFileInfo]:
    """
    Render cache file selector.
    
    Args:
        cached_files: List of cached file metadata.
        
    Returns:
        Selected cache data or None.
    """
    if not cached_files:
        return None
    
    st.markdown("**📁 Load Cached File**")
    
    cache_options = ["Select a cached file..."]
    for cache_file in cached_files:
        created_str = cache_file.created.strftime("%Y-%m-%d %H:%M")
        option = f"{cache_file.original_filename} ({created_str}) - {cache_file.page_count} pages"
        cache_options.append(option)
    
    selected_cache = st.selectbox(
        "Choose cached file:",
        cache_options,
        help="Select a previously processed file",
        label_visibility="collapsed"
    )
    
    if selected_cache != "Select a cached file...":
        selected_index = cache_options.index(selected_cache) - 1
        return cached_files[selected_index]
    
    return None

def render_sidebar_settings() -> Tuple[str, int, int, List[CachedFileInfo]]:
    """
    Render sidebar with settings and cache management.
    
    Returns:
        Tuple of (lang_code, dpi, words_per_page, cached_files).
    """
    with st.sidebar:
        st.markdown("### ⚙️ Settings")
        st.markdown("<div style='height: 1.5rem;'></div>", unsafe_allow_html=True)
        
        # Language selection
        lang_code = render_language_selector()
        
        st.markdown("<div style='height: 1.5rem;'></div>", unsafe_allow_html=True)
        
        # Quality settings
        dpi, words_per_page = render_quality_settings()
        
        st.markdown("<div style='height: 2rem;'></div>", unsafe_allow_html=True)
        st.divider()
        
        # Cache management
        st.markdown("### 💾 Cache Management")
        st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
        
        cached_files = get_cached_files()
        st.markdown(f"**Cached files:** {len(cached_files)}")
        
        # Cached file selector
        if cached_files:
            st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
            
            selected_cache_data = render_cache_selector(cached_files)
            
            if selected_cache_data:
                st.markdown("<div style='height: 0.5rem;'></div>", unsafe_allow_html=True)
                if st.button("📥 Load Selected Cache", use_container_width=True, type="primary"):
                    cached_texts = selected_cache_data.cache_data['extracted_texts']
                    cached_metadata = selected_cache_data.cache_data['metadata']
                    
                    st.session_state.extracted_texts = cached_texts
                    st.session_state.file_hash = selected_cache_data.hash
                    st.session_state.metadata = cached_metadata
                    st.session_state.processing_stage = 'pdf_ready'
                    
                    st.success("Cache loaded!")
                    st.rerun()
        
        st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
        if st.button("🗑️ Clear All Cache", use_container_width=True):
            clear_all_cache_files(cached_files)
            st.success("Cache cleared!")
            st.rerun()
    
    return lang_code, dpi, words_per_page, cached_files

def clear_all_cache_files(cached_files: List[CachedFileInfo]) -> None:
    """Clear all cached files."""
    for cache_file in cached_files:
        try:
            os.remove(os.path.join(config.CACHE_DIR, cache_file.filename))
        except OSError as e:
            logger.error(f"Failed to remove cache file {cache_file.filename}: {e}")

def render_info_section() -> None:
    """Render the information/help section."""
    st.markdown("<div style='padding: 2rem 0 1rem 0;'>", unsafe_allow_html=True)
    with st.expander("ℹ️ How it works", expanded=False):
        st.markdown("""
        <div style='padding: 1rem 0;'>
        
        ### Process Overview
        1. **📂 Upload** your PDF document or select from cached files
        2. **🔍 OCR Processing** - Each page is analyzed to extract text (cached for future use)
        3. **📄 Smart Pagination** - Text is intelligently distributed across pages
        4. **🌍 Unicode Support** - Greek and other Unicode characters are properly handled
        5. **💾 Download** your clean text PDF or plain text file
        
        ### Key Features
        - 🎯 **Preserves document structure** when possible
        - 🖼️ **Optimizes images** for better text recognition
        - 🇬🇷 **Full Unicode/Greek support** with ReportLab integration
        - 💾 **Caches OCR results** - no need to re-process files
        - 🔄 **Load previous results** from cached files instantly
        - 📊 **Comprehensive processing logs** for debugging
        
        </div>
        """, unsafe_allow_html=True)
    st.markdown("</div>", unsafe_allow_html=True)

# ---------------- MAIN APP ----------------
# ---------------- MAIN APP ----------------
def main():
    """Main application entry point."""
    # Initialize session state and clean old cache
    initialize_session_state()
    clear_old_cache()
    
    # Render header and status
    render_app_header()
    render_dependency_status()
    
    # Render sidebar settings and get values
    lang_code, dpi, words_per_page, cached_files = render_sidebar_settings()
    
    # Main content area
    if st.session_state.processing_stage == 'pdf_ready' and st.session_state.extracted_texts:
        show_cached_content(words_per_page)
    else:
        show_upload_area(lang_code, dpi, words_per_page)
    
    # Render info section
    render_info_section()

if __name__ == "__main__":
    main()