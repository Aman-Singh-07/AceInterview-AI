import json


def _seed_resume_completed(client, role='DevOps', ats=80):
    with client.session_transaction() as sess:
        sess['analyzed_filename'] = 'resume_test.pdf'
        sess['uploaded_filename'] = 'resume_test.pdf'
        sess['target_role'] = role
        sess['resume_status'] = 'completed'
        sess['ats_score'] = ats


def test_render_interview_page(client):
    _seed_resume_completed(client, role='DevOps')

    response = client.get('/interview')
    assert response.status_code == 200
    assert b'DevOps' in response.data

def test_start_interview(client, mock_granite_ai):
    _seed_resume_completed(client, role='DevOps')
    mock_granite_ai.return_value = (json.dumps({
        "questions": [
            {"id": 1, "category": "General", "difficulty": "Medium", "question": "Q1?"}
        ]
    }), None)
    
    response = client.post('/api/interview/start', json={
        "role": "DevOps",
        "type": "Technical",
        "difficulty": "Medium",
        "num_questions": 1
    })
    
    assert response.status_code == 200
    json_data = response.get_json()
    assert json_data['status'] == 'success'
    assert json_data['first_question'] == 'Q1?'
    mock_granite_ai.assert_called_once()

def test_submit_answer(client, mock_granite_ai):
    _seed_resume_completed(client)
    with client.session_transaction() as sess:
        sess['interview_questions'] = [
            {"question": "Q1?"}
        ]
        sess['current_q_index'] = 0
        sess['interview_results'] = []
        
    mock_granite_ai.return_value = (json.dumps({
        "score": 8,
        "feedback": "Good job",
        "ideal_answer": "Better job"
    }), None)
    
    response = client.post('/api/interview/answer', json={
        "answer": "My answer"
    })
    
    assert response.status_code == 200
    json_data = response.get_json()
    assert json_data['status'] == 'success'
    assert json_data['is_complete'] is True
    
def test_submit_answer_no_json(client):
    _seed_resume_completed(client)
    response = client.post('/api/interview/answer', data="bad data", content_type='application/json')
    assert response.status_code == 400
