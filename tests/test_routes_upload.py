import io
import json


def test_render_upload_page(client):
    response = client.get('/upload')
    assert response.status_code == 200
    assert b'Upload Resume' in response.data


def test_api_upload_success(client, synthetic_pdf_bytes):
    data = {
        'role': 'Frontend Developer',
        'resume': (io.BytesIO(synthetic_pdf_bytes), 'test.pdf')
    }
    response = client.post(
        '/api/upload',
        data=data,
        content_type='multipart/form-data'
    )
    assert response.status_code == 200
    json_data = response.get_json()
    assert json_data['status'] == 'success'
    assert json_data['role'] == 'Frontend Developer'
    import re
    assert re.fullmatch(r'resume_[0-9a-f]{32}\.pdf', json_data['filename'])
    assert 'test' not in json_data['filename']


def test_api_upload_no_file(client):
    response = client.post(
        '/api/upload',
        data={'role': 'Frontend Developer'},
        content_type='multipart/form-data'
    )
    assert response.status_code == 400
    assert response.get_json()['status'] == 'error'


def test_api_dashboard_start(client, mock_granite_ai, synthetic_pdf_bytes):
    mock_granite_ai.return_value = (json.dumps({
        "candidate_summary": "Solid developer",
        "ats_score": 82,
        "interview_score": 78,
        "technical_skills": ["Python"],
        "missing_skills": ["Docker"],
        "strengths": ["APIs"],
        "improvements": ["Testing"],
        "recommended_topics": ["System Design"],
        "suggestions": ["Add metrics"]
    }), None)

    upload_res = client.post(
        '/api/upload',
        data={
            'role': 'Frontend Developer',
            'resume': (io.BytesIO(synthetic_pdf_bytes), 'test.pdf')
        },
        content_type='multipart/form-data'
    )
    assert upload_res.status_code == 200
    filename = upload_res.get_json()['filename']

    response = client.post(
        '/api/dashboard/start',
        json={'filename': filename, 'role': 'Frontend Developer'}
    )
    assert response.status_code == 200
    assert 'job_id' in response.get_json()
