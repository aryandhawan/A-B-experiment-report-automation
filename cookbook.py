import fitz
import pymupdf4llm


def load_cookbook_as_markdown(pdf_path: str) -> str:
    """
    Reads a PDF and returns its content as clean markdown text —
    preserving headers, lists, and structure, unlike plain text extraction.
    """
    md_text = pymupdf4llm.to_markdown(pdf_path)
    return md_text


if __name__ == "__main__":
   
    pdf_path = "./cookbook.pdf"  
    markdown_content = load_cookbook_as_markdown(pdf_path)
    print(markdown_content)