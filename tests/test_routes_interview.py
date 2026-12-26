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
            {"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Q1?"}
        ]
    }), None)

    response = client.post('/api/interview/start', json={
        "role": "DevOps",
        "type": "Technical",
        "difficulty": "Medium",
        "num_questions": 1,
    })

    assert response.status_code == 200
    json_data = response.get_json()
    assert json_data['status'] == 'success'
    assert json_data['first_question'] == 'Q1?'
    assert json_data['total_questions'] == 1
    assert json_data['is_fallback'] is False
    assert json_data['is_partial'] is False
    assert json_data['interview_metadata']['interview_role'] == 'DevOps'
    assert json_data['interview_metadata']['interview_type'] == 'Technical'
    assert json_data['interview_metadata']['difficulty'] == 'Medium'
    assert json_data['interview_metadata']['configured_num_questions'] == 1
    assert json_data['interview_metadata']['lifecycle_status'] == 'in_progress'
    mock_granite_ai.assert_called_once()


def test_submit_answer(client, mock_granite_ai):
    _seed_resume_completed(client)
    with client.session_transaction() as sess:
        sess['interview_questions'] = [
            {"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Q1?"}
        ]
        sess['current_q_index'] = 0
        sess['interview_results'] = []
        sess['interview_status'] = 'in_progress'

    mock_granite_ai.return_value = (json.dumps({
        "rubric_type": "Technical",
        "dimensions": [
            {"key": "technical_correctness", "applicable": True, "rating": 3, "rationale": "Accurately identified namespaces and cgroups."},
            {"key": "reasoning_problem_solving", "applicable": True, "rating": 3, "rationale": "Clear mechanism summary."},
            {"key": "completeness_relevance", "applicable": True, "rating": 4, "rationale": "Directly answered the prompt."},
            {"key": "practical_application", "applicable": True, "rating": 3, "rationale": "Solid practical grounding."},
            {"key": "clarity_precision", "applicable": True, "rating": 3, "rationale": "Concise and precise."},
        ],
        "strengths": ["Clear explanation of container isolation."],
        "weaknesses": ["Could discuss resource limits and cgroups."],
        "improved_answer": "Explain namespaces, cgroups, and layered filesystems with a concrete example.",
        "interview_tip": "Tie architecture decisions back to operational trade-offs.",
    }), None)

    response = client.post('/api/interview/answer', json={
        "answer": "Containers isolate processes using Linux namespaces and cgroups.",
        "question_index": 0,
    })

    assert response.status_code == 200
    json_data = response.get_json()
    assert json_data['status'] == 'success'
    assert json_data['is_complete'] is True
    assert json_data['interview_status'] == 'completed'
    assert json_data['overall_interview_score'] == 80
    assert json_data['interview_scored_count'] == 1
    assert json_data['interview_unscored_count'] == 0
    assert json_data['unscored_indices'] == []
    assert json_data['is_fallback'] is False
    assert json_data['is_partial'] is False

    fb = json_data['feedback']
    assert isinstance(fb['score'], (int, float)) and not isinstance(fb['score'], bool)
    assert 0.0 <= fb['score'] <= 10.0
    assert fb['score'] == 8.0
    assert fb['strengths'] == ["Clear explanation of container isolation."]
    assert fb['weaknesses'] == ["Could discuss resource limits and cgroups."]
    assert "namespaces" in fb['improved_answer']
    assert "trade-offs" in fb['interview_tip']
    assert fb['quality'] == 'valid'
    assert fb['is_fallback'] is False
    assert fb['is_partial'] is False
    assert fb['score_is_fallback'] is False
    assert fb['missing_fields'] == []


def test_submit_answer_no_active_session_message(client):
    _seed_resume_completed(client)
    response = client.post('/api/interview/answer', json={"answer": "Valid answer text."})
    assert response.status_code == 400
    assert response.get_json()['message'] == "No active interview session. Please start an interview first."


def test_submit_answer_no_json(client):
    _seed_resume_completed(client)
    response = client.post('/api/interview/answer', data="bad data", content_type='application/json')
    assert response.status_code == 400
