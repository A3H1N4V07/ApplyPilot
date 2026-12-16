import io
import unittest
import zipfile
from fastapi.testclient import TestClient
from session_fixture import authorized_client
from app.main import app

TYPES = b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
DOCUMENT = b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Built Python APIs</w:t></w:r></w:p><w:p><w:r><w:t>Used PostgreSQL</w:t></w:r></w:p></w:body></w:document>'


def docx(document=DOCUMENT, types=TYPES):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", types)
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.client = authorized_client(app)

    def upload(self, name, data):
        return self.client.post(
            "/v1/resume/extract",
            files={"file": (name, data, "application/octet-stream")},
        )

    def test_extracts_docx_paragraphs(self):
        r = self.upload("resume.docx", docx())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["text"], "Built Python APIs\nUsed PostgreSQL")

    def test_rejects_fake_docx_and_wrong_content_type(self):
        self.assertEqual(self.upload("resume.docx", b"not a document").status_code, 400)
        self.assertEqual(
            self.upload(
                "resume.docx",
                docx(
                    types=b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>'
                ),
            ).status_code,
            400,
        )

    def test_rejects_xml_entities(self):
        malicious = b'<!DOCTYPE a [<!ENTITY x "boom">]><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:t>&x;</w:t></w:p></w:document>'
        self.assertEqual(
            self.upload("resume.docx", docx(document=malicious)).status_code, 400
        )

    def test_rejects_invalid_type_and_oversized_upload(self):
        self.assertEqual(self.upload("resume.txt", b"Hello").status_code, 400)
        self.assertEqual(self.upload("resume.pdf", b"x" * 2000001).status_code, 413)


if __name__ == "__main__":
    unittest.main()
