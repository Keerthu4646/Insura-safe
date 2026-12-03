import pytest
from app.main import guard_upload
from insurasafe_common.errors import ApiError

PDF = b"%PDF-1.7\n1 0 obj<<>>endobj\n%%EOF"


def test_pdf_accepted():
    assert guard_upload(PDF, "a.pdf", "application/pdf") == "application/pdf"


@pytest.mark.parametrize("data,status", [(b"MZ\x90\x00 exe", 415), (b"", 422), (PDF + b"/JavaScript", 422),
                                         (b"%PDF-1.4 X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!", 422)])
def test_upload_guardian_rejects(data, status):
    with pytest.raises(ApiError) as e:
        guard_upload(data, "x.pdf", "application/pdf")
    assert e.value.status == status
