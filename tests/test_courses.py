import zipfile

import pytest

from backend import courses, picker, tools
from backend.errors import ToolError


def make_docx(path, text):
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    with zipfile.ZipFile(path, "w") as file:
        file.writestr("word/document.xml", f'<w:document xmlns:w="{ns}"><w:body><w:p><w:r><w:t>{text}'
                                           "</w:t></w:r></w:p></w:body></w:document>")


def make_pdf(path, text):
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET"
    objects = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>",
               "<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents 4 0 R"
               "/Resources<</Font<</F1 5 0 R>>>>>>",
               f"<</Length {len(stream)}>>stream\n{stream}\nendstream",
               "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    body, offsets = "%PDF-1.4\n", []
    for number, item in enumerate(objects, 1):
        offsets.append(len(body))
        body += f"{number} 0 obj{item}endobj\n"
    table = "".join(f"{o:010} 00000 n \n" for o in offsets)
    path.write_bytes((f"{body}xref\n0 6\n0000000000 65535 f \n{table}trailer<</Size 6/Root 1 0 R>>\n"
                      f"startxref\n{len(body)}\n%%EOF").encode())


@pytest.fixture
def school(tmp_path, monkeypatch):
    root = tmp_path / "SAIT"
    (root / "CPRG305").mkdir(parents=True)
    make_docx(root / "CPRG305" / "Outline.docx", "Late labs lose ten percent per day.")
    make_pdf(root / "CPRG305" / "Week3.pdf", "Boundary value analysis")
    (root / "CPRG305" / "broken.pdf").write_bytes(b"not a pdf")
    (tmp_path / "secret.txt").write_text("boundary secret")
    monkeypatch.setenv("COURSE_FOLDER", str(root))
    return root


def test_finds_text_in_word_and_pdf(school):
    assert "ten percent" in courses.search_courses("late labs penalty")
    found = courses.search_courses("boundary value")
    assert "CPRG305/Week3.pdf" in found and "secret" not in found


def test_file_name_counts(school):
    assert "CPRG305/Outline.docx" in courses.search_courses("cprg305 outline")


def test_reads_one_file_by_page(school):
    (school / "long.txt").write_text("word " * 2000)
    assert "page 2 of 3" in courses.read_course_file("long.txt", "2")


@pytest.mark.parametrize("name", ["../secret.txt", "CPRG305/missing.pdf", ""])
def test_nothing_outside_the_folder(school, name):
    with pytest.raises(ToolError):
        courses.read_course_file(name)


def test_missing_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("COURSE_FOLDER", str(tmp_path / "nope"))
    with pytest.raises(ToolError, match="COURSE_FOLDER"):
        courses.search_courses("labs")


def test_private_and_offered(school):
    assert {"search_courses", "read_course_file"} <= set(tools.PRIVATE)
    allowed = tools.allowed_tools("what does the syllabus say", False)
    assert "search_courses" in picker.pick("what does the syllabus say", [], allowed)
    ok, result = tools.run("search_courses", '{"query": "late labs"}', False)
    assert ok and "ten percent" in result
