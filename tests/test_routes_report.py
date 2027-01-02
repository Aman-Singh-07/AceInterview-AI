def test_generate_report(client):
    with client.session_transaction() as sess:
        sess['target_role'] = 'Software Engineer'
        sess['ats_score'] = 90
        sess['interview_score'] = 80
        sess['coding_score'] = 85
        sess['overall_readiness'] = 88

    response = client.get('/report')
    assert response.status_code == 200
    assert b'Software Engineer' in response.data
    assert b'90%' in response.data
    assert b'80%' in response.data
    assert b'85%' in response.data
    assert b'Assessment Coverage' in response.data
    assert b'3/3 stages' in response.data
    assert b'Assessment Average' in response.data
    assert b'85%' in response.data
    assert b'AI-Estimated Readiness' not in response.data
