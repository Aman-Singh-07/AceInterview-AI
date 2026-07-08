import pdfplumber

def extract_text_from_pdf(pdf_path):
    """
    Extracts text from a PDF file using pdfplumber.
    Returns a tuple: (cleaned_text, error_message)
    """
    try:
        text = ""
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
        
        # Clean up empty lines and whitespace
        cleaned_text = "\n".join([line.strip() for line in text.split('\n') if line.strip()])
        
        if not cleaned_text:
            return None, "Unable to read resume. No text found or file is an image-based PDF."
            
        return cleaned_text, None
        
    except Exception as e:
        import logging
        logging.error(f"Error parsing PDF: {str(e)}")
        return None, "Unable to process this PDF. Please try a different file."