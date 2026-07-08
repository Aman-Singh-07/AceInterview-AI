import io
import json

def test_render_upload_page(client):
    response = client.get('/upload')
    assert response.status_code == 200
    assert b'Upload Resume' in response.data

def test_api_upload_success(client):
    data = {
        'role': 'Frontend Developer',
        'resume': (io.BytesIO(b"fake pdf content"), 'test.pdf')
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

def test_api_upload_no_file(client):
    response = client.post(
        '/api/upload',
        data={'role': 'Frontend Developer'},
        content_type='multipart/form-data'
    )
    assert response.status_code == 400
    assert response.get_json()['status'] == 'error'

def test_api_dashboard_start(client, mock_granite_ai):
    # Mocking granite isn't directly tested here because dashboard uses threading,
    # but we can test the start endpoint creates a job.
    with client.session_transaction() as sess:
        sess['target_role'] = 'Software Engineer'
        
    data = {'filename': 'test.pdf', 'role': 'Frontend Developer'}
    # First need a file on disk or mock os.path.exists
    import os
    from unittest.mock import patch
    
    with patch('os.path.exists', return_value=True):
        response = client.post('/api/dashboard/start', json=data)
        assert response.status_code == 200
        assert 'job_id' in response.get_json()
