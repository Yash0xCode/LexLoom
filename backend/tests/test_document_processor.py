from zipfile import ZIP_DEFLATED, ZipFile

import fitz

from app.services.document_processor import process_document_pipeline, validate_upload


def _write_docx_fixture(path):
    content_types = """<?xml version="1.0"?>
    <Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
      <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
      <Default Extension="xml" ContentType="application/xml"/>
      <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
    </Types>"""
    relationships = """<?xml version="1.0"?>
    <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
      <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
    </Relationships>"""
    document = """<?xml version="1.0"?>
    <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
                xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
      <w:body>
        <w:p><w:r><w:t>DOCX evidence fixture paragraph for legal review.</w:t></w:r></w:p>
        <w:p><w:r><w:t>Second paragraph preserves the user's document text.</w:t></w:r></w:p>
        <w:tbl><w:tr>
          <w:tc><w:p><w:r><w:t>Table date: 2026-10-05</w:t></w:r></w:p></w:tc>
          <w:tc><w:p><w:r><w:t>Amount: INR 5000</w:t></w:r></w:p></w:tc>
        </w:tr></w:tbl>
        <w:sectPr/>
      </w:body>
    </w:document>"""

    with ZipFile(path, "w", ZIP_DEFLATED) as docx:
        docx.writestr("[Content_Types].xml", content_types)
        docx.writestr("_rels/.rels", relationships)
        docx.writestr("word/document.xml", document)


def test_docx_pipeline_extracts_paragraphs_and_table_text(tmp_path):
    path = tmp_path / "evidence.docx"
    _write_docx_fixture(path)

    valid, message = validate_upload(
        path.name,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        path.stat().st_size,
    )
    assert valid, message

    text, processing_status, page_count, chunks = process_document_pipeline(
        str(path), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )

    assert processing_status == "PROCESSED"
    assert page_count == 1
    assert "DOCX evidence fixture paragraph" in text
    assert "Second paragraph preserves" in text
    assert "Table date: 2026-10-05" in text
    assert "Amount: INR 5000" in text
    assert chunks
    assert all(chunk["page_number"] == 1 for chunk in chunks)
    assert "Amount: INR 5000" in " ".join(chunk["text"] for chunk in chunks)


def test_pdf_pipeline_still_extracts_page_text(tmp_path):
    path = tmp_path / "evidence.pdf"
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (50, 72),
        "This PDF receipt confirms the purchase of goods, the payment date, and the total amount paid by the customer.",
    )
    document.save(path)
    document.close()

    text, processing_status, page_count, chunks = process_document_pipeline(
        str(path), "application/pdf"
    )

    assert processing_status == "PROCESSED"
    assert page_count == 1
    assert "PDF receipt confirms" in text
    assert chunks
    assert chunks[0]["page_number"] == 1
