# OCR2PDF - PDF Text Extraction Tool

User-friendly Streamlit application for extracting text from PDF files using OCR (Optical Character Recognition) with multi-language support, especially optimized for Greek and English text.

![Python](https://img.shields.io/badge/python-v3.7+-blue.svg)
![Streamlit](https://img.shields.io/badge/streamlit-v1.28+-red.svg)
![License](https://img.shields.io/badge/license-MIT-green.svg)

## 🌟 Features

- **Multi-Language OCR**: Support for English, Greek, and mixed language documents
- **High-Quality Text Extraction**: Optimized OCR settings for maximum accuracy
- **PDF Generation**: Convert extracted text back to searchable PDF format
- **Smart Caching**: Intelligent file caching to avoid re-processing documents
- **Greek Text Optimization**: Special handling and cleanup for Greek OCR text
- **Unicode Support**: Full Unicode compatibility with proper font handling
- **User-Friendly Interface**: Clean, intuitive web-based interface
- **One-Click Launch**: Simple batch file for easy execution
- **Progress Tracking**: Real-time progress bars for long operations
- **Error Handling**: Robust error management with detailed logging

## 🚀 Quick Start

### Prerequisites

Before running the application, ensure you have:

1. **Python 3.7+** installed on your system
2. **Tesseract OCR** installed and added to your system PATH
   - Windows: Download from [GitHub Tesseract](https://github.com/tesseract-ocr/tesseract)
   - Make sure to add Tesseract to your PATH during installation

### Installation & Launch

1. **Clone or download** this repository
2. **Double-click** `OCR2PDF.bat` to launch the application
3. The application will automatically:
   - Check Python installation
   - Install required dependencies
   - Start the web interface
   - Open your browser to the application

## 📋 System Requirements

- **Operating System**: Windows 10/11 (primary), Linux/macOS (with minor modifications)
- **Python**: Version 3.7 or higher
- **RAM**: Minimum 4GB (8GB recommended for large PDFs)
- **Storage**: 100MB for dependencies + cache storage
- **Tesseract OCR**: Latest version recommended

## 🔧 Dependencies

The application automatically installs these Python packages:

- `streamlit>=1.28.0` - Web application framework
- `PyMuPDF>=1.23.0` - PDF processing and rendering
- `pytesseract>=0.3.10` - OCR engine interface
- `Pillow>=10.0.0` - Image processing
- `reportlab>=4.0.0` - PDF generation with Unicode support
- `pdf2image>=1.16.0` - PDF to image conversion

## 💡 How to Use

### Basic Workflow

1. **Launch** the application using `OCR2PDF.bat`
2. **Configure** language and quality settings in the sidebar:
   - Choose language: English, Greek, or Greek+English
   - Adjust DPI for quality vs. speed balance
   - Set words per page for PDF output
3. **Upload** your PDF file using the file uploader
4. **Wait** for OCR processing (progress bar shows status)
5. **Review** extracted text in the interface
6. **Download** the processed text as a new PDF

### Advanced Features

- **Cache Management**: Previously processed files are cached for instant access
- **Quality Control**: Adjust DPI settings (150-300) for optimal results
- **Greek Text Handling**: Automatic detection and cleanup of Greek OCR artifacts
- **Batch Processing**: Process multiple files by reloading after each completion

## 📁 Project Structure

```
OCR2PDF/
├── app.py              # Main application file
├── OCR2PDF.bat         # One-click launcher
├── requirements.txt    # Python dependencies
├── README.md          # This file
├── cache/             # Cached OCR results
└── logs/              # Application logs
```

## ⚙️ Configuration

The application includes smart defaults but can be customized:

### OCR Settings
- **DPI**: 150-300 (higher = better quality, slower processing)
- **Language**: English, Greek, or combined detection
- **Cache Duration**: 7 days (automatically cleaned)

### PDF Generation
- **Words per Page**: 400-800 (configurable)
- **Font**: Automatic Unicode font detection
- **Encoding**: UTF-8 with Greek character support

## 🐛 Troubleshooting

### Common Issues

**Application won't start:**
- Ensure Python is installed and in PATH
- Check that Tesseract OCR is properly installed
- Run the batch file as Administrator if needed

**OCR results are poor:**
- Increase DPI setting (try 300)
- Ensure PDF has good image quality
- Check if the correct language is selected

**Greek text appears corrupted:**
- Use "Greek + English" language setting
- Check that your system supports Unicode display
- The application automatically cleans common OCR artifacts

**Browser doesn't open:**
- Manually navigate to the URL shown in the console
- Check Windows Firewall settings
- Try a different browser

### Logs

Check the `logs/ocr_app.log` file for detailed error information and processing status.

### Development Setup

For development, you can run the application directly:

```bash
# Install dependencies
pip install -r requirements.txt

# Run the application
streamlit run app.py
```

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 📊 Performance Notes

- **Small PDFs** (1-10 pages): Process in 30-60 seconds
- **Medium PDFs** (10-50 pages): Process in 2-5 minutes
- **Large PDFs** (50+ pages): May take 10+ minutes depending on system

Processing time depends on:
- PDF image quality and resolution
- Number of pages
- Language complexity (Greek text takes longer)
- System specifications

## Contact
Built by Thomas Pravinos.
Contact: tpravinos99@gmail.com or GitHub.