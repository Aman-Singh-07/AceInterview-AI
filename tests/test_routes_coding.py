import json

def test_render_coding_page(client):
    response = client.get('/coding')
    assert response.status_code == 200

def test_api_generate_coding(client, mock_granite_ai):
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
    with client.session_transaction() as sess:
        sess['active_problem'] = {"title": "Two Sum", "problem": "Find sum"}
        
    mock_granite_ai.return_value = (json.dumps({
        "syntax_score": 10,
        "logic_score": 10,
        "readability_score": 10,
        "complexity_score": 10,
        "overall_score": 10,
        "strengths": [],
        "weaknesses": [],
        "improvements": [],
        "time_complexity": "O(N)",
        "space_complexity": "O(N)",
        "edge_cases": [],
        "final_feedback": "Perfect"
    }), None)
    
    response = client.post('/api/coding/submit', json={"code": "def two_sum(): pass"})
    assert response.status_code == 200
    json_data = response.get_json()
    assert json_data['status'] == 'success'
    assert json_data['redirect'] == '/coding/result'

def test_api_submit_code_no_json(client):
    response = client.post('/api/coding/submit', data="bad", content_type='application/json')
    assert response.status_code == 400

def test_coding_result_page(client):
    with client.session_transaction() as sess:
        sess['last_review'] = {"overall_score": 90}
        sess['active_problem'] = {"title": "Two Sum"}
        
    response = client.get('/coding/result')
    assert response.status_code == 200

def test_coding_result_page_no_review(client):
    response = client.get('/coding/result', follow_redirects=True)
    assert response.status_code == 200
    # Follows redirect back to /coding
    assert request_path(response) == '/coding'

def request_path(response):
    return response.request.path
