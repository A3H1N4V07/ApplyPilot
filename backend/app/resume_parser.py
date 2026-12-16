"""Extract text from small PDF and DOCX files without executing their content."""

import io
import zipfile
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from pypdf import PdfReader

MAX_FILE_BYTES = 2_000_000
MAX_DOCX_XML_BYTES = 8_000_000
MAX_ARCHIVE_BYTES = 15_000_000
WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
CONTENT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
DOCX_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
)


class ResumeError(ValueError):
    pass


def extract_pdf(data: bytes) -> str:
    if not data.startswith(b"%PDF-"):
        raise ResumeError("File is not a valid PDF.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted or len(reader.pages) > 10:
            raise ResumeError("Use an unencrypted PDF of at most 10 pages.")
        return "\n".join(page.extract_text() or "" for page in reader.pages).strip()
    except ResumeError:
        raise
    except Exception as exc:
        raise ResumeError("Could not read this PDF.") from exc


def extract_docx(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            names = [entry.filename for entry in entries]
            if (
                len(entries) > 2000
                or len(names) != len(set(names))
                or sum(entry.file_size for entry in entries) > MAX_ARCHIVE_BYTES
            ):
                raise ResumeError("DOCX contents are too large or invalid.")
            if "word/document.xml" not in names or "[Content_Types].xml" not in names:
                raise ResumeError("File is not a valid DOCX.")
            document_info = archive.getinfo("word/document.xml")
            types_info = archive.getinfo("[Content_Types].xml")
            if (
                document_info.file_size > MAX_DOCX_XML_BYTES
                or types_info.file_size > 100_000
            ):
                raise ResumeError("DOCX contents are too large.")
            types = ElementTree.fromstring(archive.read(types_info))
            valid = any(
                node.attrib.get("PartName") == "/word/document.xml"
                and node.attrib.get("ContentType") == DOCX_CONTENT_TYPE
                for node in types.findall(f"{{{CONTENT_NS}}}Override")
            )
            if not valid:
                raise ResumeError("File is not a standard DOCX document.")
            root = ElementTree.fromstring(archive.read(document_info))
            paragraphs = []
            for paragraph in root.iter(f"{{{WORD_NS}}}p"):
                parts = []
                for node in paragraph.iter():
                    if node.tag == f"{{{WORD_NS}}}t":
                        parts.append(node.text or "")
                    elif node.tag == f"{{{WORD_NS}}}tab":
                        parts.append("\t")
                    elif node.tag in {f"{{{WORD_NS}}}br", f"{{{WORD_NS}}}cr"}:
                        parts.append("\n")
                text = "".join(parts).strip()
                if text:
                    paragraphs.append(text)
            return "\n".join(paragraphs).strip()
    except ResumeError:
        raise
    except (
        zipfile.BadZipFile,
        KeyError,
        RuntimeError,
        OSError,
        ValueError,
        NotImplementedError,
        EOFError,
        DefusedXmlException,
        ElementTree.ParseError,
    ) as exc:
        raise ResumeError(
            "Could not read this DOCX. Use a valid, unencrypted document."
        ) from exc


def extract_resume(filename: str, data: bytes) -> tuple[str, bool]:
    if len(data) > MAX_FILE_BYTES:
        raise ResumeError("File must be smaller than 2 MB.")
    lower = filename.lower()
    if lower.endswith(".pdf"):
        text = extract_pdf(data)
    elif lower.endswith(".docx"):
        text = extract_docx(data)
    else:
        raise ResumeError("Upload a PDF or DOCX file.")
    if not text:
        raise ResumeError(
            "No text found. Scanned PDFs and image-only documents are not supported; paste your resume instead."
        )
    return text[:20000], len(text) > 20000
