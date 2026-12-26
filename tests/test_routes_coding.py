import json


def _seed_resume_completed(client):
    with client.session_transaction() as sess:
        sess['analyzed_filename'] = 'resume_test.pdf'
        sess['uploaded_filename'] = 'resume_test.pdf'
        sess['target_role'] = 'Engineer'
        sess['resume_status'] = 'completed'
        sess['ats_score'] = 80


def test_render_coding_page(client):
    _seed_resume_completed(client)
    response = client.get('/coding')
    assert response.status_code == 200

def test_api_generate_coding(client, mock_granite_ai):
    _seed_resume_completed(client)
    mock_granite_ai.return_value = (json.dumps({
        "title": "Two Sum",
        "difficulty": "Easy",
        "problem": "Find sum",
        "examples": [],
        "constraints": [],
        "topics": [],
        "expected_time": "15m",
        "hints": []
    }), None)
    
    response = client.post('/api/coding/generate', json={"role": "Engineer", "difficulty": "Easy"})
    assert response.status_code == 200
    json_data = response.get_json()
    assert json_data['status'] == 'success'
    assert json_data['data']['title'] == 'Two Sum'
    
def test_api_submit_code(client, mock_granite_ai):
    _seed_resume_completed(client)
    with client.session_transaction() as sess:
        sess['active_problem'] = {
            "problem_id": "prob_test0001",
            "title": "Two Sum",
            "difficulty": "Easy",
            "problem": "Find two indices whose values sum to target.",
            "examples": ["Input: [2,7,11,15], target=9 -> [0,1]"],
            "constraints": ["2 <= n <= 10^4"],
            "topics": ["Array", "Hash Table"],
            "expected_time": "20 mins",
            "hints": ["Use a hash map."],
            "is_fallback": False,
            "is_partial": False,
            "provenance": "ai_generated",
        }
        sess['coding_status'] = 'in_progress'

    mock_granite_ai.return_value = (json.dumps({
        "syntax_score": 18,
        "logic_score": 34,
        "readability_score": 12,
        "complexity_score": 12,
        "edge_cases_score": 8,
        "total_score": 10,  # Model-emitted total MUST be ignored (server sum = 84)
        "syntax_feedback": "Clean Python syntax.",
        "logic_feedback": "Correct single-pass hash map lookup.",
        "readability_feedback": "Clear variable naming.",
        "time_complexity": "O(n)",
        "space_complexity": "O(n)",
        "bugs": [],
        "improvements": ["Add type annotations."],
        "explanation": "Solid O(n) static solution review.",
    }), None)

    response = client.post('/api/coding/submit', json={"code": "def two_sum(nums, target):\n    return [0, 1]\n", "language": "python"})
    assert response.status_code == 200
    json_data = response.get_json()
    assert json_data['status'] == 'success'
    assert json_data['redirect'] == '/coding/result'
    assert json_data['coding_status'] == 'completed'
    assert json_data['is_fallback'] is False
    assert json_data['score_is_fallback'] is False
    assert json_data['evaluation_status'] == 'valid'

    with client.session_transaction() as sess:
        assert sess['coding_status'] == 'completed'
        assert sess['coding_score'] == 84
        assert sess['last_review']['total_score'] == 84
        assert sess['last_review']['model_score_ignored'] is True
        assert sess['last_review']['is_fallback'] is False
        assert sess['last_review']['score_is_fallback'] is False

def test_api_submit_code_no_json(client):
    _seed_resume_completed(client)
    response = client.post('/api/coding/submit', data="bad", content_type='application/json')
    assert response.status_code == 400

def test_coding_result_page(client):
    _seed_resume_completed(client)
    with client.session_transaction() as sess:
        sess['last_review'] = {"overall_score": 90}
        sess['active_problem'] = {"title": "Two Sum"}

    response = client.get('/coding/result')
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Not Evaluable (Not Scored)" in html
    assert "55 / 100" not in html
    assert "90 / 100" not in html

def test_coding_result_page_no_review(client):
    _seed_resume_completed(client)
    response = client.get('/coding/result', follow_redirects=True)
    assert response.status_code == 200
    # Follows redirect back to /coding
    assert request_path(response) == '/coding'

def request_path(response):
    return response.request.path
