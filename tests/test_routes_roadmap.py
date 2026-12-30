import json


def _seed_roadmap_unlocked(client):
    with client.session_transaction() as sess:
        sess['analyzed_filename'] = 'resume_test.pdf'
        sess['uploaded_filename'] = 'resume_test.pdf'
        sess['target_role'] = 'Engineer'
        sess['resume_status'] = 'completed'
        sess['ats_score'] = 80
        sess['interview_status'] = 'completed'
        sess['interview_score'] = 75
        sess['coding_status'] = 'completed'
        sess['coding_score'] = 82


def test_render_roadmap_page(client):
    _seed_roadmap_unlocked(client)
    response = client.get('/roadmap')
    assert response.status_code == 200

def test_api_generate_roadmap(client, mock_granite_ai):
    _seed_roadmap_unlocked(client)
    mock_granite_ai.return_value = (json.dumps({
        "overall_readiness": 88,
        "summary": "Good",
        "priority_skills": [],
        "day_30_plan": [],
        "day_60_plan": [],
        "day_90_plan": [],
        "projects": [],
        "certifications": [],
        "resources": [],
        "motivation": "Keep going!"
    }), None)

    response = client.post('/api/roadmap/generate', json={})
    assert response.status_code == 200
    json_data = response.get_json()
    assert json_data['status'] == 'success'
    assert json_data['data']['overall_readiness'] == 88
    assert json_data['report_unlocked'] is True

def _seed_coach_unlocked(client):
    _seed_roadmap_unlocked(client)
    with client.session_transaction() as sess:
        sess['roadmap_status'] = 'completed'
        sess['roadmap_stale'] = False
        sess['roadmap_is_fallback'] = False
        sess['overall_readiness'] = 82


def test_api_coach_chat(client, mock_granite_ai):
    _seed_coach_unlocked(client)
    mock_granite_ai.return_value = ("Here is my advice", None)
    
    response = client.post('/api/roadmap/chat', json={"message": "Help me"})
    assert response.status_code == 200
    json_data = response.get_json()
    assert json_data['status'] == 'success'
    assert json_data['reply'] == "Here is my advice"

def test_api_coach_chat_no_json(client):
    _seed_coach_unlocked(client)
    response = client.post('/api/roadmap/chat', data="bad", content_type='application/json')
    assert response.status_code == 400
